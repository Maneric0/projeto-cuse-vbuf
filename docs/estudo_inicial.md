# Estudo inicial — FUSE e CUSE

## O que é CUSE

CUSE (*Character device in Userspace*) é a parte da libfuse que permite implementar um
**dispositivo de caractere** inteiro como um processo comum. O módulo de kernel `cuse.ko`
cria o nó em `/dev`, recebe as syscalls que as aplicações fazem nele e as transforma em
mensagens do protocolo FUSE, entregues ao daemon pelo descritor `/dev/cuse`. O daemon
processa a requisição em callbacks (`open`, `read`, `write`, `ioctl`, `release`) e responde
pelo mesmo canal. FUSE expõe um **sistema de arquivos**; CUSE expõe **um único dispositivo**.

## Driver de kernel x driver CUSE

| Aspecto | Driver de kernel | Driver CUSE |
|---|---|---|
| Onde roda | kernel space (ring 0) | user space (processo comum) |
| Bug grave | kernel panic / travar a máquina | o processo morre, o SO segue normal |
| Linguagem/libs | C do kernel, sem libc | C comum, libc, pthreads, gdb, valgrind |
| Instalação | compilar módulo para o kernel exato, `insmod` | executar um binário |
| Desempenho | chamada direta | troca de contexto extra por operação (kernel ↔ daemon) |
| Acesso a hardware | direto (IRQ, DMA, registradores) | nenhum |

## Caminho de um `read`

```
cat /dev/vbuf
  └─ read(fd, buf, 131072)                    [user space, aplicação]
       └─ VFS → file_operations do cuse.ko     [kernel]
            └─ monta fuse_in_header + fuse_read_in, enfileira e bloqueia a aplicação
                 └─ daemon lê a requisição do /dev/cuse    [user space, vbuf]
                      └─ libfuse chama vbuf_read() → device_read() (mutex)
                      └─ fuse_reply_buf() escreve a resposta no /dev/cuse
            └─ kernel copia os dados para o buffer da aplicação e a acorda
  └─ read() retorna N bytes
```

## Callbacks usados (`struct cuse_lowlevel_ops`)

| Callback | Resposta obrigatória |
|---|---|
| `open` | `fuse_reply_open` ou `fuse_reply_err` |
| `read` | `fuse_reply_buf` ou `fuse_reply_err` |
| `write` | `fuse_reply_write` ou `fuse_reply_err` |
| `ioctl` | `fuse_reply_ioctl` ou `fuse_reply_err` |
| `release` | `fuse_reply_err(req, 0)` |

Toda requisição precisa de **exatamente uma** resposta; senão a aplicação fica bloqueada.

## Descoberta durante o protótipo

O CUSE abre o dispositivo como não-posicionável e sempre envia `offset = 0` ao daemon.
Implementar o `read` usando o offset (como no exemplo oficial) faz o `cat` repetir o conteúdo
para sempre. A solução foi manter um cursor por sessão em `fi->fh`.
