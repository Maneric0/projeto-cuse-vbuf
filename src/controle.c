#include "controle.h"
#include "log.h"

#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

/* Uma semana: limite de sanidade para o -t. */
#define TEMPO_MAXIMO_PERMITIDO (7UL * 24UL * 3600UL)

static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static unsigned int g_tempo_limite;
static uid_t g_dono;
static struct timespec g_inicio;
static int g_iniciado;

static void ao_alarme(int sinal)
{
    (void)sinal;
    /*
     * kill() e async-signal-safe. O SIGTERM cai no tratador que o libfuse
     * instala (fuse_set_signal_handlers), que encerra o loop CUSE do mesmo
     * jeito que um Ctrl+C: callbacks destroy, remocao do /dev e retorno do main.
     */
    kill(getpid(), SIGTERM);
}

static int ler_segundos(const char *texto, unsigned int *destino)
{
    char *fim;
    unsigned long valor;

    if (texto == NULL || *texto == '\0' || *texto == '-' || *texto == '+')
        return -1;

    errno = 0;
    valor = strtoul(texto, &fim, 10);
    if (errno != 0 || *fim != '\0' || valor > TEMPO_MAXIMO_PERMITIDO)
        return -1;

    *destino = (unsigned int)valor;
    return 0;
}

static uid_t descobrir_dono(void)
{
    const char *sudo_uid = getenv("SUDO_UID");

    if (sudo_uid != NULL && *sudo_uid != '\0') {
        char *fim;
        unsigned long valor;

        errno = 0;
        valor = strtoul(sudo_uid, &fim, 10);
        if (errno == 0 && *fim == '\0')
            return (uid_t)valor;
    }
    return getuid();
}

int controle_configurar(int *argc, char *argv[])
{
    int lido = 1;
    int escrito = 1;

    g_dono = descobrir_dono();
    g_tempo_limite = 0;

    while (lido < *argc) {
        const char *arg = argv[lido];
        const char *valor;
        int consumidos;

        if (strcmp(arg, "-t") == 0 || strcmp(arg, "--tempo") == 0) {
            if (lido + 1 >= *argc) {
                fprintf(stderr, "%s requer um valor em segundos\n", arg);
                return -1;
            }
            valor = argv[lido + 1];
            consumidos = 2;
        } else if (strncmp(arg, "--tempo=", 8) == 0) {
            valor = arg + 8;
            consumidos = 1;
        } else {
            argv[escrito++] = argv[lido++];
            continue;
        }

        if (ler_segundos(valor, &g_tempo_limite) != 0) {
            fprintf(stderr, "tempo invalido: '%s' (segundos, 0 = sem limite, "
                            "maximo %lu)\n", valor, TEMPO_MAXIMO_PERMITIDO);
            return -1;
        }
        lido += consumidos;
    }

    *argc = escrito;
    argv[escrito] = NULL;
    return 0;
}

void controle_iniciar(void)
{
    struct sigaction acao;
    unsigned int limite;

    pthread_mutex_lock(&g_lock);
    clock_gettime(CLOCK_MONOTONIC, &g_inicio);
    g_iniciado = 1;
    limite = g_tempo_limite;
    pthread_mutex_unlock(&g_lock);

    log_info("pid %d, dono uid %u", (int)getpid(), (unsigned int)g_dono);

    if (limite == 0) {
        log_info("sem tempo maximo: encerre com Ctrl+C, SIGTERM ou o ioctl SHUTDOWN");
        return;
    }

    memset(&acao, 0, sizeof(acao));
    acao.sa_handler = ao_alarme;
    sigemptyset(&acao.sa_mask);
    if (sigaction(SIGALRM, &acao, NULL) != 0) {
        log_erro("sigaction(SIGALRM): %s; tempo maximo desativado", strerror(errno));
        pthread_mutex_lock(&g_lock);
        g_tempo_limite = 0;
        pthread_mutex_unlock(&g_lock);
        return;
    }

    /* O alarme nao passa por fork, por isso e armado aqui e nao no main. */
    alarm(limite);
    log_info("encerramento automatico em %u s", limite);
}

void controle_info(struct vdaemon_info *info)
{
    struct timespec agora;

    memset(info, 0, sizeof(*info));
    info->pid = (int32_t)getpid();

    pthread_mutex_lock(&g_lock);
    info->dono_uid = (uint32_t)g_dono;
    info->tempo_limite = g_tempo_limite;
    if (g_iniciado) {
        long decorrido;

        clock_gettime(CLOCK_MONOTONIC, &agora);
        decorrido = (long)(agora.tv_sec - g_inicio.tv_sec);
        if (decorrido < 0)
            decorrido = 0;
        info->ativo_ha = (uint64_t)decorrido;
        if (g_tempo_limite > 0 && (unsigned long)decorrido < g_tempo_limite)
            info->tempo_restante = g_tempo_limite - (unsigned int)decorrido;
    }
    pthread_mutex_unlock(&g_lock);
}

int controle_autorizar(fuse_req_t req, const char *acao)
{
    const struct fuse_ctx *ctx = fuse_req_ctx(req);
    unsigned int uid = ctx != NULL ? (unsigned int)ctx->uid : (unsigned int)-1;
    int pid = ctx != NULL ? (int)ctx->pid : 0;

    if (uid != 0 && uid != (unsigned int)g_dono) {
        log_aviso("%s negado para uid %u (pid %d)", acao, uid, pid);
        return -EPERM;
    }

    log_info("%s pedido por uid %u (pid %d)", acao, uid, pid);
    return 0;
}

void controle_encerrar(void)
{
    kill(getpid(), SIGTERM);
}
