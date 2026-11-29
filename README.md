# vbuf e vmouse: drivers de caractere em espaço de usuário (CUSE)

Dois drivers de dispositivo de caractere escritos como **processos comuns**, sem módulo de
kernel, usando CUSE (libfuse3):

- **`/dev/vbuf`**: buffer de 4096 bytes com `read`/`write`/`ioctl`, máquina de estados
  (OFFLINE / ONLINE / SUSPENSO) e estatísticas;
- **`/dev/vmouse`**: mouse simulado que entrega eventos no formato do Linux
  (`struct input_event`), com movimento automático, cliques e ioctls de controle; pode
  também mover o ponteiro real da tela (via `/dev/uinput`).

O módulo `cuse.ko` do kernel recebe cada syscall feita no `/dev` e a repassa ao daemon
correspondente, que mantém o estado do dispositivo e responde.

---

## Como executar (passo a passo)

**Ambiente:** Ubuntu 22.04 (máquina virtual) com acesso à internet. Antes da primeira
execução, prepare a VM conforme [`docs/setup.md`](docs/setup.md): atualizações
automáticas desligadas e integração do mouse do VirtualBox desligada.
Todos os comandos abaixo são executados **como root**, num terminal aberto conforme o passo 1.

### 1. Abrir um terminal como root

Abra o Terminal do Ubuntu e digite:

```bash
sudo su -
```

Digite a senha do seu usuário. O prompt passa a terminar em `#` (ex.: `root@ubuntu:~#`).
**Todos os passos seguintes são feitos neste terminal.** Se abrir outro terminal, repita
este passo e o `cd` do passo 2.

### 2. Colocar o projeto em `/root/projeto-cuse-vbuf`

Escolha **uma** opção:

**A) Baixar do GitHub**
```bash
apt update && apt install -y git
git clone https://github.com/Maneric0/projeto-cuse-vbuf.git /root/projeto-cuse-vbuf
cd /root/projeto-cuse-vbuf
```

**B) Usar uma pasta já copiada para a VM** (zip extraído, pendrive, pasta compartilhada)
```bash
cp -r /CAMINHO/DA/PASTA/DO/PROJETO /root/projeto-cuse-vbuf
cd /root/projeto-cuse-vbuf
```

Confira: `ls` deve mostrar `Makefile`, `README.md`, `src`, `scripts`, `tests`, `ui` e `docs`.

### 3. Instalar as dependências (uma única vez)

```bash
bash scripts/setup_env.sh
```

Instala compilador, libfuse3, ferramentas de teste e Tkinter, e carrega o módulo `cuse`.
As últimas linhas devem mostrar:

```
--- verificacao ---
cuse                   ...          ← módulo carregado
crw------- 1 root root 10, 203 ... /dev/cuse
3.10.5                              ← versão da libfuse3
```

### 4. Compilar

```bash
make
```

Termina sem erros e cria quatro programas na pasta: `vbuf`, `vmouse`, `client` e
`mouse_client`.

### 5. Iniciar os dois drivers

```bash
make start
```

Saída esperada:

```
/dev/vbuf pronto (log: /tmp/vbuf.log)
/dev/vmouse pronto (log: /tmp/vmouse.log)
Os daemons encerram sozinhos em 1800 s. Para parar antes: make stop
```

Os daemons rodam em segundo plano e **se encerram sozinhos após 30 minutos**, para não
ficarem rodando indefinidamente. Para outro limite: `make start TEMPO=3600`
(`TEMPO=0` = sem limite, o recomendado para a apresentação).

### 6. Usar os dispositivos

**Buffer (`/dev/vbuf`)**:

```bash
echo "HELLO" > /dev/vbuf      # write
echo "SO 2026" > /dev/vbuf    # o segundo write é acrescentado ao final
cat /dev/vbuf                 # read: mostra HELLO e SO 2026, e termina
./client stats                # ioctl VBUF_GET_STATS: modo, tamanho e contadores
./client clearline 2          # ioctl VBUF_CLEAR_LINE: remove só a linha 2
./client mode 2               # SUSPENSO
cat /dev/vbuf                 # erro esperado: Resource temporarily unavailable
./client mode 1               # volta a ONLINE
./client                      # menu interativo (opção 0 sai)
```

