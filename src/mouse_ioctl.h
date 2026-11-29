#ifndef VMOUSE_IOCTL_H
#define VMOUSE_IOCTL_H

#include <stdint.h>
#include <sys/ioctl.h>

#include "daemon_info.h"

#define VMOUSE_LARGURA 800
#define VMOUSE_ALTURA  600

#define VMOUSE_FILA 256

#define VMOUSE_INTERVALO_MS 25

typedef enum {
    VMOUSE_PAUSADO = 0,
    VMOUSE_ATIVO = 1
} vmouse_modo_t;

struct vmouse_estado {
    int32_t x;
    int32_t y;
    int32_t botoes;
    int32_t modo;
    uint32_t fila;
    uint32_t ponteiro_real;
    uint64_t gerados;
    uint64_t lidos;
    uint64_t descartados;
    uint64_t reads;
};

struct vmouse_evento {
    int32_t dx;
    int32_t dy;
    int32_t botao;
    int32_t reservado;
};

#define VMOUSE_IOCTL_MAGIC 'M'

#define VMOUSE_GET_STATE _IOR(VMOUSE_IOCTL_MAGIC, 1, struct vmouse_estado)
#define VMOUSE_SET_MODE  _IOW(VMOUSE_IOCTL_MAGIC, 2, int)
#define VMOUSE_GET_MODE  _IOR(VMOUSE_IOCTL_MAGIC, 3, int)
#define VMOUSE_RESET     _IO(VMOUSE_IOCTL_MAGIC, 4)
#define VMOUSE_INJECT    _IOW(VMOUSE_IOCTL_MAGIC, 5, struct vmouse_evento)
#define VMOUSE_SHUTDOWN  _IO(VMOUSE_IOCTL_MAGIC, 6)
#define VMOUSE_GET_INFO  _IOR(VMOUSE_IOCTL_MAGIC, 7, struct vdaemon_info)
#define VMOUSE_SET_REAL  _IOW(VMOUSE_IOCTL_MAGIC, 8, int)

#endif
