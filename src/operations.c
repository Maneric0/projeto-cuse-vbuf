#include "operations.h"
#include "device.h"

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static size_t *posicao_da_sessao(struct fuse_file_info *fi)
{
    return (size_t *)(uintptr_t)fi->fh;
}

static void registrar(const char *operacao, ssize_t resultado)
{
    if (resultado < 0)
        fprintf(stderr, "[vbuf] %-8s -> erro: %s\n", operacao, strerror((int)-resultado));
    else
        fprintf(stderr, "[vbuf] %-8s -> %zd bytes (buffer: %lu/%d)\n", operacao, resultado,
                (unsigned long)device_get_size(), VBUF_CAPACIDADE);
}

static void vbuf_open(fuse_req_t req, struct fuse_file_info *fi)
{
    size_t *posicao = calloc(1, sizeof(size_t));
    if (posicao == NULL) {
        fuse_reply_err(req, ENOMEM);
        return;
    }
    fi->fh = (uintptr_t)posicao;
    fi->nonseekable = 1;
    device_count_open();
    fprintf(stderr, "[vbuf] open\n");
    fuse_reply_open(req, fi);
}

static void vbuf_release(fuse_req_t req, struct fuse_file_info *fi)
{
    free(posicao_da_sessao(fi));
    fprintf(stderr, "[vbuf] release\n");
    fuse_reply_err(req, 0);
}

static void vbuf_read(fuse_req_t req, size_t size, off_t off, struct fuse_file_info *fi)
{
    char dados[VBUF_CAPACIDADE];
    (void)off;

    ssize_t lidos = device_read(dados, size < sizeof(dados) ? size : sizeof(dados),
                                posicao_da_sessao(fi));
    registrar("read", lidos);
    if (lidos < 0)
        fuse_reply_err(req, (int)-lidos);
    else
        fuse_reply_buf(req, dados, (size_t)lidos);
}

static void vbuf_write(fuse_req_t req, const char *buf, size_t size, off_t off,
                       struct fuse_file_info *fi)
{
    (void)off;
    (void)fi;

    ssize_t escritos = device_write(buf, size);
    registrar("write", escritos);
    if (escritos < 0)
        fuse_reply_err(req, (int)-escritos);
    else
        fuse_reply_write(req, (size_t)escritos);
}

static void responder_dados(fuse_req_t req, const void *dados, size_t tamanho, size_t out_bufsz)
{
    if (out_bufsz < tamanho) {
        device_count_error();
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
    if (in_bufsz != sizeof(modo)) {
        device_count_error();
        return -EINVAL;
    }
    memcpy(&modo, in_buf, sizeof(modo));
    return device_set_mode(modo);
}

static void vbuf_ioctl(fuse_req_t req, int cmd, void *arg, struct fuse_file_info *fi,
                       unsigned flags, const void *in_buf, size_t in_bufsz, size_t out_bufsz)
{
    (void)arg;
    (void)fi;
    (void)flags;

    device_count_ioctl();
    fprintf(stderr, "[vbuf] ioctl    -> cmd 0x%08x\n", (unsigned int)cmd);

    switch ((unsigned int)cmd) {
    case VBUF_RESET:
        device_reset();
        responder_status(req, 0);
        break;
    case VBUF_SET_MODE:
        responder_status(req, alterar_modo(in_buf, in_bufsz));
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
    default:
        device_count_error();
        fuse_reply_err(req, ENOTTY);
    }
}

const struct cuse_lowlevel_ops vbuf_ops = {
    .open = vbuf_open,
    .read = vbuf_read,
    .write = vbuf_write,
    .release = vbuf_release,
    .ioctl = vbuf_ioctl,
};