**Mouse (`/dev/vmouse`)**:

```bash
./mouse_client view 10        # ponteiro se movendo no terminal por 10 s
./mouse_client state          # x, y, botões, modo, fila e contadores
./mouse_client pause          # congela o gerador de movimento
./mouse_client inject 30 -20 1    # move (+30, -20) e pressiona o botão
./mouse_client dump 4         # eventos lidos: REL_X, REL_Y, BTN_LEFT, SYN_REPORT
./mouse_client resume
./mouse_client real 1         # ponteiro real: o mouse da tela segue o vmouse
./mouse_client inject 200 0   # o ponteiro da tela anda junto
./mouse_client real 0         # ou Ctrl+C no teclado
```

### 7. Rodar os testes automatizados

```bash
make test
```

Roda o teste unitário do vbuf e todas as suítes de integração contra os dispositivos
(básico, ioctl, erros, estados, 50 escritores simultâneos e mouse). A última linha deve ser:

```
TODAS AS SUITES PASSARAM
```

### 8. Painel gráfico (opcional, precisa da área de trabalho da VM)

```bash
make painel
```

Abre uma janela que mostra o estado dos dois drivers em tempo real e permite mudar o modo,
escrever/ler o buffer, controlar o mouse (inclusive o ponteiro real) e iniciar/parar os
daemons. O terminal precisa
ter sido aberto dentro da área de trabalho da VM, não por SSH. Detalhes em
[`docs/painel.md`](docs/painel.md).

Para ver o ponteiro real andando, a integração do mouse do VirtualBox precisa estar
desligada (`docs/setup.md`, seção 3). Com o ponteiro real ligado, **Ctrl+C** (Ctrl
esquerdo) devolve o mouse. Feche o painel antes de rodar `make test`: ele também lê a
fila do mouse.

### 9. Encerrar

```bash
make stop
```

Saída esperada:

```
/dev/vbuf removido
/dev/vmouse removido
```

### Se algo der errado

| Mensagem | Solução |
|---|---|
| `Could not get lock /var/lib/dpkg/lock` | O Ubuntu está atualizando em segundo plano. Aguarde terminar, repita o comando e desligue as atualizações automáticas (`docs/setup.md`, seção 2). |
| A VM fica lenta ou trava ao digitar, e só volta quando o mouse mexe | Atualização automática rodando em segundo plano: `docs/setup.md`, seção 2. |
| `fuse3 ... not found` ou `fuse_lowlevel.h: No such file` | O passo 3 não foi concluído: `bash scripts/setup_env.sh`. |
| `Permission denied` | O terminal não está como root: repita os passos 1 e 2. |
| `make: *** No targets specified and no makefile found` | Você não está na pasta do projeto: `cd /root/projeto-cuse-vbuf`. |
| `/dev/vbuf: No such file or directory` | Os daemons estão parados (ou passaram os 30 minutos): `make start`. |
| `ERRO: /dev/vbuf nao apareceu` | Carregue o módulo e tente de novo: `modprobe cuse && make start`. |
| `/dev/vbuf ja existe` no `make start` | Os daemons já estão rodando. Para reiniciar: `make stop && make start`. |
| `nenhuma sessao grafica encontrada` (painel) | Abra o terminal pela área de trabalho da VM. O painel é opcional: os passos 6 e 7 cobrem as mesmas funções. |
| O ponteiro real não aparece andando, mas os cliques acontecem | Integração do mouse do VirtualBox ligada: Entrada → Integração do Mouse (desmarcar). |
| O mouse ficou preso dentro da VM | Tecla Host do VirtualBox: Ctrl direito. |
| `VMOUSE_SET_REAL: Operation not permitted` | Só root ou o usuário que iniciou os daemons liga o ponteiro real. |
| `VMOUSE_SET_REAL: No such file or directory` | `/dev/uinput` ausente: `modprobe uinput`. |
| `/bin/bash^M` ou `bash\r` | Arquivos com quebra de linha do Windows: `sed -i 's/\r$//' scripts/*.sh tests/*.sh`. |

