#include <stdio.h>
#include <string.h>

#include "device.h"
#include "operations.h"

int main(int argc, char *argv[])
{
    const char *dev_info[] = { "DEVNAME=vbuf" };
    struct cuse_info ci;

    memset(&ci, 0, sizeof(ci));
    ci.dev_info_argc = 1;
    ci.dev_info_argv = dev_info;

    if (device_init() != 0) {
        fprintf(stderr, "vbuf: falha ao inicializar o dispositivo\n");
        return 1;
    }

    fprintf(stderr, "[vbuf] registrando /dev/vbuf (capacidade %d bytes)\n", VBUF_CAPACIDADE);
    int ret = cuse_lowlevel_main(argc, argv, &ci, &vbuf_ops, NULL);

    device_destroy();
    return ret;
}
