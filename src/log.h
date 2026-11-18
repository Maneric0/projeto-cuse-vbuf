#ifndef VBUF_LOG_H
#define VBUF_LOG_H

#include <stdarg.h>

typedef enum {
    NIVEL_DEBUG = 0,
    NIVEL_INFO,
    NIVEL_AVISO,
    NIVEL_ERRO
} log_nivel_t;

void log_iniciar(const char *programa);

log_nivel_t log_nivel_de_string(const char *nome);

void log_definir_nivel(log_nivel_t nivel);

void log_mensagem(log_nivel_t nivel, const char *formato, ...)
#if defined(__GNUC__) || defined(__clang__)
    __attribute__((format(printf, 2, 3)))
#endif
    ;

#define log_debug(...) log_mensagem(NIVEL_DEBUG, __VA_ARGS__)
#define log_info(...)  log_mensagem(NIVEL_INFO, __VA_ARGS__)
#define log_aviso(...) log_mensagem(NIVEL_AVISO, __VA_ARGS__)
#define log_erro(...)  log_mensagem(NIVEL_ERRO, __VA_ARGS__)

#endif
