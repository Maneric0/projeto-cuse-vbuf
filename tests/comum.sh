#!/bin/bash
DEV=/dev/vbuf
CLIENT="$(dirname "$0")/../client"
DEV_MOUSE=/dev/vmouse
CLIENT_MOUSE="$(dirname "$0")/../mouse_client"
falhas=0

suite() { echo; echo "== $1 =="; }

ok()    { echo "  [OK]    $1"; }
falha() { echo "  [FALHA] $1"; falhas=$((falhas + 1)); }

espera_igual() {
    [ "$2" = "$3" ] && ok "$1" || falha "$1 (esperado '$3', obtido '$2')"
}

espera_sucesso() {
    local desc="$1"; shift
    "$@" > /dev/null 2>&1 && ok "$desc" || falha "$desc"
}

espera_erro() {
    local desc="$1" erro="$2"; shift 2
    local saida
    saida=$("$@" 2>&1) && { falha "$desc (deveria falhar)"; return; }
    echo "$saida" | grep -qi "$erro" && ok "$desc -> $erro" || falha "$desc (saida: $saida)"
}

limpar() { "$CLIENT" mode 1 > /dev/null 2>&1; "$CLIENT" reset > /dev/null; }

fim() { exit "$falhas"; }
