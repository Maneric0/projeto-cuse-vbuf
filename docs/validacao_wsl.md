# Validação automatizada (WSL2) — 18–19/11/2026

> Registro histórico. As alterações de 26/11/2026 (encerramento controlado, painel e
> correções do mouse) ainda não foram executadas; ver `docs/testes.md`, seção 5.

Enquanto a VM oficial (Ubuntu 22.04, libfuse 3.10.5) não estava disponível, a validação
foi executada no **WSL2 Ubuntu 26.04** (kernel 6.18, gcc 15.2, libfuse 3.18.2), que expõe
`/dev/cuse`. O código usa apenas APIs estáveis do libfuse 3, mas a repetição na VM segue
necessária para o relatório (ver `docs/testes.md`, seção 5).

## Resultados

| Etapa | Comando | Resultado |
|---|---|---|
| Build com warnings como erro | `make CFLAGS="... -Werror"` | exit 0, nenhum warning |
| Teste unitário do vbuf | `make test-unit` | 37 verificações, 0 falhas |
| Teste unitário do mouse | `make test-unit-mouse` | 48 verificações, 0 falhas |
| Sanitizers | gcc `-fsanitize=address,undefined` no unitário | exit 0, sem relatos |
| Corridas | `valgrind --tool=helgrind` nos dois unitários | exit 0 |
| Integração | `make test` com vbuf e vmouse ativos | 6 suites, 77 casos, `TODAS AS SUITES PASSARAM` |
| Integração do mouse | `make test-mouse` | 24 casos, 0 falhas |
| Vazamentos | daemon vbuf sob `valgrind --leak-check=full` | 0 errors; 54 allocs / 54 frees; 0 bytes em uso no exit |
| Análise estática | `cppcheck --enable=warning,style,performance` | exit 0; somente sugestões de `const` |
| Ciclo de vida | matar os daemons com SIGTERM | `/dev/vbuf` e `/dev/vmouse` removidos |

## Evidências

```
$ ls -l /dev/vbuf
crw------- 1 root root 239, 0 Nov 18 20:01 /dev/vbuf

$ echo "HELLO" > /dev/vbuf && echo "SO 2026" >> /dev/vbuf && cat /dev/vbuf
HELLO
SO 2026

$ ./client stats
modo:          ONLINE
tamanho:       14/4096 bytes
opens:         4
reads:         2 (14 bytes)
writes:        2 (14 bytes)
ioctls:        1
erros:         0
```

```
$ tail -4 valgrind_daemon.log
==473== HEAP SUMMARY:
==473==     in use at exit: 0 bytes in 0 blocks
==473==   total heap usage: 54 allocs, 54 frees, 2,127,856 bytes allocated
==473== All heap blocks were freed -- no leaks are possible
==473== ERROR SUMMARY: 0 errors from 0 contexts
```

```
$ make test-unit
...
TODOS OS TESTES PASSARAM (0 falha(s))

$ ./scripts/run_tests.sh
...
TODAS AS SUITES PASSARAM
```

```
$ ls -l /dev/vmouse
crw------- 1 root root 240, 0 Nov 19 09:26 /dev/vmouse

$ ./mouse_client pause && ./mouse_client reset
$ ./mouse_client inject 7 -3 1
$ ./mouse_client state
x=407 y=297 botoes=1 modo=PAUSADO fila=4 gerados=324 lidos=14 descartados=306 reads=6

$ ./mouse_client dump 4
type=2 code=0 value=7      # EV_REL REL_X
type=2 code=1 value=-3     # EV_REL REL_Y
type=1 code=272 value=1    # EV_KEY BTN_LEFT
type=0 code=0 value=0      # EV_SYN SYN_REPORT
```

## O que ainda falta registrar na VM oficial

- print de `lsmod | grep cuse` e `ls -l /dev/cuse`;
- execução de `make test` e `make test-mouse` como usuário comum (regras udev `0666`);
- `strace -e trace=openat,read,write,ioctl,close ./client stats` em
  `docs/traces/strace_client.txt` (Sprint 4);
- métricas de latência (Sprint 4).

## Observações

- O `make` no WSL usou `pkg-config fuse3` 3.18.2; na VM o esperado é 3.10.5. A API usada
  (`cuse_lowlevel_main`, `cuse_lowlevel_ops`, `fuse_reply_*`) é a mesma desde a série 3.0.
- O teste de integração foi executado como root no WSL. Na VM, o `scripts/setup_env.sh`
  instala as regras udev que deixam `/dev/vbuf` e `/dev/vmouse` com modo `0666`.
- Os logs brutos ficaram fora do repositório (`wsl-out/` no workspace do agente); os
  trechos relevantes estão reproduzidos acima.
