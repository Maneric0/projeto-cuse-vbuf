# vbuf e vmouse: drivers de caractere em espaço de usuário (CUSE)

## Como rodar

**VM:** Ubuntu 22.04 LTS com área de trabalho e acesso à internet (testado no VirtualBox,
2 CPUs e 4 GB de RAM). O projeto só precisa do módulo `cuse` do kernel e da libfuse3,
presentes nas versões LTS mais novas: também rodou no Ubuntu 26.04, e o 24.04 LTS usa os
mesmos pacotes.

### 1. Preparar a VM (uma vez)

```bash
sudo systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
sudo apt update && sudo apt install -y git make
git clone https://github.com/Maneric0/projeto-cuse-vbuf.git
cd projeto-cuse-vbuf
make setup
make
```

- A primeira linha desliga as atualizações automáticas do Ubuntu, que travam a VM enquanto
  rodam em segundo plano.
- `make setup` instala as dependências (compilador, libfuse3, ferramentas de teste e
  Tkinter), carrega o módulo `cuse` e libera `/dev/vbuf` e `/dev/vmouse` para todos os
  usuários. Ele pede a senha do `sudo` durante a instalação.
- `make` compila os daemons e os clientes com o seu usuário (sem `sudo`, para os arquivos
  compilados não ficarem só para o root).

### 2. Rodar

```bash
sudo make start    # sobe /dev/vbuf e /dev/vmouse (encerram em 30 min; sem limite: sudo make start TEMPO=0)
make painel        # painel gráfico (terminal aberto na área de trabalho da VM)
make stop          # encerra os dois
```

Só o `make start` precisa de `sudo`: criar os dispositivos exige root.

**Para o ponteiro real do vmouse aparecer andando:** na janela da VM, no menu de cima do
VirtualBox, clique em **Entrada** e desmarque **Integração do Mouse** (atalho: Ctrl direito
+ I). Com ela desmarcada, a VM prende o mouse quando você clica dentro dela; o **Ctrl
direito** solta o mouse de volta para o Windows.

---

## O que é

Dois drivers de dispositivo de caractere escritos como **processos comuns**, sem módulo de
kernel, usando CUSE (libfuse3):

- **`/dev/vbuf`**: buffer de 4096 bytes com `read`/`write`/`ioctl`, máquina de estados
  (OFFLINE / ONLINE / SUSPENSO) e estatísticas;
- **`/dev/vmouse`**: mouse simulado que entrega eventos no formato do Linux
  (`struct input_event`), com movimento automático, cliques e ioctls de controle; pode
  também mover o ponteiro real da tela (via `/dev/uinput`).

O módulo `cuse.ko` do kernel recebe cada syscall feita no `/dev` e a repassa ao daemon
correspondente, que mantém o estado do dispositivo e responde.

## Usar os dispositivos

Com os daemons rodando, na pasta do projeto:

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
./mouse_client real 0         # ou Ctrl+C (Ctrl esquerdo) no teclado
```

O painel (`make painel`) faz o mesmo por botões; detalhes em
[`docs/painel.md`](docs/painel.md).

## Se algo der errado

| Mensagem | Solução |
|---|---|
| `Could not get lock /var/lib/dpkg/lock` | O Ubuntu está atualizando em segundo plano. Aguarde terminar e repita o comando. |
| A VM fica lenta ou trava ao digitar, e só volta quando o mouse mexe | Atualização automática rodando: aguarde e confira se a primeira linha do passo 1 foi executada (`docs/setup.md`, seção 2). |
| `make: command not found` | `sudo apt install -y make` |
| `fuse3 ... not found` ou `fuse_lowlevel.h: No such file` | O `make setup` não foi concluído: rode de novo. |
| `ERRO: rode como root` | Faltou o `sudo`: `sudo make start`. |
| `make: *** No targets specified and no makefile found` | Você não está na pasta do projeto: `cd projeto-cuse-vbuf`. |
| `/dev/vbuf: No such file or directory` | Os daemons estão parados (ou passaram os 30 minutos): `sudo make start`. |
| `ERRO: /dev/vbuf nao apareceu` | Carregue o módulo e tente de novo: `sudo modprobe cuse && sudo make start`. |
| `/dev/vbuf ja existe` no `make start` | Os daemons já estão rodando. Para reiniciar: `make stop && sudo make start`. |
| `nenhuma sessao grafica encontrada` (painel) | Abra o terminal pela área de trabalho da VM, não pelo SSH. |
| O ponteiro real não aparece andando, mas os cliques acontecem | Integração do mouse do VirtualBox ligada: Entrada → Integração do Mouse (desmarcar). |
| O mouse ficou preso dentro da VM | Tecla Host do VirtualBox: Ctrl direito. |
| `VMOUSE_SET_REAL: Operation not permitted` | Só root ou o usuário que iniciou os daemons liga o ponteiro real. Suba com `sudo make start`, não com `sudo su -`. |
| `VMOUSE_SET_REAL: No such file or directory` | `/dev/uinput` ausente: `sudo modprobe uinput`. |
| `/bin/bash^M` ou `bash\r` | Arquivos com quebra de linha do Windows: `sed -i 's/\r$//' scripts/*.sh tests/*.sh`. |

---

## Referência rápida

### Comandos do `make`

| Comando | O que faz |
|---|---|
| `make setup` | instala as dependências, carrega o `cuse` e cria as regras de permissão (uma vez) |
| `make` | compila os daemons e os clientes |
| `sudo make start` / `make stop` | inicia / encerra os dois daemons (`TEMPO=` define o limite em segundos; `0` = sem limite) |
| `make painel` / `make painel-simulado` | painel gráfico, com ou sem daemons |
| `make test` | teste unitário + todas as suítes de integração (daemons ativos, painel fechado) |
| `make test-unit` / `make test-unit-mouse` | testes unitários, sem daemon e sem root |
| `make test-mouse` | unitário + integração do mouse |
| `sudo make test-encerramento` | SHUTDOWN, tempo máximo e daemon em segundo plano (daemons **parados**) |
| `make helgrind` / `make check` | detecção de condições de corrida / análise estática |
| `make valgrind` / `make valgrind-mouse` | daemon em primeiro plano sob o Valgrind |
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
sudo ./vbuf -f            # primeiro plano; Ctrl+C encerra
sudo ./vbuf -f -d         # com o log de cada requisição
sudo ./vbuf -t 600        # segundo plano, encerra sozinho após 600 s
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
