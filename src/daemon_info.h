#ifndef VDAEMON_INFO_H
#define VDAEMON_INFO_H

#include <stdint.h>

/*
 * Informacoes do processo daemon, comuns ao vbuf e ao vmouse
 * (ioctls VBUF_GET_INFO e VMOUSE_GET_INFO). 24 bytes.
 */
struct vdaemon_info {
    int32_t pid;
    uint32_t dono_uid;       /* uid que pode pedir SHUTDOWN, alem do root */
    uint32_t tempo_limite;   /* segundos (-t); 0 = sem limite */
    uint32_t tempo_restante; /* segundos ate o encerramento automatico */
    uint64_t ativo_ha;       /* segundos desde o init da sessao CUSE */
};

#endif
