# Especificação dos dispositivos

Contrato observável pelas aplicações. O `/dev/vmouse` está especificado em
[`mouse.md`](mouse.md); o controle do daemon (seção 3) é comum aos dois.

## 1. `/dev/vbuf`

| Item | Definição |
|---|---|
| Tipo | dispositivo de caractere (CUSE), major/minor escolhidos pelo kernel |
| Capacidade | 4096 bytes (`VBUF_CAPACIDADE`) |
| Operações | open, read, write, ioctl, release |
| Estados | OFFLINE (0), ONLINE (1), SUSPENSO (2); inicial: ONLINE |
| Estatísticas | open_count, read_count, write_count, ioctl_count, error_count, bytes_read, bytes_written (acumuladas; `RESET` não zera) |

### Operações

| Operação | Comportamento | Erros |
|---|---|---|
| open | cria um cursor de leitura próprio da sessão | `ENOMEM` |
| read | copia a partir do cursor da sessão; 0 bytes = fim (EOF) | `ENODEV` (OFFLINE), `EAGAIN` (SUSPENSO) |
| write | acrescenta ao fim do buffer, tudo ou nada | `ENOSPC` (não cabe), `ENODEV`, `EAGAIN` |
| release | libera o cursor | — |

### Comandos ioctl (magic `'V'`, `src/ioctl_cmds.h`)

| Comando | Código | Dados | Erros |
|---|---|---|---|
| `VBUF_RESET` | `_IO('V', 1)` | — (esvazia o buffer) | — |
| `VBUF_GET_STATS` | `_IOR('V', 2, struct vbuf_stats)` | saída: estatísticas, tamanho e modo | — |
| `VBUF_SET_MODE` | `_IOW('V', 3, int)` | entrada: 0, 1 ou 2 | `EINVAL` (modo inexistente), `EPERM` (transição proibida) |
| `VBUF_GET_MODE` | `_IOR('V', 4, int)` | saída: modo atual | — |
| `VBUF_GET_SIZE` | `_IOR('V', 5, uint64_t)` | saída: bytes ocupados | — |
| `VBUF_SHUTDOWN` | `_IO('V', 6)` | — (encerra o daemon, seção 3) | `EPERM` |
| `VBUF_GET_INFO` | `_IOR('V', 7, struct vdaemon_info)` | saída: dados do daemon (seção 3) | — |
| `VBUF_CLEAR_LINE` | `_IOW('V', 8, uint32_t)` | entrada: número da linha (a partir de 1); remove a linha e a quebra dela, e o resto do buffer sobe | `EINVAL` (linha 0 ou inexistente), `EAGAIN` (SUSPENSO), `ENODEV` (OFFLINE) |
| outro | — | — | `ENOTTY` |

Os ioctls de controle funcionam em qualquer modo, para que o dispositivo sempre possa ser
reativado. O `VBUF_CLEAR_LINE` altera os dados, então segue as mesmas regras do write.
Como no `VBUF_RESET`, descritores já abertos mantêm o cursor de leitura (em bytes).

### Máquina de estados

```
          SET_MODE(1)                SET_MODE(2)
 OFFLINE ------------> ONLINE <------------------> SUSPENSO
    ^                    |        SET_MODE(1)          |
    |    SET_MODE(0)     |                             |
    +--------------------+-----------------------------+
                              SET_MODE(0)
```

| Estado | read/write | Transições permitidas |
|---|---|---|
| OFFLINE | `ENODEV` | ONLINE |
| ONLINE | funcionam | OFFLINE, SUSPENSO |
| SUSPENSO | `EAGAIN` | ONLINE, OFFLINE |

OFFLINE → SUSPENSO é proibido (`EPERM`): só faz sentido suspender um dispositivo ativo.
Pedir o modo atual é aceito sem efeito.

## 2. `/dev/vmouse`

Eventos `struct input_event` (evdev), gerador automático, fila de 256 eventos e ioctls
`VMOUSE_*` (magic `'M'`). Ver [`mouse.md`](mouse.md).

## 3. Controle do daemon (vbuf e vmouse)

### Linha de comando

```
./vbuf   [-f] [-d] [-t <segundos>]
./vmouse [-f] [-d] [-t <segundos>]
```

| Opção | Efeito |
|---|---|
| `-f` | primeiro plano (sem `-f` o processo vira daemon em segundo plano) |
| `-d` | log de cada requisição FUSE (também: `VBUF_LOG=debug`) |
| `-t <s>`, `--tempo <s>` | encerra sozinho após `s` segundos; `0` = sem limite (padrão); máximo 604800 |

Valor inválido em `-t` encerra o programa com código 2 e a mensagem `tempo invalido`.

### Encerramento

O daemon encerra de forma limpa (o `/dev` correspondente é removido) por qualquer um destes
caminhos, que levam todos ao mesmo tratador de SIGTERM do libfuse:

| Caminho | Como |
|---|---|
| Ctrl+C / SIGTERM | `kill <pid>`, `make stop` |
| ioctl `SHUTDOWN` | `./client shutdown`, `./mouse_client shutdown`, botão Parar do painel |
| tempo máximo | opção `-t` (alarme armado quando a sessão CUSE inicia) |

`SHUTDOWN` só é aceito do root ou do **dono** do daemon (o usuário que o iniciou via
`sudo`, lido de `SUDO_UID`); para os demais retorna `EPERM`. O daemon responde ao ioctl
antes de encerrar, então o cliente recebe sucesso.

### `struct vdaemon_info` (`src/daemon_info.h`, 24 bytes)

| Campo | Tipo | Conteúdo |
|---|---|---|
| `pid` | `int32_t` | pid do daemon |
| `dono_uid` | `uint32_t` | uid autorizado a pedir `SHUTDOWN`, além do root |
| `tempo_limite` | `uint32_t` | valor de `-t` (0 = sem limite) |
| `tempo_restante` | `uint32_t` | segundos até o encerramento automático |
| `ativo_ha` | `uint64_t` | segundos desde o início da sessão CUSE |
