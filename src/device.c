#include "device.h"

#include <errno.h>
#include <pthread.h>
#include <string.h>

typedef struct {
    char buffer[VBUF_CAPACIDADE];
    size_t tamanho;
    vbuf_modo_t modo;
    struct vbuf_stats stats;
    pthread_mutex_t lock;
} device_state_t;

static device_state_t g_device;

int device_init(void)
{
    memset(&g_device, 0, sizeof(g_device));
    g_device.modo = MODO_ONLINE;
    return pthread_mutex_init(&g_device.lock, NULL) == 0 ? 0 : -1;
}

void device_destroy(void)
{
    pthread_mutex_destroy(&g_device.lock);
}

static int erro_de_modo(void)
{
    if (g_device.modo == MODO_OFFLINE)
        return -ENODEV;
    if (g_device.modo == MODO_SUSPENSO)
        return -EAGAIN;
    return 0;
}

static ssize_t falhar(int erro)
{
    g_device.stats.error_count++;
    pthread_mutex_unlock(&g_device.lock);
    return erro;
}

ssize_t device_write(const char *dados, size_t tamanho)
{
    pthread_mutex_lock(&g_device.lock);

    int erro = erro_de_modo();
    if (erro)
        return falhar(erro);
    if (tamanho > VBUF_CAPACIDADE - g_device.tamanho)
        return falhar(-ENOSPC);

    /* Sempre ao final: o CUSE envia offset 0. */
    memcpy(g_device.buffer + g_device.tamanho, dados, tamanho);
    g_device.tamanho += tamanho;
    g_device.stats.write_count++;
    g_device.stats.bytes_written += tamanho;

    pthread_mutex_unlock(&g_device.lock);
    return (ssize_t)tamanho;
}

ssize_t device_read(char *destino, size_t tamanho, size_t *posicao)
{
    pthread_mutex_lock(&g_device.lock);

    int erro = erro_de_modo();
    if (erro)
        return falhar(erro);

    size_t inicio = *posicao < g_device.tamanho ? *posicao : g_device.tamanho;
    size_t disponivel = g_device.tamanho - inicio;
    size_t lidos = tamanho < disponivel ? tamanho : disponivel;

    memcpy(destino, g_device.buffer + inicio, lidos);

    *posicao = inicio + lidos;
    g_device.stats.read_count++;
    g_device.stats.bytes_read += lidos;

    pthread_mutex_unlock(&g_device.lock);
    return (ssize_t)lidos;
}

void device_reset(void)
{
    pthread_mutex_lock(&g_device.lock);
    memset(g_device.buffer, 0, sizeof(g_device.buffer));
    g_device.tamanho = 0;
    pthread_mutex_unlock(&g_device.lock);
}

static size_t fim_da_linha_locked(size_t inicio)
{
    const char *quebra = memchr(g_device.buffer + inicio, '\n', g_device.tamanho - inicio);
    return quebra != NULL ? (size_t)(quebra - g_device.buffer) + 1 : g_device.tamanho;
}

ssize_t device_clear_line(uint32_t linha)
{
    pthread_mutex_lock(&g_device.lock);

    int erro = erro_de_modo();
    if (erro)
        return falhar(erro);

    size_t inicio = 0;
    for (uint32_t i = 1; i < linha && inicio < g_device.tamanho; i++)
        inicio = fim_da_linha_locked(inicio);
    if (linha == 0 || inicio >= g_device.tamanho)
        return falhar(-EINVAL);

    size_t fim = fim_da_linha_locked(inicio);
    size_t removidos = fim - inicio;

    memmove(g_device.buffer + inicio, g_device.buffer + fim, g_device.tamanho - fim);
    g_device.tamanho -= removidos;
    memset(g_device.buffer + g_device.tamanho, 0, removidos);

    pthread_mutex_unlock(&g_device.lock);
    return (ssize_t)removidos;
}

static int transicao_valida(vbuf_modo_t de, vbuf_modo_t para)
{
    if (de == para || para == MODO_ONLINE)
        return 1;
    return de == MODO_ONLINE || (de == MODO_SUSPENSO && para == MODO_OFFLINE);
}

int device_set_mode(int modo)
{
    pthread_mutex_lock(&g_device.lock);

    if (modo < MODO_OFFLINE || modo > MODO_SUSPENSO)
        return (int)falhar(-EINVAL);
    if (!transicao_valida(g_device.modo, (vbuf_modo_t)modo))
        return (int)falhar(-EPERM);

    g_device.modo = (vbuf_modo_t)modo;
    pthread_mutex_unlock(&g_device.lock);
    return 0;
}

int device_get_mode(void)
{
    pthread_mutex_lock(&g_device.lock);
    int modo = (int)g_device.modo;
    pthread_mutex_unlock(&g_device.lock);
    return modo;
}

uint64_t device_get_size(void)
{
    pthread_mutex_lock(&g_device.lock);
    uint64_t tamanho = g_device.tamanho;
    pthread_mutex_unlock(&g_device.lock);
    return tamanho;
}

void device_get_stats(struct vbuf_stats *stats)
{
    pthread_mutex_lock(&g_device.lock);
    *stats = g_device.stats;
    stats->tamanho = g_device.tamanho;
    stats->modo = (int32_t)g_device.modo;
    pthread_mutex_unlock(&g_device.lock);
}

const char *device_nome_modo(int modo)
{
    switch (modo) {
    case MODO_OFFLINE:
        return "OFFLINE";
    case MODO_ONLINE:
        return "ONLINE";
    case MODO_SUSPENSO:
        return "SUSPENSO";
    }
    return "DESCONHECIDO";
}

static void incrementar(uint64_t *contador)
{
    pthread_mutex_lock(&g_device.lock);
    (*contador)++;
    pthread_mutex_unlock(&g_device.lock);
}

void device_count_open(void)
{
    incrementar(&g_device.stats.open_count);
}

void device_count_ioctl(void)
{
    incrementar(&g_device.stats.ioctl_count);
}

void device_count_error(void)
{
    incrementar(&g_device.stats.error_count);
}
