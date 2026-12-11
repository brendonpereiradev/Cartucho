# Cartucho

App com janela para mandar e instalar arquivos no Nintendo Switch pela rede local. Você arrasta os jogos, o Cartucho organiza a fila por jogo (base, atualização, DLC) e manda tudo para o DBI instalar, um por um. Dá para deixar rodando de madrugada.

![Tela de instalação do Cartucho](docs/tela-instalar.png)

O Cartucho só transfere arquivos que você já tem no seu computador (seus dumps, saves, homebrew, mods). Ele não baixa, não indica e não distribui jogos.

## O que tem na janela

- **Instalar jogos**: arraste arquivos ou pastas. O Cartucho agrupa por jogo, coloca na ordem base, atualização, DLC, mostra a prévia da fila e manda para a porta de instalação do DBI, com progresso por arquivo e total. Se algo falhar, aparece o botão "Tentar de novo as falhas".
- **Arquivos no SD**: navega nas pastas do cartão SD e envia homebrew, mods e saves (ftpd, sys-ftpd ou DBI na porta 5000).
- **Home server**: liga um servidor HTTP no PC para o modo "Home server" do DBI e mostra a linha pronta para o `dbi.config`.
- **Seu Switch** (barra da esquerda): o IP fica salvo e o botão Testar diz se o FTP e o DBI estão respondendo.

