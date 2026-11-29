#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <time.h>
#include <unistd.h>

#include "mouse_ioctl.h"

#define COLUNAS 40
#define LINHAS 15

static const char *caminho = "/dev/vmouse";

static const char *nome_modo(int modo)
{
    return modo == VMOUSE_ATIVO ? "ATIVO" : "PAUSADO";
}

static int abrir(int flags)
{
    int fd = open(caminho, flags);
    if (fd < 0)
        fprintf(stderr, "%s: %s\n", caminho, strerror(errno));
    return fd;
}

static int executar_ioctl(unsigned long cmd, void *arg, const char *nome)
{
    int fd = abrir(O_RDWR);
    int ret;
    int erro;

    if (fd < 0)
        return 1;

    ret = ioctl(fd, cmd, arg);
    erro = errno;
    close(fd);
    errno = erro;

    if (ret < 0) {
        fprintf(stderr, "%s: %s\n", nome, strerror(errno));
        return 1;
    }
    return 0;
}

static int cmd_state(void)
{
    struct vmouse_estado e;

    if (executar_ioctl(VMOUSE_GET_STATE, &e, "VMOUSE_GET_STATE"))
        return 1;

    printf("x=%d y=%d botoes=%d modo=%s fila=%u gerados=%llu lidos=%llu "
           "descartados=%llu reads=%llu real=%u\n",
           e.x, e.y, e.botoes, nome_modo(e.modo), e.fila,
           (unsigned long long)e.gerados, (unsigned long long)e.lidos,
           (unsigned long long)e.descartados, (unsigned long long)e.reads,
           (unsigned)e.ponteiro_real);
    return 0;
}

static int cmd_mode(int modo)
{
    if (executar_ioctl(VMOUSE_SET_MODE, &modo, "VMOUSE_SET_MODE"))
        return 1;
    printf("modo %s\n", nome_modo(modo));
    return 0;
}

static int cmd_real(int ligar)
{
    if (executar_ioctl(VMOUSE_SET_REAL, &ligar, "VMOUSE_SET_REAL"))
        return 1;
    printf("ponteiro real %s\n", ligar ? "ligado (Ctrl+C no teclado desliga)" : "desligado");
    return 0;
}

static int cmd_inject(int dx, int dy, int botao)
{
    struct vmouse_evento evento;

    memset(&evento, 0, sizeof(evento));
    evento.dx = dx;
    evento.dy = dy;
    evento.botao = botao;

    if (executar_ioctl(VMOUSE_INJECT, &evento, "VMOUSE_INJECT"))
        return 1;
    printf("injetado dx=%d dy=%d botao=%d\n", dx, dy, botao);
    return 0;
}

static int cmd_dump(int n)
{
    struct input_event eventos[32];
    int fd = abrir(O_RDONLY | O_NONBLOCK);
    int total = 0;
    int tentativas = 0;

    if (fd < 0)
        return 1;

    while (total < n) {
        int restante = n - total;
        int lote = restante < 32 ? restante : 32;
        ssize_t bytes = read(fd, eventos, (size_t)lote * sizeof(eventos[0]));
        size_t i;

        if (bytes < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) {
                struct timespec pausa = { 0, 10 * 1000 * 1000L };

                if (++tentativas >= 100)
                    break;
                nanosleep(&pausa, NULL);
                continue;
            }
            fprintf(stderr, "read: %s\n", strerror(errno));
            close(fd);
            return 1;
        }

        for (i = 0; i < (size_t)bytes / sizeof(eventos[0]) && total < n; i++) {
            printf("type=%u code=%u value=%d\n", (unsigned)eventos[i].type,
                   (unsigned)eventos[i].code, (int)eventos[i].value);
            total++;
        }
        tentativas = 0;
    }

    close(fd);
    return total == n ? 0 : 1;
}

static void aplicar_evento(const struct input_event *evento, int *x, int *y,
                           int *botoes)
{
    if (evento->type == EV_REL) {
        if (evento->code == REL_X)
            *x += evento->value;
        else if (evento->code == REL_Y)
            *y += evento->value;

        if (*x < 0)
            *x = 0;
        if (*x >= VMOUSE_LARGURA)
            *x = VMOUSE_LARGURA - 1;
        if (*y < 0)
            *y = 0;
        if (*y >= VMOUSE_ALTURA)
            *y = VMOUSE_ALTURA - 1;
    } else if (evento->type == EV_KEY && evento->code == BTN_LEFT) {
        *botoes = evento->value ? 1 : 0;
    }
}

static void desenhar(int x, int y, int botoes, unsigned long long lidos)
{
    char tela[LINHAS][COLUNAS + 1];
    int linha, coluna;
    int cx = 1 + x * (COLUNAS - 3) / (VMOUSE_LARGURA - 1);
    int cy = 1 + y * (LINHAS - 3) / (VMOUSE_ALTURA - 1);

    for (linha = 0; linha < LINHAS; linha++) {
        memset(tela[linha], ' ', COLUNAS);
        tela[linha][COLUNAS] = '\0';
    }
    for (coluna = 0; coluna < COLUNAS; coluna++) {
        tela[0][coluna] = '#';
        tela[LINHAS - 1][coluna] = '#';
    }
    for (linha = 1; linha < LINHAS - 1; linha++) {
        tela[linha][0] = '#';
        tela[linha][COLUNAS - 1] = '#';
    }

    tela[cy][cx] = botoes ? 'O' : '@';

    printf("\033[H");
    for (linha = 0; linha < LINHAS; linha++)
        printf("%s\n", tela[linha]);
    printf("x=%-3d y=%-3d botao=%s lidos=%llu   (Ctrl+C para sair)\n",
           x, y, botoes ? "PRESSIONADO" : "solto", lidos);
    fflush(stdout);
}

