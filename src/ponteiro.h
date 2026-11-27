#ifndef PONTEIRO_H
#define PONTEIRO_H

#include <linux/input.h>
#include <stddef.h>

/*
 * Ponteiro real: um dispositivo de entrada criado pelo /dev/uinput. O kernel o
 * trata como um mouse de verdade, entao o ambiente grafico move o ponteiro com
 * os mesmos eventos que o /dev/vmouse entrega no read.
 */

/* 0 se o dispositivo foi criado (ou ja existia), -errno se nao. */
int ponteiro_abrir(void);

void ponteiro_enviar(const struct input_event *eventos, size_t n);

void ponteiro_fechar(void);

#endif
