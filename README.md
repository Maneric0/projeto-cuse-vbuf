# vbuf e vmouse — drivers de caractere virtuais com CUSE

Dois drivers de dispositivo de caractere implementados em **espaço de usuário** com CUSE
(libfuse3), sem módulo de kernel:

- **`/dev/vbuf`** — buffer de 4096 bytes com `open`/`read`/`write`/`ioctl`/`close`,
  máquina de estados e estatísticas;
- **`/dev/vmouse`** — mouse simulado que entrega eventos no formato evdev
  (`struct input_event`), com movimento automático, cliques e ioctls de controle.

O kernel (módulo `cuse.ko`) encaminha cada syscall pelo canal `/dev/cuse` (protocolo FUSE)
até o daemon correspondente, que mantém o estado do dispositivo e responde.

## Status (protótipo v0.4 — Sprint 3 + extensão de mouse)

| Item | Situação |
|---|---|
| Daemon CUSE registrando `/dev/vbuf` | pronto |
| open / read / write / release | pronto |
| ioctl: RESET, GET_STATS, SET_MODE, GET_MODE, GET_SIZE | pronto |
| Máquina de estados OFFLINE / ONLINE / SUSPENSO | pronto |
| Estatísticas e thread-safety (pthread_mutex) | pronto |
| Logging em níveis (`VBUF_LOG`, `-d`) | pronto |
| Cliente C (menu interativo + linha de comando) | pronto |
| Testes de integração (básico, ioctl, erros, estados, stress) | pronto |
| Teste unitário do dispositivo, sem CUSE/root | pronto |
| **Mouse simulado `/dev/vmouse` (eventos evdev, gerador, ioctls)** | pronto |
| **Cliente com visualização do ponteiro no terminal** | pronto |
| Validação automatizada (build `-Werror`, Helgrind, Valgrind) | feita no WSL2; repetir na VM |
| Métricas de latência, diagramas, relatório e slides | Sprint 4 |

Validação de 18/11/2026 no WSL2 (Ubuntu 26.04, libfuse 3.18.2): build com `-Werror` sem
warnings, 37 verificações unitárias do vbuf e 48 do mouse, 53 casos de integração do vbuf
e 24 do mouse, Helgrind e Valgrind sem erros. Detalhes em
[`docs/validacao_wsl.md`](docs/validacao_wsl.md). A repetição na VM oficial (Ubuntu 22.04,
libfuse 3.10.5) fica para a Sprint 4.

## Como rodar (na VM Ubuntu 22.04)

```bash
bash scripts/setup_env.sh      # uma vez: dependências + módulo cuse + regras udev
make                           # compila vbuf, vmouse, client e mouse_client

# terminal 1 — driver de buffer
make run                       # sudo ./vbuf -f   (ou: make debug, mostra o protocolo FUSE)

# terminal 2
echo "HELLO" > /dev/vbuf
cat /dev/vbuf
./client stats
./client                       # menu interativo
make test-unit                 # lógica do dispositivo, sem root
make test                      # suite completa (unitário + integração)
```

Para encerrar: `Ctrl+C` no terminal 1 (ou `bash scripts/cleanup.sh`).

Log detalhado: `VBUF_LOG=debug make run`, ou `make debug` (equivalente a `-f -d`).

## Driver de mouse simulado

O `vmouse` faz o papel do hardware **e** do driver: uma thread gera movimento diagonal
com ricochete e cliques, o daemon enfileira `EV_REL`/`EV_KEY`/`EV_SYN` e o cliente lê
`struct input_event` como leria de `/dev/input/eventN`. O objetivo é demonstrar o caminho
syscall → driver, não ler um mouse físico. Detalhes em
[`docs/mouse.md`](docs/mouse.md).

```bash
make run-mouse                  # terminal 1: sudo ./vmouse -f

# terminal 2
./mouse_client                  # visualização 40x15 do ponteiro no terminal
./mouse_client state            # x, y, botões, modo, fila e contadores
./mouse_client inject 20 -10 1  # move e clica (como o "hardware" faria)
./mouse_client dump 6           # imprime os eventos decodificados
make test-mouse                 # unitário do mouse + integração (daemon ativo)
```

## Comandos dos clientes

```
./client write <texto> | read | stats | reset | mode <0|1|2> | getmode | size | invalido

./mouse_client [view [segundos] | state | pause | resume | mode <0|1> | reset |
                inject <dx> <dy> [botao] | dump [n] | invalido]
```

## Decisões de projeto

