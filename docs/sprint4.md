# Sprint 4 — Extensões, documentação e apresentação

**Objetivo original:** consolidar a aplicação, coletar métricas de latência, exportar
diagramas, escrever o relatório e preparar a apresentação.

**Status:** parcial. Mouse simulado (com ponteiro real), painel gráfico, encerramento
controlado, validação na VM oficial, métricas de latência, carga e trace entregues; teste
do painel novo na VM, diagramas, relatório e slides pendentes.

## Entregue

| Item | Onde |
|---|---|
| Driver de mouse simulado (`/dev/vmouse`), eventos evdev, ioctls e testes | `src/mouse*`, `tests/mouse_*`, `docs/mouse.md` |
| Correção: thread do mouse criada no `init` (sobrevive ao `fork` sem `-f`) | `src/mouse_ops.c`, `src/mouse_main.c` |
| Correção: `VMOUSE_INJECT` sem overflow com valores extremos | `src/mouse.c` |
| Encerramento controlado: `-t <segundos>`, ioctls `SHUTDOWN` e `GET_INFO` nos dois daemons | `src/controle.[ch]`, `src/daemon_info.h` |
| `make start` / `make stop` (daemons em segundo plano com limite de 30 min) | `scripts/start_daemons.sh`, `scripts/cleanup.sh` |
| Painel gráfico (Python + Tkinter) com modo simulado | `ui/painel.py`, `scripts/painel.sh`, `docs/painel.md` |
| Teste do ciclo de vida dos daemons | `scripts/test_encerramento.sh` |
| Documentação revisada; passo a passo de execução como root no README | `README.md`, `docs/` |
| Validação na VM oficial (Ubuntu 22.04 / libfuse 3.10.5) | `docs/validacao_vm.md` |
| Latência por operação (Tarefa 4.1): `make bench` | `tests/bench.c`, `docs/metricas.csv`, `docs/validacao_vm.md` |
| Carga com 50 clientes: CPU e memória do daemon (Tarefa 4.3) | `docs/stress_report.md` |
| `strace` do cliente | `docs/traces/strace_client.txt` |
| Correção: vazamento de 8 bytes encontrado pelo Valgrind na VM (cursor do cliente que pede `SHUTDOWN`) | `src/operations.c` |
| Ponteiro real: os eventos do vmouse também movem o mouse da tela (`VMOUSE_SET_REAL`, `/dev/uinput`) | `src/ponteiro.[ch]`, `src/mouse.c`, `docs/mouse.md` |
| Painel simplificado: um quadro por driver, erros junto da ação, conteúdo do buffer atualizado sozinho | `ui/painel.py`, `docs/painel.md` |
| `VBUF_CLEAR_LINE`: remover uma linha do buffer (driver, `client clearline`, painel) | `src/device.c`, `src/operations.c`, `ui/painel.py` |
| Ponteiro real absoluto: segue o desenho do painel e o gerador (sem cliques); Ctrl+C no teclado o desliga | `src/ponteiro.c`, `src/teclado.[ch]`, `src/mouse.c` |

## Pendente

- [x] executar na VM oficial (Ubuntu 22.04 / libfuse 3.10.5): `make`, `make test`,
      `make test-encerramento`, `make helgrind` (27/11/2026, `docs/validacao_vm.md`);
- [x] `make valgrind` na VM (0 erros depois da correção do vazamento);
- [ ] testar o painel novo e o ponteiro real na VM (precisa da área de trabalho);
- [x] medir latência por operação (vbuf e mouse) e gerar `docs/metricas.csv`;
- [x] medir CPU e memória do daemon com 50 clientes (`docs/stress_report.md`);
- [x] capturar `strace` do cliente em `docs/traces/strace_client.txt`;
- [ ] exportar diagramas em PNG (camadas, write, ioctl, estados, mouse, ciclo de vida);
- [ ] escrever o relatório técnico (10–15 páginas) e os slides (15–20);
- [ ] ensaiar a demonstração (`docs/roteiro_demo.md`).

## Observações para o relatório

- Os dois drivers mostram dois estilos sobre o mesmo CUSE: buffer com semântica de arquivo
  (`vbuf`) e fluxo de eventos (`vmouse`).
- O CUSE não cria `/dev/input/eventN`; a simulação preserva o formato `struct input_event`.
- Fila circular com descarte do mais antigo: em drivers de entrada, latência baixa importa
  mais que histórico completo.
- Bug encontrado na revisão: threads criadas antes do `fuse_daemonize` não sobrevivem ao
  `fork`. Bom exemplo de interação entre processo, threads e daemonização.
- Bug encontrado pelo Valgrind na VM: o cliente que pede `SHUTDOWN` nunca recebe o
  `release`, porque o daemon encerra antes; o cursor dele vazava. A correção guarda as
  sessões abertas e libera as que sobraram no `destroy`.
- O CUSE não alcança o subsistema de entrada; o `/dev/uinput` faz essa ponte sem módulo
  de kernel, e o `/dev/vmouse` continua sendo o driver.
- Na VM, cada operação no `/dev/vbuf` tem mediana de 2,7–3,3 µs, contra 0,1–0,2 µs em
  `/dev/null` e `/dev/zero` (14 a 35 vezes mais): é o custo da ida e volta
  kernel → daemon → kernel (`docs/validacao_vm.md`).
