#ifndef IOCTL_CMDS_H
#define IOCTL_CMDS_H

#include <stdint.h>
#include <sys/ioctl.h>

#include "daemon_info.h"

#define VBUF_CAPACIDADE 4096
#define VBUF_IOCTL_MAGIC 'V'

typedef enum {
    MODO_OFFLINE = 0,
    MODO_ONLINE = 1,
    MODO_SUSPENSO = 2
} vbuf_modo_t;

struct vbuf_stats {
    uint64_t open_count;
    uint64_t read_count;
    uint64_t write_count;
    uint64_t ioctl_count;
    uint64_t error_count;
    uint64_t bytes_read;
    uint64_t bytes_written;
    uint64_t tamanho;
    int32_t modo;
};

#define VBUF_RESET     _IO(VBUF_IOCTL_MAGIC, 1)
#define VBUF_GET_STATS _IOR(VBUF_IOCTL_MAGIC, 2, struct vbuf_stats)
#define VBUF_SET_MODE  _IOW(VBUF_IOCTL_MAGIC, 3, int)
#define VBUF_GET_MODE  _IOR(VBUF_IOCTL_MAGIC, 4, int)
#define VBUF_GET_SIZE  _IOR(VBUF_IOCTL_MAGIC, 5, uint64_t)
#define VBUF_SHUTDOWN  _IO(VBUF_IOCTL_MAGIC, 6)
#define VBUF_GET_INFO  _IOR(VBUF_IOCTL_MAGIC, 7, struct vdaemon_info)
#define VBUF_CLEAR_LINE _IOW(VBUF_IOCTL_MAGIC, 8, uint32_t)  /* linha a partir de 1 */

#endif
