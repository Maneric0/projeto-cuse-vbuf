# vbuf / vmouse - drivers de caractere virtuais com CUSE (libfuse3)
CC          ?= cc
PKG_CONFIG  ?= pkg-config

FUSE_CFLAGS := $(shell $(PKG_CONFIG) --cflags fuse3 2>/dev/null)
FUSE_LIBS   := $(shell $(PKG_CONFIG) --libs fuse3 2>/dev/null)

CPPFLAGS += -DFUSE_USE_VERSION=31 -D_FILE_OFFSET_BITS=64 -Isrc $(FUSE_CFLAGS)
CFLAGS   ?= -O0 -g
CFLAGS   += -std=gnu11 -Wall -Wextra -Wpedantic -Wshadow

LDLIBS   = $(FUSE_LIBS) -lpthread

SRC        = src/main.c src/device.c src/operations.c src/log.c src/controle.c
OBJ        = $(SRC:.c=.o)
MOUSE_SRC  = src/mouse_main.c src/mouse.c src/mouse_ops.c src/ponteiro.c src/teclado.c src/log.c src/controle.c
MOUSE_OBJ  = $(MOUSE_SRC:.c=.o)
DEP        = $(OBJ:.o=.d) $(MOUSE_OBJ:.o=.d)
BIN        = vbuf
CLIENT     = client
UNIT       = tests/device_unit
VMOUSE     = vmouse
MOUSE_CLIENT = mouse_client
UNIT_MOUSE = tests/mouse_unit
BENCH      = tests/bench

.PHONY: all clean setup start stop run run-mouse debug test test-unit test-unit-mouse \
        test-mouse test-encerramento check helgrind valgrind valgrind-mouse install \
        painel painel-simulado bench

all: $(BIN) $(CLIENT) $(VMOUSE) $(MOUSE_CLIENT)

$(BIN): $(OBJ)
	$(CC) $(LDFLAGS) -o $@ $^ $(LDLIBS)

$(VMOUSE): $(MOUSE_OBJ)
	$(CC) $(LDFLAGS) -o $@ $^ $(LDLIBS)

$(CLIENT): tests/client.c src/ioctl_cmds.h src/daemon_info.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/client.c

$(MOUSE_CLIENT): tests/mouse_client.c src/mouse_ioctl.h src/daemon_info.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/mouse_client.c

# Testes unitarios: nao precisam de CUSE nem de root.
$(UNIT): tests/device_unit.c src/device.c src/device.h src/ioctl_cmds.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/device_unit.c src/device.c -lpthread

$(UNIT_MOUSE): tests/mouse_unit.c src/mouse.c src/mouse.h src/mouse_ioctl.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/mouse_unit.c src/mouse.c -lpthread

$(BENCH): tests/bench.c src/ioctl_cmds.h src/mouse_ioctl.h src/daemon_info.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/bench.c

%.o: %.c
	$(CC) $(CPPFLAGS) $(CFLAGS) -MMD -MP -c -o $@ $<

# Dependencias, modulo cuse e regras udev (uma vez); o script pede o sudo quando precisa
setup:
	bash scripts/setup_env.sh

# Sobe vbuf e vmouse em segundo plano (como root); TEMPO em segundos, 0 = sem limite.
TEMPO ?= 1800

start: all
	bash scripts/start_daemons.sh $(TEMPO)

stop:
	bash scripts/cleanup.sh

run: $(BIN)
	sudo ./$(BIN) -f

run-mouse: $(VMOUSE)
	sudo ./$(VMOUSE) -f

debug: $(BIN)
	sudo ./$(BIN) -f -d

test: all
	bash scripts/run_tests.sh

test-unit: $(UNIT)
	./$(UNIT)

test-unit-mouse: $(UNIT_MOUSE)
	./$(UNIT_MOUSE)

test-mouse: all $(UNIT_MOUSE)
	bash scripts/run_mouse_tests.sh

# Sobe e derruba os daemons (como root, com os daemons parados).
test-encerramento: all
	bash scripts/test_encerramento.sh

# Latencia por operacao (daemons ativos); amostras em docs/metricas.csv.
bench: $(BENCH)
	./$(BENCH) docs/metricas.csv

# Interface grafica (Python 3 + Tkinter).
painel: all
	bash scripts/painel.sh

painel-simulado:
	python3 ui/painel.py --simulado

check:
	cppcheck --enable=warning,style,performance --std=c11 -Isrc src tests
	python3 -m py_compile ui/painel.py

helgrind: $(UNIT) $(UNIT_MOUSE)
	valgrind --tool=helgrind --error-exitcode=1 ./$(UNIT)
	valgrind --tool=helgrind --error-exitcode=1 ./$(UNIT_MOUSE)

valgrind: $(BIN)
	sudo valgrind --leak-check=full --show-leak-kinds=all --track-fds=yes ./$(BIN) -f

valgrind-mouse: $(VMOUSE)
	sudo valgrind --leak-check=full --show-leak-kinds=all --track-fds=yes ./$(VMOUSE) -f

install: $(BIN) $(VMOUSE)
	install -m 0755 $(BIN) /usr/local/bin/$(BIN)
	install -m 0755 $(VMOUSE) /usr/local/bin/$(VMOUSE)

clean:
	rm -f $(OBJ) $(MOUSE_OBJ) $(DEP) $(BIN) $(CLIENT) $(UNIT) $(VMOUSE) $(MOUSE_CLIENT) $(UNIT_MOUSE) $(BENCH)

-include $(DEP)
