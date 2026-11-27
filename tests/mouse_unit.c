#include "mouse.h"

#include <errno.h>
#include <limits.h>
#include <linux/input.h>
#include <stdio.h>
#include <string.h>
#include <time.h>

static int falhas;

static void verifica(int condicao, const char *descricao)
{
    if (condicao) {
        printf("  [OK]    %s\n", descricao);
    } else {
        printf("  [FALHA] %s\n", descricao);
        falhas++;
    }
}

static void dormir_ms(long ms)
{
    struct timespec pausa;

    pausa.tv_sec = ms / 1000;
    pausa.tv_nsec = (ms % 1000) * 1000000L;
    nanosleep(&pausa, NULL);
}

static struct input_event g_espelhados[16];
static size_t g_n_espelhados;

static void espelho_teste(const struct input_event *eventos, size_t n)
{
    size_t i;

    for (i = 0; i < n && g_n_espelhados < 16; i++)
        g_espelhados[g_n_espelhados++] = eventos[i];
}

static struct vmouse_evento pedido(int dx, int dy, int botao)
{
    struct vmouse_evento evento;

    memset(&evento, 0, sizeof(evento));
    evento.dx = dx;
    evento.dy = dy;
    evento.botao = botao;
    return evento;
}

int main(void)
{
    struct vmouse_estado antes, depois;
    struct input_event eventos[64];
    struct vmouse_evento evento;
    ssize_t bytes;

    if (mouse_init() != 0) {
        fprintf(stderr, "mouse_init() falhou\n");
        return 1;
    }

    printf("== estado inicial ==\n");
    mouse_get_state(&antes);
    verifica(antes.x == VMOUSE_LARGURA / 2, "x inicial = 400");
    verifica(antes.y == VMOUSE_ALTURA / 2, "y inicial = 300");
    verifica(antes.botoes == 0, "nenhum botao pressionado");
    verifica(antes.modo == VMOUSE_ATIVO, "modo inicial ATIVO");
    verifica(antes.fila == 0, "fila vazia");

    printf("== leitura ==\n");
    verifica(mouse_ler(eventos, sizeof(eventos[0]) - 1) == -EINVAL,
             "buffer menor que um evento = -EINVAL");
    verifica(mouse_ler(eventos, sizeof(eventos)) == -EAGAIN,
             "fila vazia = -EAGAIN");

    printf("== injecao de movimento ==\n");
    evento = pedido(10, 5, 0);
    verifica(mouse_injetar(&evento) == 0, "injeta dx=10 dy=5");
    mouse_get_state(&depois);
    verifica(depois.x == antes.x + 10, "x avancou 10");
    verifica(depois.y == antes.y + 5, "y avancou 5");
    verifica(depois.fila == 3, "3 eventos na fila (REL_X, REL_Y, SYN)");

    bytes = mouse_ler(eventos, sizeof(eventos));
    verifica(bytes == 3 * (ssize_t)sizeof(eventos[0]), "read devolve 3 eventos");
    verifica(eventos[0].type == EV_REL && eventos[0].code == REL_X &&
                 eventos[0].value == 10,
             "primeiro evento = REL_X 10");
    verifica(eventos[1].type == EV_REL && eventos[1].code == REL_Y &&
                 eventos[1].value == 5,
             "segundo evento = REL_Y 5");
    verifica(eventos[2].type == EV_SYN && eventos[2].code == SYN_REPORT,
             "terceiro evento = SYN_REPORT");

    mouse_get_state(&depois);
    verifica(depois.fila == 0, "fila drenada");
    verifica(depois.lidos == antes.lidos + 3, "lidos +3");

    printf("== botoes ==\n");
    evento = pedido(0, 0, 1);
    verifica(mouse_injetar(&evento) == 0, "injeta botao pressionado");
    mouse_get_state(&depois);
    verifica(depois.botoes == 1, "botoes = 1");
    verifica(depois.fila == 2, "2 eventos (KEY + SYN)");

    bytes = mouse_ler(eventos, sizeof(eventos));
    verifica(bytes == 2 * (ssize_t)sizeof(eventos[0]), "read devolve 2 eventos");
    verifica(eventos[0].type == EV_KEY && eventos[0].code == BTN_LEFT &&
                 eventos[0].value == 1,
             "EV_KEY BTN_LEFT pressionado");

    evento = pedido(0, 0, 0);
    verifica(mouse_injetar(&evento) == 0, "injeta botao solto");
    mouse_get_state(&depois);
    verifica(depois.botoes == 0, "botoes = 0");

    printf("== limites ==\n");
    mouse_reset();
    evento = pedido(-10000, 0, 0);
    verifica(mouse_injetar(&evento) == 0, "injeta movimento muito negativo");
    mouse_get_state(&depois);
    verifica(depois.x == 0, "x limitado a 0");
    bytes = mouse_ler(eventos, sizeof(eventos));
    verifica(bytes == 2 * (ssize_t)sizeof(eventos[0]), "REL_X + SYN");
    verifica(eventos[0].code == REL_X && eventos[0].value == -(VMOUSE_LARGURA / 2),
             "REL_X reporta somente o movimento real");

    mouse_reset();
    evento = pedido(INT_MAX, INT_MIN, 0);
    verifica(mouse_injetar(&evento) == 0, "injeta dx=INT_MAX dy=INT_MIN");
    mouse_get_state(&depois);
    verifica(depois.x == VMOUSE_LARGURA - 1 && depois.y == 0,
             "extremos limitados a borda, sem overflow");
    bytes = mouse_ler(eventos, sizeof(eventos));
    verifica(bytes == 3 * (ssize_t)sizeof(eventos[0]) &&
                 eventos[0].value == VMOUSE_LARGURA - 1 - VMOUSE_LARGURA / 2 &&
                 eventos[1].value == -(VMOUSE_ALTURA / 2),
             "REL_X/REL_Y extremos reportam o movimento real");

    printf("== modos e validacao ==\n");
    verifica(mouse_set_mode(7) == -EINVAL, "modo 7 invalido");
    verifica(mouse_set_mode(VMOUSE_PAUSADO) == 0, "pausa");
    verifica(mouse_get_mode() == VMOUSE_PAUSADO, "get_mode = PAUSADO");
    verifica(mouse_set_mode(VMOUSE_ATIVO) == 0, "retoma");
    verifica(mouse_get_mode() == VMOUSE_ATIVO, "get_mode = ATIVO");

    evento = pedido(1, 0, 5);
    verifica(mouse_injetar(&evento) == -EINVAL, "botao 5 invalido");
    verifica(mouse_injetar(NULL) == -EINVAL, "evento NULL invalido");

    printf("== overflow da fila ==\n");
    mouse_reset();
    mouse_get_state(&antes);
    for (int i = 0; i < 300; i++) {
        evento = pedido(1, 0, 0);
        mouse_injetar(&evento);
    }
    mouse_get_state(&depois);
    verifica(depois.fila == VMOUSE_FILA, "fila cheia (256)");
    verifica(depois.descartados - antes.descartados == 600 - VMOUSE_FILA,
             "344 eventos descartados");
    verifica(depois.gerados - antes.gerados == 600, "600 eventos gerados");

    printf("== consistencia dos contadores ==\n");
    verifica(depois.gerados == depois.lidos + depois.fila + depois.descartados,
             "gerados = lidos + fila + descartados");

    printf("== espelho (ponteiro real) ==\n");
    mouse_reset();
    mouse_definir_espelho(espelho_teste);
    mouse_get_state(&depois);
    verifica(depois.ponteiro_real == 1, "estado indica ponteiro real");
    evento = pedido(7, -3, 1);
    mouse_injetar(&evento);
    verifica(g_n_espelhados == 4 && g_espelhados[0].code == REL_X &&
                 g_espelhados[0].value == 7 && g_espelhados[1].code == REL_Y &&
                 g_espelhados[2].code == BTN_LEFT && g_espelhados[3].type == EV_SYN,
             "espelho recebe REL_X, REL_Y, BTN_LEFT e SYN");
    bytes = mouse_ler(eventos, sizeof(eventos));
    verifica(bytes == 4 * (ssize_t)sizeof(eventos[0]), "a fila recebe os mesmos 4 eventos");
    mouse_definir_espelho(NULL);
    g_n_espelhados = 0;
    evento = pedido(1, 0, 0);
    mouse_injetar(&evento);
    mouse_get_state(&depois);
    verifica(g_n_espelhados == 0, "sem espelho nada e enviado");
    verifica(depois.ponteiro_real == 0, "estado indica ponteiro real desligado");

    printf("== gerador automatico ==\n");
    mouse_reset();
    verifica(mouse_start() == 0, "thread do gerador iniciada");
    dormir_ms(300);
    mouse_get_state(&antes);
    verifica(antes.gerados > 0, "gerador produziu eventos");
    verifica(antes.x != VMOUSE_LARGURA / 2 || antes.y != VMOUSE_ALTURA / 2,
             "ponteiro se moveu");

    verifica(mouse_set_mode(VMOUSE_PAUSADO) == 0, "pausa o gerador");
    mouse_get_state(&antes);
    dormir_ms(150);
    mouse_get_state(&depois);
    verifica(depois.gerados == antes.gerados, "pausado nao gera eventos");

    verifica(mouse_set_mode(VMOUSE_ATIVO) == 0, "retoma o gerador");
    dormir_ms(150);
    mouse_get_state(&depois);
    verifica(depois.gerados > antes.gerados, "ativo volta a gerar");

    bytes = mouse_ler(eventos, sizeof(eventos));
    verifica(bytes > 0, "eventos disponiveis para leitura");

    mouse_stop();
    mouse_get_state(&antes);
    dormir_ms(100);
    mouse_get_state(&depois);
    verifica(depois.gerados == antes.gerados, "stop encerra a geracao");

    mouse_destroy();

    printf("\n%s (%d falha(s))\n",
           falhas == 0 ? "TODOS OS TESTES PASSARAM" : "HOUVE FALHAS", falhas);
    return falhas == 0 ? 0 : 1;
}
