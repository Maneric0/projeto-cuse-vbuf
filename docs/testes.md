# Plano e matriz de testes

Como validar os drivers e o que cada teste cobre. Os comandos rodam como root na pasta do
projeto (ver o passo a passo no `README.md`).

## 1. Camadas de teste

| Camada | O que usa | Precisa de daemon? | Onde |
|---|---|---|---|
| Unitário | `src/device.c` / `src/mouse.c` compilados direto | não | `tests/device_unit.c`, `tests/mouse_unit.c` |
| Integração | dispositivos reais + clientes C + shell | sim | `tests/test_*.sh` |
| Concorrência | 50 processos + testes unitários multithread | sim / não | `test_stress.sh`, `*_unit.c` |
| Ciclo de vida | sobe e derruba os daemons | não (ele mesmo sobe) | `scripts/test_encerramento.sh` |
| Robustez | valgrind, Helgrind, cppcheck | não para os unitários | `make helgrind`, `make valgrind`, `make check` |

## 2. Como rodar

```bash
make test-unit && make test-unit-mouse   # lógica, sem daemon
make start                               # sobe vbuf e vmouse
make test                                # unitário do vbuf + todas as suítes de integração
make stop
make test-encerramento                   # com os daemons parados
```

Suíte individual (com os daemons rodando):

```bash
bash tests/test_basic.sh
bash tests/test_ioctl.sh
bash tests/test_errors.sh
bash tests/test_estados.sh
bash tests/test_stress.sh
```

Cada script retorna 0 se todos os casos passaram e imprime `[OK]`/`[FALHA]` por caso.

## 3. Matriz de casos

### 3.1 Básico (`test_basic.sh`)

| ID | Caso | Resultado esperado |
|---|---|---|
| B1 | `/dev/vbuf` existe e é dispositivo de caractere | `[ -c /dev/vbuf ]` |
| B2 | `echo HELLO > /dev/vbuf` | sem erro |
| B3 | `cat /dev/vbuf` | `HELLO` e EOF (não entra em loop) |
| B4 | Segundo write | append: `HELLO` + `WORLD` |
| B5 | `VBUF_GET_SIZE` após 2 writes | 12 |
| B6 | `VBUF_RESET` | tamanho 0 |
| B7 | `cat` após reset | saída vazia |

### 3.2 ioctl (`test_ioctl.sh`)

| ID | Caso | Resultado esperado |
|---|---|---|
| I1 | `GET_MODE` inicial | `ONLINE` |
| I2 | `GET_SIZE` inicial | `0` |
| I3 | `GET_SIZE` após `write abc` | `3` |
| I4 | `GET_STATS` | responde e mostra os contadores |
| I5 | `write` incrementa `write_count` | delta 1 |
| I6 | `SET_MODE 2` + `GET_MODE` | `SUSPENSO` |
| I7 | `SET_MODE 1` + `GET_MODE` | `ONLINE` |
| I8 | `SET_MODE 0` + `GET_MODE` | `OFFLINE` |
| I9 | `GET_SIZE` em OFFLINE | funciona (ioctl independe do modo) |
| I10 | `SET_MODE 3` | `EINVAL` |
| I11 | `RESET` + `GET_SIZE` | `0` e buffer vazio |
| I12 | `clearline 2` com `um`, `dois`, `tres` | sobram `um` e `tres` |
| I13 | `clearline 5` | `EINVAL` |
| I14 | `clearline 1` em SUSPENSO | `EAGAIN` |
| I15 | unitário: `device_clear_line` | linha do meio, última linha sem quebra, linha 0, inexistente, buffer vazio, SUSPENSO e OFFLINE |

### 3.3 Erros (`test_errors.sh`)

| ID | Caso | Resultado esperado |
|---|---|---|
| E1 | ioctl desconhecido | `ENOTTY` (`inappropriate ioctl`) |
| E2 | `SET_MODE 9` / `SET_MODE -1` | `EINVAL` |
| E3 | write com buffer cheio (4096 bytes) | `ENOSPC` |
| E4 | write de 4097 bytes | `ENOSPC` |
| E5 | read em SUSPENSO | `EAGAIN` (`temporarily unavailable`) |
| E6 | write em SUSPENSO | `EAGAIN` |
| E7 | read em OFFLINE | `ENODEV` (`no such device`) |
| E8 | transição OFFLINE → SUSPENSO | `EPERM` (`not permitted`) |

