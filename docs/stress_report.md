# Carga com 50 clientes simultâneos (Tarefa 4.3) — 27/11/2026

VM oficial: Ubuntu 22.04, kernel 5.15.0-25-generic, 2 vCPUs (Intel Core i5-13600KF),
3,8 GiB de RAM, libfuse 3.10.5. Daemon `vbuf` iniciado com `make start TEMPO=0`
(pid 4520, 11 threads).

## Método

Script: `scripts/carga.sh` (daemons ativos; `bash scripts/carga.sh [segundos]`, padrão
10 s). Imprime as amostras e os totais na saída padrão.

- **CPU:** campos `utime` e `stime` de `/proc/<pid>/stat`, em ticks de 10 ms
  (`getconf CLK_TCK` = 100). O `/proc/<pid>/status` não traz tempo de CPU.
- **Memória:** `VmRSS` e `VmHWM` (pico de RSS) de `/proc/<pid>/status`.
- Os contadores `voluntary_ctxt_switches` de `/proc/<pid>/status` são só da thread
  principal (que fica parada no loop do libfuse), por isso não foram usados.

Dois cenários, em sequência:

**A. Rodada do `test_stress.sh`:** 50 processos `printf 'client_NN\n' > /dev/vbuf &`
e `wait`. Amostras antes, logo após disparar os 50 processos e depois do `wait`.

**B. Carga sustentada:** 50 clientes simultâneos, cada um em loop por 10 s:

```bash
printf 'client_%s\n' "$i" > /dev/vbuf || ./client reset   # write (reset se ENOSPC)
./client stats > /dev/null                                # ioctl GET_STATS
cat /dev/vbuf > /dev/null                                 # read até EOF
```

Amostras a cada ~1 s durante a carga e 5 s depois. Os intervalos reais ficaram entre
1,0 e 1,6 s, porque o próprio amostrador disputava as 2 vCPUs com os 50 clientes.

## Resultados

### A. Rodada do `test_stress.sh`

| Momento | utime | stime | VmRSS | VmHWM |
|---|---|---|---|---|
| antes | 13 | 142 | 1372 kB | 1372 kB |
| após disparar os 50 | 13 | 142 | 1372 kB | 1372 kB |
| depois do `wait` | 13 | 142 | 1372 kB | 1372 kB |

A rodada durou 35 ms e terminou com 50 linhas distintas e 500 bytes no buffer. O consumo
de CPU ficou abaixo da resolução de 1 tick (10 ms), então não foi possível medi-lo
neste cenário.

### B. Carga sustentada (10 s)

| Tempo desde "antes" | utime | stime | CPU acumulada | VmRSS | VmHWM |
|---|---|---|---|---|---|
| 0,000 s (antes) | 13 | 142 | 0,00 s | 1372 kB | 1372 kB |
| 1,131 s | 13 | 151 | 0,09 s | 1372 kB | 1372 kB |
| 2,648 s | 15 | 163 | 0,23 s | 1372 kB | 1372 kB |
| 4,189 s | 16 | 176 | 0,37 s | 1372 kB | 1372 kB |
| 5,747 s | 16 | 190 | 0,51 s | 1372 kB | 1372 kB |
| 7,343 s | 19 | 201 | 0,65 s | 1372 kB | 1372 kB |
| 8,851 s | 22 | 212 | 0,79 s | 1372 kB | 1372 kB |
| 10,332 s | 23 | 216 | 0,84 s | 1372 kB | 1372 kB |
| 13,412 s (fim dos clientes) | 23 | 216 | 0,84 s | 1372 kB | 1372 kB |
| 18,432 s (5 s depois) | 23 | 216 | 0,84 s | 1372 kB | 1372 kB |

- Trabalho executado: 2826 iterações no total (soma dos 50 clientes), com 90 resets por
  buffer cheio (os 90 `ENOSPC` aparecem em `error_count`).
- CPU do daemon: 84 ticks = 0,84 s (10 de usuário, 74 de sistema), em 10,332 s de
  parede até a amostra em que o contador parou de subir: 8,1% de uma CPU.
- Memória: RSS e pico de RSS constantes em 1372 kB antes, durante e depois. O buffer é
  estático (4 KB) e a única alocação por sessão é o cursor (`calloc` de 8 bytes),
  liberado no `release`.
- Depois da carga, o consumo de CPU voltou a zero (nenhum tick em 8 s).

## Interpretação

- 88% da CPU do daemon é tempo de sistema: o trabalho dele é quase todo ler e escrever
  em `/dev/cuse`. O processamento em espaço de usuário (memcpy e contadores sob o mutex)
  é pequeno.
- O gargalo da carga sustentada foi a criação de processos pelos clientes (`printf` em
  subshell, `./client`, `cat`), não o daemon. Por isso o daemon ocupou só 8,1% de uma
  CPU. A latência do daemon por operação isolada está em `docs/validacao_vm.md`.
- Não houve crescimento de memória nem erros além dos `ENOSPC` esperados.

## Repetição com o daemon recém-iniciado

O mesmo `scripts/carga.sh` foi executado logo depois de um `make start`, sem o
`make bench` antes. Cenário A: 23 ms, 50 linhas distintas, 500 bytes, CPU abaixo de
1 tick. Cenário B: 2859 iterações, 92 resets, 69 ticks de CPU (3 de usuário, 66 de
sistema), RSS e VmHWM constantes em 1204 kB, 4 threads. Os números da tabela acima
vieram de um daemon que já tinha atendido o `make bench`: ele estava com 11 threads e
RSS de 1372 kB. O libfuse cria threads de atendimento conforme a demanda e mantém
algumas ociosas.
