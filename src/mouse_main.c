#include <stdio.h>
#include <string.h>

#include "controle.h"
#include "log.h"
#include "mouse.h"
#include "mouse_ops.h"

static void ajustar_nivel_de_log(int argc, char *argv[])
{
    int i;

    log_iniciar("vmouse");

    for (i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-d") == 0 || strcmp(argv[i], "--debug") == 0) {
            log_definir_nivel(NIVEL_DEBUG);
            return;
        }
    }
}

int main(int argc, char *argv[])
{
    const char *dev_info[] = { "DEVNAME=vmouse" };
    struct cuse_info ci;
    int ret;

    ajustar_nivel_de_log(argc, argv);
    if (controle_configurar(&argc, argv) != 0)
        return 2;

    memset(&ci, 0, sizeof(ci));
    ci.dev_info_argc = 1;
    ci.dev_info_argv = dev_info;

    if (mouse_init() != 0) {
        log_erro("falha ao inicializar o estado do mouse");
        return 1;
    }
    /* O gerador e iniciado no callback init (ver mouse_ops.c), depois do fork. */
    log_info("registrando /dev/vmouse (area %dx%d, fila %d, periodo %d ms)",
             VMOUSE_LARGURA, VMOUSE_ALTURA, VMOUSE_FILA, VMOUSE_INTERVALO_MS);

    ret = cuse_lowlevel_main(argc, argv, &ci, &vmouse_ops, NULL);

    if (ret != 0)
        log_erro("loop CUSE terminou com erro (%d)", ret);
    else
        log_info("daemon encerrado");

    mouse_destroy();
    return ret;
}
