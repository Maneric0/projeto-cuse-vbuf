# Arquitetura

Como os drivers `/dev/vbuf` e `/dev/vmouse` funcionam por dentro. O contrato visível às
aplicações (operações, ioctls, erros) está em [`especificacao.md`](especificacao.md); o
mouse, em [`mouse.md`](mouse.md).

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
| `src/main.c` | Lê as opções, registra `DEVNAME=vbuf` em `struct cuse_info` e entra no loop CUSE (`cuse_lowlevel_main`). |
| `src/operations.c` | Callbacks `vbuf_init/open/read/write/release/ioctl/destroy`. Só traduz protocolo ↔ dispositivo; o único estado próprio são as sessões abertas (cursor de cada `open`, em `fi->fh`), liberadas no `release` ou, se o daemon encerrar antes, no `destroy`. |
| `src/device.[ch]` | Fonte única de verdade do vbuf: buffer, tamanho, modo, estatísticas e mutex. Toda validação acontece aqui. |
| `src/ioctl_cmds.h` | Contrato público do vbuf (`VBUF_*`, `struct vbuf_stats`), compartilhado com o cliente. |
| `src/mouse_main.c`, `mouse_ops.c`, `mouse.[ch]`, `mouse_ioctl.h` | Mesma divisão para o vmouse (ver `mouse.md`). |
| `src/ponteiro.[ch]` | Ponteiro real: mouse absoluto no `/dev/uinput` que segue a posição do vmouse (`mouse.md`, seção 5). |
| `src/teclado.[ch]` | Vigia os teclados enquanto o ponteiro real está ligado; Ctrl+C o desliga. |
| `src/controle.[ch]`, `daemon_info.h` | Ciclo de vida comum aos dois daemons: opção `-t`, alarme, `SHUTDOWN` e `GET_INFO` (seção 9). |
| `src/log.[ch]` | Log em níveis com timestamp em stderr (`VBUF_LOG`, `-d`). |
| `tests/client.c`, `tests/mouse_client.c` | Clientes de linha de comando. |
| `tests/*_unit.c` | Testes unitários da lógica (sem CUSE, sem root), inclusive concorrência. |
| `tests/test_*.sh` | Testes de integração contra os dispositivos reais. |
| `ui/painel.py` | Painel gráfico (seção 13). |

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

Os comandos usam `_IO`, `_IOR` e `_IOW` (tabela em `especificacao.md`). O daemon **não**
habilita `CUSE_UNRESTRICTED_IOCTL` (`ci.flags` fica 0). Nesse modo o
kernel decodifica `_IOC_DIR`/`_IOC_SIZE` e já entrega `in_buf`/`out_bufsz` prontos, sem
permitir retry (ver `fuse_do_ioctl()` em `fs/fuse/ioctl.c`). É por isso que
`operations.c` pode responder direto com `fuse_reply_ioctl()` e validar `out_bufsz`.

O protocolo irrestrito (com `fuse_reply_ioctl_retry`) fica como extensão: seria
necessário se algum comando tivesse tamanho variável ou apontadores.

Erros seguem o padrão do kernel: `ENOTTY` para comando desconhecido, `EINVAL` para
argumento inválido, `EPERM` para operação não permitida.

## 7. Máquina de estados

Diagrama e tabela de transições em `especificacao.md`. A transição é validada e aplicada
na mesma seção crítica, em `device_set_mode`. `OFFLINE → SUSPENSO` é proibido (`EPERM`):
não faz sentido suspender um dispositivo que nunca esteve ativo. Repetir o modo atual é aceito como no-op, o que simplifica scripts de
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

## 9. Ciclo de vida do daemon

```
main()
  ├─ controle_configurar(): lê e remove -t de argv (o libfuse recusaria a opção)
  ├─ device_init() / mouse_init()
  └─ cuse_lowlevel_main()
       ├─ fuse_daemonize(): sem -f, faz fork e o processo pai sai
       ├─ callback init → controle_iniciar(): marca o início e arma alarm(-t)
       │                  (vmouse: cria aqui a thread geradora)
       ├─ loop multithread atendendo requisições
       └─ SIGTERM/SIGINT → libfuse encerra o loop → callback destroy → /dev removido
```