### 3.4 Estados (`test_estados.sh`)

| ID | Caso | Resultado esperado |
|---|---|---|
| S1 | modo inicial após `limpar` | `ONLINE` |
| S2 | ONLINE → SUSPENSO → OFFLINE | transições aceitas |
| S3 | write em SUSPENSO | `EAGAIN` |
| S4 | read em OFFLINE | `ENODEV` |
| S5 | OFFLINE → SUSPENSO | `EPERM` |
| S6 | modo inexistente (7) | `EINVAL` |
| S7 | OFFLINE → ONLINE | aceita |
| S8 | write > 4096 | `ENOSPC` |
| S9 | ioctl desconhecido | `ENOTTY` |

### 3.5 Concorrência (`test_stress.sh`)

| ID | Caso | Resultado esperado |
|---|---|---|
| C1 | 50 escritores simultâneos (`client_NN\n`) | 50 linhas no buffer |
| C2 | integridade | 50 valores distintos, nenhum intercalado |
| C3 | tamanho | 500 bytes (50 × 10) |

### 3.6 Unitário (`tests/device_unit.c`)

- estado inicial (`ONLINE`, buffer vazio);
- write/read com cursor, EOF e cursores independentes;
- transições válidas e inválidas da máquina de estados;
- `-ENODEV`, `-EAGAIN`, `-EPERM`, `-EINVAL`, `-ENOSPC`;
- reset;
- contadores (`write_count`, `bytes_written`, `tamanho`, `modo`);
- 8 threads × 10 blocos de 8 bytes: tamanho 640, `write_count` +80, nenhum bloco
  intercalado, 10 blocos por thread.

### 3.7 Mouse simulado (`test_mouse.sh` + `mouse_unit.c`)

| ID | Caso | Resultado esperado |
|---|---|---|
| M1 | `GET_STATE` após reset | `x=400`, `y=300`, botões 0, modo `PAUSADO` |
| M2 | `inject 10 5` | estado `x=410`, `y=305`, 3 eventos na fila |
| M3 | `dump 3` | `REL_X 10`, `REL_Y 5`, `SYN_REPORT` |
| M4 | contadores após leitura | fila 0, `lidos` +3 |
| M5 | `inject 0 0 1` | botão pressionado, `EV_KEY BTN_LEFT 1` |
| M6 | `inject 0 0 0` | botão solto |
| M7 | `resume` + espera | gerador produz eventos e o ponteiro se move |
| M8 | `pause` + espera | contador de gerados não aumenta |
| M9 | `reset` | volta a `x=400`, `y=300`, fila 0 |
| M10 | ioctl desconhecido | `ENOTTY` |
| M11 | `SET_MODE 5` | `EINVAL` |
| M12 | `inject 2147483647 -2147483648` | ponteiro limitado à borda: `x=799`, `y=0` |
| M13 | unitário: fila cheia (256) | 344 eventos descartados em 600 gerados |
| M14 | unitário: consistência | `gerados = lidos + fila + descartados` |
| M15 | unitário: thread geradora | start/pause/resume/stop sem gerar após parar |
| M16 | unitário: `INT_MAX`/`INT_MIN` | sem overflow; eventos com o deslocamento real (399, -300) |
| M17 | `real 2` | `EINVAL` |
| M18 | `real 1`, `inject 5 0`, `real 0` (com `/dev/uinput`) | `vmouse (CUSE)` aparece em `/proc/bus/input/devices` como mouse absoluto (`ABS=3`) e some ao desligar; o `read` continua recebendo os eventos |
| M19 | unitário: espelho | recebe a posição absoluta ao ligar, em cada inject (com o botão) e no reset; o gerador move sem clicar; nada é enviado depois de desligar |
| M20 | manual na VM: `real 1` com o gerador ativo, depois Ctrl+C | o ponteiro da tela segue o desenho do painel; o Ctrl+C desliga o ponteiro real (`real=0`) |

