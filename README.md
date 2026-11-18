# vbuf — Driver de dispositivo virtual com CUSE

Driver de dispositivo de caractere `/dev/vbuf` implementado em **espaço de usuário** com
CUSE (libfuse3). Aplicações usam `open`/`read`/`write`/`ioctl`/`close` normalmente; o
kernel (módulo `cuse.ko`) encaminha cada syscall pelo canal `/dev/cuse` (protocolo FUSE)
até este daemon, que mantém um buffer de 4096 bytes.

## Status (protótipo v0.3 — Sprint 3 concluída)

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
| Validação automatizada (build `-Werror`, Helgrind, Valgrind) | feita no WSL2; repetir na VM |
| Métricas de latência, diagramas, relatório e slides | Sprint 4 |

Validação de 18/11/2026 no WSL2 (Ubuntu 26.04, libfuse 3.18.2): build com `-Werror` sem
warnings, 37 verificações unitárias, 53 casos de integração, Helgrind e Valgrind sem
erros. Detalhes em [`docs/validacao_wsl.md`](docs/validacao_wsl.md). A repetição na VM
oficial (Ubuntu 22.04, libfuse 3.10.5) fica para a Sprint 4.

## Como rodar (na VM Ubuntu 22.04)

```bash
bash scripts/setup_env.sh      # uma vez: dependências + módulo cuse
make                           # compila vbuf e client

# terminal 1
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

## Comandos do cliente

```
./client write <texto> | read | stats | reset | mode <0|1|2> | getmode | size | invalido
```

## Decisões de projeto

- **CUSE ignora o offset.** O kernel sempre envia `off = 0` para dispositivos CUSE
  (`cuse_read_iter`/`cuse_write_iter` em `fs/fuse/cuse.c`). Por isso:
  - cada `open` ganha um **cursor de leitura próprio** (guardado em `fi->fh`), e o `read`
    devolve EOF quando o cursor chega ao fim — sem isso o `cat` ficaria em loop infinito;
  - o `write` **acrescenta** ao final do buffer (como um log); `RESET` limpa.
- **Buffer cheio:** write que não cabe inteiro é recusado com `ENOSPC` (tudo ou nada).
- **Modo inicial ONLINE**, para que `echo`/`cat` funcionem logo ao subir o daemon.
- **ioctl restrito:** o kernel usa o tamanho/direção codificados em `_IOR`/`_IOW` para copiar os
  dados, então o daemon recebe `in_buf` pronto e não precisa do protocolo de retry do modo irrestrito.
- **Padrão de lock:** `lock → validar/copiar → unlock → fuse_reply_*`. Nenhuma resposta é enviada
  com o mutex travado. Toda a lógica com estado fica em `device.c`; `operations.c` só traduz
  entre o protocolo CUSE e o dispositivo.
- O daemon é **multithread** (`cuse_lowlevel_main` sem `-s`), o que torna o mutex necessário.

## Transições de estado

| De \ Para | OFFLINE | ONLINE | SUSPENSO |
|---|---|---|---|
| OFFLINE | — | permitido | `EPERM` |
| ONLINE | permitido | — | permitido |
| SUSPENSO | permitido | permitido | — |

read/write: ONLINE funciona; OFFLINE → `ENODEV`; SUSPENSO → `EAGAIN`. ioctl funciona em qualquer modo.

## Testes

| Alvo | O que faz |
|---|---|
| `make test-unit` | compila `src/device.c` com `tests/device_unit.c` e testa buffer, modos, estatísticas e 8 threads escritoras |
| `make test` | roda o unitário e as suites shell contra `/dev/vbuf` (daemon precisa estar rodando) |
| `make helgrind` | roda o teste unitário sob `valgrind --tool=helgrind` |
| `make valgrind` | sobe o daemon sob `valgrind --leak-check=full` |
| `make check` | `cppcheck` em `src/` e `tests/` |

Detalhes dos casos e evidências a coletar: `docs/testes.md`.

## Estrutura

```
src/ioctl_cmds.h    interface pública (comandos ioctl, struct de stats, modos)
src/device.[ch]     estado do dispositivo, buffer, mutex, máquina de estados
src/operations.[ch] callbacks CUSE (open/read/write/release/ioctl)
src/log.[ch]        logging em níveis com timestamp
src/main.c          registro do /dev/vbuf e loop CUSE
tests/client.c      cliente interativo / linha de comando
tests/device_unit.c teste unitário do estado (sem CUSE, sem root)
tests/test_*.sh     suites de integração
scripts/            setup, execução, testes e limpeza
docs/               especificação, estudo inicial, setup, arquitetura, testes,
                    validação no WSL e registros das sprints
```

## Próximos passos (Sprint 4)

- medir latência de cada operação e gerar `docs/metricas.csv`;
- capturar `strace` em `docs/traces/strace_client.txt`;
- exportar diagramas (camadas, write, ioctl, estados) em PNG;
- escrever o relatório técnico (10–15 páginas) e os slides;
- ensaiar a demonstração (`docs/roteiro_demo.md`).
