#!/bin/bash
cd "$(dirname "$0")/.." || exit 1

echo "== teste unitario do estado do dispositivo (sem CUSE) =="
if ! make -s test-unit; then
    echo "teste unitario falhou"
    exit 1
fi

if [ ! -c /dev/vbuf ]; then
    echo "/dev/vbuf nao existe. Rode antes, em outro terminal: make run"
    exit 1
fi
[ -w /dev/vbuf ] || sudo chmod 666 /dev/vbuf

falhas=0
for teste in tests/test_*.sh; do
    bash "$teste" || falhas=$((falhas + 1))
done

echo
[ "$falhas" -eq 0 ] && echo "TODAS AS SUITES PASSARAM" || echo "$falhas suite(s) com falha"
exit "$falhas"
