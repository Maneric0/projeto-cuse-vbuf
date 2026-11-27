# Painel gráfico

`ui/painel.py` é uma interface gráfica (Python 3 + Tkinter) para acompanhar e controlar
os dois drivers. É opcional: tudo o que ela faz também pode ser feito com `./client` e
`./mouse_client`.

## Como abrir

Num terminal aberto **dentro da área de trabalho da VM**, como root, na pasta do projeto:

```bash
make painel
```

O `make painel` chama `scripts/painel.sh`, que recupera o acesso à tela (`DISPLAY`), apagado
pelo `sudo su -`. Se os daemons não estiverem rodando, inicie-os pelo próprio painel (botão
**Iniciar**) ou com `make start` antes.

Pré-visualização sem daemons, em qualquer sistema com Python e Tkinter:

```bash
python3 ui/painel.py --simulado
```

Esse modo reproduz em Python a lógica dos drivers, mostra a faixa **MODO SIMULADO** e não usa
nenhum `/dev`.

## O que mostra e o que permite fazer

| Área | Informações | Ações |
|---|---|---|
| Daemon (vbuf e vmouse) | rodando/parado, pid, tempo ativo, tempo restante (barra) | **Iniciar** com tempo máximo (padrão 600 s) e log debug; **Parar** (ioctl `SHUTDOWN`) |
| Máquina de estados do vbuf | estado atual destacado; transição proibida indicada | clicar num estado envia `VBUF_SET_MODE` |
| Buffer | ocupação (bytes e %) e conteúdo lido | `write` (com ou sem `\n`), `read` até o EOF, `RESET` |
| Estatísticas do vbuf | opens, reads, writes, ioctls (e quantos foram do painel), erros, bytes; gráfico de operações por segundo | — |
| Tela do mouse | ponteiro na área 800×600, rastro, botão pressionado em vermelho | clique esquerdo: mover até o ponto; clique direito: mover e clicar |
| Estado do mouse | posição, botão, modo, gerados, lidos, descartados, ocupação da fila; gráfico de eventos por segundo | pausar/retomar, `RESET`, clique, `VMOUSE_INJECT` com dx/dy |
| Eventos | cada `struct input_event` lido, decodificado (`EV_REL REL_X +4`) | ligar/desligar a leitura |
| Log | saída dos daemons iniciados pelo painel e mensagens do painel | — |

Erros aparecem no log com o código e a causa, por exemplo:
`SET_MODE SUSPENSO: Operation not permitted (EPERM): não permitido (transição proibida...)`.

## Comportamentos que vale saber

- **O painel também é um cliente.** As consultas periódicas contam em `ioctl_count` do vbuf
  (por isso o contador aparece como `N (M do painel)`) e a leitura de eventos disputa a fila
  do mouse com outros leitores. Antes de rodar `make test` com o painel aberto, desmarque
  **atualizar ao vivo**; senão o teste do mouse encontra a fila já consumida.
- **Leitura de eventos consome a fila.** Com "ler eventos" ligado, a fila do mouse fica
  quase vazia. Desligando, ela enche até 256 e os eventos mais antigos passam a ser
  descartados (o contador "descartados" sobe).
- **Fechar o painel** com daemons que ele iniciou pergunta se deve encerrá-los. Se forem
  mantidos, continuam valendo o tempo máximo e o log em `/tmp/painel-<daemon>.log`.
- Fora do root, o painel inicia os daemons com `sudo` (pede a senha numa janela) e só
  consegue pará-los se foi o mesmo usuário que os iniciou.
