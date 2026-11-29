# Roteiro da demonstração (≈ 8 min)

## Preparação

VM ligada, sessão gráfica aberta e **dois terminais** na área de trabalho, os dois na pasta
do projeto (`cd ~/projeto-cuse-vbuf`). Os comandos rodam como usuário comum: as regras udev
do `scripts/setup_env.sh` deixam `/dev/vbuf` e `/dev/vmouse` com modo `0666`, e só subir e
parar os daemons pede `sudo`.

Confira também (`docs/setup.md`):

- atualizações automáticas desligadas e nenhuma em andamento
  (`pgrep -a unattended-upgr` sem saída), senão a VM trava no meio da apresentação;
- integração do mouse do VirtualBox desligada (menu Entrada → Integração do Mouse), para
  o ponteiro real aparecer andando. O Ctrl direito solta o mouse de volta para o Windows;
- Docker Desktop fechado no Windows.

- **Terminal 1 (driver):** sobe os daemons e fica mostrando o log deles.
- **Terminal 2 (usuário):** tudo o que um programa comum faria com os dispositivos.

Antes de começar:

```bash
# Terminal 1
sudo make stop                  # garante que nenhum daemon ficou de outro teste
make                            # "Nothing to be done" = já compilado
ls -l /dev/cuse                 # crw... 10, 203: canal do CUSE presente
```

## 1. Subir os drivers (1 min)

```bash
# Terminal 1
sudo make start TEMPO=0         # /dev/vbuf pronto, /dev/vmouse pronto
tail -f /tmp/vbuf.log /tmp/vmouse.log
```

```bash
# Terminal 2
ls -l /dev/vbuf /dev/vmouse     # 'c' = dispositivo de caractere, crw-rw-rw-
./client info                   # pid, tempo ativo, sem tempo máximo
```

Comentar: nenhum módulo de kernel foi escrito; o `cuse.ko` encaminha as syscalls ao processo.
O Terminal 1 mostra o daemon registrando o dispositivo como um processo comum.

## 2. vbuf: dispositivo que se comporta como arquivo (2 min)

```bash
# Terminal 2
echo "HELLO" > /dev/vbuf
echo "SO 2026" > /dev/vbuf      # não apaga o anterior: escrita só por append
cat /dev/vbuf                   # HELLO / SO 2026 e termina (EOF): cursor próprio por open
./client stats                  # ioctl VBUF_GET_STATS: opens, reads, writes, bytes
```

Máquina de estados (cada troca aparece no log do Terminal 1):

```bash
# Terminal 2
./client mode 2                 # SUSPENSO
echo x > /dev/vbuf              # Resource temporarily unavailable (EAGAIN)
./client mode 0                 # OFFLINE
cat /dev/vbuf                   # No such device (ENODEV)
./client mode 2                 # Operation not permitted: OFFLINE -> SUSPENSO é proibido
./client mode 1                 # volta a ONLINE
```

Syscalls reais chegando ao driver:

```bash
# Terminal 2
strace -e trace=openat,read,write,ioctl,close ./client stats
```

Comentar: aparecem o `openat` do `/dev/vbuf` e o `ioctl` com o código `0x80485602`
(`_IOR('V', 2, struct vbuf_stats)`).

## 3. vmouse: fluxo de eventos (2 min)

```bash
# Terminal 2
./mouse_client view 8           # ponteiro se move e clica sozinho por 8 s
./mouse_client pause
./mouse_client inject 30 -20 1  # o "hardware" manda movimento + clique
./mouse_client dump 4           # EV_REL REL_X, EV_REL REL_Y, EV_KEY BTN_LEFT, EV_SYN
./mouse_client resume
```

Comentar: o CUSE não cria `/dev/input/eventN` (isso é do subsistema de entrada do kernel);
o `/dev/vmouse` entrega o formato evdev (`struct input_event`, 24 bytes) a quem o lê.

Ponteiro real (o mouse da tela anda):

```bash
# Terminal 2
./mouse_client real 1           # mouse "vmouse (CUSE)" criado no kernel
./mouse_client resume           # o ponteiro da tela vai de um lado para o outro
# Ctrl+C (esquerdo) no teclado: o ponteiro real desliga e o mouse volta
./mouse_client state            # real=0
```

