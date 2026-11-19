# Arquitetura do vbuf

Documento de arquitetura do driver de caractere virtual `/dev/vbuf`, implementado em
espaço de usuário com CUSE (libfuse3). Complementa `docs/especificacao.md` (contrato do
dispositivo) e `docs/testes.md` (como validar).

## 1. Visão geral

O projeto não escreve módulo de kernel. O `cuse.ko`, já presente no Linux, cria o nó
`/dev/vbuf` e transforma cada syscall feita nele em uma mensagem do protocolo FUSE,
entregue ao processo `vbuf` pelo descritor `/dev/cuse`. O daemon mantém o estado do
dispositivo (buffer de 4096 bytes, modo, estatísticas) e responde às requisições.

```
+-------------------------------------------------------------+
|  Aplicação (cat, echo, dd, ./client)                        |
|  open / read / write / ioctl / close                        |
+-----------------------------+-------------------------------+
                              | syscall
+-----------------------------v-------------------------------+
|  Kernel: VFS + cuse.ko (fs/fuse/cuse.c)                     |
|  - resolve o inode de /dev/vbuf                             |
|  - empacota fuse_in_header + payload (protocolo FUSE)       |
|  - bloqueia a aplicação até a resposta                      |
+-----------------------------+-------------------------------+
                              | /dev/cuse (read/write)
+-----------------------------v-------------------------------+
|  Daemon vbuf (user space)                                   |
|  libfuse3: lê a requisição, despacha para vbuf_ops,         |
|            empacota a resposta                              |
|  operations.c: open/read/write/release/ioctl                |
|  device.c: buffer, modo, contadores, pthread_mutex          |
+-------------------------------------------------------------+
```

Consequências dessa divisão:

- um bug no daemon derruba apenas o processo; o sistema operacional continua;
- não há acesso a hardware: o "dispositivo" é memória do processo;
- cada operação custa pelo menos uma troca de contexto kernel → daemon → kernel;
- o dispositivo existe enquanto o daemon existir (o kernel remove o nó ao fechar o canal).

## 2. Componentes

| Arquivo | Responsabilidade |
|---|---|
| `src/main.c` | Ajusta o log, registra `DEVNAME=vbuf` em `struct cuse_info` e entra no loop CUSE com `cuse_lowlevel_main`. |
| `src/operations.c` | Callbacks `vbuf_init/open/read/write/release/ioctl/destroy`. Só traduz protocolo ↔ dispositivo; não guarda estado próprio (exceto o cursor em `fi->fh`). |
| `src/device.c` | Fonte única de verdade: buffer, tamanho, modo, estatísticas e mutex. Toda validação de limites/modo acontece aqui. |
| `src/device.h` | API interna do dispositivo, usada por `operations.c` e pelo teste unitário. |
| `src/ioctl_cmds.h` | Contrato público: `VBUF_*`, `struct vbuf_stats`, `vbuf_modo_t`. Compartilhado entre daemon e cliente. |
| `src/log.c` | Logging em níveis com timestamp (`VBUF_LOG`), sem dependência do libfuse. |
| `tests/client.c` | Cliente C: menu interativo e subcomandos (`write`, `read`, `stats`, ...). |
| `tests/device_unit.c` | Teste unitário de `device.c` (sem CUSE, sem root), inclusive concorrência. |
| `tests/test_*.sh` | Testes de integração contra `/dev/vbuf` real. |

## 3. Estado do dispositivo

```c
typedef struct {
    char buffer[VBUF_CAPACIDADE];   /* 4096 bytes */
    size_t tamanho;                 /* ocupação atual */
    vbuf_modo_t modo;               /* OFFLINE / ONLINE / SUSPENSO */
    struct vbuf_stats stats;        /* contadores acumulados */
    pthread_mutex_t lock;           /* protege todos os campos acima */
} device_state_t;

static device_state_t g_device;     /* instância única */
```

Decisões:

- **Um único mutex** protege buffer, tamanho, modo e contadores. O estado é pequeno e as
  operações são curtas (memcpy de no máximo 4 KB), então a contenção é aceitável e a
  auditoria fica simples: todo acesso a `g_device` acontece com o lock adquirido.
- **Não há estado global fora do mutex** no daemon. O único estado por sessão é o cursor
  de leitura, guardado em `fi->fh` (um `size_t *` alocado no `open` e liberado no
  `release`), que não é compartilhado entre descritores.
- `g_device` é `static` em `device.c`; a API exposta é a única porta de entrada, o que
  permite testar a lógica sem CUSE.

