#!/bin/bash
source "$(dirname "$0")/comum.sh"
suite "casos de erro"
limpar

espera_erro "ioctl desconhecido" "inappropriate ioctl" "$CLIENT" invalido
espera_erro "SET_MODE inexistente (9)" "invalid argument" "$CLIENT" mode 9
espera_erro "SET_MODE negativo (-1)" "invalid argument" "$CLIENT" mode -1

espera_sucesso "preenche exatamente 4096 bytes" \
    dd if=/dev/zero of=$DEV bs=4096 count=1 status=none
espera_igual "tamanho = 4096" "$("$CLIENT" size)" "4096"
espera_erro "write de 1 byte com buffer cheio" "no space" \
    bash -c "printf x > $DEV"
espera_erro "write de 4097 bytes" "no space" \
    dd if=/dev/zero of=$DEV bs=4097 count=1 status=none

limpar

espera_sucesso "vai para SUSPENSO" "$CLIENT" mode 2
espera_erro "read em SUSPENSO" "temporarily unavailable" "$CLIENT" read
espera_erro "write em SUSPENSO" "temporarily unavailable" "$CLIENT" write x

espera_sucesso "vai para OFFLINE" "$CLIENT" mode 0
espera_erro "read em OFFLINE" "no such device" "$CLIENT" read
espera_erro "OFFLINE -> SUSPENSO e proibido" "not permitted" "$CLIENT" mode 2

limpar
fim
