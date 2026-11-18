#include "log.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static log_nivel_t g_nivel = NIVEL_INFO;
static const char *g_programa = "vbuf";

static const char *nome_do_nivel(log_nivel_t nivel)
{
    switch (nivel) {
    case NIVEL_DEBUG:
        return "DEBUG";
    case NIVEL_INFO:
        return "INFO";
    case NIVEL_AVISO:
        return "AVISO";
    case NIVEL_ERRO:
        return "ERRO";
    }
    return "?";
}

static int iguais_sem_caixa(const char *a, const char *b)
{
    while (*a != '\0' && *b != '\0') {
        char ca = (*a >= 'A' && *a <= 'Z') ? (char)(*a - 'A' + 'a') : *a;
        char cb = (*b >= 'A' && *b <= 'Z') ? (char)(*b - 'A' + 'a') : *b;
        if (ca != cb)
            return 0;
        a++;
        b++;
    }
    return *a == '\0' && *b == '\0';
}

log_nivel_t log_nivel_de_string(const char *nome)
{
    if (nome == NULL)
        return NIVEL_INFO;
    if (iguais_sem_caixa(nome, "debug"))
        return NIVEL_DEBUG;
    if (iguais_sem_caixa(nome, "info"))
        return NIVEL_INFO;
    if (iguais_sem_caixa(nome, "aviso") || iguais_sem_caixa(nome, "warn"))
        return NIVEL_AVISO;
    if (iguais_sem_caixa(nome, "erro") || iguais_sem_caixa(nome, "error"))
        return NIVEL_ERRO;
    return NIVEL_INFO;
}

void log_definir_nivel(log_nivel_t nivel)
{
    g_nivel = nivel;
}

void log_iniciar(const char *programa)
{
    const char *env;

    if (programa != NULL && *programa != '\0')
        g_programa = programa;

    env = getenv("VBUF_LOG");
    if (env != NULL && *env != '\0')
        g_nivel = log_nivel_de_string(env);
}

void log_mensagem(log_nivel_t nivel, const char *formato, ...)
{
    struct timespec agora;
    struct tm local;
    char hora[64];
    char texto[1024];
    long milissegundos;
    va_list args;

    if (nivel < g_nivel)
        return;

    clock_gettime(CLOCK_REALTIME, &agora);
    localtime_r(&agora.tv_sec, &local);

    milissegundos = agora.tv_nsec / 1000000L;
    if (milissegundos < 0)
        milissegundos = 0;
    if (milissegundos > 999)
        milissegundos = 999;

    snprintf(hora, sizeof(hora), "%02d:%02d:%02d.%03ld",
             local.tm_hour, local.tm_min, local.tm_sec, milissegundos);

    va_start(args, formato);
    vsnprintf(texto, sizeof(texto), formato, args);
    va_end(args);

    fprintf(stderr, "[%s] [%-5s] %s: %s\n",
            hora, nome_do_nivel(nivel), g_programa, texto);
}