## 4. Fluxo de uma escrita

```
echo HELLO > /dev/vbuf
  |
  | 1. open(O_WRONLY|O_CREAT|O_TRUNC)         -> vbuf_open: aloca cursor, conta open
  | 2. write(fd, "HELLO\n", 6)
  v
VFS -> cuse.ko: monta fuse_in_header + fuse_write_in (off = 0, size = 6)
  |
  v
/dev/cuse -> libfuse3 -> vbuf_write(req, buf, 6, 0, fi)
  |
  | 3. device_write: lock
  |      erro_de_modo()? acesso a g_device.modo
  |      tamanho > 4096 - tamanho? -> -ENOSPC
  |      memcpy(buffer + tamanho, buf, 6); tamanho += 6
  |      write_count++; bytes_written += 6
  |    unlock
  | 4. fuse_reply_write(req, 6)   (fora do lock)
  v
libfuse3 -> /dev/cuse -> cuse.ko -> VFS -> write() retorna 6
```

O ponto importante é o passo 4: **nenhuma resposta é enviada com o mutex preso**. Se
`fuse_reply_*` fosse chamado dentro da seção crítica, uma requisição que dependesse do
mesmo lock poderia ficar bloqueada esperando a resposta, caracterizando deadlock.

## 5. Fluxo de uma leitura e o cursor por sessão

O kernel chama `cuse_read_iter()` com `pos = 0` **sempre** (ver `fs/fuse/cuse.c`), porque
um dispositivo de caractere não tem posição de arquivo gerenciada pelo VFS. Se o daemon
usasse apenas o `off` recebido, todo `read` devolveria o começo do buffer e `cat` nunca
chegaria ao fim.

Solução adotada: cada `open` cria um cursor (`size_t`), guardado em `fi->fh`. O callback
`read` lê a partir do cursor e o atualiza; quando o cursor alcança `tamanho`, devolve 0
(EOF). `fi->nonseekable = 1` informa ao kernel que `lseek` não faz sentido.

```
cat /dev/vbuf
  open  -> cursor = 0
  read  -> devolve N bytes, cursor += N
  read  -> ... (até cursor == tamanho)
  read  -> 0 (EOF) -> cat termina
  close -> free(cursor)
```

Esse detalhe está documentado também em `docs/estudo_inicial.md` e é um dos pontos
interessantes para o relatório: a semântica do dispositivo é definida pelo daemon, não
pelo kernel.

## 6. ioctl (controle do dispositivo)

O canal usa `_IO`, `_IOR` e `_IOW` com magic `'V'` (ver `src/ioctl_cmds.h`):

| Comando | Direção | Tamanho | Efeito |
|---|---|---|---|
| `VBUF_RESET` | nenhuma | 0 | zera buffer e tamanho; mantém contadores |
| `VBUF_GET_STATS` | saída | `sizeof(struct vbuf_stats)` | copia estatísticas + tamanho + modo |
| `VBUF_SET_MODE` | entrada | `sizeof(int)` | aplica transição validada |
| `VBUF_GET_MODE` | saída | `sizeof(int)` | modo atual |
| `VBUF_GET_SIZE` | saída | `sizeof(uint64_t)` | bytes ocupados |

O daemon **não** habilita `CUSE_UNRESTRICTED_IOCTL` (`ci.flags` fica 0). Nesse modo o
kernel decodifica `_IOC_DIR`/`_IOC_SIZE` e já entrega `in_buf`/`out_bufsz` prontos, sem
permitir retry (ver `fuse_do_ioctl()` em `fs/fuse/ioctl.c`). É por isso que
`operations.c` pode responder direto com `fuse_reply_ioctl()` e validar `out_bufsz`.

O protocolo irrestrito (com `fuse_reply_ioctl_retry`) fica como extensão: seria
necessário se algum comando tivesse tamanho variável ou apontadores.

Respostas de erro seguem o padrão do kernel:

- `ENOTTY` para comando desconhecido;
- `EINVAL` para modo inválido ou tamanho de entrada errado;
- `EPERM` para transição de estado proibida.

## 7. Máquina de estados

```
               SET_MODE(1)                 SET_MODE(2)
  OFFLINE -------------------> ONLINE <------------------> SUSPENSO
     ^                           |        SET_MODE(1)          |
     |       SET_MODE(0)         |                             |
     +---------------------------+-----------------------------+
                              SET_MODE(0)
```

