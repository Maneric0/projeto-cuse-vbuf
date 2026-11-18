# Sprint 3 — ioctl, máquina de estados e concorrência

**Objetivo:** completar a interface de controle (`ioctl`), implementar a máquina de
estados OFFLINE/ONLINE/SUSPENSO, garantir thread-safety e consolidar a suite de testes.

**Status:** implementado e validado no WSL2 (Helgrind, Valgrind e 50 clientes). Falta
repetir na VM oficial e anexar os prints; ver `docs/validacao_wsl.md`.

## Entregas

| Item | Onde |
|---|---|
| Comandos `VBUF_*` e `struct vbuf_stats` | `src/ioctl_cmds.h` |
| Handler `vbuf_ioctl` com validação de `in_bufsz`/`out_bufsz` | `src/operations.c` |
| Transições de modo e contadores | `src/device.c` |
| Cliente com `stats`, `reset`, `mode`, `getmode`, `size` | `tests/client.c` |
| Testes básicos, de ioctl, de erros, de estados e de stress | `tests/test_*.sh` |
| Teste unitário concorrente sem CUSE | `tests/device_unit.c` |
| Matriz de testes | `docs/testes.md` |

## Decisões

- **ioctl restrito.** `ci.flags` fica 0; o kernel decodifica `_IOC_DIR`/`_IOC_SIZE` e
  entrega os buffers prontos. Não é necessário `fuse_reply_ioctl_retry`.
- **`SET_MODE` validado no device.** Modo inválido → `EINVAL`; transição proibida →
  `EPERM`; repetir o modo atual é no-op.
- **Leitura em OFFLINE/SUSPENSO falha, ioctl não.** O controle continua acessível para
  que o cliente possa reativar o dispositivo.
- **Estatísticas acumuladas.** `RESET` limpa somente o buffer; os testes comparam deltas.
- **Uma resposta por requisição, sempre fora do lock.**

## Critérios de aceite

- [x] Cinco comandos ioctl implementados e documentados
- [x] Tabela de transições implementada e testada no unitário
- [x] Cliente interativo e de linha de comando
- [x] Suite com mais de 10 casos (básico, ioctl, erros, estados, stress)
- [x] Teste unitário multithread do estado
- [x] `make helgrind` sem data races (WSL: exit 0)
- [x] 50 clientes simultâneos sem perda de dados (WSL: 50 linhas, 500 bytes)
- [x] `make check` (cppcheck) sem avisos críticos (apenas sugestões de `const`)
- [ ] repetir as evidências na VM oficial (Ubuntu 22.04)

## Commits da sprint

```
53f7efd Testes automatizados: basico, estados/erros e concorrencia
2f714d8 Roteiro de demonstracao do prototipo
```

Os commits de logging, testes de ioctl/erros, teste unitário e documentação de
arquitetura fecham a sprint.

## Próximos passos (Sprint 4 — fora desta entrega)

- medição de latência por operação e `docs/metricas.csv`;
- traces de `strace` em `docs/traces/`;
- diagramas exportados em PNG;
- relatório técnico (10–15 páginas) e slides;
- ensaio da demonstração.