A interface é feita com [PySide6](https://doc.qt.io/qtforpython-6/) (Qt), com tema escuro.

## Instalação

### Windows (arquivo .exe)

Baixe o `Cartucho.exe` da página **Releases** do repositório e dê dois cliques. Ele se atualiza sozinho (veja abaixo), então só precisa baixar uma vez.

### Rodando pelo código (Windows, Linux ou macOS)

Precisa de Python 3.10 ou mais novo.

```bash
git clone https://github.com/brendonpereiradev/cartucho.git
cd cartucho
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install .
```

Depois disso, para abrir a janela: `cartucho` (ou `python -m cartucho`).

## Atualização automática

Toda vez que abre, o Cartucho pergunta ao GitHub qual é o último Release deste repositório. Não precisa clicar em nada:

- **No Cartucho.exe**: se tiver versão nova, ele baixa o .exe novo para a mesma pasta, confere o SHA-256 publicado no Release, troca o arquivo e abre de novo já atualizado. Se a fila de instalação estiver rodando, ele espera e troca quando você fechar.
- **Rodando pelo código**: ele só avisa na barra da esquerda que tem versão nova (aí é `git pull` e `pip install .`).
- **Sem internet ou com erro**: abre normal e anota o motivo em `~/.cartucho/atualizacao.log`.

A consulta é anônima, sem token dentro do app. Por isso **só funciona com o repositório público**: com ele privado, o GitHub responde que não achou nada e o Cartucho só anota isso no log.

Para lançar uma versão nova: mude a versão em `src/cartucho/__init__.py` e no `pyproject.toml` e faça o commit. Depois, na aba **Actions**, abra **app-windows**, clique em **Run workflow** e marque **publicar**. O GitHub Actions gera o .exe, calcula o SHA-256, cria a tag `v<versão>` e publica o Release. Criar a tag na mão (`git tag v0.4.0` e `git push origin v0.4.0`) faz a mesma coisa.

## No Switch

Funciona com servidores FTP homebrew:

- **DBI**: no menu principal, "Run FTP server". Segundo a [documentação do DBI](https://github.com/rashevskyv/dbi), a porta 5000 dá acesso aos arquivos do SD e a porta 6000 instala os arquivos recebidos.
- **ftpd ou sys-ftpd**: acesso ao cartão SD, normalmente na porta 5000 (só para a tela Arquivos no SD).

O IP do Switch aparece na tela do DBI ou do ftpd, ou em Configurações > Internet.

## Instalar de madrugada

1. Abra o Cartucho e coloque o IP do Switch na barra da esquerda.
2. Arraste a pasta com os jogos para a tela **Instalar jogos** e confira a prévia.
3. Clique em **Instalar tudo**.
4. No Switch, abra o DBI e escolha **Run FTP server**.

Com a opção "Esperar o DBI ligar" (padrão 30 min), dá para clicar em Instalar tudo antes de abrir o DBI: o Cartucho fica esperando o Switch aparecer na rede.

Durante a fila:

- Cada arquivo vai numa conexão própria. Se cair, ele espera e tenta de novo (padrão 3 tentativas).
- O que já foi instalado fica anotado em `~/.cartucho/instalados.json`. Com "Pular o que já foi instalado" marcado, se o PC desligar no meio, é só montar a fila de novo que ele pula o que terminou.
- O botão **Parar** termina o arquivo atual e para a fila.
- No fim aparece um aviso verde (tudo certo) ou vermelho (com erro), e a janela pisca na barra de tarefas.

### Jogo base, atualização e DLC

Um jogo muitas vezes vem em vários arquivos. Pode jogar tudo junto que o Cartucho manda primeiro o jogo base, depois a atualização, depois as DLCs (DLC 1, 2, 3...), e só então passa para o próximo jogo.

Para saber o que é cada arquivo, ele lê o title ID que costuma vir no nome, tipo `Jogo [0100AAAA00000000][v0].nsp`:

| Final do title ID | O que é |
| --- | --- |
| `...000` | jogo base |
| `...800` | atualização do mesmo jogo |
| outro (o ID base + `0x1000` + número da DLC) | DLC |

Se o nome não tiver title ID, ele procura palavras como `UPD`, `Update` ou `DLC` no nome, e o resto conta como jogo base. Nesse caso, arquivos da mesma pasta ficam juntos. A coluna "Tipo" da prévia mostra como cada arquivo foi entendido.

### O que ainda depende de você

Não é 100% sem toque, então fica registrado:

- **Abrir o DBI e ligar o FTP** precisa ser feito no Switch. O Cartucho não consegue abrir o DBI sozinho.
- **O Switch não pode entrar em suspensão** durante a fila. Deixe no carregador ou no dock e confira a suspensão automática em Configurações. No `dbi.config`, a opção `TurnOffScreen=true` da seção `[FTP]` apaga a tela enquanto o FTP roda.
- **Espaço livre**: arquivos NSZ e XCZ são comprimidos e ocupam mais espaço depois de instalados.
- **Destino SD ou memória interna** e outras opções de instalação são as do DBI. A documentação do DBI não detalha como escolher isso pela porta 6000, então confira no próprio DBI.
- O Cartucho foi testado com um servidor FTP falso no PC (veja os testes), não com um Switch de verdade. O comportamento da porta 6000 vem da documentação do DBI. Vale testar com um arquivo pequeno antes de deixar uma fila grande rodando.

## Home server (alternativa)

Na tela **Home server**, escolha a pasta e clique em **Ligar servidor**. Copie a linha que aparece para a seção `[Network sources]` do `dbi.config`, abra o DBI e escolha **Home server**. Nesse modo você escolhe os arquivos na tela do Switch, então é menos automático. O servidor não tem senha, use só na rede de casa.

## Cartão SD em FAT32

Se o SD estiver em FAT32, nenhum arquivo maior que 4 GB cabe nele como um arquivo só. Isso vale para a tela Arquivos no SD.

## Desenvolvimento

```bash
pip install -e ".[dev]"
pytest
```

Os testes sobem um servidor FTP falso com o [pyftpdlib](https://github.com/giampaolo/pyftpdlib) e abrem a janela sem tela (`QT_QPA_PLATFORM=offscreen`), clicando nos botões com o pytest-qt. O GitHub Actions roda os testes em cada push.

```
src/cartucho/
  gui.py       janela (PySide6)
  icons.py     ícones em SVG
  client.py    conexão FTP, listar, criar pasta, enviar
  install.py   fila de instalação, ordem base/atualização/DLC
  serve.py     servidor HTTP para o Home server do DBI
  settings.py  guarda IP, portas e pastas
  updater.py   atualização automática pelo GitHub Releases
packaging/     entrada usada para gerar o .exe
tests/         testes com pytest
```

## Ideias para depois

- Retomar um envio interrompido do ponto onde parou (comando REST do FTP).
- Achar o Switch na rede sozinho, sem digitar o IP.

## Licença

MIT. Veja [LICENSE](LICENSE).
