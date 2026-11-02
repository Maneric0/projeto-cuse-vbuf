#!/bin/bash
cd "$(dirname "$0")/.." || exit 1
make -s vbuf || exit 1
sudo ./vbuf -f "$@"
