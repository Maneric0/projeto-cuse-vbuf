#!/usr/bin/env python3
"""
Painel grafico do vbuf e do vmouse (Python 3 + Tkinter).

Mostra o estado dos dois drivers CUSE, permite mudar o modo do vbuf, escrever e
ler o buffer, controlar e injetar eventos no mouse (inclusive no ponteiro real
da tela) e iniciar ou parar os daemons.

Uso:
    python3 ui/painel.py              # dispositivos reais (/dev/vbuf, /dev/vmouse)
    python3 ui/painel.py --simulado   # sem daemons: dados simulados

A comunicacao com os drivers usa as mesmas syscalls dos clientes em C
(open/read/write/ioctl/close). Os codigos de ioctl e os layouts das structs
espelham src/ioctl_cmds.h, src/mouse_ioctl.h e src/daemon_info.h.
"""

import argparse
import collections
import errno
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import time

try:
    import fcntl
except ImportError:  # Windows: apenas o modo --simulado funciona
    fcntl = None

try:
    import tkinter as tk
    from tkinter import font as tkfont
    from tkinter import messagebox, simpledialog, ttk
except ImportError:
    sys.stderr.write("Tkinter nao encontrado. Instale com: sudo apt install python3-tk\n")
    sys.exit(1)

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --------------------------------------------------------------------------
# Interface binaria com os drivers (espelho dos headers em src/)
# --------------------------------------------------------------------------

_IOC_NONE, _IOC_WRITE, _IOC_READ = 0, 1, 2


def _ioc(direcao, tipo, numero, tamanho):
    return (direcao << 30) | (tamanho << 16) | (ord(tipo) << 8) | numero


def _io(tipo, numero):
    return _ioc(_IOC_NONE, tipo, numero, 0)


def _ior(tipo, numero, tamanho):
    return _ioc(_IOC_READ, tipo, numero, tamanho)


def _iow(tipo, numero, tamanho):
    return _ioc(_IOC_WRITE, tipo, numero, tamanho)


INT32 = struct.Struct("=i")
UINT32 = struct.Struct("=I")
VBUF_STATS = struct.Struct("=8Qi4x")       # struct vbuf_stats, 72 bytes
DAEMON_INFO = struct.Struct("=iIIIQ")      # struct vdaemon_info, 24 bytes
VMOUSE_ESTADO = struct.Struct("=4i2I4Q")   # struct vmouse_estado, 56 bytes
VMOUSE_EVENTO = struct.Struct("=4i")       # struct vmouse_evento, 16 bytes
INPUT_EVENT = struct.Struct("@llHHi")      # struct input_event, 24 bytes em 64 bits

VBUF_CAPACIDADE = 4096
VBUF_RESET = _io("V", 1)
VBUF_GET_STATS = _ior("V", 2, VBUF_STATS.size)
VBUF_SET_MODE = _iow("V", 3, INT32.size)
VBUF_SHUTDOWN = _io("V", 6)
VBUF_GET_INFO = _ior("V", 7, DAEMON_INFO.size)
VBUF_CLEAR_LINE = _iow("V", 8, UINT32.size)

VMOUSE_LARGURA, VMOUSE_ALTURA, VMOUSE_FILA = 800, 600, 256
VMOUSE_GET_STATE = _ior("M", 1, VMOUSE_ESTADO.size)
VMOUSE_SET_MODE = _iow("M", 2, INT32.size)
VMOUSE_RESET = _io("M", 4)
VMOUSE_INJECT = _iow("M", 5, VMOUSE_EVENTO.size)
VMOUSE_SHUTDOWN = _io("M", 6)
VMOUSE_GET_INFO = _ior("M", 7, DAEMON_INFO.size)
VMOUSE_SET_REAL = _iow("M", 8, INT32.size)

MODOS_VBUF = ("OFFLINE", "ONLINE", "SUSPENSO")

EV_SYN, EV_KEY, EV_REL = 0, 1, 2
BTN_LEFT = 272
NOMES_TIPO = {EV_SYN: "EV_SYN", EV_KEY: "EV_KEY", EV_REL: "EV_REL"}
NOMES_CODIGO = {
    (EV_SYN, 0): "SYN_REPORT",
    (EV_KEY, BTN_LEFT): "BTN_LEFT",
    (EV_REL, 0): "REL_X",
    (EV_REL, 1): "REL_Y",
}

INT32_MIN, INT32_MAX = -(2 ** 31), 2 ** 31 - 1
TEMPO_PADRAO = 1800  # o mesmo do make start: o daemon encerra sozinho em 30 min

DICAS = {
    errno.EACCES: "sem permissão no /dev: rode scripts/setup_env.sh (regra udev)",
    errno.ENOENT: "o dispositivo não existe: daemon parado",
    errno.ENODEV: "o vbuf está OFFLINE",
    errno.EAGAIN: "o vbuf está SUSPENSO",
    errno.ENOSPC: "buffer cheio: use RESET",
    errno.EPERM: "não permitido (transição proibida, ou só root/dono do daemon)",
    errno.EINVAL: "argumento inválido",
    errno.ENOTTY: "ioctl desconhecido pelo driver (binário antigo? rode make)",
}


def descrever_erro(exc):
    nome = errno.errorcode.get(exc.errno, str(exc.errno))
    dica = DICAS.get(exc.errno)
    return "%s (%s)" % (dica, nome) if dica else "%s (%s)" % (exc.strerror, nome)


def duracao(segundos):
    minutos, segs = divmod(max(int(segundos), 0), 60)
    horas, minutos = divmod(minutos, 60)
    if horas:
        return "%dh%02dm" % (horas, minutos)
    if minutos:
        return "%dm%02ds" % (minutos, segs)
    return "%ds" % segs


def descrever_evento(evento):
    _seg, _useg, tipo, codigo, valor = evento
    nome_tipo = NOMES_TIPO.get(tipo, "tipo %d" % tipo)
    nome_codigo = NOMES_CODIGO.get((tipo, codigo), "code %d" % codigo)
    texto_valor = "%+d" % valor if tipo == EV_REL else str(valor)
    return "%-6s %-10s %s" % (nome_tipo, nome_codigo, texto_valor)


# --------------------------------------------------------------------------
# Acesso aos dispositivos reais
# --------------------------------------------------------------------------

class Dispositivo:
    """Descritor persistente para os ioctls: as consultas nao reabrem o /dev."""

    def __init__(self, caminho):
        self.caminho = caminho
        self._fd = None

    def existe(self):
        return os.path.exists(self.caminho)

    def fechar(self):
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def ioctl(self, comando, arg=0, tamanho_saida=0):
        if self._fd is None:
            self._fd = os.open(self.caminho, os.O_RDWR | os.O_NONBLOCK)
        try:
            if tamanho_saida:
                buf = bytearray(tamanho_saida)
                fcntl.ioctl(self._fd, comando, buf, True)
                return bytes(buf)
            fcntl.ioctl(self._fd, comando, arg)
            return b""
        except OSError as exc:
            if exc.errno in (errno.ENODEV, errno.ENOTCONN, errno.EIO, errno.EBADF):
                self.fechar()  # daemon morreu ou foi reiniciado
            raise


