#include "mouse.h"

#include <errno.h>
#include <linux/input.h>
#include <pthread.h>
#include <string.h>
#include <time.h>

#define PASSO_PIXELS 4
#define LOTE_MAX 4  /* REL_X, REL_Y, BTN_LEFT e SYN_REPORT */

typedef struct {
    struct input_event fila[VMOUSE_FILA];
    size_t inicio;
    size_t fim;
    size_t count;

    int x;
    int y;
    int dir_x;
    int dir_y;
    int botoes;
    int tick;
    vmouse_modo_t modo;

    int gerador_ativo;
    pthread_t gerador;
    pthread_mutex_t lock;

    struct input_event lote[LOTE_MAX];
    size_t lote_n;
    mouse_espelho_t espelho;

    uint64_t gerados;
    uint64_t lidos;
    uint64_t descartados;
    uint64_t reads;
    uint64_t opens;
    uint64_t erros;
} mouse_state_t;

static mouse_state_t g_mouse;

int mouse_init(void)
{
    memset(&g_mouse, 0, sizeof(g_mouse));
    g_mouse.x = VMOUSE_LARGURA / 2;
    g_mouse.y = VMOUSE_ALTURA / 2;
    g_mouse.dir_x = 1;
    g_mouse.dir_y = 1;
    g_mouse.modo = VMOUSE_ATIVO;

    return pthread_mutex_init(&g_mouse.lock, NULL) == 0 ? 0 : -1;
}

static void preencher_tempo(struct input_event *evento)
{
    struct timespec agora;

    clock_gettime(CLOCK_REALTIME, &agora);
    evento->time.tv_sec = agora.tv_sec;
    evento->time.tv_usec = agora.tv_nsec / 1000;
}

static void enfileirar_locked(uint16_t tipo, uint16_t codigo, int32_t valor)
{
    struct input_event *evento;

    /* Fila cheia: descarta o evento mais antigo. */
    if (g_mouse.count == VMOUSE_FILA) {
        g_mouse.inicio = (g_mouse.inicio + 1) % VMOUSE_FILA;
        g_mouse.count--;
        g_mouse.descartados++;
    }

    evento = &g_mouse.fila[g_mouse.fim];
    memset(evento, 0, sizeof(*evento));
    preencher_tempo(evento);
    evento->type = tipo;
    evento->code = codigo;
    evento->value = valor;

    g_mouse.fim = (g_mouse.fim + 1) % VMOUSE_FILA;
    g_mouse.count++;
    g_mouse.gerados++;

    if (g_mouse.lote_n < LOTE_MAX)
        g_mouse.lote[g_mouse.lote_n++] = *evento;
}

/* Copia os eventos do ultimo movimento; o envio ao espelho e feito sem o lock. */
static size_t pegar_lote_locked(struct input_event *copia, mouse_espelho_t *espelho)
{
    size_t n = g_mouse.lote_n;

    memcpy(copia, g_mouse.lote, n * sizeof(copia[0]));
    g_mouse.lote_n = 0;
    *espelho = g_mouse.espelho;
    return n;
}

static void espelhar(mouse_espelho_t espelho, const struct input_event *lote, size_t n)
{
    if (espelho != NULL && n > 0)
        espelho(lote, n);
}

static int mover_locked(int dx, int dy)
{
    /* Soma em long long: dx/dy vem do usuario (VMOUSE_INJECT) e podem estar
     * perto de INT_MAX/INT_MIN, o que estouraria um int. */
    long long novo_x = (long long)g_mouse.x + dx;
    long long novo_y = (long long)g_mouse.y + dy;
    int real_dx;
    int real_dy;

    if (novo_x < 0)
        novo_x = 0;
    if (novo_x >= VMOUSE_LARGURA)
        novo_x = VMOUSE_LARGURA - 1;
    if (novo_y < 0)
        novo_y = 0;
    if (novo_y >= VMOUSE_ALTURA)
        novo_y = VMOUSE_ALTURA - 1;

    real_dx = (int)novo_x - g_mouse.x;
    real_dy = (int)novo_y - g_mouse.y;

    if (real_dx != 0)
        enfileirar_locked(EV_REL, REL_X, real_dx);
    if (real_dy != 0)
        enfileirar_locked(EV_REL, REL_Y, real_dy);

    g_mouse.x = (int)novo_x;
    g_mouse.y = (int)novo_y;
    return real_dx != 0 || real_dy != 0;
}

