#include "ponteiro.h"

#include <errno.h>
#include <fcntl.h>
#include <linux/uinput.h>
#include <pthread.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int g_fd = -1;
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;

static int configurar(int fd)
{
    struct uinput_setup config;

    if (ioctl(fd, UI_SET_EVBIT, EV_KEY) < 0 || ioctl(fd, UI_SET_KEYBIT, BTN_LEFT) < 0 ||
        ioctl(fd, UI_SET_EVBIT, EV_REL) < 0 || ioctl(fd, UI_SET_RELBIT, REL_X) < 0 ||
        ioctl(fd, UI_SET_RELBIT, REL_Y) < 0)
        return -errno;

    memset(&config, 0, sizeof(config));
    config.id.bustype = BUS_VIRTUAL;
    config.id.vendor = 0x1d6b;
    config.id.product = 0x0104;
    strncpy(config.name, "vmouse (CUSE)", sizeof(config.name) - 1);

    if (ioctl(fd, UI_DEV_SETUP, &config) < 0 || ioctl(fd, UI_DEV_CREATE) < 0)
        return -errno;
    return 0;
}

int ponteiro_abrir(void)
{
    int resultado = 0;

    pthread_mutex_lock(&g_lock);
    if (g_fd < 0) {
        int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK);

        if (fd < 0) {
            resultado = -errno;
        } else {
            resultado = configurar(fd);
            if (resultado == 0)
                g_fd = fd;
            else
                close(fd);
        }
    }
    pthread_mutex_unlock(&g_lock);
    return resultado;
}

void ponteiro_enviar(const struct input_event *eventos, size_t n)
{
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
