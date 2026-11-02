#!/bin/bash
source "$(dirname "$0")/comum.sh"
suite "maquina de estados e erros"
limpar

espera_igual "modo inicial ONLINE" "$("$CLIENT" getmode)" "ONLINE"

espera_sucesso "ONLINE -> SUSPENSO" "$CLIENT" mode 2
espera_erro "write em SUSPENSO" "temporarily unavailable" "$CLIENT" write x
espera_sucesso "SUSPENSO -> OFFLINE" "$CLIENT" mode 0
espera_erro "read em OFFLINE" "no such device" "$CLIENT" read
espera_erro "OFFLINE -> SUSPENSO (transicao proibida)" "not permitted" "$CLIENT" mode 2
espera_erro "modo inexistente (7)" "invalid argument" "$CLIENT" mode 7
espera_sucesso "OFFLINE -> ONLINE" "$CLIENT" mode 1

espera_erro "write maior que 4096 bytes" "no space" dd if=/dev/zero of=$DEV bs=5000 count=1
espera_erro "ioctl desconhecido" "inappropriate ioctl" "$CLIENT" invalido

limpar
fim
