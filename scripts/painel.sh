#!/bin/bash
# Abre o painel grafico (ui/painel.py). Funciona como root (sudo su -) dentro de
# uma sessao grafica: o "su -" apaga DISPLAY/XAUTHORITY, entao eles sao
# recuperados do terminal grafico que abriu o sudo.
cd "$(dirname "$0")/.." || exit 1

if ! python3 -c "import tkinter" 2> /dev/null; then
    echo "ERRO: Tkinter ausente. Instale com: apt install -y python3-tk"
    exit 1
fi

importar_display() {
    local pid=$$ dono casa
    while [ -n "$pid" ] && [ "$pid" -gt 1 ]; do
        if tr '\0' '\n' < "/proc/$pid/environ" 2> /dev/null | grep -q '^DISPLAY='; then
            while IFS= read -r var; do
                export "${var?}"
            done < <(tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(DISPLAY|XAUTHORITY)=')
            if [ -z "$XAUTHORITY" ]; then
                dono=$(stat -c %U "/proc/$pid")
                casa=$(getent passwd "$dono" | cut -d: -f6)
                [ -r "$casa/.Xauthority" ] && export XAUTHORITY="$casa/.Xauthority"
            fi
            return 0
        fi
        pid=$(ps -o ppid= -p "$pid" | tr -d ' ')
    done
    return 1
}

if [ -z "$DISPLAY" ] && ! importar_display; then
    echo "ERRO: nenhuma sessao grafica encontrada (DISPLAY vazio)."
    echo "Abra o terminal dentro da area de trabalho da VM, ou use os clientes"
    echo "de terminal (./client e ./mouse_client), que cobrem as mesmas funcoes."
    exit 1
fi

exec python3 ui/painel.py "$@"
