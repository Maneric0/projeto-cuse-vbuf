#!/bin/bash
sudo pkill -x vbuf && echo "daemon vbuf encerrado" || echo "daemon vbuf nao estava rodando"
sleep 1
[ -e /dev/vbuf ] && echo "aviso: /dev/vbuf ainda existe" || echo "/dev/vbuf removido"
