# Sprint 4 — Métricas, documentação e apresentação

**Objetivo original:** consolidar a aplicação, coletar métricas de latência, exportar
diagramas, escrever o relatório e preparar a apresentação.

**Status:** parcial. A extensão do mouse simulado foi entregue e validada; métricas,
traces, diagramas, relatório e slides continuam pendentes.

## Entregue nesta etapa

| Item | Onde |
|---|---|
| Driver de mouse simulado (`/dev/vmouse`) com eventos evdev | `src/mouse.[ch]`, `src/mouse_ops.[ch]`, `src/mouse_main.c` |
| Cliente com visualização do ponteiro no terminal | `tests/mouse_client.c` |
| ioctls de estado, modo, reset e injeção | `src/mouse_ioctl.h` |
| Teste unitário (fila, overflow, thread geradora) | `tests/mouse_unit.c` |
| Teste de integração | `tests/test_mouse.sh` |
| Documentação conceitual | `docs/mouse.md` |
| Validação (build `-Werror`, integração, Helgrind) | `docs/validacao_wsl.md` |

## Pendente (o terço final)

- [ ] repetir todas as evidências na VM oficial (Ubuntu 22.04 / libfuse 3.10.5);
- [ ] medir latência por operação (vbuf e mouse) e gerar `docs/metricas.csv`;
- [ ] capturar `strace` do cliente em `docs/traces/strace_client.txt`;
- [ ] exportar diagramas em PNG (camadas, write, ioctl, estados, mouse);
- [ ] escrever o relatório técnico (10–15 páginas);
- [ ] montar os slides (15–20);
- [ ] ensaiar a demonstração com os dois drivers.

## Observações para o relatório

- O mouse simulado permite comparar dois estilos de driver: buffer com semântica de
  arquivo (`vbuf`) e fluxo de eventos (`vmouse`), ambos sobre CUSE.
- O CUSE não cria `/dev/input/eventN`; isso é papel do subsistema de entrada do kernel.
  A simulação preserva o formato `struct input_event` e a semântica de leitura.
- A fila circular com descarte do evento mais antigo é uma decisão típica de drivers de
  entrada: latência baixa importa mais que histórico completo.
