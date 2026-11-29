#include "ponteiro.h"

#include <errno.h>
#include <fcntl.h>
#include <linux/uinput.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int g_fd = -1;
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;

static int configurar_eixo(int fd, int eixo, int maximo)
{
    struct uinput_abs_setup config;

    memset(&config, 0, sizeof(config));
    config.code = (uint16_t)eixo;
    config.absinfo.maximum = maximo;
    if (ioctl(fd, UI_SET_ABSBIT, eixo) < 0 || ioctl(fd, UI_ABS_SETUP, &config) < 0)
        return -errno;
    return 0;
}

static int configurar(int fd, int largura, int altura)
{
    struct uinput_setup config;
    int resultado;

    if (ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0 || ioctl(fd, UI_SET_KEYBIT, BTN_LEFT) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_ABS) < 0)
        return -errno;
    resultado = configurar_eixo(fd, ABS_X, largura - 1);
    if (resultado == 0)
        resultado = configurar_eixo(fd, ABS_Y, altura - 1);
    if (resultado < 0)
        return resultado;

    memset(&config, 0, sizeof(config));
    config.id.bustype = BUS_VIRTUAL;
    config.id.vendor = 0x1d6b;
    config.id.product = 0x0104;
    strncpy(config.name, "vmouse (CUSE)", sizeof(config.name) - 1);

    if (ioctl(fd, UI_DEV_SETUP, &config) < 0 || ioctl(fd, UI_DEV_CREATE) < 0)
        return -errno;
    return 0;
}

int ponteiro_abrir(int largura, int altura)
{
    int resultado = 0;

    pthread_mutex_lock(&g_lock);
    if (g_fd < 0) {
        int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK);

        if (fd < 0) {
            resultado = -errno;
        } else {
            resultado = configurar(fd, largura, altura);
            if (resultado == 0)
                g_fd = fd;
            else
                close(fd);
        }
    }
    pthread_mutex_unlock(&g_lock);
    return resultado;
}

static void preencher(struct input_event *evento, int tipo, int codigo, int valor)
{
    memset(evento, 0, sizeof(*evento));
    evento->type = (uint16_t)tipo;
    evento->code = (uint16_t)codigo;
    evento->value = valor;
}

void ponteiro_enviar(int x, int y, int botao)
{
    struct input_event eventos[4];
    size_t n = 0;

    preencher(&eventos[n++], EV_ABS, ABS_X, x);
    preencher(&eventos[n++], EV_ABS, ABS_Y, y);
    if (botao >= 0)
        preencher(&eventos[n++], EV_KEY, BTN_LEFT, botao);
    preencher(&eventos[n++], EV_SYN, SYN_REPORT, 0);

    pthread_mutex_lock(&g_lock);
    if (g_fd >= 0) {
        /* Perder um movimento do ponteiro real nao afeta o /dev/vmouse. */
        ssize_t escritos = write(g_fd, eventos, n * sizeof(eventos[0]));
        (void)escritos;
    }
    pthread_mutex_unlock(&g_lock);
}

void ponteiro_fechar(void)
{
    pthread_mutex_lock(&g_lock);
    if (g_fd >= 0) {
        ioctl(g_fd, UI_DEV_DESTROY);
        close(g_fd);
        g_fd = -1;
    }
    pthread_mutex_unlock(&g_lock);
}
