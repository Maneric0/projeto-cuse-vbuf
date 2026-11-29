#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include "ioctl_cmds.h"

static const char *caminho = "/dev/vbuf";

static const char *nome_modo(int modo)
{
    static const char *nomes[] = { "OFFLINE", "ONLINE", "SUSPENSO" };
    return modo >= 0 && modo <= 2 ? nomes[modo] : "DESCONHECIDO";
}

static int falha(const char *operacao)
{
    fprintf(stderr, "%s: %s\n", operacao, strerror(errno));
    return 1;
}

static int abrir(int flags)
{
    int fd = open(caminho, flags);
    if (fd < 0)
        falha(caminho);
    return fd;
}

static int executar_ioctl(unsigned long cmd, void *arg, const char *nome)
{
    int fd = abrir(O_RDWR);
    if (fd < 0)
        return 1;
    int ret = ioctl(fd, cmd, arg);
    int erro = errno;
    close(fd);
    errno = erro;
    return ret < 0 ? falha(nome) : 0;
}

static int cmd_write(const char *texto)
{
    int fd = abrir(O_WRONLY);
    if (fd < 0)
        return 1;
    ssize_t n = write(fd, texto, strlen(texto));
    int erro = errno;
    close(fd);
    errno = erro;
    if (n < 0)
        return falha("write");
    printf("%zd bytes escritos\n", n);
    return 0;
}

static int cmd_read(void)
{
    char dados[VBUF_CAPACIDADE];
    size_t total = 0;
    ssize_t n;

    int fd = abrir(O_RDONLY);
    if (fd < 0)
        return 1;
    while ((n = read(fd, dados, sizeof(dados))) > 0) {
        fwrite(dados, 1, (size_t)n, stdout);
        total += (size_t)n;
    }
    int erro = errno;
    close(fd);
    errno = erro;
    if (n < 0)
        return falha("read");
    printf("\n(%zu bytes lidos)\n", total);
    return 0;
}

static int cmd_stats(void)
{
    struct vbuf_stats s;
    if (executar_ioctl(VBUF_GET_STATS, &s, "VBUF_GET_STATS"))
        return 1;
    printf("modo:          %s\n", nome_modo(s.modo));
    printf("tamanho:       %lu/%d bytes\n", (unsigned long)s.tamanho, VBUF_CAPACIDADE);
    printf("opens:         %lu\n", (unsigned long)s.open_count);
    printf("reads:         %lu (%lu bytes)\n", (unsigned long)s.read_count, (unsigned long)s.bytes_read);
    printf("writes:        %lu (%lu bytes)\n", (unsigned long)s.write_count, (unsigned long)s.bytes_written);
    printf("ioctls:        %lu\n", (unsigned long)s.ioctl_count);
    printf("erros:         %lu\n", (unsigned long)s.error_count);
    return 0;
}

static int cmd_reset(void)
{
    if (executar_ioctl(VBUF_RESET, NULL, "VBUF_RESET"))
        return 1;
    printf("buffer limpo\n");
    return 0;
}

static int cmd_clear_line(uint32_t linha)
{
    if (executar_ioctl(VBUF_CLEAR_LINE, &linha, "VBUF_CLEAR_LINE"))
        return 1;
    printf("linha %u removida\n", linha);
    return 0;
}

static int cmd_set_mode(int modo)
{
    if (executar_ioctl(VBUF_SET_MODE, &modo, "VBUF_SET_MODE"))
        return 1;
    printf("modo alterado para %s\n", nome_modo(modo));
    return 0;
}

static int cmd_get_mode(void)
{
    int modo;
    if (executar_ioctl(VBUF_GET_MODE, &modo, "VBUF_GET_MODE"))
        return 1;
    printf("%s\n", nome_modo(modo));
    return 0;
}

static int cmd_size(void)
{
    uint64_t tamanho;
    if (executar_ioctl(VBUF_GET_SIZE, &tamanho, "VBUF_GET_SIZE"))
        return 1;
    printf("%lu\n", (unsigned long)tamanho);
    return 0;
}

