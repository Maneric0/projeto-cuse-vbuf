#!/bin/bash
source "$(dirname "$0")/comum.sh"
suite "read/write basico"
limpar

espera_igual "dispositivo existe" "$([ -c $DEV ] && echo sim)" "sim"
espera_sucesso "echo HELLO > /dev/vbuf" bash -c "echo HELLO > $DEV"
espera_igual "cat devolve HELLO" "$(cat $DEV)" "HELLO"
espera_sucesso "segundo write (append)" bash -c "echo WORLD > $DEV"
espera_igual "cat devolve as duas linhas" "$(cat $DEV | tr '\n' ' ')" "HELLO WORLD "
espera_igual "VBUF_GET_SIZE = 12" "$("$CLIENT" size)" "12"
espera_sucesso "VBUF_RESET" "$CLIENT" reset
espera_igual "buffer vazio apos reset" "$("$CLIENT" size)" "0"

fim