- **CUSE ignora o offset.** O kernel sempre envia `off = 0` para dispositivos CUSE
  (`cuse_read_iter`/`cuse_write_iter` em `fs/fuse/cuse.c`). Por isso:
  - cada `open` do vbuf ganha um **cursor de leitura próprio** (guardado em `fi->fh`), e o
    `read` devolve EOF quando o cursor chega ao fim — sem isso o `cat` ficaria em loop
    infinito;
  - o `write` do vbuf **acrescenta** ao final do buffer (como um log); `RESET` limpa.
- **Buffer cheio:** write que não cabe inteiro é recusado com `ENOSPC` (tudo ou nada).
- **Modo inicial ONLINE**, para que `echo`/`cat` funcionem logo ao subir o daemon.
- **ioctl restrito:** o kernel usa o tamanho/direção codificados em `_IOR`/`_IOW` para copiar os
  dados, então o daemon recebe `in_buf` pronto e não precisa do protocolo de retry do modo irrestrito.
- **Padrão de lock:** `lock → validar/copiar → unlock → fuse_reply_*`. Nenhuma resposta é enviada
  com o mutex travado. Toda a lógica com estado fica em `device.c`/`mouse.c`; os `*_ops.c` só
  traduzem entre o protocolo CUSE e o dispositivo.
- O daemon é **multithread** (`cuse_lowlevel_main` sem `-s`), o que torna o mutex necessário.
- **Mouse com fila e descarte:** a fila circular guarda 256 eventos; se encher, o mais antigo
  é descartado (movimento recente vale mais). `read` vazio devolve `EAGAIN`; `poll` fica como
  extensão.

## Transições de estado (vbuf)

| De \ Para | OFFLINE | ONLINE | SUSPENSO |
|---|---|---|---|
| OFFLINE | — | permitido | `EPERM` |
| ONLINE | permitido | — | permitido |
| SUSPENSO | permitido | permitido | — |

read/write: ONLINE funciona; OFFLINE → `ENODEV`; SUSPENSO → `EAGAIN`. ioctl funciona em qualquer modo.
O mouse tem dois modos simples: `ATIVO` (gerador ligado) e `PAUSADO`.

## Testes

| Alvo | O que faz |
|---|---|
| `make test-unit` | `src/device.c` + `tests/device_unit.c`: buffer, modos, estatísticas e 8 threads escritoras |
| `make test-unit-mouse` | `src/mouse.c` + `tests/mouse_unit.c`: fila, injeção, botões, overflow e thread geradora |
| `make test` | unitário do vbuf + suites shell contra `/dev/vbuf` (e do mouse, se `/dev/vmouse` existir) |
| `make test-mouse` | unitário do mouse + suites contra `/dev/vmouse` |
| `make helgrind` | roda os dois testes unitários sob `valgrind --tool=helgrind` |
| `make valgrind` / `make valgrind-mouse` | sobe o daemon correspondente sob `valgrind --leak-check=full` |
| `make check` | `cppcheck` em `src/` e `tests/` |

Detalhes dos casos e evidências: `docs/testes.md`.

## Estrutura

```
src/ioctl_cmds.h     interface pública do vbuf (comandos ioctl, stats, modos)
src/device.[ch]      estado do buffer, mutex, máquina de estados
src/operations.[ch]  callbacks CUSE do vbuf
src/mouse_ioctl.h    interface pública do mouse (estado, injeção, ioctls)
src/mouse.[ch]       fila circular, posição, botões e thread geradora
src/mouse_ops.[ch]   callbacks CUSE do mouse
src/log.[ch]         logging em níveis com timestamp
src/main.c           registro do /dev/vbuf e loop CUSE
src/mouse_main.c     registro do /dev/vmouse e loop CUSE
tests/client.c       cliente do vbuf (menu + linha de comando)
tests/mouse_client.c cliente do mouse (visualização + eventos + injeção)
tests/device_unit.c  teste unitário do vbuf (sem CUSE, sem root)
tests/mouse_unit.c   teste unitário do mouse (sem CUSE, sem root)
tests/test_*.sh      suites de integração
scripts/             setup, execução, testes e limpeza
docs/                especificação, estudo inicial, setup, arquitetura, mouse, testes,
                     validação no WSL e registros das sprints
```

## Próximos passos (Sprint 4)

- medir latência de cada operação e gerar `docs/metricas.csv`;
- capturar `strace` em `docs/traces/strace_client.txt`;
- exportar diagramas (camadas, write, ioctl, estados, mouse) em PNG;
- escrever o relatório técnico (10–15 páginas) e os slides;
- ensaiar a demonstração (`docs/roteiro_demo.md`).
