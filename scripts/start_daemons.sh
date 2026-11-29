#!/bin/bash
# Sobe os daemons vbuf e vmouse em segundo plano, com tempo maximo de execucao.
# Uso (como root): bash scripts/start_daemons.sh [segundos]
#   padrao: 1800 (30 min); 0 = sem limite. Para parar antes: make stop
cd "$(dirname "$0")/.." || exit 1

TEMPO="${1:-1800}"

if [ "$(id -u)" -ne 0 ]; then
    echo "ERRO: rode como root. Abra o terminal com: sudo su -"
    exit 1
fi
case "$TEMPO" in
    '' | *[!0-9]*) echo "ERRO: tempo invalido '$TEMPO' (use segundos)"; exit 1 ;;
esac

make -s all || exit 1
[ -c /dev/cuse ] || modprobe cuse || { echo "ERRO: modulo cuse indisponivel"; exit 1; }
[ -c /dev/uinput ] || modprobe uinput 2> /dev/null  # opcional: ponteiro real do vmouse

for d in vbuf vmouse; do
    if [ -e "/dev/$d" ]; then
        echo "/dev/$d ja existe (daemon ja estava rodando)"
        continue
    fi
    # -f mantem o libfuse em primeiro plano (sem fork); o & do shell o coloca em
    # segundo plano e o log vai para /tmp/<daemon>.log
    ./"$d" -f -t "$TEMPO" > "/tmp/$d.log" 2>&1 &
done

falhou=0
for d in vbuf vmouse; do
    for _ in $(seq 1 50); do
        [ -c "/dev/$d" ] && break
        sleep 0.1
    done
    if [ -c "/dev/$d" ]; then
        chmod 666 "/dev/$d"
        echo "/dev/$d pronto (log: /tmp/$d.log)"
    else
        echo "ERRO: /dev/$d nao apareceu. Log do daemon:"
        cat "/tmp/$d.log"
        falhou=1
    fi
done

if [ "$falhou" -eq 0 ]; then
    if [ "$TEMPO" -gt 0 ]; then
        echo "Os daemons encerram sozinhos em $TEMPO s. Para parar antes: make stop"
    else
        echo "Sem tempo maximo. Para parar: make stop"
    fi
fi
exit "$falhou"
