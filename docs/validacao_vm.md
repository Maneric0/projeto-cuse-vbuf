# Validação na VM oficial (Ubuntu 22.04) — 27/11/2026

Execução completa na VM do projeto, incluindo as alterações de 26/11/2026 (encerramento
controlado, painel e correções do mouse) que não tinham sido executadas no WSL2
(`docs/validacao_wsl.md`).

## Ambiente

| Item | Valor |
|---|---|
| Sistema | Ubuntu 22.04 LTS (Jammy Jellyfish) |
| Kernel | 5.15.0-25-generic |
| CPU | 13th Gen Intel(R) Core(TM) i5-13600KF, 2 vCPUs |
| Memória | 3,8 GiB total, 975 MiB de swap |
| Compilador | gcc 11.2.0 (Ubuntu 11.2.0-19ubuntu1) |
| libfuse3 | 3.10.5 |
| Valgrind / cppcheck | 3.18.1 / 2.7 |

## Resultados

| Etapa | Comando | Resultado |
|---|---|---|
| Build | `make clean && make` | exit 0, nenhum warning (`-Wall -Wextra -Wpedantic -Wshadow`) |
| Subir os daemons | `sudo make start TEMPO=0` | `/dev/vbuf` e `/dev/vmouse` criados, modo `0666` |
| Unitário + integração | `make test` (como usuário comum) | 37 verificações unitárias + 79 casos de integração (53 vbuf, 26 mouse), 0 falhas, `TODAS AS SUITES PASSARAM` |
| Parar os daemons | `sudo make stop` | `/dev/vbuf` e `/dev/vmouse` removidos |
| Ciclo de vida | `sudo make test-encerramento` | 14 casos, 0 falhas (T1–T5) |
| Corridas | `make helgrind` | exit 0; 0 erros nos dois unitários (37 + 51 verificações) |
| Análise estática | `make check` | exit 0; 1 sugestão de estilo (`variableScope` em `tests/mouse_client.c:286`); `py_compile` do painel sem erro |
| Trace | `strace ... ./client stats` | `docs/traces/strace_client.txt` |
| Latência | `make bench` | 20 casos × 10000 amostras em `docs/metricas.csv` |
| Carga | `bash scripts/carga.sh` (50 clientes simultâneos) | `docs/stress_report.md` |

Não executados nesta rodada: `make valgrind` (interativo) e o painel gráfico (a sessão
foi feita sem área de trabalho). O `make valgrind` foi executado depois, à mão (seção
"Valgrind").

## Evidências

```
$ uname -r
5.15.0-25-generic

$ lsmod | grep cuse
cuse                   16384  0

$ ls -l /dev/cuse /dev/vbuf /dev/vmouse
crw------- 1 root root  10, 203 Nov 27 09:19 /dev/cuse
crw-rw-rw- 1 root root 234,   0 Nov 27 09:26 /dev/vbuf
crw-rw-rw- 1 root root 235,   0 Nov 27 09:26 /dev/vmouse
```

```
$ make test
...
== driver de mouse simulado ==
...
  [OK]    inject extremo limita x
  [OK]    inject extremo limita y
...
== concorrencia (50 escritores simultaneos) ==
  [OK]    50 linhas no buffer
  [OK]    nenhuma linha perdida/misturada
  [OK]    tamanho = 50 x 10 bytes

TODAS AS SUITES PASSARAM

$ sudo make stop
bash scripts/cleanup.sh
/dev/vbuf removido
/dev/vmouse removido
```

```
$ sudo make test-encerramento
== opcao -t invalida ==
  [OK]    vbuf -t abc recusado -> tempo invalido
  [OK]    vmouse -t sem valor recusado -> requer um valor
== vbuf: encerramento pelo ioctl SHUTDOWN ==
  [OK]    /dev/vbuf criado
  [OK]    VBUF_GET_INFO sem tempo maximo
  [OK]    VBUF_SHUTDOWN
  [OK]    /dev/vbuf removido
== vbuf: tempo maximo (-t 2) ==
  [OK]    /dev/vbuf criado
  [OK]    VBUF_GET_INFO informa o limite
  [OK]    encerrou sozinho apos 2 s
== vmouse sem -f (daemon em segundo plano) e SHUTDOWN ==
  [OK]    comando retornou (fork do daemon)
  [OK]    /dev/vmouse criado
  [OK]    gerador ativo apos o fork
  [OK]    VMOUSE_SHUTDOWN
  [OK]    /dev/vmouse removido
```

```
$ make helgrind
valgrind --tool=helgrind --error-exitcode=1 ./tests/device_unit
TODOS OS TESTES PASSARAM (0 falha(s))
==4484== ERROR SUMMARY: 0 errors from 0 contexts (suppressed: 238 from 7)
valgrind --tool=helgrind --error-exitcode=1 ./tests/mouse_unit
TODOS OS TESTES PASSARAM (0 falha(s))
==4493== ERROR SUMMARY: 0 errors from 0 contexts (suppressed: 87 from 46)

$ make check
...
tests/mouse_client.c:286:9: style: The scope of the variable 'segundos' can be reduced. [variableScope]
...
python3 -m py_compile ui/painel.py
```