def ler_info(dispositivo, comando):
    valores = DAEMON_INFO.unpack(dispositivo.ioctl(comando, tamanho_saida=DAEMON_INFO.size))
    return dict(zip(("pid", "dono_uid", "tempo_limite", "tempo_restante", "ativo_ha"), valores))


class VbufReal:
    def __init__(self, caminho="/dev/vbuf"):
        self.caminho = caminho
        self.dev = Dispositivo(caminho)

    def existe(self):
        return self.dev.existe()

    def fechar(self):
        self.dev.fechar()

    def stats(self):
        valores = VBUF_STATS.unpack(self.dev.ioctl(VBUF_GET_STATS, tamanho_saida=VBUF_STATS.size))
        chaves = ("opens", "reads", "writes", "ioctls", "erros",
                  "bytes_lidos", "bytes_escritos", "tamanho", "modo")
        return dict(zip(chaves, valores))

    def info(self):
        return ler_info(self.dev, VBUF_GET_INFO)

    def set_mode(self, modo):
        self.dev.ioctl(VBUF_SET_MODE, INT32.pack(modo))

    def reset(self):
        self.dev.ioctl(VBUF_RESET)

    def limpar_linha(self, linha):
        self.dev.ioctl(VBUF_CLEAR_LINE, UINT32.pack(linha))

    def shutdown(self):
        self.dev.ioctl(VBUF_SHUTDOWN)
        self.dev.fechar()

    def escrever(self, dados):
        fd = os.open(self.caminho, os.O_WRONLY)
        try:
            return os.write(fd, dados)
        finally:
            os.close(fd)

    def ler(self):
        """Como o cat: abre, le ate o EOF e fecha."""
        fd = os.open(self.caminho, os.O_RDONLY)
        partes = []
        try:
            while True:
                bloco = os.read(fd, VBUF_CAPACIDADE)
                if not bloco:
                    break
                partes.append(bloco)
        finally:
            os.close(fd)
        return b"".join(partes)


class VmouseReal:
    def __init__(self, caminho="/dev/vmouse"):
        self.caminho = caminho
        self.dev = Dispositivo(caminho)
        self._fd_eventos = None

    def existe(self):
        return self.dev.existe()

    def fechar_eventos(self):
        if self._fd_eventos is not None:
            try:
                os.close(self._fd_eventos)
            except OSError:
                pass
            self._fd_eventos = None

    def fechar(self):
        self.dev.fechar()
        self.fechar_eventos()

    def estado(self):
        valores = VMOUSE_ESTADO.unpack(
            self.dev.ioctl(VMOUSE_GET_STATE, tamanho_saida=VMOUSE_ESTADO.size))
        chaves = ("x", "y", "botoes", "modo", "fila", "ponteiro_real",
                  "gerados", "lidos", "descartados", "reads")
        return dict(zip(chaves, valores))

    def info(self):
        return ler_info(self.dev, VMOUSE_GET_INFO)

    def set_mode(self, modo):
        self.dev.ioctl(VMOUSE_SET_MODE, INT32.pack(modo))

    def set_real(self, ligar):
        self.dev.ioctl(VMOUSE_SET_REAL, INT32.pack(ligar))

    def reset(self):
        self.dev.ioctl(VMOUSE_RESET)

    def injetar(self, dx, dy, botao):
        self.dev.ioctl(VMOUSE_INJECT, VMOUSE_EVENTO.pack(dx, dy, botao, 0))

    def shutdown(self):
        self.dev.ioctl(VMOUSE_SHUTDOWN)
        self.fechar()

    def ler_eventos(self, maximo=64):
        if self._fd_eventos is None:
            self._fd_eventos = os.open(self.caminho, os.O_RDONLY | os.O_NONBLOCK)
        try:
            dados = os.read(self._fd_eventos, INPUT_EVENT.size * maximo)
        except BlockingIOError:
            return []  # fila vazia: o driver responde EAGAIN
        except OSError:
            self.fechar_eventos()
            raise
        tamanho = INPUT_EVENT.size
        return [INPUT_EVENT.unpack_from(dados, i)
                for i in range(0, len(dados) - tamanho + 1, tamanho)]


