#!/bin/bash
source "$(dirname "$0")/comum.sh"
suite "comandos ioctl"
limpar

espera_igual "GET_MODE inicial" "$("$CLIENT" getmode)" "ONLINE"
espera_igual "GET_SIZE inicial" "$("$CLIENT" size)" "0"

espera_sucesso "write abc" "$CLIENT" write abc
espera_igual "GET_SIZE = 3" "$("$CLIENT" size)" "3"

espera_sucesso "GET_STATS responde" "$CLIENT" stats

antes=$("$CLIENT" stats | awk '/^writes:/{print $2}')
espera_sucesso "write de" "$CLIENT" write de
depois=$("$CLIENT" stats | awk '/^writes:/{print $2}')
espera_igual "write_count incrementou" "$((depois - antes))" "1"

espera_sucesso "SET_MODE 2" "$CLIENT" mode 2
espera_igual "GET_MODE em SUSPENSO" "$("$CLIENT" getmode)" "SUSPENSO"
espera_sucesso "SET_MODE 1" "$CLIENT" mode 1
espera_igual "GET_MODE em ONLINE" "$("$CLIENT" getmode)" "ONLINE"

espera_sucesso "SET_MODE 0" "$CLIENT" mode 0
espera_igual "GET_MODE em OFFLINE" "$("$CLIENT" getmode)" "OFFLINE"
espera_sucesso "GET_SIZE funciona em OFFLINE" "$CLIENT" size
espera_sucesso "SET_MODE 1 (volta a ONLINE)" "$CLIENT" mode 1

espera_erro "SET_MODE 3 invalido" "invalid argument" "$CLIENT" mode 3

"$CLIENT" reset > /dev/null
printf 'um\ndois\ntres\n' > $DEV
espera_sucesso "CLEAR_LINE 2" "$CLIENT" clearline 2
espera_igual "so a linha 2 sumiu" "$(cat $DEV | tr '\n' ' ')" "um tres "
espera_erro "CLEAR_LINE 5 inexistente" "invalid argument" "$CLIENT" clearline 5
espera_sucesso "SET_MODE 2" "$CLIENT" mode 2
espera_erro "CLEAR_LINE em SUSPENSO" "resource temporarily unavailable" "$CLIENT" clearline 1
espera_sucesso "SET_MODE 1" "$CLIENT" mode 1

espera_sucesso "RESET" "$CLIENT" reset
espera_igual "GET_SIZE apos RESET" "$("$CLIENT" size)" "0"
espera_igual "buffer vazio apos RESET" "$(cat $DEV)" ""

limpar
fim
