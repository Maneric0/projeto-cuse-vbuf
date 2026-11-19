# Roteiro de demonstração do protótipo (≈5 min)

**Terminal 1 — daemon com o protocolo visível**
```bash
VBUF_LOG=debug make debug   # sudo ./vbuf -f -d : log do vbuf + mensagens FUSE
```
O log mostra `open`, `read`, `write`, `ioctl` com tamanhos e o modo em uso.

**Terminal 2 — o dispositivo se comporta como um arquivo de /dev**
```bash
ls -l /dev/vbuf                 # 'c' = dispositivo de caractere, criado pelo daemon
echo "HELLO" > /dev/vbuf        # apontar no terminal 1 a requisição WRITE chegando
echo "SO 2026" > /dev/vbuf
cat /dev/vbuf                   # leitura com EOF correto (cursor por sessão)
./client stats                  # ioctl VBUF_GET_STATS
```

**Máquina de estados**
```bash
./client mode 2                 # SUSPENSO
echo x > /dev/vbuf              # Resource temporarily unavailable (EAGAIN)
./client mode 0                 # OFFLINE
cat /dev/vbuf                   # No such device (ENODEV)
./client mode 2                 # Operation not permitted: transição proibida
./client mode 1                 # volta a ONLINE
```

**Syscalls reais com strace**
```bash
strace -e trace=openat,read,write,ioctl,close ./client stats
```

**Testes automatizados e concorrência**
```bash
make test-unit                  # lógica do dispositivo, sem root (8 threads)
make test                       # unitário + suites, inclui 50 escritores simultâneos
make helgrind                   # prova de ausência de data races no unitário
```

**Mouse simulado (≈2 min, outro terminal com o daemon)**
```bash
make run-mouse                  # terminal 3: sudo ./vmouse -f
./mouse_client                  # terminal 4: ponteiro se move e clica no terminal
./mouse_client state            # posição, botões, fila e contadores
./mouse_client inject 30 -20 1  # "hardware" manda um movimento + clique
./mouse_client dump 4           # EV_REL REL_X, REL_Y, EV_KEY, EV_SYN
./mouse_client pause            # congela o ponteiro; resume para continuar
```
Comentar: o CUSE não cria `/dev/input/eventN` (isso é do subsistema de entrada do kernel);
o que está sendo simulado é o contrato de eventos evdev e o caminho syscall → driver.

**Pontos para comentar**
1. Nenhum módulo de kernel foi escrito: o `cuse.ko` encaminha as syscalls para o processo.
2. Se o daemon morre, o `/dev/vbuf` (ou `/dev/vmouse`) some e o SO continua de pé.
3. Descoberta: CUSE sempre manda offset 0 → cursor de leitura próprio por `open`.
4. Padrão lock → copiar → unlock → reply, validado com Helgrind.
5. Próximos passos (Sprint 4): métricas de latência em CSV, traces, diagramas, relatório e
   slides.
