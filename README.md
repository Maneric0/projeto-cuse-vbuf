# vbuf — Driver de dispositivo virtual com CUSE

Driver de dispositivo de caractere `/dev/vbuf` implementado em **espaço de usuário** com CUSE (libfuse3).
Aplicações usam `open`/`read`/`write`/`ioctl`/`close` normalmente; o kernel (módulo `cuse.ko`)
encaminha cada syscall pelo canal `/dev/cuse` (protocolo FUSE) até este daemon, que mantém um buffer de 4096 bytes.

## Status (protótipo v0.2)

| Item | Situação |
|---|---|
| Daemon CUSE registrando `/dev/vbuf` | pronto |
| open / read / write / release | pronto |
| ioctl: RESET, GET_STATS, SET_MODE, GET_MODE, GET_SIZE | pronto |
| Máquina de estados OFFLINE / ONLINE / SUSPENSO | pronto |
| Estatísticas e thread-safety (pthread_mutex) | pronto |
| Cliente C (menu interativo + linha de comando) | pronto |
| Testes automatizados (básico, estados/erros, concorrência) | pronto |
| Logging em níveis, métricas de latência, strace, relatório | próximas sprints |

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
make test                      # suite automatizada
```

Para encerrar: `Ctrl+C` no terminal 1 (ou `bash scripts/cleanup.sh`).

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

## Estrutura

```
src/ioctl_cmds.h   interface pública (comandos ioctl, struct de stats, modos)
src/device.[ch]    estado do dispositivo, buffer, mutex, máquina de estados
src/operations.[ch] callbacks CUSE (open/read/write/release/ioctl)
src/main.c         registro do /dev/vbuf e loop CUSE
tests/client.c     cliente interativo / linha de comando
tests/test_*.sh    suites automatizadas
scripts/           setup, execução, testes e limpeza
docs/              especificação, estudo inicial, setup da VM
```
