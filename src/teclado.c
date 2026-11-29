#include "teclado.h"

#include <fcntl.h>
#include <linux/input.h>
#include <poll.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#define MAX_TECLADOS 8
#define MAX_EVENTOS 32
#define BITS_LONG (8 * sizeof(unsigned long))

static struct pollfd g_teclados[MAX_TECLADOS];
static int g_n;
static void (*g_ao_atalho)(void);
static pthread_t g_thread;
static int g_criada;
static int g_parar;
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;   /* g_parar */
static pthread_mutex_t g_ciclo = PTHREAD_MUTEX_INITIALIZER;  /* iniciar/parar */

static int tem_tecla(const unsigned long *bits, int tecla)
{
    return (int)((bits[tecla / BITS_LONG] >> (tecla % BITS_LONG)) & 1UL);
}

static int eh_teclado(int fd)
{
    unsigned long teclas[KEY_MAX / BITS_LONG + 1];

    memset(teclas, 0, sizeof(teclas));
    if (ioctl(fd, EVIOCGBIT(EV_KEY, sizeof(teclas)), teclas) < 0)
        return 0;
    return tem_tecla(teclas, KEY_C) && tem_tecla(teclas, KEY_LEFTCTRL);
}

static void abrir_teclados(void)
{
    char caminho[32];
    int i;

    g_n = 0;
    for (i = 0; i < MAX_EVENTOS && g_n < MAX_TECLADOS; i++) {
        int fd;

        snprintf(caminho, sizeof(caminho), "/dev/input/event%d", i);
        fd = open(caminho, O_RDONLY | O_NONBLOCK);
        if (fd < 0)
            continue;
        if (!eh_teclado(fd)) {
            close(fd);
            continue;
        }
        g_teclados[g_n].fd = fd;
        g_teclados[g_n].events = POLLIN;
        g_n++;
    }
}

static void fechar_teclados(void)
{
    int i;

    for (i = 0; i < g_n; i++)
        if (g_teclados[i].fd >= 0)
            close(g_teclados[i].fd);
    g_n = 0;
}

static int deve_parar(void)
{
    int parar;

    pthread_mutex_lock(&g_lock);
    parar = g_parar;
    pthread_mutex_unlock(&g_lock);
    return parar;
}

/* 1 quando o Ctrl+C foi pressionado. */
static int ler_teclas(int fd, int *ctrl)
{
    struct input_event evento;

    while (read(fd, &evento, sizeof(evento)) == (ssize_t)sizeof(evento)) {
        if (evento.type != EV_KEY)
            continue;
        if (evento.code == KEY_LEFTCTRL || evento.code == KEY_RIGHTCTRL)
            *ctrl = evento.value != 0;
        else if (evento.code == KEY_C && evento.value == 1 && *ctrl)
            return 1;
    }
    return 0;
}

static void *vigiar(void *arg)
{
    int ctrl = 0;
    int i;

    (void)arg;
    while (!deve_parar()) {
        if (poll(g_teclados, (nfds_t)g_n, 200) <= 0)
            continue;
        for (i = 0; i < g_n; i++) {
            if (g_teclados[i].revents & (POLLERR | POLLHUP | POLLNVAL)) {
                close(g_teclados[i].fd);
                g_teclados[i].fd = -1;  /* teclado removido: o poll passa a ignorar */
            } else if ((g_teclados[i].revents & POLLIN) &&
                       ler_teclas(g_teclados[i].fd, &ctrl)) {
                g_ao_atalho();
                return NULL;
            }
        }
    }
    return NULL;
}

static void encerrar_locked(void)
{
    if (!g_criada)
        return;
    pthread_mutex_lock(&g_lock);
    g_parar = 1;
    pthread_mutex_unlock(&g_lock);
    pthread_join(g_thread, NULL);
    fechar_teclados();
    g_criada = 0;
}

int teclado_iniciar(void (*ao_atalho)(void))
{
    int n;

    pthread_mutex_lock(&g_ciclo);
    encerrar_locked();
    g_ao_atalho = ao_atalho;
    g_parar = 0;
    abrir_teclados();
    if (g_n > 0 && pthread_create(&g_thread, NULL, vigiar, NULL) == 0)
        g_criada = 1;
    else
        fechar_teclados();
    n = g_n;
    pthread_mutex_unlock(&g_ciclo);
    return n;
}

void teclado_parar(void)
{
    pthread_mutex_lock(&g_ciclo);
    encerrar_locked();
    pthread_mutex_unlock(&g_ciclo);
}