| Estado | read/write | ioctl | Transições permitidas |
|---|---|---|---|
| OFFLINE | `-ENODEV` | todos | `ONLINE` |
| ONLINE | funciona | todos | `OFFLINE`, `SUSPENSO` |
| SUSPENSO | `-EAGAIN` | todos | `ONLINE`, `OFFLINE` |

`OFFLINE -> SUSPENSO` é proibido (`-EPERM`): não faz sentido suspender um dispositivo que
nunca esteve ativo. Repetir o modo atual é aceito como no-op, o que simplifica scripts de
teste (`client mode 1` sempre deixa o dispositivo pronto).

O modo inicial é `ONLINE` para que `echo`/`cat` funcionem imediatamente após subir o
daemon; sem isso, toda demonstração começaria com um ioctl.

## 8. Concorrência

O daemon é multithread: `cuse_lowlevel_main` usa `fuse_session_loop_mt`, e o kernel pode
entregar várias requisições ao mesmo tempo. Regras aplicadas:

1. Todo acesso a `g_device` ocorre com `pthread_mutex_lock(&g_device.lock)`.
2. O padrão é **lock → validar/copiar → unlock → responder**. Nunca se chama
   `fuse_reply_*` dentro do lock.
3. Contadores pontuais (`device_count_open`, `device_count_ioctl`,
   `device_count_error`) usam o mesmo mutex, para não competir com o resto do estado.
4. O cursor de leitura é privado de cada `open`; não há corrida entre descritores.
5. `device_set_mode` valida a transição e aplica a mudança na mesma seção crítica, então
   dois `SET_MODE` concorrentes não podem produzir uma transição inválida.

Validação: `tests/device_unit.c` exercita 8 threads escrevendo blocos de 8 bytes e
verifica que nenhum bloco foi intercalado; `make helgrind` roda esse teste sob o
Helgrind. A suite `test_stress.sh` faz o mesmo com 50 processos reais contra `/dev/vbuf`.

## 9. Decisões e justificativas

| Decisão | Motivo |
|---|---|
| Escrita append-only | O CUSE envia `off = 0`; o dispositivo funciona como um buffer de log. `RESET` limpa. |
| Write tudo-ou-nada | `ENOSPC` quando o dado não cabe inteiro evita escrita parcial silenciosa e facilita os testes. |
| Buffer fixo de 4096 bytes | Escopo do semestre; estatísticas e ioctls de tamanho ficam simples. `VBUF_CAPACIDADE` centraliza o valor. |
| Estatísticas no `device_state_t` | Um único lock e um retrato consistente em `GET_STATS`; não há necessidade de módulo `stats.c` separado. |
| `DEVNAME=vbuf` fixo | Um dispositivo por execução, como no escopo. Major/minor ficam dinâmicos (kernel escolhe). |
| Logging em stderr | Não interfere no canal CUSE; `VBUF_LOG=debug` ou `-d` mostra cada requisição. |
| Código de erro negativo na API interna | `device_*` devolve `-errno`; `operations.c` converte para a resposta FUSE. Mantém o device independente do libfuse. |

## 10. Limitações e extensões

- Capacidade fixa em tempo de compilação; poderia virar `realloc` controlado por ioctl.
- Sem `poll`/`select` (extensão opcional citada no escopo).
- Um único dispositivo por processo; múltiplos exigiriam um daemon por `DEVNAME` ou um
  roteador de instâncias.
- Sem persistência entre execuções (por definição).
- Sem métricas de latência no daemon; a Sprint 4 adiciona medição por operação e exporta
  `docs/metricas.csv`.

## 11. Extensão: mouse simulado

O mesmo modelo de daemon CUSE foi reutilizado para simular um driver de mouse
(`/dev/vmouse`), que entrega `struct input_event` no formato evdev. A diferença central é
que os eventos não vêm de hardware: uma thread geradora dentro do daemon sintetiza
movimento e cliques, e uma fila circular de 256 eventos desacopla produção e consumo.
ioctls controlam o gerador (ATIVO/PAUSADO), injetam movimento/clique e expõem posição e
contadores.

O CUSE não registra o dispositivo no subsistema de entrada do kernel, então não existe um
`/dev/input/eventN` real; o contrato observável (formato e semântica de leitura) é o mesmo.
Detalhes, protocolo e limitações em `docs/mouse.md`.

## 12. Referências internas

- `docs/especificacao.md` — contrato do dispositivo.
- `docs/mouse.md` — extensão do mouse simulado.
- `docs/testes.md` — matriz de testes e comandos de validação.
- `docs/roteiro_demo.md` — roteiro de demonstração.
- `docs/estudo_inicial.md` — fundamentação FUSE/CUSE.
