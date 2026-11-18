# Sprint 2 — Esqueleto e operações básicas

**Objetivo:** daemon CUSE que registra `/dev/vbuf` e responde a `open`, `read`, `write` e
`release`, com estado protegido por mutex e build reproduzível.

**Status:** implementado e validado no WSL2 (build `-Werror`, unitário, integração e
Valgrind). Falta repetir as evidências na VM oficial; ver `docs/testes.md` (seção 5) e
`docs/validacao_wsl.md`.

## Entregas

| Item | Onde |
|---|---|
| Registro do dispositivo (`DEVNAME=vbuf`) e loop CUSE | `src/main.c` |
| Estado, buffer, modo e contadores | `src/device.[ch]` |
| Callbacks `open/read/write/release` | `src/operations.[ch]` |
| Makefile com `all`, `run`, `debug`, `clean` | `Makefile` |
| Cliente C (menu + subcomandos) | `tests/client.c` |
| Logging em níveis | `src/log.[ch]` |

## Decisões

- **Cursor por `open`.** O kernel CUSE entrega `off = 0` em todo `read`; sem um cursor por
  sessão, `cat` repetiria o conteúdo para sempre. O cursor vive em `fi->fh`.
- **Escrita append-only e tudo-ou-nada.** `write` acrescenta ao final; se o dado não cabe
  inteiro, retorna `ENOSPC` sem alterar o buffer.
- **Modo inicial ONLINE.** Permite validar `echo`/`cat` imediatamente após subir o daemon.
- **Resposta sempre fora do lock.** O padrão `lock → validar/copiar → unlock → reply`
  elimina a possibilidade de deadlock entre a resposta e uma nova requisição.
- **`g_device` privado em `device.c`.** A API `device_*` é a única porta de entrada, o que
  permite o teste unitário sem CUSE.

## Critérios de aceite

- [x] `/dev/vbuf` é criado pelo daemon e removido ao encerrar
- [x] `open`, `read`, `write` e `release` implementados
- [x] Buffer de 4096 bytes com validação de limites
- [x] Mutex inicializado antes de qualquer callback
- [x] Makefile com targets e `-Wall -Wextra -Wpedantic`
- [x] Zero warnings de compilação (build com `-Werror` no WSL)
- [x] `valgrind --leak-check=full` no daemon sem leaks (WSL: 54 allocs / 54 frees)
- [x] `echo "HELLO" > /dev/vbuf` e `cat /dev/vbuf` validados (WSL)
- [ ] repetir as evidências na VM oficial (Ubuntu 22.04)

## Validação

Resultados e trechos de saída: `docs/validacao_wsl.md`.

## Commits da sprint

```
1e59a14 Estrutura inicial do projeto: README, Makefile e gitignore
e1aeeb1 Documentacao da Sprint 1: estudo inicial, especificacao e setup da VM
049e063 Scripts de preparacao do ambiente e execucao do driver
516e91a Estado do dispositivo: buffer, maquina de estados e mutex
f3b4796 Callbacks CUSE e registro do /dev/vbuf
409d938 Cliente interativo e de linha de comando
```

## Pendências para a Sprint 3

- ioctl (`RESET`, `GET_STATS`, `SET_MODE`, `GET_MODE`, `GET_SIZE`);
- máquina de estados completa e testes de erro;
- concorrência com múltiplos clientes;
- Helgrind/Valgrind documentados.