static int cmd_view(int segundos)
{
    struct input_event eventos[32];
    struct vmouse_estado estado;
    struct timespec inicio, agora;
    unsigned long long lidos = 0;
    int tty = isatty(STDOUT_FILENO);
    int x, y, botoes;
    int fd = abrir(O_RDONLY | O_NONBLOCK);

    if (fd < 0)
        return 1;
    if (executar_ioctl(VMOUSE_GET_STATE, &estado, "VMOUSE_GET_STATE")) {
        close(fd);
        return 1;
    }
    x = estado.x;
    y = estado.y;
    botoes = estado.botoes;

    if (tty)
        printf("\033[2J");
    clock_gettime(CLOCK_MONOTONIC, &inicio);

    for (;;) {
        ssize_t bytes;

        while ((bytes = read(fd, eventos, sizeof(eventos))) > 0) {
            size_t i;

            for (i = 0; i < (size_t)bytes / sizeof(eventos[0]); i++) {
                aplicar_evento(&eventos[i], &x, &y, &botoes);
                lidos++;
                if (!tty)
                    printf("type=%u code=%u value=%d\n",
                           (unsigned)eventos[i].type,
                           (unsigned)eventos[i].code,
                           (int)eventos[i].value);
            }
        }
        if (bytes < 0 && errno != EAGAIN && errno != EWOULDBLOCK) {
            fprintf(stderr, "read: %s\n", strerror(errno));
            close(fd);
            return 1;
        }

        clock_gettime(CLOCK_MONOTONIC, &agora);
        if (segundos > 0 && agora.tv_sec - inicio.tv_sec >= segundos)
            break;

        if (tty)
            desenhar(x, y, botoes, lidos);

        {
            struct timespec pausa = { 0, 50 * 1000 * 1000L };
            nanosleep(&pausa, NULL);
        }
    }

    close(fd);
    if (tty)
        printf("\n");
    return 0;
}

static int cmd_invalido(void)
{
    return executar_ioctl(_IO(VMOUSE_IOCTL_MAGIC, 99), NULL, "ioctl invalido");
}

static int cmd_info(void)
{
    struct vdaemon_info info;

    if (executar_ioctl(VMOUSE_GET_INFO, &info, "VMOUSE_GET_INFO"))
        return 1;
    printf("pid=%d dono_uid=%u ativo_ha=%llu tempo_limite=%u tempo_restante=%u\n",
           (int)info.pid, (unsigned)info.dono_uid, (unsigned long long)info.ativo_ha,
           (unsigned)info.tempo_limite, (unsigned)info.tempo_restante);
    return 0;
}

static int cmd_shutdown(void)
{
    if (executar_ioctl(VMOUSE_SHUTDOWN, NULL, "VMOUSE_SHUTDOWN"))
        return 1;
    printf("daemon encerrando\n");
    return 0;
}

static int uso(void)
{
    fprintf(stderr,
            "uso: mouse_client [view [segundos] | state | pause | resume |\n"
            "                   mode <0|1> | reset | inject <dx> <dy> [botao] |\n"
            "                   dump [n] | real <0|1> | info | shutdown | invalido]\n");
    return 2;
}

int main(int argc, char *argv[])
{
    const char *cmd;
    int segundos = 0;

    if (getenv("VMOUSE_DEV"))
        caminho = getenv("VMOUSE_DEV");

    if (argc < 2)
        return cmd_view(0);

    cmd = argv[1];
    if (strcmp(cmd, "view") == 0) {
        if (argc > 2)
            segundos = atoi(argv[2]);
        return cmd_view(segundos);
    }
    if (strcmp(cmd, "state") == 0) return cmd_state();
    if (strcmp(cmd, "pause") == 0) return cmd_mode(VMOUSE_PAUSADO);
    if (strcmp(cmd, "resume") == 0) return cmd_mode(VMOUSE_ATIVO);
    if (strcmp(cmd, "mode") == 0 && argc == 3) return cmd_mode(atoi(argv[2]));
    if (strcmp(cmd, "reset") == 0) {
        if (executar_ioctl(VMOUSE_RESET, NULL, "VMOUSE_RESET"))
            return 1;
        printf("reset\n");
        return 0;
    }
    if (strcmp(cmd, "inject") == 0 && argc >= 4) {
        int botao = argc > 4 ? atoi(argv[4]) : 0;
        return cmd_inject(atoi(argv[2]), atoi(argv[3]), botao);
    }
    if (strcmp(cmd, "dump") == 0) {
        int n = argc > 2 ? atoi(argv[2]) : 20;
        return cmd_dump(n);
    }
    if (strcmp(cmd, "real") == 0 && argc == 3) return cmd_real(atoi(argv[2]));
    if (strcmp(cmd, "info") == 0) return cmd_info();
    if (strcmp(cmd, "shutdown") == 0) return cmd_shutdown();
    if (strcmp(cmd, "invalido") == 0) return cmd_invalido();
    return uso();
}
