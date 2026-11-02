CC      ?= gcc
CFLAGS  = -std=gnu11 -Wall -Wextra -Wpedantic -g -O0 -DFUSE_USE_VERSION=31 -Isrc
CFLAGS += $(shell pkg-config fuse3 --cflags)
LDLIBS  = $(shell pkg-config fuse3 --libs) -lpthread

SRC     = src/main.c src/device.c src/operations.c
OBJ     = $(SRC:.c=.o)
BIN     = vbuf
CLIENT  = client

.PHONY: all clean run debug test check

all: $(BIN) $(CLIENT)

$(BIN): $(OBJ)
	$(CC) $(CFLAGS) -o $@ $^ $(LDLIBS)

$(CLIENT): tests/client.c src/ioctl_cmds.h
	$(CC) -std=gnu11 -Wall -Wextra -Wpedantic -g -Isrc -o $@ tests/client.c

%.o: %.c src/device.h src/ioctl_cmds.h
	$(CC) $(CFLAGS) -c -o $@ $<

run: $(BIN)
	sudo ./$(BIN) -f

debug: $(BIN)
	sudo ./$(BIN) -f -d

test: all
	./scripts/run_tests.sh

check:
	cppcheck --enable=warning,style,performance --std=c11 -Isrc src tests

clean:
	rm -f $(OBJ) $(BIN) $(CLIENT)
