#include "operations.h"
#include "controle.h"
#include "device.h"
#include "log.h"

#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Sessoes abertas: o destroy libera as que nao receberam release (ex.: SHUTDOWN). */
struct sessao {
    size_t posicao;
    struct sessao *ant, *prox;
};

static struct sessao *g_sessoes;
static pthread_mutex_t g_lock_sessoes = PTHREAD_MUTEX_INITIALIZER;

static struct sessao *sessao_de(struct fuse_file_info *fi)
{
    return (struct sessao *)(uintptr_t)fi->fh;
}

static void sessao_inserir(struct sessao *s)
{
    pthread_mutex_lock(&g_lock_sessoes);
    s->prox = g_sessoes;
    if (g_sessoes != NULL)
        g_sessoes->ant = s;
    g_sessoes = s;
    pthread_mutex_unlock(&g_lock_sessoes);
}

static void sessao_remover(struct sessao *s)
{
    pthread_mutex_lock(&g_lock_sessoes);
    if (s->ant != NULL)
        s->ant->prox = s->prox;
    else
        g_sessoes = s->prox;
    if (s->prox != NULL)
        s->prox->ant = s->ant;
    pthread_mutex_unlock(&g_lock_sessoes);
    free(s);
}

static void registrar(const char *operacao, ssize_t resultado)
{
    if (resultado < 0)
        log_debug("%s -> erro: %s", operacao, strerror((int)-resultado));
    else
        log_debug("%s -> %zd bytes (buffer: %zu/%d)", operacao, resultado,
                  (size_t)device_get_size(), VBUF_CAPACIDADE);
}

static void vbuf_init(void *userdata, struct fuse_conn_info *conn)
{
    (void)userdata;
    log_info("sessao CUSE iniciada (protocolo FUSE %u.%u)",
             conn->proto_major, conn->proto_minor);
    controle_iniciar();
}

static void vbuf_destroy(void *userdata)
{
    (void)userdata;
    while (g_sessoes != NULL)
        sessao_remover(g_sessoes);
    log_info("sessao CUSE encerrada");
}

static void vbuf_open(fuse_req_t req, struct fuse_file_info *fi)
{
    struct sessao *s = calloc(1, sizeof(*s));
    if (s == NULL) {
        device_count_error();
        log_erro("open: sem memoria para o cursor de leitura");
        fuse_reply_err(req, ENOMEM);
        return;
    }

    sessao_inserir(s);
    fi->fh = (uintptr_t)s;
    fi->nonseekable = 1;
    device_count_open();
    log_debug("open");
    fuse_reply_open(req, fi);
}

static void vbuf_release(fuse_req_t req, struct fuse_file_info *fi)
{
    sessao_remover(sessao_de(fi));
    log_debug("release");
    fuse_reply_err(req, 0);
}

/* off do CUSE e sempre 0; o cursor em fi->fh garante o EOF. */
static void vbuf_read(fuse_req_t req, size_t size, off_t off,
                      struct fuse_file_info *fi)
{
    char dados[VBUF_CAPACIDADE];
    (void)off;

    ssize_t lidos = device_read(dados, size < sizeof(dados) ? size : sizeof(dados),
                                &sessao_de(fi)->posicao);
    registrar("read", lidos);
    if (lidos < 0) {
        fuse_reply_err(req, (int)-lidos);
        return;
    }
    fuse_reply_buf(req, dados, (size_t)lidos);
}

static void vbuf_write(fuse_req_t req, const char *buf, size_t size, off_t off,
                       struct fuse_file_info *fi)
{
    (void)off;
    (void)fi;

    ssize_t escritos = device_write(buf, size);
    registrar("write", escritos);
    if (escritos < 0) {
        fuse_reply_err(req, (int)-escritos);
        return;
    }
    fuse_reply_write(req, (size_t)escritos);
}

static const char *nome_ioctl(unsigned int cmd)
{
    switch (cmd) {
    case VBUF_RESET:
        return "VBUF_RESET";
    case VBUF_GET_STATS:
        return "VBUF_GET_STATS";
    case VBUF_SET_MODE:
        return "VBUF_SET_MODE";
    case VBUF_GET_MODE:
        return "VBUF_GET_MODE";
    case VBUF_GET_SIZE:
        return "VBUF_GET_SIZE";
    case VBUF_SHUTDOWN:
        return "VBUF_SHUTDOWN";
    case VBUF_GET_INFO:
        return "VBUF_GET_INFO";
    case VBUF_CLEAR_LINE:
        return "VBUF_CLEAR_LINE";
    }
    return "desconhecido";
}

