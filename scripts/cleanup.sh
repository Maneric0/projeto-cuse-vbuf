#!/bin/bash
for daemon in vbuf vmouse; do
    if sudo pkill -x "$daemon"; then
        echo "daemon $daemon encerrado"
    else
        echo "daemon $daemon nao estava rodando"
    fi
done
sleep 1

for dev in /dev/vbuf /dev/vmouse; do
    if [ -e "$dev" ]; then
        echo "aviso: $dev ainda existe"
    else
        echo "$dev removido"
    fi
done
