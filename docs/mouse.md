# Extensão: driver de mouse simulado (`/dev/vmouse`)

Este documento descreve a simulação de um driver de mouse em espaço de usuário,
construída sobre a mesma infraestrutura CUSE do `/dev/vbuf`. O objetivo **não é ler um
mouse físico**: o daemon faz o papel do hardware e do driver, sintetizando eventos no
mesmo formato que o subsistema de entrada do Linux usa.

## 1. O que é simulado

Um driver de mouse real, no Linux, é um driver de kernel que:

1. recebe interrupções/URBs do dispositivo (USB, PS/2, I2C);
2. traduz para o protocolo do subsistema de entrada (`input_event`);
3. registra um dispositivo de entrada, que o kernel expõe como `/dev/input/eventN`;
4. aplica o filtro de eventos, o repeat de teclas, etc.

No projeto, os passos 1–2 são substituídos por uma **thread geradora** dentro do daemon
e o passo 3 por um **dispositivo de caractere CUSE** (`/dev/vmouse`). O passo 4 não existe.
O resultado é que uma aplicação lê `struct input_event` exatamente como leria de
`/dev/input/eventN`, mas o "mouse" é um processo comum.

| Aspecto | Driver de mouse real | `vmouse` (este projeto) |
|---|---|---|
| Origem dos eventos | hardware (USB/PS2) | thread geradora + ioctl de injeção |
| Onde roda | kernel space | user space (CUSE) |
| Nó no sistema | `/dev/input/eventN` (input subsystem) | `/dev/vmouse` (char device) |
| Consumidor | libinput/X11/Wayland | qualquer programa que leia `input_event` |
| Falha | kernel panic possível | derruba só o daemon |
| Instalação | módulo assinado | executar um binário como root |

### Por que não criar um `/dev/input/eventN` de verdade?

Porque `/dev/input/eventN` é criado pelo **subsistema de entrada do kernel**, e o CUSE
cria dispositivos de caractere genéricos — ele não se registra como `input_dev`. Para
aparecer em `/dev/input`, seria necessário um módulo de kernel (ou usar `uinput`, que é
outro driver de kernel). Isso fugiria do escopo de "driver em espaço de usuário" e traria
de volta a necessidade de compilar módulos para o kernel exato da VM.

A simulação mantém o contrato observável (o formato dos eventos e a semântica de
leitura), que é o que importa para demonstrar o caminho syscall → driver → aplicação.

## 2. Arquitetura

```
+-------------------------------------------------------------+
| Aplicação: mouse_client (view/state/dump/inject)            |
|   read() -> struct input_event                              |
+-----------------------------+-------------------------------+
                              | /dev/vmouse
+-----------------------------v-------------------------------+
| Daemon vmouse (user space)                                  |
|                                                             |
|  callbacks CUSE: open/read/release/ioctl                    |
|        |                                                    |
|        v                                                    |
|  mouse.c: fila circular de 256 eventos + mutex              |
|        ^                                                    |
|        | produz eventos                                     |
|  thread geradora (25 ms): movimento diagonal com ricochete  |
|  e clique de 125 ms a cada 2 s                              |
+-------------------------------------------------------------+
```

- **Thread geradora**: simula o "hardware" produzindo `EV_REL`/`EV_KEY`/`EV_SYN`.
  É criada no callback `init` do CUSE (e encerrada no `destroy`), não no `main`: sem
  `-f`, o `cuse_lowlevel_main` faz `fork` para virar daemon, e uma thread criada antes
  disso não existiria no processo filho.
- **Fila circular**: desacopla a taxa de geração da taxa de leitura. Se encher, o evento
  mais antigo é descartado (movimento recente vale mais).
- **ioctl**: permite pausar/retomar o gerador, injetar um movimento/clique e consultar
  posição, botões e contadores.
- **Cliente**: lê os eventos, mantém a posição na tela e desenha um cursor no terminal.

## 3. Formato dos eventos

O dispositivo entrega `struct input_event` (de `<linux/input.h>`), com 24 bytes em
x86-64:

| Campo | Conteúdo |
|---|---|
| `time` | `CLOCK_REALTIME` do momento da geração |
| `type` | `EV_REL` (2), `EV_KEY` (1) ou `EV_SYN` (0) |
| `code` | `REL_X` (0), `REL_Y` (1), `BTN_LEFT` (272), `SYN_REPORT` (0) |
| `value` | deslocamento, 0/1 para o botão, 0 para o SYN |

