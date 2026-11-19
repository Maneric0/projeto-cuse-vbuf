#ifndef VMOUSE_H
#define VMOUSE_H

#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#include "mouse_ioctl.h"

int mouse_init(void);

int mouse_start(void);

void mouse_stop(void);

void mouse_destroy(void);

int mouse_set_mode(int modo);

int mouse_get_mode(void);

void mouse_reset(void);

int mouse_injetar(const struct vmouse_evento *evento);

void mouse_get_state(struct vmouse_estado *estado);

ssize_t mouse_ler(void *destino, size_t capacidade);

void mouse_count_open(void);

void mouse_count_erro(void);

#endif
