# Sprint 4 — Extensões, documentação e apresentação

**Objetivo original:** consolidar a aplicação, coletar métricas de latência, exportar
diagramas, escrever o relatório e preparar a apresentação.

**Status:** parcial. Mouse simulado, painel gráfico e encerramento controlado entregues;
métricas, diagramas, relatório e slides pendentes.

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

## Pendente

- [ ] executar na VM oficial (Ubuntu 22.04 / libfuse 3.10.5): `make`, `make test`,
      `make test-encerramento`, `make helgrind` e o painel;
- [ ] medir latência por operação (vbuf e mouse) e gerar `docs/metricas.csv`;
- [ ] capturar `strace` do cliente em `docs/traces/strace_client.txt`;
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
