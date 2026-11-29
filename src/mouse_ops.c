#include "mouse_ops.h"
#include "controle.h"
#include "log.h"
#include "mouse.h"
#include "ponteiro.h"
#include "teclado.h"

#include <errno.h>
#include <linux/input.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static void vmouse_init(void *userdata, struct fuse_conn_info *conn)
{
    (void)userdata;
    log_info("sessao CUSE iniciada (protocolo FUSE %u.%u)",
             conn->proto_major, conn->proto_minor);

    /*
     * A thread do gerador nasce aqui, e nao no main: sem -f, o
     * cuse_lowlevel_main chama fuse_daemonize() (fork) depois de ler a linha
     * de comando, e threads criadas antes do fork nao existem no processo
     * filho, que e o que atende o /dev/vmouse.
     */
    if (mouse_start() != 0)
        log_erro("falha ao criar a thread do gerador; "
                 "somente VMOUSE_INJECT produzira eventos");
    controle_iniciar();
}

static void vmouse_destroy(void *userdata)
{
    (void)userdata;
    mouse_stop();
    teclado_parar();
    mouse_definir_espelho(NULL);
    ponteiro_fechar();
    log_info("sessao CUSE encerrada");
}

static void vmouse_open(fuse_req_t req, struct fuse_file_info *fi)
{
    fi->nonseekable = 1;
    mouse_count_open();
    log_debug("open");
    fuse_reply_open(req, fi);
}

static void vmouse_release(fuse_req_t req, struct fuse_file_info *fi)
{
    (void)fi;
    log_debug("release");
    fuse_reply_err(req, 0);
}

static void vmouse_read(fuse_req_t req, size_t size, off_t off,
                        struct fuse_file_info *fi)
{
    struct input_event dados[VMOUSE_FILA];
    size_t capacidade = size < sizeof(dados) ? size : sizeof(dados);
    ssize_t bytes;

    (void)off;
    (void)fi;

    bytes = mouse_ler(dados, capacidade);
    if (bytes < 0) {
        log_debug("read -> %s", strerror((int)-bytes));
        fuse_reply_err(req, (int)-bytes);
        return;
    }

    log_debug("read -> %zd bytes (%zu eventos)", bytes,
              (size_t)bytes / sizeof(struct input_event));
    fuse_reply_buf(req, (const char *)dados, (size_t)bytes);
}

static void vmouse_write(fuse_req_t req, const char *buf, size_t size, off_t off,
                         struct fuse_file_info *fi)
{
    (void)buf;
    (void)size;
    (void)off;
    (void)fi;

    mouse_count_erro();
    log_debug("write recusado (use ioctl VMOUSE_INJECT)");
    fuse_reply_err(req, EOPNOTSUPP);
}

static const char *nome_ioctl(unsigned int cmd)
{
    switch (cmd) {
    case VMOUSE_GET_STATE:
        return "VMOUSE_GET_STATE";
    case VMOUSE_SET_MODE:
        return "VMOUSE_SET_MODE";
    case VMOUSE_GET_MODE:
        return "VMOUSE_GET_MODE";
    case VMOUSE_RESET:
        return "VMOUSE_RESET";
    case VMOUSE_INJECT:
        return "VMOUSE_INJECT";
    case VMOUSE_SHUTDOWN:
        return "VMOUSE_SHUTDOWN";
    case VMOUSE_GET_INFO:
        return "VMOUSE_GET_INFO";
    case VMOUSE_SET_REAL:
        return "VMOUSE_SET_REAL";
    }
    return "desconhecido";
}

