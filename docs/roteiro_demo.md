# Roteiro de demonstração do protótipo (≈5 min)

**Terminal 1 — daemon com o protocolo visível**
```bash
make debug        # sudo ./vbuf -f -d : mostra cada mensagem FUSE (opcode READ, WRITE, IOCTL...)
```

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
make test                       # inclui 50 escritores simultâneos sem perder dados
```

**Pontos para comentar**
1. Nenhum módulo de kernel foi escrito: o `cuse.ko` encaminha as syscalls para o processo.
2. Se o daemon morre, o `/dev/vbuf` some e o SO continua de pé.
3. Descoberta: CUSE sempre manda offset 0 → cursor de leitura próprio por `open`.
4. Padrão lock → copiar → unlock → reply, validado com Helgrind.
5. Próximos passos: logging em níveis, métricas de latência (CSV), traces, relatório.
