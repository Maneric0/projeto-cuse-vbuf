# vbuf - driver de caractere virtual com CUSE (libfuse3)
CC          ?= cc
PKG_CONFIG  ?= pkg-config

FUSE_CFLAGS := $(shell $(PKG_CONFIG) --cflags fuse3)
FUSE_LIBS   := $(shell $(PKG_CONFIG) --libs fuse3)

CPPFLAGS += -DFUSE_USE_VERSION=31 -D_FILE_OFFSET_BITS=64 -Isrc $(FUSE_CFLAGS)
CFLAGS   ?= -O0 -g
CFLAGS   += -std=gnu11 -Wall -Wextra -Wpedantic -Wshadow

LDLIBS   = $(FUSE_LIBS) -lpthread

SRC     = src/main.c src/device.c src/operations.c src/log.c
OBJ     = $(SRC:.c=.o)
DEP     = $(OBJ:.o=.d)
BIN     = vbuf
CLIENT  = client
UNIT    = tests/device_unit

.PHONY: all clean run debug test test-unit check helgrind valgrind install

all: $(BIN) $(CLIENT)

$(BIN): $(OBJ)
	$(CC) $(LDFLAGS) -o $@ $^ $(LDLIBS)

$(CLIENT): tests/client.c src/ioctl_cmds.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/client.c

# Teste unitario do estado do dispositivo: nao precisa de CUSE nem de root.
$(UNIT): tests/device_unit.c src/device.c src/device.h src/ioctl_cmds.h
	$(CC) $(CPPFLAGS) $(CFLAGS) -o $@ tests/device_unit.c src/device.c -lpthread

%.o: %.c
	$(CC) $(CPPFLAGS) $(CFLAGS) -MMD -MP -c -o $@ $<

run: $(BIN)
	sudo ./$(BIN) -f

debug: $(BIN)
	sudo ./$(BIN) -f -d

test: all
	./scripts/run_tests.sh

test-unit: $(UNIT)
	./$(UNIT)

check:
	cppcheck --enable=warning,style,performance --std=c11 -Isrc src tests

helgrind: $(UNIT)
	valgrind --tool=helgrind --error-exitcode=1 ./$(UNIT)

valgrind: $(BIN)
	sudo valgrind --leak-check=full --show-leak-kinds=all --track-fds=yes ./$(BIN) -f

install: $(BIN)
	install -m 0755 $(BIN) /usr/local/bin/$(BIN)

clean:
	rm -f $(OBJ) $(DEP) $(BIN) $(CLIENT) $(UNIT)

-include $(DEP)
