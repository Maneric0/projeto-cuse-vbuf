#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "ioctl_cmds.h"
#include "mouse_ioctl.h"

#define REPETICOES 10000
#define AQUECIMENTO 100

static const size_t tamanhos[] = { 1, 64, 512, 4096 };
#define N_TAMANHOS (sizeof(tamanhos) / sizeof(tamanhos[0]))

static const char *dev_vbuf = "/dev/vbuf";
static const char *dev_mouse = "/dev/vmouse";

static FILE *csv;
static long amostras[REPETICOES];
static char dados[VBUF_CAPACIDADE];

static void morrer(const char *operacao)
{
    fprintf(stderr, "%s: %s\n", operacao, strerror(errno));
    exit(1);
}

static int abrir(const char *caminho, int flags)
{
    int fd = open(caminho, flags);
    if (fd < 0)
        morrer(caminho);
    return fd;
}

static long agora_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000L + t.tv_nsec;
}

static int comparar(const void *a, const void *b)
{
    long x = *(const long *)a, y = *(const long *)b;
    return (x > y) - (x < y);
}

static void registrar(const char *operacao, size_t tamanho)
{
    long ordenadas[REPETICOES];
    double soma = 0;
    int i;

    for (i = 0; i < REPETICOES; i++) {
        fprintf(csv, "%s,%zu,%ld\n", operacao, tamanho, amostras[i]);
        soma += (double)amostras[i];
        ordenadas[i] = amostras[i];
    }
    qsort(ordenadas, REPETICOES, sizeof(long), comparar);

    double mediana = (ordenadas[REPETICOES / 2 - 1] + ordenadas[REPETICOES / 2]) / 2.0;
    long p99 = ordenadas[(REPETICOES * 99 + 99) / 100 - 1];
    printf("%-20s %6zu %12.1f %12.1f %10ld\n", operacao, tamanho,
           soma / REPETICOES, mediana, p99);
}

static void vbuf_ioctl(int fd, unsigned long cmd, void *arg, const char *nome)
{
    if (ioctl(fd, cmd, arg) < 0)
        morrer(nome);
}

static void medir_vbuf_write(size_t tamanho)
{
    int fd = abrir(dev_vbuf, O_RDWR);
    size_t ocupado = VBUF_CAPACIDADE;
    int i;

    for (i = -AQUECIMENTO; i < REPETICOES; i++) {
        if (ocupado + tamanho > VBUF_CAPACIDADE) {
            vbuf_ioctl(fd, VBUF_RESET, NULL, "VBUF_RESET");
            ocupado = 0;
        }
        long inicio = agora_ns();
        ssize_t n = write(fd, dados, tamanho);
        long fim = agora_ns();
        if (n != (ssize_t)tamanho)
            morrer("write /dev/vbuf");
        ocupado += tamanho;
        if (i >= 0)
            amostras[i] = fim - inicio;
    }
    vbuf_ioctl(fd, VBUF_RESET, NULL, "VBUF_RESET");
    close(fd);
    registrar("vbuf_write", tamanho);
}

static void medir_vbuf_read(size_t tamanho)
{
    char destino[VBUF_CAPACIDADE];
    int fd = abrir(dev_vbuf, O_RDWR);
    size_t cursor = 0;
    int i;

    vbuf_ioctl(fd, VBUF_RESET, NULL, "VBUF_RESET");
    if (write(fd, dados, VBUF_CAPACIDADE) != VBUF_CAPACIDADE)
        morrer("write /dev/vbuf");

    for (i = -AQUECIMENTO; i < REPETICOES; i++) {
        if (cursor + tamanho > VBUF_CAPACIDADE) {
            close(fd);
            fd = abrir(dev_vbuf, O_RDWR);
            cursor = 0;
        }
        long inicio = agora_ns();
        ssize_t n = read(fd, destino, tamanho);
        long fim = agora_ns();
        if (n != (ssize_t)tamanho)
            morrer("read /dev/vbuf");
        cursor += tamanho;
        if (i >= 0)
            amostras[i] = fim - inicio;
    }
    vbuf_ioctl(fd, VBUF_RESET, NULL, "VBUF_RESET");
    close(fd);
    registrar("vbuf_read", tamanho);
}

static void medir_vbuf_ioctl(unsigned long cmd, size_t tamanho, const char *nome)
{
    char saida[sizeof(struct vbuf_stats)];
    int fd = abrir(dev_vbuf, O_RDWR);
    int i;

    for (i = -AQUECIMENTO; i < REPETICOES; i++) {
        long inicio = agora_ns();
        int ret = ioctl(fd, cmd, saida);
        long fim = agora_ns();
        if (ret < 0)
            morrer(nome);
        if (i >= 0)
            amostras[i] = fim - inicio;
    }
    close(fd);
    registrar(nome, tamanho);
}

