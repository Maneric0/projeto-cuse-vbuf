#!/bin/bash
# Encerramento controlado dos daemons: ioctl SHUTDOWN, tempo maximo (-t) e o
# vmouse rodando sem -f (gerador criado depois do fork do fuse_daemonize).
# Rode como root, com os daemons parados (make stop).
cd "$(dirname "$0")/.." || exit 1
source tests/comum.sh

if [ "$(id -u)" -ne 0 ]; then
    echo "ERRO: rode como root (sudo su -)"
    exit 1
fi
for dev in /dev/vbuf /dev/vmouse; do
    if [ -e "$dev" ]; then
        echo "ERRO: $dev ja existe. Pare os daemons antes: make stop"
        exit 1
    fi
done
make -s all || exit 1

# $1 = dispositivo, $2 = 1 (esperar aparecer) ou 0 (esperar sumir), $3 = decimos de segundo
espera_dispositivo() {
    local i
    for i in $(seq 1 "${3:-50}"); do
        if [ "$2" = 1 ] && [ -c "$1" ]; then return 0; fi
        if [ "$2" = 0 ] && [ ! -e "$1" ]; then return 0; fi
        sleep 0.1
    done
    return 1
}

campo() { tr ' ' '\n' | sed -n "s/^$1=//p"; }

suite "opcao -t invalida"
espera_erro "vbuf -t abc recusado" "tempo invalido" ./vbuf -t abc
espera_erro "vmouse -t sem valor recusado" "requer um valor" ./vmouse -t

suite "vbuf: encerramento pelo ioctl SHUTDOWN"
./vbuf -f > /tmp/vbuf_teste.log 2>&1 &
espera_dispositivo /dev/vbuf 1 && ok "/dev/vbuf criado" || falha "/dev/vbuf nao apareceu"
espera_igual "VBUF_GET_INFO sem tempo maximo" "$(./client info | campo tempo_limite)" "0"
espera_sucesso "VBUF_SHUTDOWN" ./client shutdown
espera_dispositivo /dev/vbuf 0 && ok "/dev/vbuf removido" || falha "/dev/vbuf continua existindo"

suite "vbuf: tempo maximo (-t 2)"
./vbuf -f -t 2 > /tmp/vbuf_teste.log 2>&1 &
espera_dispositivo /dev/vbuf 1 && ok "/dev/vbuf criado" || falha "/dev/vbuf nao apareceu"
espera_igual "VBUF_GET_INFO informa o limite" "$(./client info | campo tempo_limite)" "2"
espera_dispositivo /dev/vbuf 0 60 && ok "encerrou sozinho apos 2 s" || falha "nao encerrou sozinho"

suite "vmouse sem -f (daemon em segundo plano) e SHUTDOWN"
./vmouse -t 60 > /tmp/vmouse_teste.log 2>&1
espera_igual "comando retornou (fork do daemon)" "$?" "0"
espera_dispositivo /dev/vmouse 1 && ok "/dev/vmouse criado" || falha "/dev/vmouse nao apareceu"
antes=$(./mouse_client state | campo gerados)
sleep 0.5
depois=$(./mouse_client state | campo gerados)
if [ -n "$antes" ] && [ -n "$depois" ] && [ "$depois" -gt "$antes" ]; then
    ok "gerador ativo apos o fork"
else
    falha "gerador parado apos o fork (antes=$antes depois=$depois)"
fi
espera_sucesso "VMOUSE_SHUTDOWN" ./mouse_client shutdown
espera_dispositivo /dev/vmouse 0 && ok "/dev/vmouse removido" || falha "/dev/vmouse continua existindo"

pkill -x vbuf 2> /dev/null
pkill -x vmouse 2> /dev/null
wait 2> /dev/null
fim