```
$ strace -e trace=openat,read,write,ioctl,close -o docs/traces/strace_client.txt ./client stats
$ tail -5 docs/traces/strace_client.txt
openat(AT_FDCWD, "/dev/vbuf", O_RDWR)   = 3
ioctl(3, _IOC(_IOC_READ, 0x56, 0x2, 0x48), 0x7ffc58d78460) = 0
close(3)                                = 0
write(1, "modo:          ONLINE\ntamanho:  "..., 155) = 155
+++ exited with 0 +++
```

O `ioctl` aparece decodificado como `_IOC(_IOC_READ, 0x56, 0x2, 0x48)`: magic `'V'`
(0x56), comando 2 e 72 bytes (`sizeof(struct vbuf_stats)`), ou seja, `VBUF_GET_STATS`.

## Valgrind

`make valgrind` num terminal; no outro, `echo oi > /dev/vbuf`, `cat /dev/vbuf`,
`./client stats` e `./client shutdown`. Primeira execução:

```
==2819== HEAP SUMMARY:
==2819==     in use at exit: 8 bytes in 1 blocks
==2819==   total heap usage: 45 allocs, 44 frees, 2,119,145 bytes allocated
==2819==
==2819== 8 bytes in 1 blocks are definitely lost in loss record 1 of 1
==2819==    at 0x484DA83: calloc (in /usr/libexec/valgrind/vgpreload_memcheck-amd64-linux.so)
==2819==    by 0x109E12: vbuf_open (operations.c:42)
...
==2819== ERROR SUMMARY: 1 errors from 1 contexts (suppressed: 0 from 0)
```

O bloco perdido é o cursor de leitura alocado no `open` do próprio `./client shutdown`:
o daemon responde ao ioctl e encerra, e o `release` desse descritor nunca chega. Na
validação do WSL2 isso não aparecia porque o daemon era encerrado com Ctrl+C, sem cliente
aberto. A correção (`src/operations.c`) mantém as sessões abertas numa lista e o callback
`destroy` libera as que sobraram. Repetindo o mesmo roteiro: `ERROR SUMMARY: 0 errors`.

## Latência por operação (Tarefa 4.1)

`tests/bench.c` (`make bench`, daemons ativos, painel fechado). Cada syscall é cercada
por `clock_gettime(CLOCK_MONOTONIC)` no próprio processo de teste; 10000 amostras por
caso, depois de 100 repetições de aquecimento descartadas. Detalhes de cada caso:

- `vbuf_write`: um descritor aberto; `VBUF_RESET` (fora da medição) sempre que o
  próximo write não caberia nos 4096 bytes.
- `vbuf_read`: buffer cheio com 4096 bytes; quando o cursor chega ao fim, o descritor é
  fechado e reaberto (fora da medição) para voltar ao início.
- `vmouse_read`: gerador pausado; antes de cada read, um `VMOUSE_INJECT` (fora da
  medição) coloca 3 eventos na fila, e o read devolve os 3 (72 bytes). O modo anterior
  é restaurado no fim.
- `null_write` / `zero_read`: as mesmas syscalls em `/dev/null` e `/dev/zero`, que são
  atendidas no kernel.

Resumo impresso pelo `make bench` (latência em ns):

| Operação | Bytes | Média | Mediana | p99 |
|---|---|---|---|---|
| vbuf_write | 1 | 3604.2 | 2668.0 | 12235 |
| vbuf_write | 64 | 3286.1 | 2669.0 | 10872 |
| vbuf_write | 512 | 3532.5 | 2666.0 | 13980 |
| vbuf_write | 4096 | 8884.8 | 3328.0 | 175411 |
| vbuf_read | 1 | 27897.4 | 2840.5 | 383925 |
| vbuf_read | 64 | 23794.4 | 3012.0 | 334940 |
| vbuf_read | 512 | 38024.2 | 3288.0 | 405004 |
| vbuf_read | 4096 | 17605.7 | 3198.5 | 296037 |
| vbuf_ioctl_get_stats | 72 | 3777.7 | 3104.0 | 11809 |
| vbuf_ioctl_get_mode | 4 | 10994.6 | 3131.0 | 248824 |
| vbuf_ioctl_get_size | 8 | 9548.1 | 3077.0 | 235201 |
| vmouse_read | 72 | 6925.5 | 3176.0 | 148179 |
| null_write | 1 | 102.3 | 95.0 | 135 |
| null_write | 64 | 106.6 | 94.0 | 124 |
| null_write | 512 | 125.3 | 96.0 | 144 |
| null_write | 4096 | 98.9 | 95.0 | 129 |
| zero_read | 1 | 133.1 | 113.0 | 199 |
| zero_read | 64 | 133.8 | 114.0 | 181 |
| zero_read | 512 | 173.0 | 135.0 | 219 |
| zero_read | 4096 | 290.8 | 220.0 | 375 |

