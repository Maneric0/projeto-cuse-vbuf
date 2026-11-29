#ifndef TECLADO_H
#define TECLADO_H

/*
 * Vigia os teclados (/dev/input/event*, so leitura e sem exclusividade: as
 * teclas continuam chegando aos programas) e chama ao_atalho uma vez quando
 * Ctrl+C e pressionado. Precisa de root. Devolve quantos teclados foram abertos.
 */
int teclado_iniciar(void (*ao_atalho)(void));

/* Nao pode ser chamada de dentro de ao_atalho. */
void teclado_parar(void);

#endif
