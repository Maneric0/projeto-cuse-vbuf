#ifndef CONTROLE_H
#define CONTROLE_H

#include <cuse_lowlevel.h>

#include "daemon_info.h"

/*
 * Encerramento controlado dos daemons, compartilhado pelo vbuf e pelo vmouse:
 * tempo maximo de execucao (-t <segundos>) e ioctl de SHUTDOWN.
 */

/*
 * Le e remove de argv as opcoes -t <s>, --tempo <s> e --tempo=<s> (o
 * cuse_lowlevel_main recusaria opcoes desconhecidas). Tambem registra o dono
 * do daemon (SUDO_UID, ou o uid real). Retorna 0, ou -1 se o valor for invalido.
 */
int controle_configurar(int *argc, char *argv[]);

/* Chamado no callback init, depois do fork do fuse_daemonize: arma o alarme. */
void controle_iniciar(void);

void controle_info(struct vdaemon_info *info);

/* 0 se quem fez a requisicao pode encerrar o daemon (root ou dono), -EPERM se nao. */
int controle_autorizar_encerramento(fuse_req_t req);

/* Envia SIGTERM ao proprio processo; o libfuse encerra o loop CUSE. */
void controle_encerrar(void);

#endif