Um movimento de `(dx, dy)` gera:

```
EV_REL REL_X dx
EV_REL REL_Y dy      (se dy != 0)
EV_SYN SYN_REPORT 0
```

Um clique gera `EV_KEY BTN_LEFT 1` (ou 0) seguido de `EV_SYN`. O `SYN_REPORT` delimita o
"pacote" de eventos, como no protocolo evdev.

### Semântica de leitura

- `read()` devolve **eventos completos**, nunca um `input_event` pela metade.
- Se não há eventos, retorna `EAGAIN` (não bloqueia). O cliente faz *polling* com
  `usleep`; um `poll()`/`select()` de verdade fica como extensão.
- Cada `read` consome da mesma fila global (como em `/dev/input/eventN`, leitores
  concorrentes competem pelos eventos).
- `write()` não é suportado (`EOPNOTSUPP`); a entrada é feita por ioctl.

## 4. ioctl de controle

| Comando | Direção | Dados | Efeito |
|---|---|---|---|
| `VMOUSE_GET_STATE` | saída | `struct vmouse_estado` (56 bytes) | posição, botões, modo, fila e contadores |
| `VMOUSE_SET_MODE` | entrada | `int` (0/1) | pausa/retoma o gerador |
| `VMOUSE_GET_MODE` | saída | `int` | modo atual |
| `VMOUSE_RESET` | — | — | limpa a fila, recentraliza e solta os botões |
| `VMOUSE_INJECT` | entrada | `struct vmouse_evento` (16 bytes) | injeta `dx`, `dy` e botão |
| `VMOUSE_SHUTDOWN` | — | — | encerra o daemon (ver `especificacao.md`, seção 3) |
| `VMOUSE_GET_INFO` | saída | `struct vdaemon_info` (24 bytes) | pid, tempo ativo e tempo restante |
| outro | — | — | `ENOTTY` |

`VMOUSE_INJECT` é o equivalente ao "hardware" enviando um movimento: o daemon aplica o
deslocamento, limita à área 800×600 e enfileira os eventos correspondentes. A soma é
feita em 64 bits, então valores extremos (`INT_MAX`) apenas levam o ponteiro à borda.

## 5. Como rodar

Como root, na pasta do projeto (passo a passo completo no `README.md`):

```bash
make start                       # sobe vbuf e vmouse
./mouse_client view 10           # visualização ao vivo (40x15) por 10 s
./mouse_client state             # x=... y=... botoes=... modo=... fila=... contadores
./mouse_client pause
./mouse_client inject 20 -10 1   # move e clica
./mouse_client dump 6            # type=... code=... value=...
./mouse_client resume
make test-mouse                  # unitário + integração
make stop
```

Os testes de integração do mouse são pulados quando `/dev/vmouse` não existe, para que
`make test` funcione também só com o `vbuf`.

## 6. Testes

| Camada | Arquivo | Cobre |
|---|---|---|
| Unitário | `tests/mouse_unit.c` | fila, injeção, botões, limites (inclusive `INT_MAX`/`INT_MIN`), overflow, modo, thread geradora, consistência dos contadores |
| Integração | `tests/test_mouse.sh` | estado, injeção, leitura de eventos, pausa/retomada, reset, ioctls inválidos |
| Ciclo de vida | `scripts/test_encerramento.sh` | gerador ativo com o daemon em segundo plano, `SHUTDOWN` |
| Concorrência | `make helgrind` | corrida entre gerador, leitura e ioctls |

## 7. Limitações

- Sem `poll`/`select`; leitura é não bloqueante com `EAGAIN`.
- Área fixa 800×600 e apenas o botão esquerdo.
- Quando a fila enche, o evento mais antigo é descartado sem aviso; o evdev real emite
  `SYN_DROPPED` para o leitor saber que perdeu parte de um pacote.
- Um dispositivo por daemon.
- Não integra com X11/libinput (exigiria `uinput` ou módulo de kernel).

## 8. O que o recurso demonstra na disciplina

- o caminho completo de uma syscall `read()` até um driver em espaço de usuário;
- a diferença entre driver de kernel e driver CUSE, inclusive no formato dos dados;
- concorrência produtor/consumidor (thread geradora × leitores) protegida por mutex;
- buffer circular com política de descarte;
- ioctl como interface de controle do dispositivo;
- máquina de estados (ATIVO/PAUSADO) e reset;
- separação entre "hardware simulado" (daemon) e "aplicação" (cliente).