- **Por que no `init` e não no `main`:** sem `-f`, o `fuse_daemonize` faz `fork` depois de
  ler a linha de comando. Threads e alarmes criados antes do fork não existem no processo
  filho, que é o que atende o dispositivo. Criar a thread do mouse no `main` deixava o
  ponteiro parado quando o daemon rodava em segundo plano.
- **Um único caminho de saída:** o alarme do `-t` e o ioctl `SHUTDOWN` apenas enviam
  SIGTERM ao próprio processo (`kill(getpid(), SIGTERM)`, permitido dentro de um tratador
  de sinal). O tratador instalado pelo libfuse encerra o loop como num Ctrl+C, então a
  limpeza é sempre a mesma.
- **`SHUTDOWN` responde antes de encerrar**, para o cliente receber sucesso. Só o root e
  o dono (o `SUDO_UID` de quem iniciou) podem pedir; os demais recebem `EPERM`. A mesma
  regra (`controle_autorizar`) vale para ligar o ponteiro real do vmouse.

## 10. Decisões e justificativas

| Decisão | Motivo |
|---|---|
| Escrita append-only | O CUSE envia `off = 0`; o dispositivo funciona como um buffer de log. `RESET` limpa. |
| Write tudo-ou-nada | `ENOSPC` quando o dado não cabe inteiro evita escrita parcial silenciosa e facilita os testes. |
| Buffer fixo de 4096 bytes | Escopo do semestre; estatísticas e ioctls de tamanho ficam simples. `VBUF_CAPACIDADE` centraliza o valor. |
| Estatísticas no `device_state_t` | Um único lock e um retrato consistente em `GET_STATS`; não há necessidade de módulo `stats.c` separado. |
| `DEVNAME=vbuf` fixo | Um dispositivo por execução, como no escopo. Major/minor ficam dinâmicos (kernel escolhe). |
| Logging em stderr | Não interfere no canal CUSE; `VBUF_LOG=debug` ou `-d` mostra cada requisição. |
| Código de erro negativo na API interna | `device_*` devolve `-errno`; `operations.c` converte para a resposta FUSE. Mantém o device independente do libfuse. |

## 11. Limitações

- Capacidade fixa em tempo de compilação.
- Sem `poll`/`select`.
- Um único dispositivo por processo.
- Sem persistência entre execuções (por definição).

## 12. Extensão: mouse simulado

O mesmo modelo de daemon CUSE foi reutilizado para simular um driver de mouse
(`/dev/vmouse`), que entrega `struct input_event` no formato evdev. A diferença central é
que os eventos não vêm de hardware: uma thread geradora dentro do daemon sintetiza
movimento e cliques, e uma fila circular de 256 eventos desacopla produção e consumo.
ioctls controlam o gerador (ATIVO/PAUSADO), injetam movimento/clique e expõem posição e
contadores.

O CUSE não registra o dispositivo no subsistema de entrada do kernel, então o
`/dev/vmouse` não é um `/dev/input/eventN`; o contrato observável (formato e semântica de
leitura) é o mesmo. Para mover o ponteiro da tela, o daemon cria à parte um mouse absoluto
no `/dev/uinput` e repassa a ele a posição do vmouse, fora do mutex; enquanto ele está
ligado, uma segunda thread lê os teclados e desliga o ponteiro real no Ctrl+C. Detalhes,
protocolo e limitações em `docs/mouse.md`.

## 13. Painel gráfico

`ui/painel.py` (Python + Tkinter) é só mais um cliente: usa as mesmas syscalls
(`open`/`read`/`write`/`ioctl`) dos clientes em C, com os códigos de ioctl e o layout das
structs replicados dos headers. Ele mantém um descritor aberto para as consultas
periódicas (para não inflar `open_count`); as leituras do buffer abrem e fecham o
dispositivo como um `cat`. Detalhes em `docs/painel.md`.