static int botao_locked(int pressionado)
{
    int novo = pressionado ? 1 : 0;

    if (g_mouse.botoes == novo)
        return 0;

    g_mouse.botoes = novo;
    enfileirar_locked(EV_KEY, BTN_LEFT, novo);
    return 1;
}

static void gerar_tick_locked(void)
{
    int mudou = 0;

    g_mouse.tick++;

    if (g_mouse.tick % 80 == 0)
        mudou |= botao_locked(1);
    if (g_mouse.tick % 80 == 5)
        mudou |= botao_locked(0);

    if (g_mouse.x + g_mouse.dir_x * PASSO_PIXELS < 0 ||
        g_mouse.x + g_mouse.dir_x * PASSO_PIXELS >= VMOUSE_LARGURA)
        g_mouse.dir_x = -g_mouse.dir_x;
    if (g_mouse.y + g_mouse.dir_y * PASSO_PIXELS < 0 ||
        g_mouse.y + g_mouse.dir_y * PASSO_PIXELS >= VMOUSE_ALTURA)
        g_mouse.dir_y = -g_mouse.dir_y;

    mudou |= mover_locked(g_mouse.dir_x * PASSO_PIXELS,
                          g_mouse.dir_y * PASSO_PIXELS);

    if (mudou)
        enfileirar_locked(EV_SYN, SYN_REPORT, 0);
}

static void *thread_gerador(void *arg)
{
    struct timespec pausa;
    (void)arg;

    pausa.tv_sec = 0;
    pausa.tv_nsec = VMOUSE_INTERVALO_MS * 1000000L;

    for (;;) {
        struct input_event lote[LOTE_MAX];
        mouse_espelho_t espelho = NULL;
        size_t n = 0;

        nanosleep(&pausa, NULL);

        pthread_mutex_lock(&g_mouse.lock);
        if (!g_mouse.gerador_ativo) {
            pthread_mutex_unlock(&g_mouse.lock);
            break;
        }
        if (g_mouse.modo == VMOUSE_ATIVO) {
            gerar_tick_locked();
            n = pegar_lote_locked(lote, &espelho);
        }
        pthread_mutex_unlock(&g_mouse.lock);

        espelhar(espelho, lote, n);
    }
    return NULL;
}

int mouse_start(void)
{
    int rc;

    pthread_mutex_lock(&g_mouse.lock);
    if (g_mouse.gerador_ativo) {
        pthread_mutex_unlock(&g_mouse.lock);
        return 0;
    }
    g_mouse.gerador_ativo = 1;
    pthread_mutex_unlock(&g_mouse.lock);

    rc = pthread_create(&g_mouse.gerador, NULL, thread_gerador, NULL);
    if (rc != 0) {
        pthread_mutex_lock(&g_mouse.lock);
        g_mouse.gerador_ativo = 0;
        pthread_mutex_unlock(&g_mouse.lock);
        return -1;
    }
    return 0;
}

void mouse_stop(void)
{
    int ativo;

    pthread_mutex_lock(&g_mouse.lock);
    ativo = g_mouse.gerador_ativo;
    g_mouse.gerador_ativo = 0;
    pthread_mutex_unlock(&g_mouse.lock);

    if (ativo)
        pthread_join(g_mouse.gerador, NULL);
}

void mouse_destroy(void)
{
    mouse_stop();
    pthread_mutex_destroy(&g_mouse.lock);
}