Comentar: o driver continua sendo o `/dev/vmouse`; o daemon cria um mouse absoluto no
`/dev/uinput`, a porta que o kernel oferece para criar dispositivos de entrada a partir do
espaço de usuário, e repassa a ele a posição do vmouse. Sem módulo de kernel. O Ctrl+C
vem de uma thread do daemon que lê o teclado sem tirá-lo dos outros programas.

## 4. Painel gráfico (2 min)

```bash
# Terminal 2
make painel                     # o terminal fica preso até fechar a janela
```

Na janela, nesta ordem:

1. **vbuf, write:** digitar um texto e clicar em **write**. O texto aparece em
   "Conteúdo do buffer", e a mensagem verde confirma os bytes gravados. Escrever mais duas
   linhas, clicar na do meio e em **limpar linha**: só ela some. **read (cat)** mostra o
   conteúdo também no Terminal 2.
2. **Estados:** clicar em SUSPENSO e tentar **write** de novo: a mensagem vermelha mostra o
   `EAGAIN`. Clicar em OFFLINE e depois em SUSPENSO: a transição proibida dá `EPERM`. Voltar
   para ONLINE. As trocas também aparecem no log do Terminal 1.
3. **vmouse, tela:** o ponteiro anda sozinho. Clicar num ponto da tela leva o ponteiro até
   lá; os eventos lidos aparecem na lista.
4. **Fila cheia:** desmarcar **ler eventos**. A fila sobe até 256 e "descartados" cresce (o
   driver descarta o evento mais antigo). Marcar de novo esvazia a fila.
5. **Ponteiro real:** com o gerador ativo, marcar **Mover o ponteiro real**: o ponteiro do
   sistema passa a seguir o desenho do painel, de um lado para o outro. **Ctrl+C**
   (esquerdo) no teclado devolve o mouse, e a caixa desmarca sozinha.
6. **Parar e Iniciar:** **Parar** no vbuf envia o ioctl SHUTDOWN; o status vira "parado" e
   o Terminal 1 mostra o daemon encerrando. **Iniciar** sobe de novo.

Fechar o painel. Se perguntar sobre daemons iniciados por ele, responder **Não** para
deixar rodando.

Extra: com o painel aberto, um `echo "do terminal" > /dev/vbuf` num terceiro terminal
aparece sozinho no "Conteúdo do buffer".

## 5. Testes e encerramento (1 min)

```bash
# Terminal 2
make test                       # TODAS AS SUITES PASSARAM (50 escritores simultâneos incluídos)
./client shutdown               # ioctl SHUTDOWN: /dev/vbuf some
ls -l /dev/vbuf                 # No such file or directory
```

```bash
# Terminal 1
Ctrl+C                          # sai do tail
sudo make stop                  # encerra o vmouse e o que mais tiver restado
ls -l /dev/vbuf /dev/vmouse     # os dois sumiram
```

## 6. Extra: encerramento por tempo máximo

```bash
# Terminal 1
sudo make start TEMPO=60
```

```bash
# Terminal 2
./client info                   # mostra quanto falta
ls -l /dev/vbuf /dev/vmouse     # depois de 1 min: os dois sumiram sozinhos
```

## Plano B

Se a VM falhar na hora, `make painel-simulado` abre o painel com dados fictícios, sem
daemons e sem root, para mostrar ao menos a interface.

## Pontos para comentar

1. Se o daemon morre, o `/dev` some e o sistema continua de pé.
2. O CUSE sempre manda offset 0, por isso o vbuf mantém um cursor por `open`.
3. Padrão lock → copiar → unlock → responder, validado com Helgrind.
4. Encerramento controlado: Ctrl+C, SIGTERM, ioctl `SHUTDOWN` e tempo máximo (`-t`) seguem
   o mesmo caminho de limpeza.
5. A thread do mouse nasce no callback `init` porque, em segundo plano, o libfuse faz `fork`
   e threads criadas antes não sobrevivem.
