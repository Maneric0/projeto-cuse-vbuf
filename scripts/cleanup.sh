#!/bin/bash
# Encerra os daemons: primeiro pelo ioctl SHUTDOWN (encerramento limpo),
# depois por SIGTERM se algum ainda estiver vivo.
cd "$(dirname "$0")/.." || exit 1

[ -c /dev/vbuf ] && [ -x ./client ] && ./client shutdown > /dev/null 2>&1
[ -c /dev/vmouse ] && [ -x ./mouse_client ] && ./mouse_client shutdown > /dev/null 2>&1
sleep 1

for daemon in vbuf vmouse; do
    if pgrep -x "$daemon" > /dev/null; then
        sudo pkill -x "$daemon" && echo "daemon $daemon encerrado por SIGTERM"
    fi
done
sleep 0.5

restou=0
for dev in /dev/vbuf /dev/vmouse; do
    if [ -e "$dev" ]; then
        echo "aviso: $dev ainda existe"
        restou=1
    else
        echo "$dev removido"
    fi
done
exit "$restou"