static void medir_vmouse_read(void)
{
    struct input_event eventos[3];
    struct vmouse_evento injecao;
    int fd = abrir(dev_mouse, O_RDWR);
    int modo_anterior, pausado = VMOUSE_PAUSADO;
    int i;

    if (ioctl(fd, VMOUSE_GET_MODE, &modo_anterior) < 0)
        morrer("VMOUSE_GET_MODE");
    if (ioctl(fd, VMOUSE_SET_MODE, &pausado) < 0)
        morrer("VMOUSE_SET_MODE");
    if (ioctl(fd, VMOUSE_RESET) < 0)
        morrer("VMOUSE_RESET");

    memset(&injecao, 0, sizeof(injecao));
    for (i = -AQUECIMENTO; i < REPETICOES; i++) {
        injecao.dx = injecao.dy = (i % 2) ? -1 : 1;
        if (ioctl(fd, VMOUSE_INJECT, &injecao) < 0)
            morrer("VMOUSE_INJECT");
        long inicio = agora_ns();
        ssize_t n = read(fd, eventos, sizeof(eventos));
        long fim = agora_ns();
        if (n != (ssize_t)sizeof(eventos))
            morrer("read /dev/vmouse");
        if (i >= 0)
            amostras[i] = fim - inicio;
    }

    if (ioctl(fd, VMOUSE_RESET) < 0)
        morrer("VMOUSE_RESET");
    if (ioctl(fd, VMOUSE_SET_MODE, &modo_anterior) < 0)
        morrer("VMOUSE_SET_MODE");
    close(fd);
    registrar("vmouse_read", sizeof(eventos));
}

static void medir_referencia(const char *caminho, int escrita, const char *nome, size_t tamanho)
{
    char destino[VBUF_CAPACIDADE];
    int fd = abrir(caminho, escrita ? O_WRONLY : O_RDONLY);
    int i;

    for (i = -AQUECIMENTO; i < REPETICOES; i++) {
        long inicio = agora_ns();
        ssize_t n = escrita ? write(fd, dados, tamanho) : read(fd, destino, tamanho);
        long fim = agora_ns();
        if (n != (ssize_t)tamanho)
            morrer(caminho);
        if (i >= 0)
            amostras[i] = fim - inicio;
    }
    close(fd);
    registrar(nome, tamanho);
}

int main(int argc, char *argv[])
{
    const char *saida = argc > 1 ? argv[1] : "docs/metricas.csv";
    int modo = MODO_ONLINE;
    size_t t;

    memset(dados, 'x', sizeof(dados));

    int fd = abrir(dev_vbuf, O_RDWR);
    vbuf_ioctl(fd, VBUF_SET_MODE, &modo, "VBUF_SET_MODE");
    close(fd);

    csv = fopen(saida, "w");
    if (csv == NULL)
        morrer(saida);
    fprintf(csv, "operacao,tamanho,latencia_ns\n");

    printf("%d repeticoes por caso (%d de aquecimento descartadas), latencia em ns\n\n",
           REPETICOES, AQUECIMENTO);
    printf("%-20s %6s %12s %12s %10s\n", "operacao", "bytes", "media", "mediana", "p99");

    for (t = 0; t < N_TAMANHOS; t++)
        medir_vbuf_write(tamanhos[t]);
    for (t = 0; t < N_TAMANHOS; t++)
        medir_vbuf_read(tamanhos[t]);
    medir_vbuf_ioctl(VBUF_GET_STATS, sizeof(struct vbuf_stats), "vbuf_ioctl_get_stats");
    medir_vbuf_ioctl(VBUF_GET_MODE, sizeof(int), "vbuf_ioctl_get_mode");
    medir_vbuf_ioctl(VBUF_GET_SIZE, sizeof(uint64_t), "vbuf_ioctl_get_size");
    medir_vmouse_read();
    for (t = 0; t < N_TAMANHOS; t++)
        medir_referencia("/dev/null", 1, "null_write", tamanhos[t]);
    for (t = 0; t < N_TAMANHOS; t++)
        medir_referencia("/dev/zero", 0, "zero_read", tamanhos[t]);

    if (fclose(csv) != 0)
        morrer(saida);
    printf("\namostras gravadas em %s\n", saida);
    return 0;
}
