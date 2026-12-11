# Cartucho

Cliente em Python para mandar arquivos do PC para o Nintendo Switch pela rede local, usando FTP. Ele também tem uma fila de instalação que usa o FTP do DBI, pensada para deixar rodando de madrugada sem ninguém mexendo.

O Cartucho só transfere arquivos que você já tem no seu computador (seus dumps, saves, homebrew, mods). Ele não baixa, não indica e não distribui jogos.

## O que ele faz

- `put`: envia um ou vários arquivos (ou pastas inteiras) para o cartão SD, com barra de progresso.
- `ls`, `mkdir`, `rm`: lista, cria pastas e apaga arquivos no Switch.
- `install`: manda uma fila de NSP/NSZ/XCI/XCZ para a porta de instalação do DBI, um por vez, tentando de novo se a conexão cair e lembrando o que já foi instalado.
- `serve`: serve uma pasta do PC por HTTP para o modo "Home server" do DBI.
- `gui`: uma janela simples (Tkinter) para escolher arquivos e enviar.

Não precisa de nenhuma biblioteca fora a padrão do Python.

## Instalação

Precisa de Python 3.10 ou mais novo.

```bash
git clone https://github.com/brendonpereiradev/cartucho.git
cd cartucho
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e .
```

Depois disso o comando `cartucho` fica disponível. Também dá para rodar com `python -m cartucho`.

Para não digitar o IP toda hora:

```bash
# Linux/macOS
export CARTUCHO_HOST=192.168.0.50
# Windows (PowerShell)
$env:CARTUCHO_HOST = "192.168.0.50"
```

## No Switch

Funciona com qualquer servidor FTP homebrew. Os que eu uso:

- **ftpd ou sys-ftpd**: acesso ao cartão SD, normalmente na porta 5000.
- **DBI**: no menu principal, "Run FTP server". Segundo a [documentação do DBI](https://github.com/rashevskyv/dbi), a porta 5000 dá acesso aos arquivos do SD e a porta 6000 instala os arquivos recebidos.

O IP do Switch aparece na tela do ftpd ou do DBI, ou em Configurações > Internet.

## Usando

```bash
# testar a conexão
cartucho --host 192.168.0.50 info

# ver o que tem no SD
cartucho --host 192.168.0.50 ls /switch

# mandar homebrew e uma pasta de mods
cartucho --host 192.168.0.50 put app.nro --dest /switch/app
cartucho --host 192.168.0.50 put ./MeuMod --dest /atmosphere/contents
```

A porta padrão é 5000. Se o seu servidor usa outra, passe `--port`. Se ele pede usuário e senha, use `--user` e a variável `CARTUCHO_PASSWORD`.

## Instalar de madrugada com o DBI

A ideia: deixar o PC mandando a fila e o DBI instalando cada jogo assim que recebe.

1. No Switch, abra o DBI e escolha **Run FTP server**. Esse é o único toque no Switch.
2. No PC, rode:

```bash
cartucho --host 192.168.0.50 install ~/MeusDumps --wait 30
```

O que acontece:

- Ele procura NSP, NSZ, XCI e XCZ dentro da pasta (inclusive subpastas) e manda todos.
- Cada jogo vai na ordem **base, atualização, DLC** (veja abaixo como ele descobre isso).
- Com `--wait 30`, ele espera até 30 minutos o DBI aparecer na rede antes de começar. Dá para rodar o comando primeiro e abrir o DBI depois.
- Cada arquivo vai para a porta 6000 numa conexão própria. Se cair, ele espera e tenta de novo (`--retries`, padrão 3).
- O que já foi instalado fica anotado em `~/.cartucho/instalados.json`. Se o PC desligar no meio, é só rodar de novo que ele pula o que já terminou. Use `--again` para ignorar essa lista.
- No fim aparece um resumo com o que foi enviado, pulado e o que deu erro.

Para conferir a fila e a ordem sem enviar nada:

```bash
cartucho install ~/MeusDumps --dry-run
```

### Jogo base, atualização e DLC

Um jogo muitas vezes vem em vários arquivos. Pode jogar tudo na mesma pasta que o Cartucho organiza a fila assim: primeiro o jogo base, depois a atualização, depois as DLCs (DLC 1, 2, 3...), e só então passa para o próximo jogo.

Para saber o que é cada arquivo, ele lê o title ID que costuma vir no nome, tipo `Jogo [0100AAAA00000000][v0].nsp`:

| Final do title ID | O que é |
| --- | --- |
| `...000` | jogo base |
| `...800` | atualização do mesmo jogo |
| outro (o ID base + `0x1000` + número da DLC) | DLC |

Se o nome não tiver title ID, ele procura palavras como `UPD`, `Update` ou `DLC` no nome, e o resto conta como jogo base. Nesse caso, arquivos da mesma pasta ficam juntos. O `--dry-run` mostra como cada arquivo foi entendido, então dá para conferir antes de deixar rodando.

### O que ainda depende de você

Eu não quero prometer que é 100% automático, então fica registrado:

- **Abrir o DBI e ligar o FTP** precisa ser feito no Switch. O Cartucho não consegue abrir o DBI sozinho.
- **O Switch não pode entrar em suspensão** durante a fila. Deixe ele no carregador ou no dock e confira a suspensão automática em Configurações. No `dbi.config`, a opção `TurnOffScreen=true` da seção `[FTP]` apaga a tela enquanto o FTP roda.
- **Espaço livre**: arquivos NSZ e XCZ são comprimidos e ocupam mais espaço depois de instalados.
- **Destino SD ou memória interna** e outras opções de instalação são as do DBI. A documentação do DBI não detalha como escolher isso pela porta 6000, então confira no próprio DBI.
- Eu testei o Cartucho com um servidor FTP falso no PC (veja os testes). O comportamento da porta 6000 vem da documentação do DBI. Vale testar com um arquivo pequeno antes de deixar uma fila grande rodando.

### Alternativa: modo Home server do DBI

O DBI também instala a partir de um servidor HTTP no PC. Nesse modo você escolhe os arquivos na tela do Switch, então é menos automático.

```bash
cartucho serve ~/MeusDumps
```

Ele mostra a linha para colocar no `dbi.config`, algo como:

```ini
[Network sources]
Cartucho=ApacheHTTP|http://192.168.0.10:8000/
```

Depois é só abrir o DBI, escolher **Home server** e selecionar os arquivos. Esse servidor não tem senha, então use só na sua rede de casa.

## Interface gráfica

```bash
cartucho gui
```

Preencha o IP, a porta e a pasta de destino, adicione arquivos ou pastas e clique em **Enviar**. No Linux pode ser preciso instalar o pacote `python3-tk`.

## Cartão SD em FAT32

Se o SD estiver em FAT32, nenhum arquivo maior que 4 GB cabe nele como um arquivo só. Isso vale para o `put`.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest
```

Os testes sobem um servidor FTP falso com o [pyftpdlib](https://github.com/giampaolo/pyftpdlib), então rodam sem Switch. O GitHub Actions roda os testes em cada push.

Estrutura:

```
src/cartucho/
  client.py    conexão FTP, listar, criar pasta, enviar
  install.py   fila de instalação pela porta 6000 do DBI
  serve.py     servidor HTTP para o Home server do DBI
  progress.py  barra de progresso do terminal
  cli.py       linha de comando
  gui.py       interface Tkinter
tests/         testes com pytest
```

## Ideias para depois

- Retomar um envio interrompido do ponto onde parou (comando REST do FTP).
- Botão de instalação pelo DBI na interface gráfica.
- Um módulo no Switch que abra o DBI e ligue o FTP sozinho, para tirar o último toque manual.

## Licença

MIT. Veja [LICENSE](LICENSE).