class ProcessoDaemon:
    """Daemon iniciado pelo painel: sudo ./<nome> -f -t N, saida em arquivo."""

    def __init__(self, nome):
        self.nome = nome
        self.binario = os.path.join(RAIZ, nome)
        self.arquivo_log = os.path.join(tempfile.gettempdir(), "painel-%s.log" % nome)
        self.proc = None
        self.ajustar_permissao = False
        self._saida_informada = True

    def rodando_pelo_painel(self):
        return self.proc is not None and self.proc.poll() is None

    def iniciar(self, tempo, pedir_senha):
        if not os.path.exists(self.binario):
            raise RuntimeError("%s não existe: rode make" % self.binario)
        comando = [self.binario, "-f", "-t", str(tempo)]

        senha = None
        if os.geteuid() != 0:
            if shutil.which("sudo") is None:
                raise RuntimeError("sudo não encontrado")
            sem_senha = subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL).returncode == 0
            if sem_senha:
                comando = ["sudo", "-n"] + comando
            else:
                senha = pedir_senha()
                if senha is None:
                    return False
                comando = ["sudo", "-S", "-p", ""] + comando

        # Arquivo em vez de pipe: se o painel fechar, o daemon continua com
        # onde escrever o log (um pipe sem leitor o mataria com SIGPIPE).
        with open(self.arquivo_log, "wb") as saida:
            self.proc = subprocess.Popen(
                comando, cwd=RAIZ,
                stdin=subprocess.PIPE if senha is not None else subprocess.DEVNULL,
                stdout=saida, stderr=subprocess.STDOUT)
        if senha is not None:
            try:
                self.proc.stdin.write((senha + "\n").encode())
                self.proc.stdin.close()
            except OSError:
                pass
        self._saida_informada = False
        self.ajustar_permissao = os.geteuid() != 0
        return True

    def saida_nova(self):
        """Codigo de saida do processo, informado uma unica vez."""
        if self.proc is None or self._saida_informada:
            return None
        codigo = self.proc.poll()
        if codigo is not None:
            self._saida_informada = True
        return codigo

    def terminar(self):
        if self.rodando_pelo_painel():
            self.proc.terminate()  # o sudo repassa o SIGTERM ao daemon

    def liberar_dispositivo(self, caminho):
        """Sem a regra udev do setup_env.sh, o /dev nasce 0600 (so root)."""
        self.ajustar_permissao = False
        if not os.access(caminho, os.R_OK | os.W_OK):
            subprocess.run(["sudo", "-n", "chmod", "666", caminho], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --------------------------------------------------------------------------
# Modo simulado: mesmo contrato dos backends reais, sem /dev nem root
# --------------------------------------------------------------------------

class _Simulado:
    def __init__(self, nome):
        self.nome = nome
        self.caminho = "/dev/" + nome
        self.rodando = False
        self.inicio = 0.0
        self.limite = 0
        self.pid = 0

    def _erro(self, codigo):
        raise OSError(codigo, os.strerror(codigo))

    def _checar(self):
        if self.rodando and self.limite and time.monotonic() - self.inicio >= self.limite:
            self.rodando = False
        if not self.rodando:
            self._erro(errno.ENOENT)

    def existe(self):
        try:
            self._checar()
        except OSError:
            return False
        return True

    def fechar(self):
        pass

    def iniciar(self, tempo):
        self.rodando = True
        self.inicio = time.monotonic()
        self.limite = tempo
        self.pid = random.randint(2000, 30000)
        self._ao_iniciar()

    def info(self):
        self._checar()
        decorrido = int(time.monotonic() - self.inicio)
        restante = max(self.limite - decorrido, 0) if self.limite else 0
        return {"pid": self.pid, "dono_uid": 1000, "tempo_limite": self.limite,
                "tempo_restante": restante, "ativo_ha": decorrido}

    def shutdown(self):
        self._checar()
        self.rodando = False


class VbufSimulado(_Simulado):
    def __init__(self):
        super().__init__("vbuf")
        self._ao_iniciar()

    def _ao_iniciar(self):
        self.buffer = bytearray()
        self.modo = 1
        self.c = dict(opens=0, reads=0, writes=0, ioctls=0, erros=0,
                      bytes_lidos=0, bytes_escritos=0)

    def _erro(self, codigo):
        if self.rodando:
            self.c["erros"] += 1
        super()._erro(codigo)

    def _checar_io(self):
        if self.modo == 0:
            self._erro(errno.ENODEV)
        if self.modo == 2:
            self._erro(errno.EAGAIN)

    def stats(self):
        self._checar()
        self.c["ioctls"] += 1
        dados = dict(self.c)
        dados["tamanho"] = len(self.buffer)
        dados["modo"] = self.modo
        return dados

    def set_mode(self, modo):
        self._checar()
        self.c["ioctls"] += 1
        if modo not in (0, 1, 2):
            self._erro(errno.EINVAL)
        if self.modo == 0 and modo == 2:
            self._erro(errno.EPERM)
        self.modo = modo

    def reset(self):
        self._checar()
        self.c["ioctls"] += 1
        self.buffer.clear()

    def limpar_linha(self, linha):
        self._checar()
        self.c["ioctls"] += 1
        self._checar_io()
        linhas = bytes(self.buffer).splitlines(keepends=True)
        if not 1 <= linha <= len(linhas):
            self._erro(errno.EINVAL)
        del linhas[linha - 1]
        self.buffer = bytearray(b"".join(linhas))

    def escrever(self, dados):
        self._checar()
        self.c["opens"] += 1
        self._checar_io()
        if len(self.buffer) + len(dados) > VBUF_CAPACIDADE:
            self._erro(errno.ENOSPC)
        self.buffer += dados
        self.c["writes"] += 1
        self.c["bytes_escritos"] += len(dados)
        return len(dados)

    def ler(self):
        self._checar()
        self.c["opens"] += 1
        self._checar_io()
        self.c["reads"] += 2  # dados + EOF
        self.c["bytes_lidos"] += len(self.buffer)
        return bytes(self.buffer)


class VmouseSimulado(_Simulado):
    """Porta em Python da logica de src/mouse.c (gerador a cada 25 ms)."""

    PASSO = 4
    TICK = 0.025

    def __init__(self):
        super().__init__("vmouse")
        self._ao_iniciar()

    def _ao_iniciar(self):
        self.modo = 1
        self.ponteiro_real = 0
        self.fila = collections.deque()
        self.gerados = self.lidos = self.descartados = self.reads = 0
        self._zerar_posicao()
        self.ultimo = time.monotonic()

    def _zerar_posicao(self):
        self.x, self.y = VMOUSE_LARGURA // 2, VMOUSE_ALTURA // 2
        self.dir_x = self.dir_y = 1
        self.botoes = 0
        self.tick = 0

    def _enfileirar(self, tipo, codigo, valor):
        if len(self.fila) == VMOUSE_FILA:
            self.fila.popleft()
            self.descartados += 1
        agora = time.time()
        self.fila.append((int(agora), int((agora % 1) * 1e6), tipo, codigo, valor))
        self.gerados += 1

    def _mover(self, dx, dy):
        novo_x = min(max(self.x + dx, 0), VMOUSE_LARGURA - 1)
        novo_y = min(max(self.y + dy, 0), VMOUSE_ALTURA - 1)
        real_dx, real_dy = novo_x - self.x, novo_y - self.y
        if real_dx:
            self._enfileirar(EV_REL, 0, real_dx)
        if real_dy:
            self._enfileirar(EV_REL, 1, real_dy)
        self.x, self.y = novo_x, novo_y
        return bool(real_dx or real_dy)

    def _botao(self, pressionado):
        novo = 1 if pressionado else 0
        if self.botoes == novo:
            return False
        self.botoes = novo
        self._enfileirar(EV_KEY, BTN_LEFT, novo)
        return True

    def _tick(self):
        self.tick += 1
        mudou = False
        if self.tick % 80 == 0:
            mudou |= self._botao(1)
        if self.tick % 80 == 5:
            mudou |= self._botao(0)
        if not 0 <= self.x + self.dir_x * self.PASSO < VMOUSE_LARGURA:
            self.dir_x = -self.dir_x
        if not 0 <= self.y + self.dir_y * self.PASSO < VMOUSE_ALTURA:
            self.dir_y = -self.dir_y
        mudou |= self._mover(self.dir_x * self.PASSO, self.dir_y * self.PASSO)
        if mudou:
            self._enfileirar(EV_SYN, 0, 0)

    def _avancar(self):
        agora = time.monotonic()
        ticks = int((agora - self.ultimo) / self.TICK)
        if ticks <= 0:
            return
        self.ultimo += ticks * self.TICK
        if self.modo == 1:
            for _ in range(min(ticks, 400)):
                self._tick()

    def estado(self):
        self._checar()
        self._avancar()
        return {"x": self.x, "y": self.y, "botoes": self.botoes, "modo": self.modo,
                "fila": len(self.fila), "ponteiro_real": self.ponteiro_real,
                "gerados": self.gerados, "lidos": self.lidos,
                "descartados": self.descartados, "reads": self.reads}

    def set_mode(self, modo):
        self._checar()
        self._avancar()
        if modo not in (0, 1):
            self._erro(errno.EINVAL)
        self.modo = modo

    def set_real(self, ligar):
        self._checar()
        self.ponteiro_real = ligar

    def reset(self):
        self._checar()
        self._avancar()
        self.descartados += len(self.fila)
        self.fila.clear()
        self._zerar_posicao()

    def injetar(self, dx, dy, botao):
        self._checar()
        self._avancar()
        if botao not in (0, 1):
            self._erro(errno.EINVAL)
        mudou = self._mover(dx, dy)
        mudou |= self._botao(botao)
        if mudou:
            self._enfileirar(EV_SYN, 0, 0)

    def ler_eventos(self, maximo=64):
        self._checar()
        self._avancar()
        self.reads += 1
        saida = []
        while self.fila and len(saida) < maximo:
            saida.append(self.fila.popleft())
        self.lidos += len(saida)
        return saida

    def fechar_eventos(self):
        pass


class ProcessoSimulado:
    def __init__(self, api):
        self.api = api
        self.arquivo_log = "(simulado)"
        self.ajustar_permissao = False

    def rodando_pelo_painel(self):
        return self.api.existe()

    def iniciar(self, tempo, pedir_senha):
        self.api.iniciar(tempo)
        return True

    def saida_nova(self):
        return None

    def terminar(self):
        self.api.rodando = False

    def liberar_dispositivo(self, caminho):
        pass


# --------------------------------------------------------------------------
# Componentes visuais
# --------------------------------------------------------------------------

C = {
    "fundo": "#eef1f5", "card": "#ffffff", "texto": "#1f2328", "suave": "#656d76",
    "borda": "#d0d7de", "azul": "#0969da", "verde": "#1a7f37", "ambar": "#bf8700",
    "vermelho": "#cf222e", "cinza": "#8c959f", "caixa": "#f6f8fa",
}
COR_MODO_VBUF = {0: C["cinza"], 1: C["verde"], 2: C["ambar"]}
COR_ESTADO = {"rodando": C["verde"], "parado": C["cinza"], "aviso": C["ambar"],
              "erro": C["vermelho"]}


class LinhaDaemon(ttk.Frame):
    """Luz + status do processo daemon e os botoes Iniciar/Parar."""

    def __init__(self, master, ao_iniciar, ao_parar):
        super().__init__(master, style="Card.TFrame")
        self.luz = tk.Canvas(self, width=12, height=12, highlightthickness=0, bg=C["card"])
        self.luz_id = self.luz.create_oval(1, 1, 11, 11, fill=C["cinza"], outline="")
        self.luz.pack(side="left", padx=(0, 6))
        self.botao_parar = ttk.Button(self, text="Parar", width=7, command=ao_parar)
        self.botao_parar.pack(side="right")
        self.botao_iniciar = ttk.Button(self, text="Iniciar", width=7, command=ao_iniciar)
        self.botao_iniciar.pack(side="right", padx=(0, 6))
        self.texto = ttk.Label(self, text="", style="Card.TLabel")
        self.texto.pack(side="left")
        self.mostrar("parado", "parado")

    def mostrar(self, estado, texto):
        self.luz.itemconfigure(self.luz_id, fill=COR_ESTADO[estado])
        self.texto.configure(text=texto)
        ativo = estado in ("rodando", "aviso")
        self.botao_iniciar.state(["disabled"] if ativo else ["!disabled"])
        self.botao_parar.state(["!disabled"] if ativo else ["disabled"])


class MaquinaEstados(tk.Canvas):
    """OFFLINE / ONLINE / SUSPENSO; clicar num estado pede SET_MODE."""

    POS = {0: 62, 1: 182, 2: 302}
    Y = 22

    def __init__(self, master, ao_escolher):
        super().__init__(master, width=364, height=76, highlightthickness=0, bg=C["card"])
        self.nos = {}
        y = self.Y
        for a, b in ((0, 1), (1, 2)):
            self.create_line(self.POS[a] + 52, y, self.POS[b] - 52, y,
                             arrow="both", fill=C["suave"], width=1.5)
        x_s, x_o = self.POS[2], self.POS[0]
        self.create_line(x_s, y + 16, x_s, y + 34, x_o, y + 34, x_o, y + 18,
                         arrow="last", fill=C["suave"], width=1.5)
        self.create_text(182, y + 46, text="OFFLINE → SUSPENSO é proibido (EPERM)",
                         fill=C["vermelho"], font=("TkSmallCaptionFont",))
        for modo, x in self.POS.items():
            tag = "no%d" % modo
            ret = self.create_rectangle(x - 50, y - 16, x + 50, y + 16, width=2, tags=(tag,))
            txt = self.create_text(x, y, text=MODOS_VBUF[modo], tags=(tag,),
                                   font=("TkHeadingFont",))
            self.tag_bind(tag, "<Button-1>", lambda _e, m=modo: ao_escolher(m))
            self.tag_bind(tag, "<Enter>", lambda _e: self.configure(cursor="hand2"))
            self.tag_bind(tag, "<Leave>", lambda _e: self.configure(cursor=""))
            self.nos[modo] = (ret, txt)
        self.marcar(None)

    def marcar(self, atual):
        for modo, (ret, txt) in self.nos.items():
            if modo == atual:
                self.itemconfigure(ret, fill=COR_MODO_VBUF[modo], outline=COR_MODO_VBUF[modo])
                self.itemconfigure(txt, fill="white")
            else:
                self.itemconfigure(ret, fill=C["card"], outline=C["borda"])
                self.itemconfigure(txt, fill=C["cinza"] if atual is None else C["texto"])


class TelaMouse(tk.Canvas):
    """Area 800x600 do driver em escala reduzida, com rastro do ponteiro."""

    ESCALA = 0.45

    def __init__(self, master, ao_clicar):
        largura = int(VMOUSE_LARGURA * self.ESCALA)
        altura = int(VMOUSE_ALTURA * self.ESCALA)
        super().__init__(master, width=largura, height=altura, bg="#0d1117",
                         highlightthickness=0)
        for x in range(100, VMOUSE_LARGURA, 100):
            self.create_line(x * self.ESCALA, 0, x * self.ESCALA, altura, fill="#1f2630")
        for y in range(100, VMOUSE_ALTURA, 100):
            self.create_line(0, y * self.ESCALA, largura, y * self.ESCALA, fill="#1f2630")
        self.create_text(6, 5, anchor="nw", fill="#6e7681", font=("TkSmallCaptionFont",),
                         text="clique: mover até o ponto · botão direito: mover e clicar")
        self.rastro = self.create_line(0, 0, 0, 0, fill="#2f81f7", width=2)
        self.ponteiro = self.create_polygon(0, 0, 0, 0, 0, 0, fill="white", outline="#0d1117")
        self.texto = self.create_text(largura - 6, altura - 5, anchor="se", fill="#8b949e",
                                      font=("TkFixedFont",), text="")
        self.aviso = self.create_text(largura / 2, altura / 2, fill="#8b949e",
                                      font=("TkHeadingFont",), text="")
        self.pontos = collections.deque(maxlen=90)
        self.bind("<Button-1>", lambda e: ao_clicar(e.x / self.ESCALA, e.y / self.ESCALA, False))
        self.bind("<Button-3>", lambda e: ao_clicar(e.x / self.ESCALA, e.y / self.ESCALA, True))

    def mostrar(self, x, y, botao):
        sx, sy = x * self.ESCALA, y * self.ESCALA
        if not self.pontos or self.pontos[-1] != (sx, sy):
            self.pontos.append((sx, sy))
        coords = [c for p in self.pontos for c in p]
        if len(coords) < 4:
            coords = [sx, sy, sx, sy]
        self.coords(self.rastro, *coords)
        self.coords(self.ponteiro, sx, sy, sx, sy + 17, sx + 4.5, sy + 12.5, sx + 12, sy + 12)
        self.itemconfigure(self.ponteiro, fill="#f85149" if botao else "white", state="normal")
        self.itemconfigure(self.texto, text="x=%d y=%d" % (x, y))
        self.itemconfigure(self.aviso, text="")

    def indisponivel(self, texto):
        self.itemconfigure(self.aviso, text=texto)
        self.itemconfigure(self.ponteiro, state="hidden")

    def limpar_rastro(self):
        self.pontos.clear()


# --------------------------------------------------------------------------
# Janela principal
# --------------------------------------------------------------------------

class Painel(tk.Tk):
    TICK_MS = 100

    def __init__(self, simulado):
        super().__init__()
        self.simulado = simulado
        self.title("Painel vbuf + vmouse" + (" (simulado)" if simulado else ""))
        self.geometry("1000x680")
        self.minsize(900, 600)

        if simulado:
            self.vbuf, self.mouse = VbufSimulado(), VmouseSimulado()
            self.processos = {"vbuf": ProcessoSimulado(self.vbuf),
                              "vmouse": ProcessoSimulado(self.mouse)}
        else:
            self.vbuf, self.mouse = VbufReal(), VmouseReal()
            self.processos = {"vbuf": ProcessoDaemon("vbuf"),
                              "vmouse": ProcessoDaemon("vmouse")}
        self.apis = {"vbuf": self.vbuf, "vmouse": self.mouse}
        self.ok = {"vbuf": False, "vmouse": False}
        self._tick = 0
        self._ultimo_mouse = None
        self._tamanho_mostrado = None

        self._estilos()
        self._montar()
        self.linhas = {"vbuf": self.l_vbuf, "vmouse": self.l_mouse}
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self.after(50, self._ciclo)

    # ---------------------------------------------------------------- layout

    def _estilos(self):
        estilo = ttk.Style(self)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        base = tkfont.nametofont("TkDefaultFont")
        familia, tamanho = base.actual("family"), base.actual("size")
        self.fonte_titulo = tkfont.Font(family=familia, size=tamanho + 5, weight="bold")
        self.fonte_secao = tkfont.Font(family=familia, size=tamanho + 2, weight="bold")

        self.configure(bg=C["fundo"])
        estilo.configure(".", background=C["fundo"], foreground=C["texto"])
        estilo.configure("TFrame", background=C["fundo"])
        estilo.configure("Card.TFrame", background=C["card"])
        estilo.configure("TLabel", background=C["fundo"], foreground=C["texto"])
        estilo.configure("Titulo.TLabel", font=self.fonte_titulo)
        estilo.configure("Suave.TLabel", foreground=C["suave"])
        estilo.configure("Card.TLabel", background=C["card"])
        estilo.configure("CardSuave.TLabel", background=C["card"], foreground=C["suave"])
        estilo.configure("Secao.TLabel", background=C["card"], font=self.fonte_secao)
        estilo.configure("Card.TCheckbutton", background=C["card"])
        estilo.configure("Simulado.TLabel", background=C["ambar"], foreground="white",
                         padding=(8, 2))
        estilo.configure("Horizontal.TProgressbar", troughcolor=C["fundo"],
                         background=C["azul"], bordercolor=C["borda"])

    def _rotulo(self, master, texto):
        ttk.Label(master, text=texto, style="CardSuave.TLabel").pack(anchor="w", pady=(8, 2))

    def _mensagem(self, master):
        """Resultado da ultima acao, no rodape do quadro (reservado antes do resto)."""
        rotulo = tk.Label(master, text="", anchor="w", justify="left", bg=C["card"],
                          fg=C["suave"], wraplength=440)
        rotulo.pack(side="bottom", fill="x", pady=(6, 0))
        return rotulo

    def _montar(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        topo = ttk.Frame(self, padding=(14, 10, 14, 8))
        topo.grid(row=0, column=0, sticky="ew")
        ttk.Label(topo, text="vbuf + vmouse", style="Titulo.TLabel").pack(side="left")
        ttk.Label(topo, text="   drivers de caractere em espaço de usuário (CUSE)",
                  style="Suave.TLabel").pack(side="left", pady=(6, 0))
        if self.simulado:
            ttk.Label(topo, text="MODO SIMULADO", style="Simulado.TLabel").pack(side="right")
        self.cuse = ttk.Label(topo, text="", style="Suave.TLabel")
        self.cuse.pack(side="right", padx=8)

        corpo = ttk.Frame(self, padding=(14, 0, 14, 14))
        corpo.grid(row=1, column=0, sticky="nsew")
        corpo.rowconfigure(0, weight=1)
        corpo.columnconfigure(0, weight=1, uniform="col")
        corpo.columnconfigure(1, weight=1, uniform="col")
        esquerda = ttk.Frame(corpo, style="Card.TFrame", padding=12)
        esquerda.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        direita = ttk.Frame(corpo, style="Card.TFrame", padding=12)
        direita.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self._montar_vbuf(esquerda)
        self._montar_mouse(direita)

    def _montar_vbuf(self, c):
        ttk.Label(c, text="/dev/vbuf · buffer de 4096 bytes", style="Secao.TLabel").pack(
            anchor="w")
        self.l_vbuf = LinhaDaemon(c, lambda: self._iniciar("vbuf"), lambda: self._parar("vbuf"))
        self.l_vbuf.pack(fill="x", pady=(6, 0))
        self.msg_vbuf = self._mensagem(c)

        self._rotulo(c, "Estado (clique para mudar)")
        self.maquina = MaquinaEstados(c, self._vbuf_modo)
        self.maquina.pack(anchor="w")

        self._rotulo(c, "Escrever no buffer (write)")
        linha = ttk.Frame(c, style="Card.TFrame")
        linha.pack(fill="x")
        self.entrada = ttk.Entry(linha)
        self.entrada.pack(side="left", fill="x", expand=True)
        self.entrada.bind("<Return>", lambda _e: self._vbuf_escrever())
        ttk.Button(linha, text="write", command=self._vbuf_escrever).pack(side="left", padx=(6, 0))

        linha = ttk.Frame(c, style="Card.TFrame")
        linha.pack(fill="x", pady=(10, 2))
        ttk.Label(linha, text="Conteúdo do buffer (read até o EOF)",
                  style="CardSuave.TLabel").pack(side="left")
        self.texto_tamanho = ttk.Label(linha, text="", style="CardSuave.TLabel")
        self.texto_tamanho.pack(side="right")
        self.barra_buffer = ttk.Progressbar(c, maximum=VBUF_CAPACIDADE)
        self.barra_buffer.pack(fill="x", pady=(0, 4))
        self.conteudo = tk.Text(c, height=7, wrap="char", font=("TkFixedFont",),
                                relief="flat", bg=C["caixa"], fg=C["texto"], padx=8, pady=6,
                                highlightthickness=1, highlightbackground=C["borda"],
                                state="disabled")
        self.conteudo.tag_configure("vazio", foreground=C["cinza"])
        self.conteudo.tag_configure("selecionada", background="#ddf4ff")
        self.conteudo.bind("<Button-1>", self._vbuf_selecionar)
        self.conteudo.pack(fill="both", expand=True)

        linha = ttk.Frame(c, style="Card.TFrame")
        linha.pack(fill="x", pady=(6, 0))
        ttk.Button(linha, text="read (cat)", command=self._vbuf_ler).pack(side="left")
        ttk.Button(linha, text="limpar linha", command=self._vbuf_limpar_linha).pack(
            side="left", padx=(6, 0))
        ttk.Button(linha, text="RESET", command=self._vbuf_reset).pack(side="left", padx=6)
        self.texto_contadores = ttk.Label(c, text="", style="CardSuave.TLabel")
        self.texto_contadores.pack(anchor="w", pady=(6, 0))

    def _montar_mouse(self, c):
        ttk.Label(c, text="/dev/vmouse · mouse (eventos evdev)", style="Secao.TLabel").pack(
            anchor="w")
        self.l_mouse = LinhaDaemon(c, lambda: self._iniciar("vmouse"),
                                   lambda: self._parar("vmouse"))
        self.l_mouse.pack(fill="x", pady=(6, 8))

        self.msg_mouse = self._mensagem(c)

        self.tela = TelaMouse(c, self._mouse_clique_tela)
        self.tela.pack(anchor="w")

        controles = ttk.Frame(c, style="Card.TFrame")
        controles.pack(fill="x", pady=(8, 0))
        self.botao_pausa = ttk.Button(controles, text="Pausar", width=8,
                                      command=self._mouse_alternar)
        self.botao_pausa.pack(side="left")
        ttk.Button(controles, text="RESET", width=7, command=self._mouse_reset).pack(
            side="left", padx=6)
        self.real = tk.BooleanVar(value=False)
        ttk.Checkbutton(controles, text="Mover o ponteiro real", variable=self.real,
                        command=self._mouse_real, style="Card.TCheckbutton").pack(
            side="left", padx=(8, 0))

        controles = ttk.Frame(c, style="Card.TFrame")
        controles.pack(fill="x", pady=(6, 0))
        ttk.Label(controles, text="Injetar   dx", style="Card.TLabel").pack(side="left")
        self.dx = tk.StringVar(value="40")
        ttk.Entry(controles, textvariable=self.dx, width=6).pack(side="left", padx=(4, 8))
        ttk.Label(controles, text="dy", style="Card.TLabel").pack(side="left")
        self.dy = tk.StringVar(value="-20")
        ttk.Entry(controles, textvariable=self.dy, width=6).pack(side="left", padx=(4, 8))
        self.com_clique = tk.BooleanVar(value=False)
        ttk.Checkbutton(controles, text="clique", variable=self.com_clique,
                        style="Card.TCheckbutton").pack(side="left")
        ttk.Button(controles, text="Injetar", command=self._mouse_injetar_campos).pack(
            side="right")

        linha = ttk.Frame(c, style="Card.TFrame")
        linha.pack(fill="x", pady=(8, 2))
        self.texto_fila = ttk.Label(linha, text="", style="CardSuave.TLabel")
        self.texto_fila.pack(side="left")
        self.capturar = tk.BooleanVar(value=True)
        ttk.Checkbutton(linha, text="ler eventos (read)", variable=self.capturar,
                        command=self._mouse_captura_mudou,
                        style="Card.TCheckbutton").pack(side="right")
        self.barra_fila = ttk.Progressbar(c, maximum=VMOUSE_FILA)
        self.barra_fila.pack(fill="x")
        self.lista = tk.Listbox(c, height=5, font=("TkFixedFont",), activestyle="none",
                                relief="flat", bg=C["caixa"], highlightthickness=1,
                                highlightbackground=C["borda"])
        self.lista.pack(fill="both", expand=True, pady=(4, 0))

    # ---------------------------------------------------------------- mensagens

    def _avisar(self, nome, texto, erro=False):
        rotulo = self.msg_vbuf if nome == "vbuf" else self.msg_mouse
        rotulo.configure(text=texto, fg=C["vermelho"] if erro else C["verde"])

    def _executar(self, nome, descricao, funcao, *args):
        try:
            return True, funcao(*args)
        except OSError as exc:
            self._avisar(nome, "%s: %s" % (descricao, descrever_erro(exc)), erro=True)
            return False, None

    # ---------------------------------------------------------------- daemons

    def _iniciar(self, nome):
        api, processo = self.apis[nome], self.processos[nome]
        if api.existe():
            self._avisar(nome, "%s já existe: o daemon já está rodando" % api.caminho)
            return

        def pedir_senha():
            return simpledialog.askstring(
                "sudo", "Senha do sudo para iniciar o %s:" % nome, show="*", parent=self)

        try:
            iniciado = processo.iniciar(TEMPO_PADRAO, pedir_senha)
        except (OSError, RuntimeError) as exc:
            self._avisar(nome, "não foi possível iniciar: %s" % exc, erro=True)
            return
        if iniciado:
            self._avisar(nome, "iniciando %s (encerra sozinho em 30 min)" % nome)
            self.linhas[nome].mostrar("aviso", "iniciando…")

    def _parar(self, nome):
        api, processo = self.apis[nome], self.processos[nome]
        try:
            api.shutdown()
            self._avisar(nome, "SHUTDOWN enviado: o daemon encerra e o %s some" % api.caminho)
        except OSError as exc:
            if processo.rodando_pelo_painel():
                processo.terminar()
                self._avisar(nome, "SHUTDOWN recusado; SIGTERM enviado ao processo")
            else:
                self._avisar(nome, "SHUTDOWN: %s" % descrever_erro(exc), erro=True)
        api.fechar()

    def _ao_fechar(self):
        ativos = [n for n, p in self.processos.items()
                  if p.rodando_pelo_painel() and not self.simulado]
        if ativos:
            resposta = messagebox.askyesnocancel(
                "Encerrar daemons?",
                "Daemons iniciados pelo painel ainda rodando: %s.\n\n"
                "Sim: encerrar agora.\nNão: deixar rodando." % ", ".join(ativos))
            if resposta is None:
                return
            if resposta:
                for nome in ativos:
                    self._parar(nome)
        for api in self.apis.values():
            api.fechar()
        self.destroy()

    # ---------------------------------------------------------------- ciclo

    def _ciclo(self):
        self._tick += 1
        try:
            self._atualizar_mouse()
            if self._tick % 5 == 1:
                self._atualizar_vbuf()
            if self._tick % 10 == 1:
                self._atualizar_infos()
                self._verificar_processos()
        except Exception as exc:  # o laco nunca pode morrer
            self._avisar("vbuf", "erro interno do painel: %r" % (exc,), erro=True)
        self.after(self.TICK_MS, self._ciclo)

    def _sem_daemon(self, nome, exc=None):
        self.ok[nome] = False
        self.apis[nome].fechar()
        if exc is None or exc.errno == errno.ENOENT:
            if self.simulado or not self.processos[nome].rodando_pelo_painel():
                self.linhas[nome].mostrar("parado", "parado")
        else:
            self.linhas[nome].mostrar("aviso", "sem acesso: " + descrever_erro(exc))

    def _atualizar_infos(self, nomes=("vbuf", "vmouse")):
        for nome in nomes:
            if not self.ok[nome]:
                continue
            try:
                i = self.apis[nome].info()
            except OSError:
                self.linhas[nome].mostrar("rodando", "rodando")
                continue
            texto = "rodando, pid %d" % i["pid"]
            if i["tempo_limite"]:
                texto += " (fim em %s)" % duracao(i["tempo_restante"])
            self.linhas[nome].mostrar("rodando", texto)
        if not self.simulado:
            self.cuse.configure(text="/dev/cuse presente" if os.path.exists("/dev/cuse")
                                else "/dev/cuse ausente (sudo modprobe cuse)")

    def _verificar_processos(self):
        for nome, processo in self.processos.items():
            codigo = processo.saida_nova()
            if codigo and not self.apis[nome].existe():
                self.linhas[nome].mostrar("erro", "falhou (código %d)" % codigo)
                self._avisar(nome, "o daemon terminou com erro: veja %s" % processo.arquivo_log,
                             erro=True)
            if processo.ajustar_permissao and self.apis[nome].existe():
                processo.liberar_dispositivo(self.apis[nome].caminho)

    # ---------------------------------------------------------------- vbuf

    def _mostrar_conteudo(self, dados):
        self.conteudo.configure(state="normal")
        self.conteudo.delete("1.0", "end")
        if dados:
            self.conteudo.insert("1.0", dados.decode("utf-8", "replace"))
        else:
            self.conteudo.insert("1.0", "(buffer vazio)", "vazio")
        self.conteudo.configure(state="disabled")
        self._tamanho_mostrado = len(dados)
        self._linhas_mostradas = dados.count(b"\n") + (0 if dados.endswith(b"\n") else 1)
        self._linha_selecionada = None

    def _atualizar_vbuf(self):
        if not self.vbuf.existe():
            self._sem_daemon("vbuf")
            self.maquina.marcar(None)
            self.texto_tamanho.configure(text="")
            self.texto_contadores.configure(text="")
            self.barra_buffer.configure(value=0)
            self._tamanho_mostrado = None
            return
        try:
            s = self.vbuf.stats()
        except OSError as exc:
            self._sem_daemon("vbuf", exc)
            self.maquina.marcar(None)
            return
        if not self.ok["vbuf"]:
            self.ok["vbuf"] = True
            self._atualizar_infos(("vbuf",))

        self.maquina.marcar(s["modo"])
        self.barra_buffer.configure(value=s["tamanho"])
        self.texto_tamanho.configure(text="%d / %d bytes" % (s["tamanho"], VBUF_CAPACIDADE))
        self.texto_contadores.configure(
            text="ioctl GET_STATS: opens %d · reads %d · writes %d · erros %d" % (
                s["opens"], s["reads"], s["writes"], s["erros"]))

        # Outro programa (echo no terminal, por exemplo) mudou o buffer: rele.
        if s["tamanho"] != self._tamanho_mostrado:
            if s["tamanho"] == 0:
                self._mostrar_conteudo(b"")
            elif s["modo"] == 1:
                try:
                    self._mostrar_conteudo(self.vbuf.ler())
                except OSError:
                    pass

    def _vbuf_modo(self, modo):
        ok, _ = self._executar("vbuf", "SET_MODE %s" % MODOS_VBUF[modo], self.vbuf.set_mode, modo)
        if ok:
            self._avisar("vbuf", "modo alterado para %s" % MODOS_VBUF[modo])
        self._atualizar_vbuf()

    def _vbuf_escrever(self):
        texto = self.entrada.get()
        if not texto:
            self._avisar("vbuf", "digite um texto para escrever", erro=True)
            return
        ok, n = self._executar("vbuf", "write", self.vbuf.escrever, (texto + "\n").encode())
        if ok:
            self.entrada.delete(0, "end")
            self._avisar("vbuf", "write: %d bytes gravados no buffer" % n)
        self._atualizar_vbuf()

    def _vbuf_ler(self):
        ok, dados = self._executar("vbuf", "read", self.vbuf.ler)
        if ok:
            self._mostrar_conteudo(dados)
            # Saida no terminal que abriu o painel, como um cat /dev/vbuf
            texto = dados.decode("utf-8", "replace")
            print("$ cat %s" % self.vbuf.caminho)
            print(texto, end="" if texto.endswith("\n") or not texto else "\n", flush=True)
            self._avisar("vbuf", "read: %d bytes lidos até o EOF (também no terminal)"
                         % len(dados))
        self._atualizar_vbuf()

    def _vbuf_selecionar(self, evento):
        linha = int(self.conteudo.index("@%d,%d" % (evento.x, evento.y)).split(".")[0])
        self.conteudo.tag_remove("selecionada", "1.0", "end")
        if not self._tamanho_mostrado or linha > self._linhas_mostradas:
            self._linha_selecionada = None
            return
        self._linha_selecionada = linha
        self.conteudo.tag_add("selecionada", "%d.0" % linha, "%d.0" % (linha + 1))
        self._avisar("vbuf", "linha %d selecionada: clique em limpar linha" % linha)

    def _vbuf_limpar_linha(self):
        linha = self._linha_selecionada
        if linha is None:
            self._avisar("vbuf", "clique numa linha do conteúdo do buffer antes", erro=True)
            return
        ok, _ = self._executar("vbuf", "CLEAR_LINE %d" % linha, self.vbuf.limpar_linha, linha)
        if ok:
            self._avisar("vbuf", "CLEAR_LINE: linha %d removida do buffer" % linha)
            try:
                self._mostrar_conteudo(self.vbuf.ler())
            except OSError:
                pass
        self._atualizar_vbuf()

    def _vbuf_reset(self):
        ok, _ = self._executar("vbuf", "RESET", self.vbuf.reset)
        if ok:
            self._avisar("vbuf", "RESET: buffer limpo")
        self._atualizar_vbuf()

    # ---------------------------------------------------------------- vmouse

    def _atualizar_mouse(self):
        if not self.mouse.existe():
            self._sem_daemon("vmouse")
            self.tela.indisponivel("daemon parado")
            self.real.set(False)
            return
        try:
            e = self.mouse.estado()
        except OSError as exc:
            self._sem_daemon("vmouse", exc)
            self.tela.indisponivel("sem acesso ao /dev/vmouse")
            return
        if not self.ok["vmouse"]:
            self.ok["vmouse"] = True
            self.tela.limpar_rastro()
            self._atualizar_infos(("vmouse",))

        self._ultimo_mouse = e
        self.tela.mostrar(e["x"], e["y"], e["botoes"])
        self.texto_fila.configure(text="fila %d/%d · descartados %d" % (
            e["fila"], VMOUSE_FILA, e["descartados"]))
        self.barra_fila.configure(value=e["fila"])
        self.botao_pausa.configure(text="Retomar" if e["modo"] == 0 else "Pausar")
        self.real.set(bool(e["ponteiro_real"]))

        if self.capturar.get():
            try:
                eventos = self.mouse.ler_eventos()
            except OSError as exc:
                self._avisar("vmouse", "read: %s" % descrever_erro(exc), erro=True)
                self.capturar.set(False)
                return
            for evento in eventos:
                self.lista.insert("end", descrever_evento(evento))
            excesso = self.lista.size() - 200
            if excesso > 0:
                self.lista.delete(0, excesso - 1)
            if eventos:
                self.lista.see("end")

    def _mouse_alternar(self):
        novo = 1 if self._ultimo_mouse and self._ultimo_mouse["modo"] == 0 else 0
        ok, _ = self._executar("vmouse", "SET_MODE", self.mouse.set_mode, novo)
        if ok:
            self._avisar("vmouse", "gerador automático %s" % ("ligado" if novo else "pausado"))

    def _mouse_reset(self):
        ok, _ = self._executar("vmouse", "RESET", self.mouse.reset)
        if ok:
            self.tela.limpar_rastro()
            self._avisar("vmouse", "RESET: fila limpa e ponteiro no centro")

    def _mouse_injetar(self, dx, dy, clique):
        ok, _ = self._executar("vmouse", "INJECT", self.mouse.injetar, dx, dy, 1 if clique else 0)
        if ok and clique:
            # solta o botao depois de 120 ms, como um clique de verdade
            self.after(120, lambda: self._executar("vmouse", "INJECT", self.mouse.injetar, 0, 0, 0))
        return ok

    def _mouse_injetar_campos(self):
        try:
            dx, dy = int(self.dx.get()), int(self.dy.get())
        except ValueError:
            self._avisar("vmouse", "dx e dy devem ser números inteiros", erro=True)
            return
        if not (INT32_MIN <= dx <= INT32_MAX and INT32_MIN <= dy <= INT32_MAX):
            self._avisar("vmouse", "dx e dy precisam caber em 32 bits", erro=True)
            return
        if self._mouse_injetar(dx, dy, self.com_clique.get()):
            self._avisar("vmouse", "INJECT dx=%d dy=%d%s" % (
                dx, dy, " com clique" if self.com_clique.get() else ""))

    def _mouse_clique_tela(self, x, y, clique):
        if self._ultimo_mouse:
            self._mouse_injetar(int(round(x)) - self._ultimo_mouse["x"],
                                int(round(y)) - self._ultimo_mouse["y"], clique)

    def _mouse_real(self):
        ligar = self.real.get()
        try:
            self.mouse.set_real(1 if ligar else 0)
        except OSError as exc:
            self.real.set(not ligar)
            if exc.errno == errno.ENOENT:
                texto = "/dev/uinput não existe: rode sudo modprobe uinput e tente de novo"
            else:
                texto = "ponteiro real: %s" % descrever_erro(exc)
            self._avisar("vmouse", texto, erro=True)
            return
        if ligar:
            self._avisar("vmouse", "ponteiro real ligado: o ponteiro do sistema segue o "
                                   "desenho; Ctrl+C no teclado devolve o mouse")
        else:
            self._avisar("vmouse", "ponteiro real desligado")

    def _mouse_captura_mudou(self):
        if not self.capturar.get():
            self.mouse.fechar_eventos()
            self._avisar("vmouse", "leitura desligada: a fila enche até 256 e o driver "
                                   "descarta os eventos mais antigos")


def main():
    parser = argparse.ArgumentParser(description="Painel gráfico do vbuf e do vmouse.")
    parser.add_argument("--simulado", action="store_true",
                        help="não usa /dev: simula os dois daemons")
    parser.add_argument("--fechar-apos", type=float, default=0, metavar="S",
                        help=argparse.SUPPRESS)  # usado em testes automatizados
    args = parser.parse_args()

    if not args.simulado and fcntl is None:
        sys.stderr.write("este sistema não tem fcntl/ioctl: use --simulado\n")
        return 1

    try:
        painel = Painel(args.simulado)
    except tk.TclError as exc:
        sys.stderr.write("não foi possível abrir a janela (%s).\n"
                         "Rode pelo terminal da área de trabalho: bash scripts/painel.sh\n" % exc)
        return 1
    if args.fechar_apos > 0:
        painel.after(int(args.fechar_apos * 1000), painel.destroy)
    painel.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
