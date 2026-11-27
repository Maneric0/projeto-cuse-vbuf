# Roteiro da demonstração (≈ 8 min)

Preparação: VM ligada, terminal aberto como root na pasta do projeto
(`sudo su -` e `cd /root/projeto-cuse-vbuf`), projeto já compilado (`make`).

## 1. Subir os drivers (1 min)

```bash
make start                      # /dev/vbuf pronto, /dev/vmouse pronto
ls -l /dev/vbuf /dev/vmouse     # 'c' = dispositivo de caractere, criado pelo daemon
./client info                   # pid, tempo ativo, encerra sozinho em 30 min
```

Comentar: nenhum módulo de kernel foi escrito; o `cuse.ko` encaminha as syscalls ao processo.

## 2. vbuf: dispositivo que se comporta como arquivo (2 min)

```bash
echo "HELLO" > /dev/vbuf
echo "SO 2026" > /dev/vbuf
cat /dev/vbuf                   # termina com EOF: cursor próprio por open
./client stats                  # ioctl VBUF_GET_STATS
```

Máquina de estados:

```bash
./client mode 2                 # SUSPENSO
echo x > /dev/vbuf              # Resource temporarily unavailable (EAGAIN)
./client mode 0                 # OFFLINE
cat /dev/vbuf                   # No such device (ENODEV)
./client mode 2                 # Operation not permitted: transição proibida
./client mode 1                 # volta a ONLINE
```

Syscalls reais chegando ao driver:

```bash
strace -e trace=openat,read,write,ioctl,close ./client stats
```

## 3. vmouse: fluxo de eventos (2 min)

```bash
./mouse_client view 8           # ponteiro se move e clica no terminal
./mouse_client pause
./mouse_client inject 30 -20 1  # o "hardware" manda movimento + clique
./mouse_client dump 4           # EV_REL REL_X, REL_Y, EV_KEY BTN_LEFT, EV_SYN
./mouse_client resume
```

Comentar: o CUSE não cria `/dev/input/eventN` (isso é do subsistema de entrada do kernel);
o que se simula é o formato evdev e o caminho syscall → driver.

## 4. Painel gráfico (2 min, se houver área de trabalho)

```bash
make painel
```

Mostrar: clique nos estados do vbuf (inclusive o proibido, que aparece no log), write/read,
ponteiro ao vivo, clique na tela do mouse, desligar "ler eventos" e ver a fila encher e o
contador de descartados subir.

## 5. Testes e encerramento (1 min)

```bash
make test                       # TODAS AS SUITES PASSARAM (50 escritores simultâneos incluídos)
./client shutdown               # ioctl SHUTDOWN: /dev/vbuf some
make stop                       # encerra o que restou
```

## Pontos para comentar

1. Se o daemon morre, o `/dev` some e o sistema continua de pé.
2. O CUSE sempre manda offset 0, por isso o vbuf mantém um cursor por `open`.
3. Padrão lock → copiar → unlock → responder, validado com Helgrind.
4. Encerramento controlado: Ctrl+C, SIGTERM, ioctl `SHUTDOWN` e tempo máximo (`-t`) seguem
   o mesmo caminho de limpeza.
5. A thread do mouse nasce no callback `init` porque, em segundo plano, o libfuse faz `fork`
   e threads criadas antes não sobrevivem.
