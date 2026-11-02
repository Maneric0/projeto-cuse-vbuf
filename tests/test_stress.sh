#!/bin/bash
source "$(dirname "$0")/comum.sh"
suite "concorrencia (50 escritores simultaneos)"
limpar

for i in $(seq -w 1 50); do
    printf 'client_%s\n' "$i" > $DEV &
done
wait

espera_igual "50 linhas no buffer" "$(cat $DEV | wc -l)" "50"
espera_igual "nenhuma linha perdida/misturada" "$(cat $DEV | sort -u | grep -c '^client_[0-9][0-9]$')" "50"
espera_igual "tamanho = 50 x 10 bytes" "$("$CLIENT" size)" "500"

limpar
fim
