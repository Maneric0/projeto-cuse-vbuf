#ifndef DEVICE_H
#define DEVICE_H

#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#include "ioctl_cmds.h"

int device_init(void);

void device_destroy(void);

ssize_t device_write(const char *dados, size_t tamanho);

ssize_t device_read(char *destino, size_t tamanho, size_t *posicao);

void device_reset(void);

/* Remove a linha (a partir de 1) e o '\n' dela; devolve os bytes removidos. */
ssize_t device_clear_line(uint32_t linha);

int device_set_mode(int modo);

int device_get_mode(void);

uint64_t device_get_size(void);

void device_get_stats(struct vbuf_stats *stats);

const char *device_nome_modo(int modo);

void device_count_open(void);

void device_count_ioctl(void);

void device_count_error(void);

#endif
