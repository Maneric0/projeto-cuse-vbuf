#!/usr/bin/env python3
"""
Painel grafico do vbuf e do vmouse (Python 3 + Tkinter).

Mostra em tempo real o estado dos dois drivers CUSE, permite mudar o modo do
vbuf, escrever/ler o buffer, controlar e injetar eventos no mouse, e iniciar
ou parar os daemons, com tempo maximo de execucao para que nao fiquem rodando
indefinidamente.

Uso:
    python3 ui/painel.py              # dispositivos reais (/dev/vbuf, /dev/vmouse)
    python3 ui/painel.py --simulado   # sem daemons: dados simulados (preview)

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
U64 = struct.Struct("=Q")
VBUF_STATS = struct.Struct("=8Qi4x")       # struct vbuf_stats, 72 bytes
DAEMON_INFO = struct.Struct("=iIIIQ")      # struct vdaemon_info, 24 bytes
VMOUSE_ESTADO = struct.Struct("=4i2I4Q")   # struct vmouse_estado, 56 bytes
VMOUSE_EVENTO = struct.Struct("=4i")       # struct vmouse_evento, 16 bytes
INPUT_EVENT = struct.Struct("@llHHi")      # struct input_event, 24 bytes em 64 bits

VBUF_CAPACIDADE = 4096
VBUF_RESET = _io("V", 1)
VBUF_GET_STATS = _ior("V", 2, VBUF_STATS.size)
VBUF_SET_MODE = _iow("V", 3, INT32.size)
VBUF_GET_MODE = _ior("V", 4, INT32.size)
VBUF_GET_SIZE = _ior("V", 5, U64.size)
VBUF_SHUTDOWN = _io("V", 6)
VBUF_GET_INFO = _ior("V", 7, DAEMON_INFO.size)

VMOUSE_LARGURA, VMOUSE_ALTURA, VMOUSE_FILA = 800, 600, 256
VMOUSE_GET_STATE = _ior("M", 1, VMOUSE_ESTADO.size)
VMOUSE_SET_MODE = _iow("M", 2, INT32.size)
VMOUSE_GET_MODE = _ior("M", 3, INT32.size)
VMOUSE_RESET = _io("M", 4)
VMOUSE_INJECT = _iow("M", 5, VMOUSE_EVENTO.size)
VMOUSE_SHUTDOWN = _io("M", 6)
VMOUSE_GET_INFO = _ior("M", 7, DAEMON_INFO.size)

MODOS_VBUF = ("OFFLINE", "ONLINE", "SUSPENSO")
MODOS_MOUSE = ("PAUSADO", "ATIVO")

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

DICAS = {
    errno.EACCES: "sem permissão no /dev: rode scripts/setup_env.sh (regra udev) ou sudo chmod 666",
    errno.ENOENT: "o dispositivo não existe: daemon parado",
    errno.ENODEV: "dispositivo OFFLINE (ou daemon encerrado)",
    errno.EAGAIN: "dispositivo SUSPENSO",
    errno.ENOSPC: "buffer cheio: use Reset",
    errno.EPERM: "não permitido (transição proibida ou daemon de outro usuário)",
    errno.EINVAL: "argumento inválido",
    errno.ENOTTY: "ioctl desconhecido pelo driver (binário antigo? rode make)",
}


def descrever_erro(exc):
    nome = errno.errorcode.get(exc.errno, str(exc.errno))
    texto = "%s (%s)" % (exc.strerror or os.strerror(exc.errno or 0), nome)
    dica = DICAS.get(exc.errno)
    return "%s: %s" % (texto, dica) if dica else texto


def duracao(segundos):
    segundos = max(int(segundos), 0)
    horas, resto = divmod(segundos, 3600)
    minutos, segs = divmod(resto, 60)
    if horas:
        return "%dh%02dm" % (horas, minutos)
    if minutos:
        return "%dm%02ds" % (minutos, segs)
    return "%ds" % segs


def descrever_evento(evento):
    seg, useg, tipo, codigo, valor = evento
    hora = time.strftime("%H:%M:%S", time.localtime(seg))
    nome_tipo = NOMES_TIPO.get(tipo, "tipo %d" % tipo)
    nome_codigo = NOMES_CODIGO.get((tipo, codigo), "code %d" % codigo)
    texto_valor = "%+d" % valor if tipo == EV_REL else str(valor)
    return "%s.%03d  %-6s %-10s %s" % (hora, useg // 1000, nome_tipo, nome_codigo, texto_valor)


# --------------------------------------------------------------------------
# Acesso aos dispositivos reais
# --------------------------------------------------------------------------

class Dispositivo:
    """Descritor persistente: as consultas periodicas nao reabrem o /dev."""

    def __init__(self, caminho):
        self.caminho = caminho
        self.chamadas = 0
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
        self.chamadas += 1
        try:
            if tamanho_saida:
                buf = bytearray(tamanho_saida)
                fcntl.ioctl(self._fd, comando, buf, True)
                return bytes(buf)
            fcntl.ioctl(self._fd, comando, arg)
            return b""
        except OSError as exc:
            if exc.errno in (errno.ENODEV, errno.ENOTCONN, errno.EIO,
                             errno.EBADF, errno.ECONNABORTED):
                self.fechar()  # daemon morreu ou foi reiniciado
            raise


def ler_info(dispositivo, comando):
    valores = DAEMON_INFO.unpack(dispositivo.ioctl(comando, tamanho_saida=DAEMON_INFO.size))
    return dict(zip(("pid", "dono_uid", "tempo_limite", "tempo_restante", "ativo_ha"), valores))


class VbufReal:
    def __init__(self, caminho="/dev/vbuf"):
        self.caminho = caminho
        self.dev = Dispositivo(caminho)

    @property
    def ioctls_painel(self):
        return self.dev.chamadas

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
        chaves = ("x", "y", "botoes", "modo", "fila", "reservado",
                  "gerados", "lidos", "descartados", "reads")
        return dict(zip(chaves, valores))

    def info(self):
        return ler_info(self.dev, VMOUSE_GET_INFO)

    def set_mode(self, modo):
        self.dev.ioctl(VMOUSE_SET_MODE, INT32.pack(modo))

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
    """Daemon iniciado pelo painel: sudo ./<nome> -f [-t N] [-d], saida em arquivo."""

    def __init__(self, nome):
        self.nome = nome
        self.binario = os.path.join(RAIZ, nome)
        self.arquivo_log = os.path.join(tempfile.gettempdir(), "painel-%s.log" % nome)
        self.proc = None
        self.ajustar_permissao = False
        self._leitor = None
        self._resto = b""
        self._saida_informada = True

    def rodando_pelo_painel(self):
        return self.proc is not None and self.proc.poll() is None

    def iniciar(self, tempo, debug, pedir_senha):
        if not os.path.exists(self.binario):
            raise RuntimeError("%s não existe: rode make" % self.binario)
        if self.rodando_pelo_painel():
            raise RuntimeError("o %s já foi iniciado pelo painel" % self.nome)

        comando = [self.binario, "-f"]
        if tempo > 0:
            comando += ["-t", str(tempo)]
        if debug:
            comando.append("-d")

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

        self._fechar_leitor()
        # Arquivo em vez de pipe: se o painel fechar, o daemon continua com
        # onde escrever o log (um pipe sem leitor o mataria com SIGPIPE).
        saida = open(self.arquivo_log, "wb")
        try:
            self.proc = subprocess.Popen(
                comando, cwd=RAIZ,
                stdin=subprocess.PIPE if senha is not None else subprocess.DEVNULL,
                stdout=saida, stderr=subprocess.STDOUT)
        finally:
            saida.close()
        if senha is not None:
            try:
                self.proc.stdin.write((senha + "\n").encode())
                self.proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
        self._leitor = open(self.arquivo_log, "rb")
        self._resto = b""
        self._saida_informada = False
        self.ajustar_permissao = os.geteuid() != 0
        return True

    def _fechar_leitor(self):
        if self._leitor is not None:
            self._leitor.close()
            self._leitor = None

    def ler_log_novo(self):
        if self._leitor is None:
            return []
        dados = self._leitor.read()
        if not dados:
            return []
        partes = (self._resto + dados).split(b"\n")
        self._resto = partes.pop()
        return [p.decode("utf-8", "replace") for p in partes]

    def saida_nova(self):
        """Codigo de saida do processo, informado uma unica vez."""
        if self.proc is None or self._saida_informada:
            return None
        codigo = self.proc.poll()
        if codigo is None:
            return None
        self._saida_informada = True
        return codigo

    def terminar(self):
        if self.rodando_pelo_painel():
            self.proc.terminate()  # o sudo repassa o SIGTERM ao daemon

    def liberar_dispositivo(self, caminho):
        """Sem a regra udev do setup_env.sh, o /dev nasce 0600 (so root)."""
        self.ajustar_permissao = False
        if os.access(caminho, os.R_OK | os.W_OK):
            return None
        r = subprocess.run(["sudo", "-n", "chmod", "666", caminho],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
        if r.returncode == 0:
            return "permissão de %s ajustada (chmod 666)" % caminho
        return "sem permissão em %s: rode scripts/setup_env.sh" % caminho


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
        self.logs = []

    def _log(self, nivel, texto):
        agora = time.time()
        self.logs.append("[%s.%03d] [%-5s] %s: %s" % (
            time.strftime("%H:%M:%S", time.localtime(agora)),
            int(agora * 1000) % 1000, nivel, self.nome, texto))

    def _erro(self, codigo):
        raise OSError(codigo, os.strerror(codigo))

    def _checar(self):
        if self.rodando and self.limite and time.monotonic() - self.inicio >= self.limite:
            self._log("INFO", "tempo maximo atingido")
            self._log("INFO", "sessao CUSE encerrada")
            self.rodando = False
        if not self.rodando:
            self._erro(errno.ENOENT)

    def _contar_ioctl(self):
        pass

    def existe(self):
        try:
            self._checar()
        except OSError:
            return False
        return True

    def fechar(self):
        pass

    def iniciar(self, tempo, debug):
        self.rodando = True
        self.inicio = time.monotonic()
        self.limite = tempo
        self.pid = random.randint(2000, 30000)
        self._log("INFO", "registrando %s (simulado)" % self.caminho)
        self._log("INFO", "sessao CUSE iniciada (protocolo FUSE 7.31)")
        self._log("INFO", "pid %d, dono uid 1000" % self.pid)
        if tempo:
            self._log("INFO", "encerramento automatico em %d s" % tempo)
        else:
            self._log("INFO", "sem tempo maximo: encerre com Ctrl+C, SIGTERM ou o ioctl SHUTDOWN")
        if debug:
            self._log("DEBUG", "log em nivel debug")
        self._ao_iniciar()

    def info(self):
        self._checar()
        self._contar_ioctl()
        decorrido = int(time.monotonic() - self.inicio)
        restante = max(self.limite - decorrido, 0) if self.limite else 0
        return {"pid": self.pid, "dono_uid": 1000, "tempo_limite": self.limite,
                "tempo_restante": restante, "ativo_ha": decorrido}

    def shutdown(self):
        self._checar()
        self._contar_ioctl()
        self._log("INFO", "SHUTDOWN pedido por uid 1000 (pid %d)" % os.getpid())
        self._log("INFO", "sessao CUSE encerrada")
        self._log("INFO", "daemon encerrado")
        self.rodando = False

    def ler_log_novo(self):
        linhas, self.logs = self.logs, []
        return linhas


class VbufSimulado(_Simulado):
    def __init__(self):
        super().__init__("vbuf")
        self.ioctls_painel = 0
        self._ao_iniciar()

    def _ao_iniciar(self):
        self.buffer = bytearray()
        self.modo = 1
        self.c = dict(opens=0, reads=0, writes=0, ioctls=0, erros=0,
                      bytes_lidos=0, bytes_escritos=0)
        self.ioctls_painel = 0

    def _contar_ioctl(self):
        self.c["ioctls"] += 1
        self.ioctls_painel += 1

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
        self._contar_ioctl()
        if self.modo == 1 and random.random() < 0.35:  # "outros processos"
            self.c["reads"] += random.randint(1, 4)
        dados = dict(self.c)
        dados["tamanho"] = len(self.buffer)
        dados["modo"] = self.modo
        return dados

    def set_mode(self, modo):
        self._checar()
        self._contar_ioctl()
        if modo not in (0, 1, 2):
            self._erro(errno.EINVAL)
        if self.modo == 0 and modo == 2:
            self._erro(errno.EPERM)
        if modo != self.modo:
            self._log("INFO", "modo alterado para %s" % MODOS_VBUF[modo])
        self.modo = modo

    def reset(self):
        self._checar()
        self._contar_ioctl()
        self.buffer.clear()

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
                "fila": len(self.fila), "reservado": 0, "gerados": self.gerados,
                "lidos": self.lidos, "descartados": self.descartados, "reads": self.reads}

    def set_mode(self, modo):
        self._checar()
        self._avancar()
        if modo not in (0, 1):
            self._erro(errno.EINVAL)
        if modo != self.modo:
            self._log("INFO", "modo alterado para %s" % MODOS_MOUSE[modo])
        self.modo = modo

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

    def iniciar(self, tempo, debug, pedir_senha):
        if self.api.existe():
            raise RuntimeError("o %s já está rodando" % self.api.nome)
        self.api.iniciar(tempo, debug)
        return True

    def ler_log_novo(self):
        return self.api.ler_log_novo()

    def saida_nova(self):
        return None

    def terminar(self):
        self.api.rodando = False

    def liberar_dispositivo(self, caminho):
        return None


# --------------------------------------------------------------------------
# Componentes visuais
# --------------------------------------------------------------------------

C = {
    "fundo": "#eef1f5", "card": "#ffffff", "texto": "#1f2328", "suave": "#656d76",
    "borda": "#d0d7de", "azul": "#0969da", "verde": "#1a7f37", "ambar": "#bf8700",
    "vermelho": "#cf222e", "cinza": "#8c959f",
}
COR_MODO_VBUF = {0: C["cinza"], 1: C["verde"], 2: C["ambar"]}
COR_ESTADO = {"rodando": C["verde"], "parado": C["cinza"], "aviso": C["ambar"],
              "erro": C["vermelho"]}


class QuadroDaemon(ttk.Frame):
    """Status do processo daemon + iniciar/parar com tempo maximo."""

    def __init__(self, master, ao_iniciar, ao_parar):
        super().__init__(master, style="Card.TFrame", padding=(10, 8))
        self.columnconfigure(2, weight=1)

        self.luz = tk.Canvas(self, width=14, height=14, highlightthickness=0, bg=C["card"])
        self.luz_id = self.luz.create_oval(2, 2, 13, 13, fill=C["cinza"], outline="")
        self.luz.grid(row=0, column=0, padx=(0, 6))
        self.status = ttk.Label(self, text="parado", style="CardForte.TLabel", width=10)
        self.status.grid(row=0, column=1, sticky="w")
        self.detalhe = ttk.Label(self, text="", style="CardSuave.TLabel")
        self.detalhe.grid(row=0, column=2, sticky="w")
        self.barra = ttk.Progressbar(self, length=90, maximum=1.0, value=0)
        self.barra.grid(row=0, column=3, sticky="e")

        linha = ttk.Frame(self, style="Card.TFrame")
        linha.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(6, 0))
        ttk.Label(linha, text="tempo máximo (s)", style="Card.TLabel").pack(side="left")
        self.tempo = tk.StringVar(value="600")
        ttk.Spinbox(linha, from_=0, to=86400, increment=60, width=7,
                    textvariable=self.tempo).pack(side="left", padx=(4, 10))
        self.debug = tk.BooleanVar(value=False)
        ttk.Checkbutton(linha, text="log debug (-d)", variable=self.debug,
                        style="Card.TCheckbutton").pack(side="left")
        self.botao_parar = ttk.Button(linha, text="■  Parar", command=ao_parar)
        self.botao_parar.pack(side="right")
        self.botao_iniciar = ttk.Button(linha, text="▶  Iniciar", command=ao_iniciar,
                                        style="Destaque.TButton")
        self.botao_iniciar.pack(side="right", padx=(0, 6))
        self.mostrar("parado", "parado", "")

    def mostrar(self, estado, texto, detalhe, fracao=0.0):
        self.luz.itemconfigure(self.luz_id, fill=COR_ESTADO[estado])
        self.status.configure(text=texto)
        self.detalhe.configure(text=detalhe)
        self.barra.configure(value=fracao)
        self.botao_iniciar.state(["disabled"] if estado in ("rodando", "aviso") else ["!disabled"])
        self.botao_parar.state(["!disabled"] if estado in ("rodando", "aviso") else ["disabled"])

    def tempo_escolhido(self):
        valor = int(self.tempo.get().strip())
        if not 0 <= valor <= 7 * 24 * 3600:
            raise ValueError(valor)
        return valor


class Grafico(tk.Canvas):
    """Grafico de linhas dos ultimos N segundos (uma amostra por segundo)."""

    def __init__(self, master, series, amostras=60, altura=64):
        super().__init__(master, height=altura, highlightthickness=0, bg=C["card"])
        self.series = series
        self.valores = [collections.deque([0.0] * amostras, maxlen=amostras) for _ in series]
        self.bind("<Configure>", lambda _e: self._desenhar())

    def adicionar(self, *valores):
        for fila, valor in zip(self.valores, valores):
            fila.append(float(valor))
        self._desenhar()

    def _desenhar(self):
        self.delete("all")
        largura, altura = self.winfo_width(), self.winfo_height()
        if largura < 20:
            return
        topo, base = 16, altura - 4
        self.create_line(0, base, largura, base, fill=C["borda"])
        maximo = max(max(max(f) for f in self.valores), 1.0)
        x_legenda = 4
        for (rotulo, cor), fila in zip(self.series, self.valores):
            n = len(fila)
            pontos = []
            for i, valor in enumerate(fila):
                pontos.append(2 + i * (largura - 4) / (n - 1))
                pontos.append(base - valor * (base - topo) / maximo)
            self.create_line(*pontos, fill=cor, width=2)
            texto = "%s: %.0f" % (rotulo, fila[-1])
            item = self.create_text(x_legenda, 2, anchor="nw", text=texto, fill=cor,
                                    font=("TkSmallCaptionFont",))
            x_legenda = self.bbox(item)[2] + 14
        self.create_text(largura - 4, 2, anchor="ne", fill=C["suave"],
                         text="máx %.0f · 60 s" % maximo, font=("TkSmallCaptionFont",))


class MaquinaEstados(tk.Canvas):
    """OFFLINE / ONLINE / SUSPENSO; clicar num estado pede SET_MODE."""

    POS = {0: 62, 1: 182, 2: 302}
    Y = 30

    def __init__(self, master, ao_escolher):
        super().__init__(master, width=364, height=100, highlightthickness=0, bg=C["card"])
        self.nos = {}
        y = self.Y
        for a, b in ((0, 1), (1, 2)):
            self.create_line(self.POS[a] + 52, y, self.POS[b] - 52, y,
                             arrow="both", fill=C["suave"], width=1.5)
        x_s, x_o = self.POS[2], self.POS[0]
        self.create_line(x_s, y + 16, x_s, y + 36, x_o, y + 36, x_o, y + 18,
                         arrow="last", fill=C["suave"], width=1.5)
        self.create_text(182, y + 45, text="SUSPENSO → OFFLINE permitido",
                         fill=C["suave"], font=("TkSmallCaptionFont",))
        self.create_text(182, y + 60, text="OFFLINE → SUSPENSO é proibido (EPERM)",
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
    """Area 800x600 em escala 1:2, com rastro do ponteiro."""

    ESCALA = 0.5

    def __init__(self, master, ao_clicar):
        largura = int(VMOUSE_LARGURA * self.ESCALA)
        altura = int(VMOUSE_ALTURA * self.ESCALA)
        super().__init__(master, width=largura, height=altura, bg="#0d1117",
                         highlightthickness=1, highlightbackground=C["borda"])
        for x in range(100, VMOUSE_LARGURA, 100):
            self.create_line(x * self.ESCALA, 0, x * self.ESCALA, altura, fill="#1f2630")
        for y in range(100, VMOUSE_ALTURA, 100):
            self.create_line(0, y * self.ESCALA, largura, y * self.ESCALA, fill="#1f2630")
        self.create_text(6, 5, anchor="nw", fill="#6e7681", font=("TkSmallCaptionFont",),
                         text="800×600 · esquerdo: mover · direito: mover + clicar")
        self.rastro = self.create_line(0, 0, 0, 0, fill="#2f81f7", width=2)
        self.anel = self.create_oval(0, 0, 0, 0, outline="#f85149", width=2, state="hidden")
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
        self.coords(self.anel, sx - 11, sy - 11, sx + 11, sy + 11)
        self.itemconfigure(self.anel, state="normal" if botao else "hidden")
        self.itemconfigure(self.texto, text="x=%d y=%d" % (x, y))
        self.itemconfigure(self.aviso, text="")

    def indisponivel(self, texto):
        self.itemconfigure(self.aviso, text=texto)
        self.itemconfigure(self.ponteiro, state="hidden")
        self.itemconfigure(self.anel, state="hidden")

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
        self.title("Painel vbuf + vmouse (CUSE)" + (" · simulado" if simulado else ""))
        self.geometry("1240x800")
        self.minsize(1080, 680)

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
        self._ultimo_vbuf = None
        self._amostra_anterior = {}
        self._lidos_painel = 0

        self._estilos()
        self._montar()
        self.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        self._registrar("painel", "modo simulado: nenhum /dev é usado" if simulado else
                        "monitorando /dev/vbuf e /dev/vmouse (raiz: %s)" % RAIZ)
        self.after(50, self._ciclo)

    # ---------------------------------------------------------------- layout

    def _estilos(self):
        estilo = ttk.Style(self)
        if "clam" in estilo.theme_names():
            estilo.theme_use("clam")
        base = tkfont.nametofont("TkDefaultFont")
        familia = base.actual("family")
        self.fonte_titulo = tkfont.Font(family=familia, size=base.actual("size") + 5, weight="bold")
        self.fonte_secao = tkfont.Font(family=familia, size=base.actual("size") + 1, weight="bold")
        self.fonte_numero = tkfont.Font(family=familia, size=base.actual("size") + 3, weight="bold")

        self.configure(bg=C["fundo"])
        estilo.configure(".", background=C["fundo"], foreground=C["texto"])
        estilo.configure("TFrame", background=C["fundo"])
        estilo.configure("Card.TFrame", background=C["card"], relief="solid", borderwidth=0)
        estilo.configure("TLabel", background=C["fundo"], foreground=C["texto"])
        estilo.configure("Titulo.TLabel", font=self.fonte_titulo)
        estilo.configure("Suave.TLabel", foreground=C["suave"])
        estilo.configure("Secao.TLabel", font=self.fonte_secao)
        estilo.configure("Card.TLabel", background=C["card"])
        estilo.configure("CardSuave.TLabel", background=C["card"], foreground=C["suave"])
        estilo.configure("CardForte.TLabel", background=C["card"], font=self.fonte_secao)
        estilo.configure("Numero.TLabel", background=C["card"], font=self.fonte_numero)
        estilo.configure("Card.TCheckbutton", background=C["card"])
        estilo.configure("TCheckbutton", background=C["fundo"])
        estilo.configure("Destaque.TButton", foreground="white", background=C["azul"])
        estilo.map("Destaque.TButton",
                   background=[("disabled", C["borda"]), ("active", "#0550ae")],
                   foreground=[("disabled", C["suave"])])
        estilo.configure("Simulado.TLabel", background=C["ambar"], foreground="white",
                         padding=(8, 2))
        estilo.configure("Horizontal.TProgressbar", troughcolor=C["fundo"],
                         background=C["azul"], bordercolor=C["borda"])

    def _secao(self, master, titulo):
        quadro = ttk.Frame(master, style="Card.TFrame", padding=(10, 8))
        ttk.Label(quadro, text=titulo, style="CardForte.TLabel").pack(anchor="w", pady=(0, 4))
        return quadro

    def _numero(self, master, rotulo, coluna, linha=0):
        var = tk.StringVar(value="–")
        caixa = ttk.Frame(master, style="Card.TFrame")
        caixa.grid(row=linha, column=coluna, sticky="w", padx=(0, 18), pady=2)
        ttk.Label(caixa, text=rotulo, style="CardSuave.TLabel").pack(anchor="w")
        ttk.Label(caixa, textvariable=var, style="Numero.TLabel").pack(anchor="w")
        return var

    def _montar(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        topo = ttk.Frame(self, padding=(14, 10, 14, 6))
        topo.grid(row=0, column=0, sticky="ew")
        ttk.Label(topo, text="vbuf + vmouse", style="Titulo.TLabel").pack(side="left")
        ttk.Label(topo, text="   drivers de caractere em espaço de usuário (CUSE / libfuse3)",
                  style="Suave.TLabel").pack(side="left", pady=(6, 0))
        if self.simulado:
            ttk.Label(topo, text="MODO SIMULADO · dados fictícios",
                      style="Simulado.TLabel").pack(side="right")
        self.ao_vivo = tk.BooleanVar(value=True)
        ttk.Checkbutton(topo, text="atualizar ao vivo", variable=self.ao_vivo).pack(
            side="right", padx=12)
        self.cuse = ttk.Label(topo, text="", style="Suave.TLabel")
        self.cuse.pack(side="right", padx=6)

        corpo = ttk.Frame(self, padding=(14, 0, 14, 6))
        corpo.grid(row=1, column=0, sticky="nsew")
        corpo.columnconfigure(0, weight=4, uniform="col")
        corpo.columnconfigure(1, weight=6, uniform="col")
        esquerda = ttk.Frame(corpo)
        esquerda.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        direita = ttk.Frame(corpo)
        direita.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        self._montar_vbuf(esquerda)
        self._montar_mouse(direita)

        rodape = ttk.Frame(self, padding=(14, 0, 14, 4))
        rodape.grid(row=2, column=0, sticky="nsew")
        rodape.columnconfigure(0, weight=1)
        rodape.rowconfigure(1, weight=1)
        ttk.Label(rodape, text="Log dos daemons e do painel", style="Secao.TLabel").grid(
            row=0, column=0, sticky="w")
        self.log = tk.Text(rodape, height=6, wrap="none", font=("TkFixedFont",),
                           bg="#0d1117", fg="#c9d1d9", insertbackground="#c9d1d9",
                           relief="flat", padx=8, pady=4, state="disabled")
        self.log.grid(row=1, column=0, sticky="nsew")
        rolagem = ttk.Scrollbar(rodape, orient="vertical", command=self.log.yview)
        rolagem.grid(row=1, column=1, sticky="ns")
        self.log.configure(yscrollcommand=rolagem.set)
        for tag, cor in (("ERRO", "#ff7b72"), ("AVISO", "#d29922"), ("DEBUG", "#6e7681"),
                         ("painel", "#79c0ff"), ("INFO", "#c9d1d9")):
            self.log.tag_configure(tag, foreground=cor)

        self.status = ttk.Label(self, text="", style="Suave.TLabel", padding=(14, 0, 14, 6))
        self.status.grid(row=3, column=0, sticky="ew")

    def _montar_vbuf(self, coluna):
        ttk.Label(coluna, text="/dev/vbuf · buffer de 4096 bytes", style="Secao.TLabel").pack(
            anchor="w", pady=(0, 4))
        self.q_vbuf = QuadroDaemon(coluna, lambda: self._iniciar("vbuf"),
                                   lambda: self._parar("vbuf"))
        self.q_vbuf.pack(fill="x", pady=(0, 8))

        sec = self._secao(coluna, "Máquina de estados · clique para SET_MODE")
        sec.pack(fill="x", pady=(0, 8))
        self.maquina = MaquinaEstados(sec, self._vbuf_modo)
        self.maquina.pack(anchor="w")

        sec = self._secao(coluna, "Buffer")
        sec.pack(fill="x", pady=(0, 8))
        linha = ttk.Frame(sec, style="Card.TFrame")
        linha.pack(fill="x")
        self.barra_buffer = ttk.Progressbar(linha, maximum=VBUF_CAPACIDADE, value=0)
        self.barra_buffer.pack(side="left", fill="x", expand=True)
        self.texto_buffer = ttk.Label(linha, text="–", style="Card.TLabel", width=22, anchor="e")
        self.texto_buffer.pack(side="left", padx=(8, 0))

        linha = ttk.Frame(sec, style="Card.TFrame")
        linha.pack(fill="x", pady=(6, 0))
        self.entrada = ttk.Entry(linha)
        self.entrada.pack(side="left", fill="x", expand=True)
        self.entrada.bind("<Return>", lambda _e: self._vbuf_escrever())
        self.quebra = tk.BooleanVar(value=True)
        ttk.Checkbutton(linha, text="\\n", variable=self.quebra,
                        style="Card.TCheckbutton").pack(side="left", padx=4)
        ttk.Button(linha, text="write", command=self._vbuf_escrever).pack(side="left")

        linha = ttk.Frame(sec, style="Card.TFrame")
        linha.pack(fill="x", pady=(6, 4))
        ttk.Button(linha, text="read (cat)", command=self._vbuf_ler).pack(side="left")
        ttk.Button(linha, text="RESET", command=self._vbuf_reset).pack(side="left", padx=6)
        self.texto_lido = ttk.Label(linha, text="", style="CardSuave.TLabel")
        self.texto_lido.pack(side="left", padx=4)
        self.conteudo = tk.Text(sec, height=4, wrap="char", font=("TkFixedFont",),
                                relief="flat", bg=C["fundo"], state="disabled")
        self.conteudo.pack(fill="x")

        sec = self._secao(coluna, "Estatísticas (VBUF_GET_STATS)")
        sec.pack(fill="both", expand=True)
        grade = ttk.Frame(sec, style="Card.TFrame")
        grade.pack(fill="x")
        self.v_opens = self._numero(grade, "opens", 0)
        self.v_reads = self._numero(grade, "reads", 1)
        self.v_writes = self._numero(grade, "writes", 2)
        self.v_ioctls = self._numero(grade, "ioctls", 0, 1)
        self.v_erros = self._numero(grade, "erros", 1, 1)
        self.v_bytes = self._numero(grade, "bytes lidos / escritos", 2, 1)
        self.grafico_vbuf = Grafico(sec, [("read+write/s", C["azul"]),
                                          ("ioctl/s (sem o painel)", C["ambar"])])
        self.grafico_vbuf.pack(fill="x", pady=(6, 0))

    def _montar_mouse(self, coluna):
        ttk.Label(coluna, text="/dev/vmouse · mouse simulado (eventos evdev)",
                  style="Secao.TLabel").pack(anchor="w", pady=(0, 4))
        self.q_mouse = QuadroDaemon(coluna, lambda: self._iniciar("vmouse"),
                                    lambda: self._parar("vmouse"))
        self.q_mouse.pack(fill="x", pady=(0, 8))

        sec = ttk.Frame(coluna, style="Card.TFrame", padding=(10, 8))
        sec.pack(fill="both", expand=True)
        sec.columnconfigure(1, weight=1)
        sec.rowconfigure(0, weight=1)

        self.tela = TelaMouse(sec, self._mouse_clique_tela)
        self.tela.grid(row=0, column=0, sticky="nw")

        lado = ttk.Frame(sec, style="Card.TFrame")
        lado.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        ttk.Label(lado, text="Eventos lidos (read → struct input_event)",
                  style="CardForte.TLabel").pack(anchor="w")
        self.capturar = tk.BooleanVar(value=True)
        ttk.Checkbutton(lado, text="ler eventos (consome a fila do driver)",
                        variable=self.capturar, command=self._mouse_captura_mudou,
                        style="Card.TCheckbutton").pack(anchor="w", pady=(2, 4))
        quadro_lista = ttk.Frame(lado, style="Card.TFrame")
        quadro_lista.pack(fill="both", expand=True)
        self.lista = tk.Listbox(quadro_lista, font=("TkFixedFont",), activestyle="none",
                                relief="flat", bg=C["fundo"], highlightthickness=0)
        self.lista.pack(side="left", fill="both", expand=True)
        rolagem = ttk.Scrollbar(quadro_lista, orient="vertical", command=self.lista.yview)
        rolagem.pack(side="right", fill="y")
        self.lista.configure(yscrollcommand=rolagem.set)

        grade = ttk.Frame(sec, style="Card.TFrame")
        grade.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.v_pos = self._numero(grade, "posição", 0)
        self.v_botao = self._numero(grade, "botão", 1)
        self.v_modo_mouse = self._numero(grade, "modo", 2)
        self.v_gerados = self._numero(grade, "gerados", 3)
        self.v_lidos = self._numero(grade, "lidos", 4)
        self.v_descartados = self._numero(grade, "descartados", 5)
        fila = ttk.Frame(grade, style="Card.TFrame")
        fila.grid(row=0, column=6, sticky="w")
        self.texto_fila = ttk.Label(fila, text="fila –/256", style="CardSuave.TLabel")
        self.texto_fila.pack(anchor="w")
        self.barra_fila = ttk.Progressbar(fila, maximum=VMOUSE_FILA, length=110)
        self.barra_fila.pack(anchor="w", pady=(4, 0))

        controles = ttk.Frame(sec, style="Card.TFrame")
        controles.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.botao_pausa = ttk.Button(controles, text="⏸  Pausar", width=11,
                                      command=self._mouse_alternar)
        self.botao_pausa.pack(side="left")
        ttk.Button(controles, text="RESET", command=self._mouse_reset).pack(side="left", padx=6)
        ttk.Button(controles, text="clique", command=lambda: self._mouse_injetar(0, 0, True)).pack(
            side="left")
        ttk.Label(controles, text="   dx", style="Card.TLabel").pack(side="left")
        self.dx = tk.StringVar(value="20")
        ttk.Entry(controles, textvariable=self.dx, width=6).pack(side="left", padx=2)
        ttk.Label(controles, text="dy", style="Card.TLabel").pack(side="left")
        self.dy = tk.StringVar(value="-10")
        ttk.Entry(controles, textvariable=self.dy, width=6).pack(side="left", padx=2)
        self.com_clique = tk.BooleanVar(value=False)
        ttk.Checkbutton(controles, text="com clique", variable=self.com_clique,
                        style="Card.TCheckbutton").pack(side="left", padx=4)
        ttk.Button(controles, text="VMOUSE_INJECT", command=self._mouse_injetar_campos).pack(
            side="left")

        self.grafico_mouse = Grafico(sec, [("gerados/s", C["azul"]),
                                           ("lidos/s", C["verde"]),
                                           ("descartados/s", C["vermelho"])])
        self.grafico_mouse.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    # ---------------------------------------------------------------- log

    def _registrar(self, origem, texto, nivel="INFO"):
        if origem == "painel":
            linha = "[%s] [%-5s] painel: %s" % (time.strftime("%H:%M:%S"), nivel, texto)
            tag = "painel" if nivel == "INFO" else nivel
            self.status.configure(text=texto)
        else:
            linha = texto
            tag = "INFO"
            for nome in ("ERRO", "AVISO", "DEBUG"):
                if "[%s" % nome in texto:
                    tag = nome
            if not texto.startswith("["):
                tag = "AVISO"  # saida do sudo, por exemplo "Sorry, try again."
        self.log.configure(state="normal")
        self.log.insert("end", linha + "\n", tag)
        if int(self.log.index("end-1c").split(".")[0]) > 1500:
            self.log.delete("1.0", "300.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _executar(self, descricao, funcao, *args):
        try:
            return True, funcao(*args)
        except OSError as exc:
            self._registrar("painel", "%s: %s" % (descricao, descrever_erro(exc)), "ERRO")
            return False, None

    # ---------------------------------------------------------------- daemons

    def _iniciar(self, nome):
        quadro = self.q_vbuf if nome == "vbuf" else self.q_mouse
        api, processo = self.apis[nome], self.processos[nome]
        if api.existe():
            messagebox.showinfo("Já está rodando",
                                "%s já existe: o daemon já está rodando." % api.caminho)
            return
        try:
            tempo = quadro.tempo_escolhido()
        except ValueError:
            messagebox.showerror("Tempo inválido",
                                 "Use segundos inteiros entre 0 e 604800 (0 = sem limite).")
            return
        if tempo == 0 and not messagebox.askyesno(
                "Sem tempo máximo",
                "Com 0 o daemon roda até ser parado (Parar, Ctrl+C ou SIGTERM). Continuar?"):
            return

        def pedir_senha():
            return simpledialog.askstring(
                "sudo", "Senha do sudo para iniciar o %s:" % nome, show="*", parent=self)

        try:
            iniciado = processo.iniciar(tempo, quadro.debug.get(), pedir_senha)
        except (OSError, RuntimeError) as exc:
            self._registrar("painel", "não foi possível iniciar o %s: %s" % (nome, exc), "ERRO")
            messagebox.showerror("Falha ao iniciar", str(exc))
            return
        if not iniciado:
            return
        self._registrar("painel", "iniciando %s (tempo máximo: %s; log em %s)" % (
            nome, duracao(tempo) if tempo else "sem limite", processo.arquivo_log))
        quadro.mostrar("aviso", "iniciando…", "aguardando %s" % api.caminho)

    def _parar(self, nome):
        api, processo = self.apis[nome], self.processos[nome]
        try:
            api.shutdown()
            self._registrar("painel", "SHUTDOWN enviado ao %s" % nome)
        except OSError as exc:
            if processo.rodando_pelo_painel():
                processo.terminar()
                self._registrar("painel", "SHUTDOWN falhou (%s); SIGTERM enviado ao processo"
                                % descrever_erro(exc), "AVISO")
            else:
                self._registrar("painel", "SHUTDOWN do %s: %s" % (nome, descrever_erro(exc)),
                                "ERRO")
        api.fechar()

    def _ao_fechar(self):
        ativos = [n for n, p in self.processos.items() if p.rodando_pelo_painel()]
        if ativos:
            resposta = messagebox.askyesnocancel(
                "Encerrar daemons?",
                "Daemons iniciados pelo painel ainda rodando: %s.\n\n"
                "Sim: encerrar agora.\n"
                "Não: deixar rodando (o tempo máximo continua valendo)." % ", ".join(ativos))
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
            if self.ao_vivo.get():
                self._atualizar_mouse()
                if self._tick % 5 == 1:
                    self._atualizar_vbuf()
                if self._tick % 10 == 1:
                    self._atualizar_infos()
                    self._amostrar()
            self._coletar_logs()
        except Exception as exc:  # o laco nunca pode morrer
            self._registrar("painel", "erro interno: %r" % (exc,), "ERRO")
        self.after(self.TICK_MS, self._ciclo)

    def _sem_daemon(self, nome, quadro, exc=None):
        self.ok[nome] = False
        self.apis[nome].fechar()
        if exc is None or exc.errno == errno.ENOENT:
            if not self.processos[nome].rodando_pelo_painel() or self.simulado:
                quadro.mostrar("parado", "parado", "%s não existe" % self.apis[nome].caminho)
        else:
            quadro.mostrar("aviso", "sem acesso", descrever_erro(exc))

    def _atualizar_vbuf(self):
        if not self.vbuf.existe():
            if self.ok["vbuf"]:
                self._registrar("painel", "/dev/vbuf removido (daemon encerrado)")
            self._sem_daemon("vbuf", self.q_vbuf)
            self.maquina.marcar(None)
            self.texto_buffer.configure(text="–")
            self.barra_buffer.configure(value=0)
            return
        try:
            s = self.vbuf.stats()
        except OSError as exc:
            self._sem_daemon("vbuf", self.q_vbuf, exc)
            self.maquina.marcar(None)
            return
        if not self.ok["vbuf"]:
            self.ok["vbuf"] = True
            self._atualizar_infos(("vbuf",))
        self._ultimo_vbuf = s
        self.maquina.marcar(s["modo"])
        self.barra_buffer.configure(value=s["tamanho"])
        self.texto_buffer.configure(text="%d / %d bytes (%.0f%%)" % (
            s["tamanho"], VBUF_CAPACIDADE, 100.0 * s["tamanho"] / VBUF_CAPACIDADE))
        self.v_opens.set(str(s["opens"]))
        self.v_reads.set(str(s["reads"]))
        self.v_writes.set(str(s["writes"]))
        self.v_ioctls.set("%d (%d do painel)" % (s["ioctls"], self.vbuf.ioctls_painel))
        self.v_erros.set(str(s["erros"]))
        self.v_bytes.set("%d / %d" % (s["bytes_lidos"], s["bytes_escritos"]))

    def _atualizar_mouse(self):
        if not self.mouse.existe():
            if self.ok["vmouse"]:
                self._registrar("painel", "/dev/vmouse removido (daemon encerrado)")
            self._sem_daemon("vmouse", self.q_mouse)
            self.tela.indisponivel("daemon parado")
            return
        try:
            e = self.mouse.estado()
        except OSError as exc:
            self._sem_daemon("vmouse", self.q_mouse, exc)
            self.tela.indisponivel("sem acesso ao /dev/vmouse")
            return
        if not self.ok["vmouse"]:
            self.ok["vmouse"] = True
            self.tela.limpar_rastro()
            self._atualizar_infos(("vmouse",))
        self._ultimo_mouse = e
        self.tela.mostrar(e["x"], e["y"], e["botoes"])
        self.v_pos.set("%d, %d" % (e["x"], e["y"]))
        self.v_botao.set("pressionado" if e["botoes"] else "solto")
        self.v_modo_mouse.set(MODOS_MOUSE[e["modo"]] if e["modo"] in (0, 1) else str(e["modo"]))
        self.v_gerados.set(str(e["gerados"]))
        self.v_lidos.set(str(e["lidos"]))
        self.v_descartados.set(str(e["descartados"]))
        self.texto_fila.configure(text="fila %d/%d" % (e["fila"], VMOUSE_FILA))
        self.barra_fila.configure(value=e["fila"])
        self.botao_pausa.configure(text="▶  Retomar" if e["modo"] == 0 else "⏸  Pausar")

        if self.capturar.get():
            try:
                eventos = self.mouse.ler_eventos()
            except OSError as exc:
                self._registrar("painel", "read do vmouse: %s" % descrever_erro(exc), "ERRO")
                self.capturar.set(False)
                return
            for evento in eventos:
                self.lista.insert("end", descrever_evento(evento))
            excesso = self.lista.size() - 400
            if excesso > 0:
                self.lista.delete(0, excesso - 1)
            if eventos:
                self.lista.see("end")

    def _atualizar_infos(self, nomes=("vbuf", "vmouse")):
        for nome in nomes:
            if not self.ok[nome]:
                continue
            quadro = self.q_vbuf if nome == "vbuf" else self.q_mouse
            try:
                i = self.apis[nome].info()
            except OSError as exc:
                if exc.errno == errno.ENOTTY:
                    quadro.mostrar("rodando", "rodando", "binário sem GET_INFO: rode make")
                else:
                    quadro.mostrar("aviso", "sem acesso", descrever_erro(exc))
                continue
            detalhe = "pid %d · ativo há %s" % (i["pid"], duracao(i["ativo_ha"]))
            fracao = 0.0
            if i["tempo_limite"]:
                detalhe += " · encerra em %s" % duracao(i["tempo_restante"])
                fracao = i["tempo_restante"] / float(i["tempo_limite"])
            else:
                detalhe += " · sem tempo máximo"
            quadro.mostrar("rodando", "rodando", detalhe, fracao)

    def _amostrar(self):
        """Uma amostra por segundo para os graficos (diferenca dos contadores)."""
        agora = time.monotonic()
        atual = {}
        if self.ok["vbuf"] and self._ultimo_vbuf:
            s = self._ultimo_vbuf
            atual["vbuf"] = (s["reads"] + s["writes"], s["ioctls"] - self.vbuf.ioctls_painel)
        if self.ok["vmouse"] and self._ultimo_mouse:
            e = self._ultimo_mouse
            atual["vmouse"] = (e["gerados"], e["lidos"], e["descartados"])

        for nome, grafico, n in (("vbuf", self.grafico_vbuf, 2),
                                 ("vmouse", self.grafico_mouse, 3)):
            anterior = self._amostra_anterior.get(nome)
            if nome in atual and anterior is not None:
                dt = max(agora - anterior[0], 1e-3)
                taxas = [max(a - b, 0) / dt for a, b in zip(atual[nome], anterior[1])]
                grafico.adicionar(*taxas)
            else:
                grafico.adicionar(*([0] * n))
            self._amostra_anterior[nome] = (agora, atual[nome]) if nome in atual else None

        if not self.simulado:
            self.cuse.configure(text="/dev/cuse: %s" % (
                "presente" if os.path.exists("/dev/cuse") else "AUSENTE (sudo modprobe cuse)"))

    def _coletar_logs(self):
        for nome, processo in self.processos.items():
            for linha in processo.ler_log_novo():
                self._registrar(nome, linha)
            codigo = processo.saida_nova()
            if codigo is not None:
                nivel = "INFO" if codigo == 0 else "ERRO"
                self._registrar("painel", "processo do %s terminou (código %d)" % (nome, codigo),
                                nivel)
                if codigo != 0 and not self.apis[nome].existe():
                    quadro = self.q_vbuf if nome == "vbuf" else self.q_mouse
                    quadro.mostrar("erro", "falhou", "código %d: veja o log abaixo" % codigo)
            if processo.ajustar_permissao and self.apis[nome].existe():
                mensagem = processo.liberar_dispositivo(self.apis[nome].caminho)
                if mensagem:
                    self._registrar("painel", mensagem)

    # ---------------------------------------------------------------- vbuf

    def _vbuf_modo(self, modo):
        ok, _ = self._executar("SET_MODE %s" % MODOS_VBUF[modo], self.vbuf.set_mode, modo)
        if ok:
            self._registrar("painel", "vbuf: SET_MODE %s" % MODOS_VBUF[modo])
        self._atualizar_vbuf()

    def _vbuf_escrever(self):
        texto = self.entrada.get()
        if self.quebra.get():
            texto += "\n"
        dados = texto.encode("utf-8")
        if not dados:
            return
        ok, n = self._executar("write", self.vbuf.escrever, dados)
        if ok:
            self._registrar("painel", "vbuf: write de %d bytes" % n)
            self.entrada.delete(0, "end")
            self._vbuf_ler(silencioso=True)
        self._atualizar_vbuf()

    def _vbuf_ler(self, silencioso=False):
        ok, dados = self._executar("read", self.vbuf.ler)
        if ok:
            self.conteudo.configure(state="normal")
            self.conteudo.delete("1.0", "end")
            self.conteudo.insert("1.0", dados.decode("utf-8", "replace"))
            self.conteudo.configure(state="disabled")
            self.texto_lido.configure(text="%d bytes lidos até o EOF" % len(dados))
            if not silencioso:
                self._registrar("painel", "vbuf: read de %d bytes" % len(dados))
        self._atualizar_vbuf()

    def _vbuf_reset(self):
        ok, _ = self._executar("VBUF_RESET", self.vbuf.reset)
        if ok:
            self._registrar("painel", "vbuf: RESET (buffer limpo; contadores mantidos)")
            self.conteudo.configure(state="normal")
            self.conteudo.delete("1.0", "end")
            self.conteudo.configure(state="disabled")
            self.texto_lido.configure(text="")
        self._atualizar_vbuf()

    # ---------------------------------------------------------------- vmouse

    def _mouse_alternar(self):
        atual = self._ultimo_mouse["modo"] if self._ultimo_mouse else 1
        novo = 0 if atual == 1 else 1
        ok, _ = self._executar("VMOUSE_SET_MODE", self.mouse.set_mode, novo)
        if ok:
            self._registrar("painel", "vmouse: modo %s" % MODOS_MOUSE[novo])

    def _mouse_reset(self):
        ok, _ = self._executar("VMOUSE_RESET", self.mouse.reset)
        if ok:
            self.tela.limpar_rastro()
            self._registrar("painel", "vmouse: RESET (fila limpa, ponteiro no centro)")

    def _mouse_injetar(self, dx, dy, clique):
        ok, _ = self._executar("VMOUSE_INJECT", self.mouse.injetar, dx, dy, 1 if clique else 0)
        if ok and clique:
            # solta o botao depois de 120 ms, como um clique de verdade
            self.after(120, lambda: self._executar("VMOUSE_INJECT", self.mouse.injetar, 0, 0, 0))
        return ok

    def _mouse_injetar_campos(self):
        try:
            dx, dy = int(self.dx.get()), int(self.dy.get())
        except ValueError:
            messagebox.showerror("Valor inválido", "dx e dy devem ser inteiros.")
            return
        if not (INT32_MIN <= dx <= INT32_MAX and INT32_MIN <= dy <= INT32_MAX):
            messagebox.showerror("Valor inválido", "dx e dy precisam caber em int32.")
            return
        if self._mouse_injetar(dx, dy, self.com_clique.get()):
            self._registrar("painel", "vmouse: INJECT dx=%d dy=%d%s" % (
                dx, dy, " + clique" if self.com_clique.get() else ""))

    def _mouse_clique_tela(self, x, y, clique):
        if not self._ultimo_mouse:
            return
        dx = int(round(x)) - self._ultimo_mouse["x"]
        dy = int(round(y)) - self._ultimo_mouse["y"]
        self._mouse_injetar(dx, dy, clique)

    def _mouse_captura_mudou(self):
        if not self.capturar.get():
            self.mouse.fechar_eventos()
            self._registrar("painel", "leitura de eventos desligada: a fila do driver vai "
                                      "encher (256) e descartar os mais antigos")


def main():
    parser = argparse.ArgumentParser(description="Painel gráfico do vbuf e do vmouse.")
    parser.add_argument("--simulado", action="store_true",
                        help="não usa /dev: simula os dois daemons (para preview/prints)")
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