static int cmd_invalido(void)
{
    return executar_ioctl(_IO(VBUF_IOCTL_MAGIC, 99), NULL, "ioctl invalido");
}

static int cmd_info(void)
{
    struct vdaemon_info info;
    if (executar_ioctl(VBUF_GET_INFO, &info, "VBUF_GET_INFO"))
        return 1;
    printf("pid=%d dono_uid=%u ativo_ha=%llu tempo_limite=%u tempo_restante=%u\n",
           (int)info.pid, (unsigned)info.dono_uid, (unsigned long long)info.ativo_ha,
           (unsigned)info.tempo_limite, (unsigned)info.tempo_restante);
    return 0;
}

static int cmd_shutdown(void)
{
    if (executar_ioctl(VBUF_SHUTDOWN, NULL, "VBUF_SHUTDOWN"))
        return 1;
    printf("daemon encerrando\n");
    return 0;
}

static void ler_linha(const char *rotulo, char *destino, size_t tamanho)
{
    printf("%s", rotulo);
    if (fgets(destino, (int)tamanho, stdin) == NULL)
        destino[0] = '\0';
    destino[strcspn(destino, "\n")] = '\0';
}

static int menu(void)
{
    char linha[VBUF_CAPACIDADE];

    for (;;) {
        printf("\n=== VBUF Client ===\n"
               "1. Escrever dados\n2. Ler dados\n3. Ver estatisticas\n"
               "4. Resetar dispositivo\n5. Alterar modo\n6. Ver tamanho atual\n"
               "7. Limpar uma linha\n0. Sair\n");
        ler_linha("Opcao: ", linha, sizeof(linha));

        switch (linha[0]) {
        case '1':
            ler_linha("Texto: ", linha, sizeof(linha) - 1);
            strcat(linha, "\n");
            cmd_write(linha);
            break;
        case '2': cmd_read(); break;
        case '3': cmd_stats(); break;
        case '4': cmd_reset(); break;
        case '5':
            ler_linha("Modo (0=OFFLINE, 1=ONLINE, 2=SUSPENSO): ", linha, sizeof(linha));
            cmd_set_mode(atoi(linha));
            break;
        case '6': cmd_size(); break;
        case '7':
            ler_linha("Linha (a partir de 1): ", linha, sizeof(linha));
            cmd_clear_line((uint32_t)strtoul(linha, NULL, 10));
            break;
        case '0': return 0;
        default: printf("opcao invalida\n");
        }
    }
}

static int uso(void)
{
    fprintf(stderr, "uso: client [write <texto> | read | stats | reset | clearline <n> |"
                    " mode <0|1|2> | getmode | size | info | shutdown | invalido]\n"
                    "(sem argumentos abre o menu interativo;"
                    " VBUF_DEV troca o dispositivo)\n");
    return 2;
}

int main(int argc, char *argv[])
{
    if (getenv("VBUF_DEV"))
        caminho = getenv("VBUF_DEV");
    if (argc < 2)
        return menu();

    const char *cmd = argv[1];
    if (strcmp(cmd, "write") == 0 && argc == 3) return cmd_write(argv[2]);
    if (strcmp(cmd, "read") == 0) return cmd_read();
    if (strcmp(cmd, "stats") == 0) return cmd_stats();
    if (strcmp(cmd, "reset") == 0) return cmd_reset();
    if (strcmp(cmd, "clearline") == 0 && argc == 3)
        return cmd_clear_line((uint32_t)strtoul(argv[2], NULL, 10));
    if (strcmp(cmd, "mode") == 0 && argc == 3) return cmd_set_mode(atoi(argv[2]));
    if (strcmp(cmd, "getmode") == 0) return cmd_get_mode();
    if (strcmp(cmd, "size") == 0) return cmd_size();
    if (strcmp(cmd, "info") == 0) return cmd_info();
    if (strcmp(cmd, "shutdown") == 0) return cmd_shutdown();
    if (strcmp(cmd, "invalido") == 0) return cmd_invalido();
    return uso();
}