### 3.8 Ciclo de vida (`scripts/test_encerramento.sh`, daemons parados)

| ID | Caso | Resultado esperado |
|---|---|---|
| T1 | `./vbuf -t abc`, `./vmouse -t` | recusados (`tempo invalido`, `requer um valor`) |
| T2 | `./client shutdown` com o vbuf rodando | `/dev/vbuf` removido |
| T3 | `./vbuf -f -t 2` | `GET_INFO` informa limite 2; encerra sozinho |
| T4 | `./vmouse -t 60` (sem `-f`) | comando retorna, `/dev/vmouse` criado e o gerador continua produzindo eventos |
| T5 | `./mouse_client shutdown` | `/dev/vmouse` removido |

## 4. Robustez e ferramentas

```bash
make helgrind      # Helgrind nos dois testes unitários (condições de corrida)
make valgrind      # daemon vbuf sob valgrind em primeiro plano (Ctrl+C para sair)
make valgrind-mouse
make check         # cppcheck em src/ e tests/ + verificação de sintaxe do painel
```

Evidências para o relatório:

```bash
strace -e trace=openat,read,write,ioctl,close ./client stats
lsmod | grep cuse
ls -l /dev/vbuf /dev/vmouse
```

## 5. Validação

**18–19/11/2026, WSL2** (Ubuntu 26.04, libfuse 3.18.2): build com `-Werror` sem warnings,
37 verificações unitárias do vbuf e 48 do mouse, 53 casos de integração do vbuf e 24 do
mouse, Helgrind e Valgrind sem erros. Detalhes em `docs/validacao_wsl.md`.

**27/11/2026, VM oficial** (Ubuntu 22.04, kernel 5.15.0-25-generic, libfuse 3.10.5),
já com as alterações de 26/11/2026 (thread do mouse no `init`, limite de `inject`, `-t`,
`SHUTDOWN`/`GET_INFO`, `make start/stop`): build sem warnings; `make test` como usuário
comum com 37 verificações unitárias e 79 casos de integração (53 do vbuf, 26 do mouse,
incluindo M12); `make test-encerramento` com 14 casos (T1–T5); `make helgrind` sem erros
(37 + 51 verificações, incluindo M16); `make check` com uma sugestão de estilo. Latência
(`make bench`) e carga com 50 clientes também foram medidas. Detalhes em
`docs/validacao_vm.md` e `docs/stress_report.md`.

**27/11/2026, VM, `make valgrind`:** a primeira execução, encerrada com `./client shutdown`,
mostrou 8 bytes perdidos: o cursor de leitura do próprio cliente que pediu o `SHUTDOWN`,
cujo `release` nunca chega porque o daemon encerra antes. Corrigido em `src/operations.c`
(as sessões abertas ficam numa lista e o `destroy` libera as que sobraram); a repetição
terminou com `ERROR SUMMARY: 0 errors`.

- [x] build sem warnings, unitários, integração, Helgrind e Valgrind (WSL2)
- [x] repetir na VM oficial (Ubuntu 22.04), incluindo `make test-encerramento`
- [x] `strace`, `ls -l /dev/vbuf` e `lsmod | grep cuse` para o relatório
- [x] `make valgrind` na VM
- [ ] painel novo, limpar linha e ponteiro real (M18, M20) na VM

## 6. Limitações conhecidas dos testes

- As suítes de integração exigem os daemons rodando (`make start`).
- Estatísticas são **acumuladas**; `VBUF_RESET` limpa o buffer, não os contadores. Por
  isso os testes comparam diferenças, não valores absolutos.
- Outro leitor do `/dev/vmouse` (por exemplo, o painel com "ler eventos" ligado) consome a
  fila e faz o teste do mouse falhar.
- M18 só roda com `/dev/uinput` e quando quem executa é o dono do daemon ou root; caso
  contrário aparece como `[PULADO]`.
- `dd` pode reportar erro parcial; os testes verificam a mensagem `No space left on
  device` e o estado final do buffer.
