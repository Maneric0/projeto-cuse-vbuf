#!/bin/bash
set -e

sudo apt update
sudo apt install -y build-essential pkg-config libfuse3-dev fuse3 \
                    git vim gdb strace valgrind cppcheck python3 python3-tk

sudo modprobe cuse
grep -qx cuse /etc/modules || echo cuse | sudo tee -a /etc/modules > /dev/null

{
    echo 'KERNEL=="vbuf", MODE="0666"'
    echo 'KERNEL=="vmouse", MODE="0666"'
} | sudo tee /etc/udev/rules.d/99-vbuf.rules > /dev/null
sudo udevadm control --reload-rules

echo "--- verificacao ---"
lsmod | grep cuse
ls -l /dev/cuse
pkg-config fuse3 --modversion
