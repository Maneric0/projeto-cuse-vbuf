#!/bin/bash
# CPU e memoria do daemon vbuf com 50 clientes simultaneos (daemons ativos: make start).
# Uso: bash scripts/carga.sh [segundos]   (padrao: 10)
cd "$(dirname "$0")/.." || exit 1

DURACAO="${1:-10}"
PID=$(pgrep -x vbuf)
if [ -z "$PID" ] || [ ! -c /dev/vbuf ]; then
    echo "ERRO: daemon vbuf nao esta rodando. Rode antes: make start"
    exit 1
fi
RES=$(mktemp -d)
trap 'rm -rf "$RES"' EXIT

amostra() {
    local s
    read -r -a s < "/proc/$PID/stat"
    printf '%-12s t=%s utime=%s stime=%s %s %s %s\n' "$1" "$(date +%s.%N)" "${s[13]}" "${s[14]}" \
        "$(grep VmRSS "/proc/$PID/status" | tr -s ' \t' ' ')" \
        "$(grep VmHWM "/proc/$PID/status" | tr -s ' \t' ' ')" \
        "$(grep Threads "/proc/$PID/status" | tr -s ' \t' ' ')"
}

cliente() {
    local i="$1" fim=$(( $(date +%s) + DURACAO )) n=0 e=0
    while [ "$(date +%s)" -lt "$fim" ]; do
        if ! printf 'client_%s\n' "$i" > /dev/vbuf 2>/dev/null; then
            ./client reset > /dev/null 2>&1
            e=$((e + 1))
        fi
        ./client stats > /dev/null
        cat /dev/vbuf > /dev/null
        n=$((n + 1))
    done
    echo "$n $e"
}

echo "pid=$PID nproc=$(nproc) CLK_TCK=$(getconf CLK_TCK)"
./client mode 1 > /dev/null
./client reset > /dev/null

echo "== A: rodada do test_stress.sh (50 escritores, 1 write cada) =="
amostra antes
ini=$(date +%s%N)
for i in $(seq -w 1 50); do
    printf 'client_%s\n' "$i" > /dev/vbuf &
done
amostra durante
wait
fim=$(date +%s%N)
amostra depois
echo "duracao_ms=$(( (fim - ini) / 1000000 )) linhas=$(cat /dev/vbuf | wc -l)" \
     "distintas=$(cat /dev/vbuf | sort -u | grep -c '^client_[0-9][0-9]$') tamanho=$(./client size)"
./client reset > /dev/null

echo "== B: carga sustentada (50 clientes simultaneos por $DURACAO s) =="
sleep 1
amostra antes
for i in $(seq -w 1 50); do
    cliente "$i" > "$RES/$i" &
done
for k in $(seq 1 "$DURACAO"); do
    sleep 1
    amostra "durante_$k"
done
wait
amostra depois_0s
sleep 5
amostra depois_5s

total=0
resets=0
for i in $(seq -w 1 50); do
    read -r n e < "$RES/$i"
    total=$((total + n))
    resets=$((resets + e))
done
echo "iteracoes=$total (write + ioctl GET_STATS + cat) resets_por_buffer_cheio=$resets"
./client reset > /dev/null
./client stats
