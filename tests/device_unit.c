#include "device.h"

#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>

#define ESCRITORES          8
#define ESCRITAS_POR_THREAD 10
#define BLOCO               8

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

struct escritor {
    char caractere;
    int erros;
};

static void *escrever_blocos(void *arg)
{
    struct escritor *e = arg;
    char bloco[BLOCO];
    int i;

    memset(bloco, e->caractere, sizeof(bloco));
    for (i = 0; i < ESCRITAS_POR_THREAD; i++) {
        if (device_write(bloco, sizeof(bloco)) != (ssize_t)sizeof(bloco))
            e->erros++;
    }
    return NULL;
}

int main(void)
{
    struct vbuf_stats antes, depois;
    char dados[VBUF_CAPACIDADE];
    char grande[VBUF_CAPACIDADE];
    pthread_t threads[ESCRITORES];
    struct escritor escritores[ESCRITORES];
    size_t cursor1 = 0;
    size_t cursor2 = 0;
    size_t pos;
    ssize_t n;
    int i, erros;

    if (device_init() != 0) {
        fprintf(stderr, "device_init() falhou\n");
        return 1;
    }

    printf("== estado inicial ==\n");
    verifica(device_get_mode() == MODO_ONLINE, "modo inicial ONLINE");
    verifica(device_get_size() == 0, "buffer vazio");

    printf("== write/read ==\n");
    device_reset();
    verifica(device_write("abc", 3) == 3, "write de 3 bytes");
    verifica(device_get_size() == 3, "tamanho = 3");

    pos = 0;
    n = device_read(dados, sizeof(dados), &pos);
    verifica(n == 3, "read devolve 3 bytes");
    verifica(pos == 3, "cursor avanca para 3");
    verifica(memcmp(dados, "abc", 3) == 0, "conteudo lido confere");

    n = device_read(dados, sizeof(dados), &pos);
    verifica(n == 0, "segundo read devolve EOF (0)");

    device_reset();
    verifica(device_write("xyz", 3) == 3, "write para teste de cursores");
    n = device_read(dados, sizeof(dados), &cursor1);
    verifica(n == 3, "cursor 1 le 3 bytes");
    n = device_read(dados, sizeof(dados), &cursor2);
    verifica(n == 3 && memcmp(dados, "xyz", 3) == 0,
             "cursor 2 le do inicio (cursores independentes)");

    printf("== maquina de estados ==\n");
    verifica(device_set_mode(MODO_SUSPENSO) == 0, "ONLINE -> SUSPENSO");
    verifica(device_set_mode(MODO_SUSPENSO) == 0, "SUSPENSO -> SUSPENSO (no-op)");
    verifica(device_write("x", 1) == -EAGAIN, "write em SUSPENSO = -EAGAIN");
    pos = 0;
    verifica(device_read(dados, sizeof(dados), &pos) == -EAGAIN,
             "read em SUSPENSO = -EAGAIN");

    verifica(device_set_mode(MODO_OFFLINE) == 0, "SUSPENSO -> OFFLINE");
    verifica(device_write("x", 1) == -ENODEV, "write em OFFLINE = -ENODEV");
    verifica(device_set_mode(MODO_SUSPENSO) == -EPERM,
             "OFFLINE -> SUSPENSO proibido (-EPERM)");
    verifica(device_set_mode(7) == -EINVAL, "modo 7 invalido (-EINVAL)");
    verifica(device_set_mode(-1) == -EINVAL, "modo -1 invalido (-EINVAL)");
    verifica(device_set_mode(MODO_ONLINE) == 0, "OFFLINE -> ONLINE");

    printf("== capacidade ==\n");
    device_reset();
    memset(grande, 'x', sizeof(grande));
    verifica(device_write(grande, sizeof(grande)) == (ssize_t)sizeof(grande),
             "write de 4096 bytes");
    verifica(device_get_size() == VBUF_CAPACIDADE, "buffer cheio");
    verifica(device_write("y", 1) == -ENOSPC, "write extra = -ENOSPC");

    device_reset();
    verifica(device_get_size() == 0, "reset zera o tamanho");

    printf("== limpar uma linha ==\n");
    device_write("um\ndois\ntres", 12);
    verifica(device_clear_line(2) == 5, "linha 2 removida (5 bytes, com o \\n)");
    pos = 0;
    n = device_read(dados, sizeof(dados), &pos);
    verifica(n == 7 && memcmp(dados, "um\ntres", 7) == 0, "sobram as linhas 1 e 3");
    verifica(device_clear_line(2) == 4, "ultima linha sem \\n removida");
    verifica(device_clear_line(2) == -EINVAL, "linha inexistente = -EINVAL");
    verifica(device_clear_line(0) == -EINVAL, "linha 0 = -EINVAL");
    verifica(device_clear_line(1) == 3 && device_get_size() == 0, "linha 1 removida, buffer vazio");
    verifica(device_clear_line(1) == -EINVAL, "buffer vazio = -EINVAL");
    device_write("x\n", 2);
    device_set_mode(MODO_SUSPENSO);
    verifica(device_clear_line(1) == -EAGAIN, "em SUSPENSO = -EAGAIN");
    device_set_mode(MODO_OFFLINE);
    verifica(device_clear_line(1) == -ENODEV, "em OFFLINE = -ENODEV");
    device_set_mode(MODO_ONLINE);
    device_reset();

    printf("== estatisticas ==\n");
    device_get_stats(&antes);
    verifica(device_write("dados", 5) == 5, "write para estatistica");
    device_get_stats(&depois);
    verifica(depois.write_count == antes.write_count + 1, "write_count +1");
    verifica(depois.bytes_written == antes.bytes_written + 5, "bytes_written +5");
    verifica(depois.tamanho == 5, "stats.tamanho = 5");
    verifica(depois.modo == MODO_ONLINE, "stats.modo = ONLINE");

    printf("== concorrencia (%d escritores x %d blocos) ==\n",
           ESCRITORES, ESCRITAS_POR_THREAD);
    device_reset();
    device_get_stats(&antes);

    for (i = 0; i < ESCRITORES; i++) {
        escritores[i].caractere = (char)('A' + i);
        escritores[i].erros = 0;
        if (pthread_create(&threads[i], NULL, escrever_blocos,
                           &escritores[i]) != 0) {
            fprintf(stderr, "pthread_create falhou\n");
            device_destroy();
            return 1;
        }
    }

    erros = 0;
    for (i = 0; i < ESCRITORES; i++) {
        pthread_join(threads[i], NULL);
        erros += escritores[i].erros;
    }

    verifica(erros == 0, "todas as escritas concorrentes tiveram sucesso");
    verifica(device_get_size() == ESCRITORES * ESCRITAS_POR_THREAD * BLOCO,
             "tamanho total = 640 bytes");

    device_get_stats(&depois);
    verifica(depois.write_count - antes.write_count ==
                 ESCRITORES * ESCRITAS_POR_THREAD,
             "write_count +80");
    verifica(depois.bytes_written - antes.bytes_written == 640,
             "bytes_written +640");

    pos = 0;
    n = device_read(dados, sizeof(dados), &pos);
    verifica(n == 640, "read devolve os 640 bytes");
    if (n == 640) {
        int contagem[ESCRITORES] = { 0 };
        int blocos_ok = 1;
        int b, k;

        for (b = 0; b < ESCRITORES * ESCRITAS_POR_THREAD; b++) {
            char c = dados[b * BLOCO];

            for (k = 1; k < BLOCO; k++) {
                if (dados[b * BLOCO + k] != c)
                    blocos_ok = 0;
            }
            if (c < 'A' || c >= 'A' + ESCRITORES)
                blocos_ok = 0;
            else
                contagem[c - 'A']++;
        }
        verifica(blocos_ok, "nenhum bloco foi intercalado por outra thread");

        blocos_ok = 1;
        for (i = 0; i < ESCRITORES; i++) {
            if (contagem[i] != ESCRITAS_POR_THREAD)
                blocos_ok = 0;
        }
        verifica(blocos_ok, "cada escritor gravou 10 blocos");
    }

    device_destroy();

    printf("\n%s (%d falha(s))\n",
           falhas == 0 ? "TODOS OS TESTES PASSARAM" : "HOUVE FALHAS", falhas);
    return falhas == 0 ? 0 : 1;
}