static void responder_dados(fuse_req_t req, const void *dados, size_t tamanho,
                            size_t out_bufsz)
{
    if (out_bufsz < tamanho) {
        mouse_count_erro();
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

static int injetar(const void *in_buf, size_t in_bufsz)
{
    struct vmouse_evento evento;

    if (in_bufsz != sizeof(evento)) {
        mouse_count_erro();
        return -EINVAL;
    }
    memcpy(&evento, in_buf, sizeof(evento));
    return mouse_injetar(&evento);
}

static void desligar_ponteiro_real(void)
{
    mouse_definir_espelho(NULL);
    ponteiro_fechar();
}

/* Roda na thread do teclado: por isso nao chama teclado_parar. */
static void ao_ctrl_c(void)
{
    desligar_ponteiro_real();
    log_info("Ctrl+C no teclado: ponteiro real desligado");
}

/* Liga: cria o mouse no /dev/uinput, que passa a seguir a posicao do vmouse. */
static int definir_ponteiro_real(fuse_req_t req, int ligar)
{
    int resultado = controle_autorizar(req, "VMOUSE_SET_REAL");

    if (resultado < 0)
        return resultado;

    if (!ligar) {
        teclado_parar();
        desligar_ponteiro_real();
        log_info("ponteiro real desligado");
        return 0;
    }

    resultado = ponteiro_abrir(VMOUSE_LARGURA, VMOUSE_ALTURA);
    if (resultado < 0) {
        log_erro("ponteiro real: /dev/uinput: %s", strerror(-resultado));
        return resultado;
    }
    mouse_definir_espelho(ponteiro_enviar);
    if (teclado_iniciar(ao_ctrl_c) > 0)
        log_info("ponteiro real ligado (Ctrl+C no teclado desliga)");
    else
        log_aviso("ponteiro real ligado; nenhum teclado em /dev/input, desligue com real 0");
    return 0;
}

static void vmouse_ioctl(fuse_req_t req, int cmd, void *arg,
                         struct fuse_file_info *fi, unsigned flags,
                         const void *in_buf, size_t in_bufsz, size_t out_bufsz)
{
    unsigned int comando = (unsigned int)cmd;

    (void)arg;
    (void)fi;
    (void)flags;

    log_debug("ioctl %s (0x%08x, in=%zu, out=%zu)", nome_ioctl(comando),
              comando, in_bufsz, out_bufsz);

    switch (comando) {
    case VMOUSE_GET_STATE: {
        struct vmouse_estado estado;
        mouse_get_state(&estado);
        responder_dados(req, &estado, sizeof(estado), out_bufsz);
        break;
    }
    case VMOUSE_SET_MODE: {
        int modo;
        int resultado;
        if (in_bufsz != sizeof(modo)) {
            mouse_count_erro();
            fuse_reply_err(req, EINVAL);
            break;
        }
        memcpy(&modo, in_buf, sizeof(modo));
        resultado = mouse_set_mode(modo);
        if (resultado == 0)
            log_info("modo alterado para %s",
                     modo == VMOUSE_ATIVO ? "ATIVO" : "PAUSADO");
        responder_status(req, resultado);
        break;
    }
    case VMOUSE_GET_MODE: {
        int modo = mouse_get_mode();
        responder_dados(req, &modo, sizeof(modo), out_bufsz);
        break;
    }
    case VMOUSE_RESET:
        mouse_reset();
        log_debug("estado resetado");
        responder_status(req, 0);
        break;
    case VMOUSE_INJECT:
        responder_status(req, injetar(in_buf, in_bufsz));
        break;
    case VMOUSE_GET_INFO: {
        struct vdaemon_info info;
        controle_info(&info);
        responder_dados(req, &info, sizeof(info), out_bufsz);
        break;
    }
    case VMOUSE_SET_REAL: {
        int ligar;
        int resultado;
        if (in_bufsz != sizeof(ligar)) {
            mouse_count_erro();
            fuse_reply_err(req, EINVAL);
            break;
        }
        memcpy(&ligar, in_buf, sizeof(ligar));
        resultado = (ligar == 0 || ligar == 1) ? definir_ponteiro_real(req, ligar) : -EINVAL;
        if (resultado < 0)
            mouse_count_erro();
        responder_status(req, resultado);
        break;
    }
    case VMOUSE_SHUTDOWN: {
        int resultado = controle_autorizar(req, "SHUTDOWN");
        if (resultado < 0)
            mouse_count_erro();
        responder_status(req, resultado);
        /* Depois da resposta, para o cliente receber o OK antes do fim. */
        if (resultado == 0)
            controle_encerrar();
        break;
    }
    default:
        mouse_count_erro();
        log_debug("ioctl desconhecido 0x%08x", comando);
        fuse_reply_err(req, ENOTTY);
        break;
    }
}

const struct cuse_lowlevel_ops vmouse_ops = {
    .init = vmouse_init,
    .destroy = vmouse_destroy,
    .open = vmouse_open,
    .read = vmouse_read,
    .write = vmouse_write,
    .release = vmouse_release,
    .ioctl = vmouse_ioctl,
};