Comparação das medianas (calculada a partir de `docs/metricas.csv`):

| Bytes | vbuf_write / null_write | vbuf_read / zero_read |
|---|---|---|
| 1 | 2668 / 95 = 28,1× | 2840,5 / 113 = 25,1× |
| 64 | 2669 / 94 = 28,4× | 3012 / 114 = 26,4× |
| 512 | 2666 / 96 = 27,8× | 3288 / 135 = 24,4× |
| 4096 | 3328 / 95 = 35,0× | 3198,5 / 220 = 14,5× |

### Interpretação

- **Custo fixo do CUSE:** a mediana de qualquer operação no vbuf ficou entre 2,7 e
  3,3 µs, contra 0,1–0,2 µs em `/dev/null` e `/dev/zero`: cerca de 2,6–3,2 µs a mais
  por syscall, de 14 a 35 vezes mais lento. Em `/dev/null` e `/dev/zero`, a syscall
  entra no kernel, executa uma função curta do driver e volta. No `/dev/vbuf`, o
  `cuse.ko` empacota a requisição, coloca na fila do canal `/dev/cuse` e bloqueia a
  aplicação. Uma thread do daemon é acordada, sai do `read` em `/dev/cuse`, processa em
  espaço de usuário e faz um `write` em `/dev/cuse` com a resposta. Só então o kernel
  acorda a aplicação. São pelo menos duas trocas de contexto entre processos (aplicação
  → daemon → aplicação) e três passagens pela fronteira usuário/kernel além da syscall
  original.
- **O tamanho pesa pouco:** de 1 para 4096 bytes, a mediana do write sobe 660 ns
  (2668 → 3328) e a do read 358 ns (2840,5 → 3198,5). O custo dominante é o ida e volta
  até o daemon, não a cópia dos dados. Em `/dev/zero` a cópia aparece mais
  (113 → 220 ns), porque ali ela é quase todo o custo.
- **ioctl e mouse** custam o mesmo que um read/write pequeno (medianas de 3077 a
  3176 ns): passam pelo mesmo caminho.
- **Caudas:** as médias e os p99 do vbuf (até 405 µs) são dominados por poucas amostras
  muito lentas. Em `vbuf_write` de 1 byte, 24 das 10000 amostras passaram de 50 µs; em
  `vbuf_read` de 4096 bytes, 586. Esses atrasos aparecem quando o escalonador da VM
  (2 vCPUs) demora a colocar a thread do daemon ou a aplicação para rodar, o que não
  ocorre em `/dev/null` (sem troca de processo). Uma segunda execução do `make bench`
  (não versionada) deu medianas parecidas, de 2725 a 4146,5 ns no vbuf, mas médias e
  p99 bem diferentes: por exemplo, `vbuf_write` de 1 byte teve média 38388,1 ns e p99
  375605 ns, e `vbuf_read` de 1 byte teve média 6451,5 ns e p99 69037 ns. Por isso a
  mediana é a medida mais confiável para comparar as operações nesta VM.

## Observações

- `make test` rodou como usuário comum (`ubuntu`): o `start_daemons.sh` aplica
  `chmod 666` nos dois dispositivos.
- Em relação ao WSL2, o mouse ganhou verificações: 26 casos de integração (eram 24) e
  51 verificações unitárias (eram 48), correspondentes a M12 e M16.
- Os logs brutos não foram versionados; os trechos relevantes estão reproduzidos acima.

## Travamento da VM (29/11/2026)

Sintoma: durante os testes, a área de trabalho ficou travada; o terminal só respondia
quando o mouse se mexia. Diagnóstico feito por SSH, a partir dos logs da sessão anterior
(`journalctl -b -1`, `~/.local/share/xorg/Xorg.0.log.old`):

- o `apt-daily-upgrade` (atualização automática do Ubuntu) rodou durante a sessão e consumiu
  7 min 51 s de CPU, com 747 pacotes desatualizados na imagem;
- o kernel registrou `watchdog: BUG: soft lockup - CPU#1 stuck for 29s! [unattended-upgr]`,
  com a pilha em E/S de disco;
- o Xorg registrou `SYN_DROPPED` no mouse de integração do VirtualBox (eventos perdidos por
  falta de CPU);
- o travamento terminou quando o apt desistiu (`apt-daily-upgrade.service: Consumed 7min
  51.888s CPU time`).

Com a VM ociosa, a mesma sequência (build, unitários, todas as suítes, ponteiro real,
valgrind do vmouse) rodou sem travar. Correção: desligar as atualizações automáticas
(`docs/setup.md`, seção 2). Depois disso, a VM não travou mais.

Na mesma rodada apareceu o "ponteiro fantasma": com a integração do mouse do VirtualBox
ligada, os cliques do ponteiro real aconteciam, mas o cursor visível ficava parado, porque
quem o desenha é o VirtualBox, na posição do mouse do Windows (`docs/setup.md`, seção 3). O
ponteiro real foi refeito depois disso como mouse absoluto (`docs/mouse.md`, seção 5).
