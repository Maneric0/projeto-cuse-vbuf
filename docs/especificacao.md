# Especificação do dispositivo `/dev/vbuf`

| Item | Definição |
|---|---|
| Nome | `/dev/vbuf` |
| Tipo | Dispositivo de caractere (CUSE) |
| Capacidade | 4096 bytes (`VBUF_CAPACIDADE`) |
| Operações | open, read, write, ioctl, release |
| Estados | OFFLINE (0), ONLINE (1), SUSPENSO (2) — inicial: ONLINE |
| Estatísticas | open_count, read_count, write_count, ioctl_count, error_count, bytes_read, bytes_written |

## Semântica das operações

| Operação | Comportamento | Erros |
|---|---|---|
| open | cria cursor de leitura da sessão (`fi->fh`) | `ENOMEM` |
| read | copia a partir do cursor da sessão; 0 bytes = EOF | `ENODEV` (offline), `EAGAIN` (suspenso) |
| write | acrescenta ao fim do buffer, tudo ou nada | `ENOSPC`, `ENODEV`, `EAGAIN` |
| release | libera o cursor | — |

## Comandos ioctl (magic `'V'`)

| Comando | Código | Dados | Erros |
|---|---|---|---|
| `VBUF_RESET` | `_IO('V', 1)` | — | — |
| `VBUF_GET_STATS` | `_IOR('V', 2, struct vbuf_stats)` | saída: estatísticas + tamanho + modo | — |
| `VBUF_SET_MODE` | `_IOW('V', 3, int)` | entrada: 0, 1 ou 2 | `EINVAL` (modo inexistente), `EPERM` (transição proibida) |
| `VBUF_GET_MODE` | `_IOR('V', 4, int)` | saída: modo atual | — |
| `VBUF_GET_SIZE` | `_IOR('V', 5, uint64_t)` | saída: bytes ocupados | — |
| outro | — | — | `ENOTTY` |

## Máquina de estados

```
          SET_MODE(1)                SET_MODE(2)
 OFFLINE ------------> ONLINE <------------------> SUSPENSO
    ^                    |        SET_MODE(1)          |
    |    SET_MODE(0)     |                             |
    +--------------------+-----------------------------+
                              SET_MODE(0)
```

OFFLINE → SUSPENSO é proibido (`EPERM`): só faz sentido suspender um dispositivo ativo.
