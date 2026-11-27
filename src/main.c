#include <stdio.h>
#include <string.h>

#include "controle.h"
#include "device.h"
#include "log.h"
#include "operations.h"

static void ajustar_nivel_de_log(int argc, char *argv[])
{
    int i;

    log_iniciar("vbuf");

    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-d") == 0 || strcmp(argv[i], "--debug") == 0) {
            log_definir_nivel(NIVEL_DEBUG);
            return;
        }
    }
}

int main(int argc, char *argv[])
{
    const char *dev_info[] = { "DEVNAME=vbuf" };
    struct cuse_info ci;
    int ret;

    ajustar_nivel_de_log(argc, argv);
    if (controle_configurar(&argc, argv) != 0)
        return 2;

    memset(&ci, 0, sizeof(ci));
    ci.dev_info_argc = 1;
    ci.dev_info_argv = dev_info;

    if (device_init() != 0) {
        log_erro("falha ao inicializar o estado do dispositivo");
        return 1;
    }

    log_info("registrando /dev/vbuf (capacidade %d bytes)", VBUF_CAPACIDADE);

    ret = cuse_lowlevel_main(argc, argv, &ci, &vbuf_ops, NULL);

    if (ret != 0)
        log_erro("loop CUSE terminou com erro (%d)", ret);
    else
        log_info("daemon encerrado");

    device_destroy();
    return ret;
}
