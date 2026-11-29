#ifndef PONTEIRO_H
#define PONTEIRO_H

/*
 * Ponteiro real: um dispositivo de entrada criado pelo /dev/uinput. E um mouse
 * absoluto (como o tablet USB das VMs): a area largura x altura do vmouse e
 * mapeada na tela inteira, entao o ponteiro do sistema fica sempre no mesmo
 * ponto que o vmouse.
 */

/* 0 se o dispositivo foi criado (ou ja existia), -errno se nao. */
int ponteiro_abrir(int largura, int altura);

/* botao < 0 mantem o botao como esta. */
void ponteiro_enviar(int x, int y, int botao);

void ponteiro_fechar(void);

#endif
