# Painel gráfico

`ui/painel.py` é uma interface gráfica (Python 3 + Tkinter) para acompanhar e controlar
os dois drivers. É opcional: tudo o que ela faz também pode ser feito com `./client` e
`./mouse_client`.

## Como abrir

Num terminal aberto **dentro da área de trabalho da VM**, na pasta do projeto:

```bash
sudo make start      # se os daemons ainda não estiverem rodando
make painel
```

O `make painel` chama `scripts/painel.sh`, que também funciona depois de um `sudo su -`
(recupera o acesso à tela, `DISPLAY`). Os daemons também podem ser iniciados pelo botão
**Iniciar** do próprio painel.

Pré-visualização sem daemons, em qualquer sistema com Python e Tkinter:

```bash
python3 ui/painel.py --simulado
```

Esse modo reproduz em Python a lógica dos drivers, mostra a faixa **MODO SIMULADO** e não usa
nenhum `/dev`.

## O que mostra e o que permite fazer

A janela (1000×680) tem um quadro para cada driver. O resultado de cada ação aparece no pé
do quadro: em verde quando deu certo, em vermelho com a causa quando falhou (por exemplo,
`write: o vbuf está SUSPENSO (EAGAIN)`).

**`/dev/vbuf`**

| Área | O que faz |
|---|---|
| Daemon | rodando/parado e pid; **Iniciar** (encerra sozinho em 30 min, como o `make start`) e **Parar** (ioctl `SHUTDOWN`) |
| Estado | OFFLINE / ONLINE / SUSPENSO; clicar num estado envia `VBUF_SET_MODE` |
| Escrever | campo de texto + **write** (cada texto vai com `\n`, como o `echo`) |
| Conteúdo do buffer | o que um `cat` leria e a ocupação em bytes; atualiza sozinho quando outro programa escreve (por exemplo, um `echo` no terminal); clicar numa linha a seleciona |
| **read (cat)** / **limpar linha** / **RESET** | lê até o EOF e mostra o conteúdo também no terminal que abriu o painel / remove só a linha selecionada (`VBUF_CLEAR_LINE`) / limpa o buffer |
| Contadores | `opens`, `reads`, `writes` e `erros` do `VBUF_GET_STATS` |

**`/dev/vmouse`**

| Área | O que faz |
|---|---|
| Daemon | igual ao vbuf |
| Tela | ponteiro na área 800×600 do driver e o rastro; clique: mover até o ponto; botão direito: mover e clicar |
| **Pausar/Retomar** e **RESET** | gerador automático e reset do estado |
| **Mover o ponteiro real** | liga o `VMOUSE_SET_REAL`: o ponteiro do sistema passa a seguir o desenho da tela (`mouse.md`, seção 5); Ctrl+C no teclado desliga |
| **Injetar** | `VMOUSE_INJECT` com dx, dy e, opcionalmente, clique |
| Fila | ocupação (de 256) e eventos descartados |
| Eventos | cada `struct input_event` lido, decodificado (`EV_REL REL_X +4`); "ler eventos" liga/desliga a leitura |

## Comportamentos que vale saber

- **O painel também é um cliente.** As consultas periódicas contam como ioctls no vbuf, e
  a leitura de eventos disputa a fila do mouse com outros leitores. Feche o painel antes de
  rodar `make test`; senão o teste do mouse encontra a fila já consumida.
- **Leitura de eventos consome a fila.** Com "ler eventos" ligado, a fila do mouse fica
  quase vazia. Desligando, ela enche até 256 e os eventos mais antigos passam a ser
  descartados (o contador "descartados" sobe).
- **Ponteiro real** exige que o painel rode com o mesmo usuário que iniciou os daemons (ou
  root) e que exista `/dev/uinput` (`sudo modprobe uinput`). Com o gerador ativo, o
  ponteiro do sistema anda sozinho (sem clicar) e o mouse físico não consegue tirá-lo do
  lugar: **Ctrl+C** no teclado desliga o ponteiro real e a caixa desmarca sozinha. Na VM,
  desligue a integração de mouse do VirtualBox para ver o cursor andar.
- **Fechar o painel** com daemons que ele iniciou pergunta se deve encerrá-los. O log
  desses daemons fica em `/tmp/painel-<daemon>.log`.
- Fora do root, o painel inicia os daemons com `sudo` (pede a senha numa janela, se for
  preciso).