---

## Referência rápida

### Comandos do `make`

| Comando | O que faz |
|---|---|
| `make` | compila os daemons e os clientes |
| `make start` / `make stop` | inicia / encerra os dois daemons (`TEMPO=` define o limite em segundos) |
| `make test` | teste unitário + todas as suítes de integração (daemons ativos) |
| `make test-unit` / `make test-unit-mouse` | testes unitários, sem daemon e sem root |
| `make test-mouse` | unitário + integração do mouse |
| `make test-encerramento` | SHUTDOWN, tempo máximo e daemon em segundo plano (daemons **parados**) |
| `make painel` | painel gráfico |
| `make helgrind` / `make check` | detecção de condições de corrida / análise estática |
| `make bench` | latência de cada operação (daemons ativos); amostras em `docs/metricas.csv` |
| `make run` / `make debug` | vbuf em primeiro plano neste terminal (`debug` mostra cada requisição) |

### Clientes de linha de comando

```
./client [write <texto> | read | stats | reset | clearline <n> | mode <0|1|2> |
          getmode | size | info | shutdown | invalido]   (sem argumentos: menu interativo)

./mouse_client [view [segundos] | state | pause | resume | mode <0|1> | reset |
                inject <dx> <dy> [botao] | dump [n] | real <0|1> | info | shutdown |
                invalido]
```

`info` mostra pid, tempo ativo e tempo restante do daemon; `shutdown` encerra o daemon.

### Executar um daemon manualmente

```bash
./vbuf -f            # primeiro plano; Ctrl+C encerra
./vbuf -f -d         # com o log de cada requisição
./vbuf -t 600        # segundo plano, encerra sozinho após 600 s
```

As mesmas opções valem para o `./vmouse`. O encerramento ocorre por `Ctrl+C`, SIGTERM, ioctl
`SHUTDOWN` (`./client shutdown`) ou pelo tempo máximo (`-t`). Em todos os casos o
`/dev` correspondente é removido.

---

## Estrutura

```
src/        daemons: vbuf (main.c, operations.c, device.c), vmouse (mouse_main.c,
            mouse_ops.c, mouse.c, ponteiro.c, teclado.c) e código comum (controle.c, log.c,
            headers de ioctl)
tests/      clientes C, testes unitários e suítes de integração (test_*.sh)
ui/         painel gráfico (painel.py)
scripts/    preparação do ambiente, start/stop dos daemons e execução dos testes
docs/       documentação técnica
```

## Documentação

| Documento | Conteúdo |
|---|---|
| [`docs/especificacao.md`](docs/especificacao.md) | contrato dos dispositivos: operações, ioctls, erros e estados |
| [`docs/arquitetura.md`](docs/arquitetura.md) | como funciona por dentro: camadas, fluxos, concorrência e ciclo de vida |
| [`docs/mouse.md`](docs/mouse.md) | driver de mouse simulado e o formato evdev |
| [`docs/painel.md`](docs/painel.md) | painel gráfico |
| [`docs/testes.md`](docs/testes.md) | matriz de testes e como validar |
| [`docs/roteiro_demo.md`](docs/roteiro_demo.md) | roteiro da apresentação |
| [`docs/estudo_inicial.md`](docs/estudo_inicial.md) | fundamentos de FUSE/CUSE |
| [`docs/setup.md`](docs/setup.md) | preparar a VM: importar, desligar atualizações automáticas, mouse e teclado no VirtualBox |
| [`docs/validacao_vm.md`](docs/validacao_vm.md), [`docs/stress_report.md`](docs/stress_report.md) | validação na VM, latência, carga e o travamento de 29/11 |
| `docs/sprint*.md`, [`docs/validacao_wsl.md`](docs/validacao_wsl.md) | registros das sprints e evidências |