int mouse_set_mode(int modo)
{
    if (modo != VMOUSE_PAUSADO && modo != VMOUSE_ATIVO)
        return -EINVAL;

    pthread_mutex_lock(&g_mouse.lock);
    g_mouse.modo = (vmouse_modo_t)modo;
    pthread_mutex_unlock(&g_mouse.lock);
    return 0;
}

int mouse_get_mode(void)
{
    int modo;

    pthread_mutex_lock(&g_mouse.lock);
    modo = (int)g_mouse.modo;
    pthread_mutex_unlock(&g_mouse.lock);
    return modo;
}

void mouse_reset(void)
{
    pthread_mutex_lock(&g_mouse.lock);

    g_mouse.descartados += g_mouse.count;
    g_mouse.inicio = 0;
    g_mouse.fim = 0;
    g_mouse.count = 0;
    g_mouse.x = VMOUSE_LARGURA / 2;
    g_mouse.y = VMOUSE_ALTURA / 2;
    g_mouse.dir_x = 1;
    g_mouse.dir_y = 1;
    g_mouse.botoes = 0;
    g_mouse.tick = 0;
    pthread_mutex_unlock(&g_mouse.lock);
}

int mouse_injetar(const struct vmouse_evento *evento)
{
    struct input_event lote[LOTE_MAX];
    mouse_espelho_t espelho;
    size_t n;
    int mudou;

    if (evento == NULL || evento->botao < 0 || evento->botao > 1)
        return -EINVAL;

    pthread_mutex_lock(&g_mouse.lock);
    mudou = mover_locked(evento->dx, evento->dy);
    mudou |= botao_locked(evento->botao);
    if (mudou)
        enfileirar_locked(EV_SYN, SYN_REPORT, 0);
    n = pegar_lote_locked(lote, &espelho);
    pthread_mutex_unlock(&g_mouse.lock);

    espelhar(espelho, lote, n);
    return 0;
}

void mouse_get_state(struct vmouse_estado *estado)
{
    pthread_mutex_lock(&g_mouse.lock);
    estado->x = g_mouse.x;
    estado->y = g_mouse.y;
    estado->botoes = g_mouse.botoes;
    estado->modo = (int32_t)g_mouse.modo;
    estado->fila = (uint32_t)g_mouse.count;
    estado->ponteiro_real = g_mouse.espelho != NULL;
    estado->gerados = g_mouse.gerados;
    estado->lidos = g_mouse.lidos;
    estado->descartados = g_mouse.descartados;
    estado->reads = g_mouse.reads;
    pthread_mutex_unlock(&g_mouse.lock);
}

ssize_t mouse_ler(void *destino, size_t capacidade)
{
    struct input_event *saida = destino;
    size_t maximo;
    size_t n = 0;

    if (destino == NULL || capacidade < sizeof(struct input_event))
        return -EINVAL;

    maximo = capacidade / sizeof(struct input_event);

    pthread_mutex_lock(&g_mouse.lock);
    while (n < maximo && g_mouse.count > 0) {
        saida[n] = g_mouse.fila[g_mouse.inicio];
        g_mouse.inicio = (g_mouse.inicio + 1) % VMOUSE_FILA;
        g_mouse.count--;
        n++;
    }
    g_mouse.lidos += n;
    g_mouse.reads++;
    pthread_mutex_unlock(&g_mouse.lock);

    if (n == 0)
        return -EAGAIN;

    return (ssize_t)(n * sizeof(struct input_event));
}

void mouse_count_open(void)
{
    pthread_mutex_lock(&g_mouse.lock);
    g_mouse.opens++;
    pthread_mutex_unlock(&g_mouse.lock);
}

void mouse_count_erro(void)
{
    pthread_mutex_lock(&g_mouse.lock);
    g_mouse.erros++;
    pthread_mutex_unlock(&g_mouse.lock);
}

void mouse_definir_espelho(mouse_espelho_t espelho)
{
    pthread_mutex_lock(&g_mouse.lock);
    g_mouse.espelho = espelho;
    pthread_mutex_unlock(&g_mouse.lock);
}
