#ifndef VMOUSE_H
#define VMOUSE_H

#include <linux/input.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#include "mouse_ioctl.h"

/*
 * Ponteiro real: recebe, fora do lock, a posicao (x, y) depois de cada mudanca.
 * botao vale 0/1, ou MOUSE_BOTAO_MANTER quando o botao nao deve ser alterado.
 */
#define MOUSE_BOTAO_MANTER (-1)
typedef void (*mouse_espelho_t)(int x, int y, int botao);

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

void mouse_definir_espelho(mouse_espelho_t espelho);

#endif