static void responder_dados(fuse_req_t req, const void *dados, size_t tamanho,
                            size_t out_bufsz)
{
    if (out_bufsz < tamanho) {
        device_count_error();
        log_erro("ioctl: buffer de saida pequeno (%zu < %zu)", out_bufsz, tamanho);
        fuse_reply_err(req, EINVAL);
        return;
    }
    fuse_reply_ioctl(req, 0, dados, tamanho);
}

static void responder_status(fuse_req_t req, int resultado)
{
    if (resultado < 0)
        fuse_reply_err(req, -resultado);
    else
        fuse_reply_ioctl(req, 0, NULL, 0);
}

static int alterar_modo(const void *in_buf, size_t in_bufsz)
{
    int modo;
    int resultado;

    if (in_bufsz != sizeof(modo)) {
        device_count_error();
        return -EINVAL;
    }
    memcpy(&modo, in_buf, sizeof(modo));

    resultado = device_set_mode(modo);
    if (resultado == 0)
        log_info("modo alterado para %s", device_nome_modo(modo));
    return resultado;
}

static int limpar_linha(const void *in_buf, size_t in_bufsz)
{
    uint32_t linha;
    ssize_t removidos;

    if (in_bufsz != sizeof(linha)) {
        device_count_error();
        return -EINVAL;
    }
    memcpy(&linha, in_buf, sizeof(linha));

    removidos = device_clear_line(linha);
    if (removidos < 0)
        return (int)removidos;
    log_info("linha %u removida (%zd bytes)", linha, removidos);
    return 0;
}

static void vbuf_ioctl(fuse_req_t req, int cmd, void *arg,
                       struct fuse_file_info *fi, unsigned flags,
                       const void *in_buf, size_t in_bufsz, size_t out_bufsz)
{
    unsigned int comando = (unsigned int)cmd;

    (void)arg;
    (void)fi;
    (void)flags;

    device_count_ioctl();
    log_debug("ioctl %s (0x%08x, in=%zu, out=%zu)", nome_ioctl(comando),
              comando, in_bufsz, out_bufsz);

    switch (comando) {
    case VBUF_RESET:
        device_reset();
        log_debug("buffer zerado");
        responder_status(req, 0);
        break;
    case VBUF_SET_MODE:
        responder_status(req, alterar_modo(in_buf, in_bufsz));
        break;
    case VBUF_CLEAR_LINE:
        responder_status(req, limpar_linha(in_buf, in_bufsz));
        break;
    case VBUF_GET_STATS: {
        struct vbuf_stats stats;
        device_get_stats(&stats);
        responder_dados(req, &stats, sizeof(stats), out_bufsz);
        break;
    }
    case VBUF_GET_MODE: {
        int modo = device_get_mode();
        responder_dados(req, &modo, sizeof(modo), out_bufsz);
        break;
    }
    case VBUF_GET_SIZE: {
        uint64_t tamanho = device_get_size();
        responder_dados(req, &tamanho, sizeof(tamanho), out_bufsz);
        break;
    }
    case VBUF_GET_INFO: {
        struct vdaemon_info info;
        controle_info(&info);
        responder_dados(req, &info, sizeof(info), out_bufsz);
        break;
    }
    case VBUF_SHUTDOWN: {
        int resultado = controle_autorizar(req, "SHUTDOWN");
        if (resultado < 0)
            device_count_error();
        responder_status(req, resultado);
        /* Depois da resposta, para o cliente receber o OK antes do fim. */
        if (resultado == 0)
            controle_encerrar();
        break;
    }
    default:
        device_count_error();
        log_debug("ioctl desconhecido 0x%08x", comando);
        fuse_reply_err(req, ENOTTY);
        break;
    }
}

const struct cuse_lowlevel_ops vbuf_ops = {
    .init = vbuf_init,
    .destroy = vbuf_destroy,
    .open = vbuf_open,
    .read = vbuf_read,
    .write = vbuf_write,
    .release = vbuf_release,
    .ioctl = vbuf_ioctl,
};
