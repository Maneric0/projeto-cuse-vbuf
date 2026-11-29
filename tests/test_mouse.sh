#!/bin/bash
source "$(dirname "$0")/comum.sh"

if [ ! -c "$DEV_MOUSE" ]; then
    echo
    echo "  [PULADO] $DEV_MOUSE nao existe (rode: make run-mouse)"
    exit 0
fi

suite "driver de mouse simulado"

"$CLIENT_MOUSE" pause > /dev/null 2>&1
"$CLIENT_MOUSE" reset > /dev/null 2>&1

estado=$("$CLIENT_MOUSE" state)
campo() { printf '%s\n' "$estado" | tr ' ' '\n' | sed -n "s/^$1=//p"; }

espera_igual "posicao inicial x" "$(campo x)" "400"
espera_igual "posicao inicial y" "$(campo y)" "300"
espera_igual "botoes soltos" "$(campo botoes)" "0"
espera_igual "modo pausado" "$(campo modo)" "PAUSADO"
espera_igual "fila vazia" "$(campo fila)" "0"

lidos_antes=$(campo lidos)
"$CLIENT_MOUSE" inject 10 5 > /dev/null
estado=$("$CLIENT_MOUSE" state)
espera_igual "inject move x" "$(campo x)" "410"
espera_igual "inject move y" "$(campo y)" "305"
espera_igual "fila com 3 eventos" "$(campo fila)" "3"

saida=$("$CLIENT_MOUSE" dump 3)
espera_igual "evento REL_X 10" "$(echo "$saida" | grep -c '^type=2 code=0 value=10$')" "1"
espera_igual "evento REL_Y 5" "$(echo "$saida" | grep -c '^type=2 code=1 value=5$')" "1"
espera_igual "evento SYN_REPORT" "$(echo "$saida" | grep -c '^type=0 code=0 value=0$')" "1"

estado=$("$CLIENT_MOUSE" state)
espera_igual "fila drenada" "$(campo fila)" "0"
espera_igual "lidos +3" "$(( $(campo lidos) - lidos_antes ))" "3"

"$CLIENT_MOUSE" inject 0 0 1 > /dev/null
estado=$("$CLIENT_MOUSE" state)
espera_igual "botao pressionado" "$(campo botoes)" "1"
saida=$("$CLIENT_MOUSE" dump 2)
espera_igual "evento BTN_LEFT pressionado" \
    "$(echo "$saida" | grep -c '^type=1 code=272 value=1$')" "1"

"$CLIENT_MOUSE" inject 0 0 0 > /dev/null
estado=$("$CLIENT_MOUSE" state)
espera_igual "botao solto" "$(campo botoes)" "0"
"$CLIENT_MOUSE" dump 2 > /dev/null

"$CLIENT_MOUSE" resume > /dev/null
estado=$("$CLIENT_MOUSE" state)
gerados_antes=$(campo gerados)
sleep 0.4
estado=$("$CLIENT_MOUSE" state)
espera_igual "modo ativo" "$(campo modo)" "ATIVO"
if [ "$(campo gerados)" -gt "$gerados_antes" ]; then
    ok "gerador automatico produziu eventos"
else
    falha "gerador automatico nao produziu eventos"
fi

"$CLIENT_MOUSE" pause > /dev/null
estado=$("$CLIENT_MOUSE" state)
pausado_antes=$(campo gerados)
sleep 0.2
estado=$("$CLIENT_MOUSE" state)
espera_igual "pausado nao gera" "$(campo gerados)" "$pausado_antes"

"$CLIENT_MOUSE" inject 2147483647 -2147483648 > /dev/null
estado=$("$CLIENT_MOUSE" state)
espera_igual "inject extremo limita x" "$(campo x)" "799"
espera_igual "inject extremo limita y" "$(campo y)" "0"

"$CLIENT_MOUSE" reset > /dev/null
estado=$("$CLIENT_MOUSE" state)
espera_igual "reset x" "$(campo x)" "400"
espera_igual "reset y" "$(campo y)" "300"
espera_igual "reset fila" "$(campo fila)" "0"

espera_erro "ioctl desconhecido" "inappropriate ioctl" "$CLIENT_MOUSE" invalido
espera_erro "modo invalido (5)" "invalid argument" "$CLIENT_MOUSE" mode 5
espera_erro "ponteiro real invalido (2)" "invalid argument" "$CLIENT_MOUSE" real 2

nome_uinput='N: Name="vmouse (CUSE)"'
dispositivos() { grep -c "$nome_uinput" /proc/bus/input/devices; }
eixos_abs() { awk -v RS= -v nome="$nome_uinput" 'index($0, nome)' /proc/bus/input/devices |
              sed -n 's/^B: ABS=//p'; }
if [ -c /dev/uinput ] && "$CLIENT_MOUSE" real 1 > /dev/null 2>&1; then
    estado=$("$CLIENT_MOUSE" state)
    espera_igual "ponteiro real ligado" "$(campo real)" "1"
    espera_igual "mouse criado no subsistema de entrada" "$(dispositivos)" "1"
    espera_igual "mouse absoluto (ABS_X e ABS_Y)" "$(eixos_abs)" "3"
    "$CLIENT_MOUSE" inject 5 0 > /dev/null
    saida=$("$CLIENT_MOUSE" dump 2)
    espera_igual "o read continua recebendo os eventos" \
        "$(echo "$saida" | grep -c '^type=2 code=0 value=5$')" "1"
    espera_sucesso "ponteiro real desligado" "$CLIENT_MOUSE" real 0
    espera_igual "mouse removido do subsistema de entrada" "$(dispositivos)" "0"
else
    echo "  [PULADO] ponteiro real: /dev/uinput ausente ou usuario nao e o dono do daemon"
fi

"$CLIENT_MOUSE" resume > /dev/null

fim
