#!/bin/bash
cd "$(dirname "$0")/.." || exit 1

echo "== teste unitario do mouse (sem CUSE) =="
if ! make -s test-unit-mouse; then
    echo "teste unitario do mouse falhou"
    exit 1
fi

if [ ! -c /dev/vmouse ]; then
    echo "/dev/vmouse nao existe. Rode antes, em outro terminal: make run-mouse"
    exit 1
fi
[ -w /dev/vmouse ] || sudo chmod 666 /dev/vmouse

bash tests/test_mouse.sh
