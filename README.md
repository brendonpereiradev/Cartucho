<p align="center">
  <img src="docs/brand/cartucho-logo-animated.svg" width="560" alt="Cartucho, FTP e instalação no Switch">
</p>

<p align="center">
  App com janela para mandar e instalar arquivos no Nintendo Switch pela rede local, com fila de instalação pelo DBI.
</p>

---

## Sobre o projeto

O **Cartucho** manda arquivos do computador para o Nintendo Switch pela rede de casa. Você arrasta os jogos, o Cartucho organiza a fila por jogo (base, atualização, DLC) e manda tudo para o DBI instalar, um por um. Dá para deixar rodando de madrugada.

![Tela de instalação do Cartucho](docs/tela-instalar.png)

O Cartucho só transfere arquivos que você já tem no seu computador (seus dumps, saves, homebrew, mods). Ele não baixa, não indica e não distribui jogos.

O código fica em `src/cartucho/`: `gui.py` (janela em PySide6, com tema escuro e as fontes IBM Plex em `fonts/`), `icons.py` (ícones em SVG), `client.py` (conexão FTP, listar, criar pasta, enviar), `install.py` (fila de instalação e ordem base, atualização e DLC), `serve.py` (servidor HTTP para o Home server do DBI), `settings.py` (guarda IP, portas e pastas), `history.py` (histórico de envios), `discover.py` (acha o Switch na rede) e `updater.py` (atualização automática pelo GitHub Releases). A pasta `packaging/` tem a entrada usada para gerar o .exe e `tests/` tem os testes com pytest.

---

## Funcionalidades

| Funcionalidade | Descrição |
|---|---|
| Instalar jogos | Arraste arquivos ou pastas. O Cartucho agrupa por jogo, coloca na ordem base, atualização, DLC, mostra a prévia da fila e manda para a porta de instalação do DBI, com progresso por arquivo e total. Se algo falhar, aparece o botão "Tentar de novo as falhas". |
| Arquivos no SD | Navega nas pastas do cartão SD e envia homebrew, mods e saves (ftpd, sys-ftpd ou DBI na porta 5000). |
| Home server | Liga um servidor HTTP no PC para o modo "Home server" do DBI e mostra a linha pronta para o `dbi.config`. |
| Seu Switch | Na barra da esquerda, o IP fica salvo. **Procurar** acha o Switch na rede sozinho e **Testar** diz se o FTP e o DBI estão respondendo. Se o IP mudar (depois de reiniciar o Switch, por exemplo), a fila procura o DBI na rede e troca o IP sozinha. |
| Histórico | Cada arquivo mandado para o DBI fica anotado: quando, tamanho, tempo, velocidade, tentativas e se terminou bem. |
| Fila resistente | Cada arquivo vai numa conexão própria. Se a conexão cair, o Cartucho espera o DBI voltar antes de tentar de novo. O que já foi instalado fica anotado para não repetir, e se o app fechar no meio, ele oferece continuar a fila na próxima vez. |
| Atualização automática | O Cartucho.exe se atualiza sozinho pelo último Release do GitHub, conferindo o SHA-256. |

---

## Stack

- **Python 3.10 ou mais novo**: app inteiro, com `ftplib` para o FTP e `http.server` para o Home server.
- **PySide6 (Qt)**: interface com tema escuro.
- **PyInstaller**: geração do `Cartucho.exe` de um arquivo só.
- **pytest, pytest-qt e pyftpdlib**: testes com servidor FTP falso e janela sem tela.
- **GitHub Actions**: testes em cada push e publicação do .exe no Release.

---

## Como executar

Há duas formas de usar o Cartucho:

| | Baixar o release | Executar o código-fonte |
|---|---|---|
| Para quem | Quem só quer instalar os jogos no Switch. | Quem vai alterar ou testar o código, ou usa Linux ou macOS. |
| O que baixar | `Cartucho.exe`, um arquivo único. | O repositório inteiro, com `git clone`. |
| Precisa do Python | Não. | Sim, o Python 3.10 ou mais novo. |
| Atualização | Sozinho, ao abrir. | Avisa na barra da esquerda; atualize com `git pull` e `pip install .`. |

Nas duas formas é preciso ter, no Switch, o DBI ou um servidor FTP homebrew (ftpd ou sys-ftpd), e o PC e o Switch na mesma rede.

### Opção 1: baixar o release

Baixe o `Cartucho.exe` da página **Releases** do repositório e dê dois cliques. Ele se atualiza sozinho (veja [Atualização automática](#atualização-automática)), então só precisa baixar uma vez.

### Opção 2: executar o código-fonte

1. Clone o repositório e instale:

   ```bash
   git clone https://github.com/brendonpereiradev/cartucho.git
   cd cartucho
   python -m venv .venv
   # Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
   pip install .
   ```

2. Abra a janela com `cartucho` (ou `python -m cartucho`).

### Comandos disponíveis

| Comando | Descrição |
|---|---|
| `pip install .` | Instala o Cartucho e o comando `cartucho`. |
| `cartucho` | Abre a janela. |
| `pip install -e ".[dev]"` | Instala em modo de desenvolvimento, com as bibliotecas de teste. |
| `pytest` | Executa os testes. Eles sobem um servidor FTP falso com o [pyftpdlib](https://github.com/giampaolo/pyftpdlib) e abrem a janela sem tela (`QT_QPA_PLATFORM=offscreen`), clicando nos botões com o pytest-qt. O GitHub Actions roda os testes em cada push. |

---

## Como usar

### No Switch

Funciona com servidores FTP homebrew:

- **DBI**: no menu principal, "Run FTP server". Segundo a [documentação do DBI](https://github.com/rashevskyv/dbi), a porta 5000 dá acesso aos arquivos do SD e a porta 6000 instala os arquivos recebidos.
- **ftpd ou sys-ftpd**: acesso ao cartão SD, normalmente na porta 5000 (só para a tela Arquivos no SD).

O IP do Switch aparece na tela do DBI ou do ftpd, ou em Configurações > Internet.

### Instalar de madrugada

1. Abra o Cartucho e coloque o IP do Switch na barra da esquerda.
2. Arraste a pasta com os jogos para a tela **Instalar jogos** e confira a prévia.
3. Clique em **Instalar tudo**.
4. No Switch, abra o DBI e escolha **Run FTP server**.

Com a opção "Esperar o DBI ligar" (padrão 30 min), dá para clicar em Instalar tudo antes de abrir o DBI: o Cartucho fica esperando o Switch aparecer na rede.

Durante a fila:

- Cada arquivo vai numa conexão própria. Se cair, ele espera o DBI voltar a responder (até o tempo de "Esperar o DBI") e tenta de novo (padrão 3 tentativas).
- O DBI instala enquanto recebe e a documentação dele não fala em continuar um arquivo do meio, então a nova tentativa manda aquele arquivo inteiro de novo. Os que já terminaram não são reenviados.
- O que já foi instalado fica anotado em `~/.cartucho/instalados.json`. "Pular o que já foi instalado" vem ligado.
- A fila que falta fica em `~/.cartucho/fila.json`. Se o Cartucho fechar ou o PC desligar no meio, na próxima vez aparece **Continuar a fila**.
- Se o IP do Switch mudou, o Cartucho procura o DBI nos outros endereços da rede de casa e segue com o IP novo.
- Cada envio vai para a tela **Histórico** e para `~/.cartucho/historico.jsonl` (uma linha por arquivo).
- O registro da fila (quedas, tentativas, erros) fica em `~/.cartucho/cartucho.log`, para dar para ver o que aconteceu depois de fechar o app.
- Se um arquivo da fila for apagado ou movido no PC, ele aparece como **sumiu do PC** e a fila segue com os outros.
- Durante a fila, **Testar** e **Procurar** ficam desligados, porque abririam outra conexão com o DBI no meio do envio.
- O botão **Parar** corta na hora o arquivo que está indo e para a fila. O DBI não guarda o arquivo pela metade, então esse jogo vai inteiro de novo na próxima vez (ele aparece como parado e o botão de tentar de novo manda ele e o resto).
- Dá para **adicionar e remover jogos com a fila rodando**: o que entra vai para o fim da ordem e o que sai não é enviado. Só o arquivo que está indo naquela hora não sai da fila (para ele, use Parar).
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

### Se o Testar não responder

O botão Testar tenta as portas 5000 (arquivos) e 6000 (instalação do DBI) e diz onde parou:

| Aviso | O que fazer |
| --- | --- |
| DBI pronto | Tudo certo, pode instalar. |
| FTP ok, DBI off | Só a porta 5000 respondeu. Para instalar, abra o DBI em **Run FTP server** (o ftpd sozinho não instala). |
| DBI fechado | O Switch respondeu, mas o FTP está desligado. Abra o DBI em **Run FTP server** e deixe nessa tela. |
| Sem resposta | Nada respondeu nesse IP. Use **Procurar** para achar o Switch, ou confira se o PC e o Switch estão no mesmo Wi-Fi (rede de visitante costuma isolar os aparelhos), se o IP é o que aparece na tela do DBI e se o Switch não entrou em suspensão. |
| Não achei | O Procurar não achou nenhum DBI na rede. Abra o DBI em **Run FTP server** e confira o Wi-Fi. |

O Procurar testa os endereços da mesma rede do PC (ex: `192.168.0.1` a `192.168.0.254`) nas portas 6000 e 5000 e confirma que é FTP. Só olha redes de casa (`10.x`, `172.16.x` a `172.31.x`, `192.168.x`).
| IP inválido | Use só os números do IP, ex: `192.168.0.50`. Se colar o endereço do DBI (`ftp://192.168.0.50:5000`), o Cartucho tira o resto sozinho. |

### Home server (alternativa)

Na tela **Home server**, escolha a pasta e clique em **Ligar servidor**. Copie a linha que aparece para a seção `[Network sources]` do `dbi.config`, abra o DBI e escolha **Home server**. Nesse modo você escolhe os arquivos na tela do Switch, então é menos automático. O servidor não tem senha, use só na rede de casa.

### Cartão SD em FAT32

Se o SD estiver em FAT32, nenhum arquivo maior que 4 GB cabe nele como um arquivo só. Isso vale para a tela Arquivos no SD.

### Atualização automática

Toda vez que abre, o Cartucho pergunta ao GitHub qual é o último Release deste repositório. Não precisa clicar em nada:

- **No Cartucho.exe**: se tiver versão nova, ele baixa o .exe novo para a mesma pasta, confere o SHA-256 publicado no Release, troca o arquivo e abre de novo já atualizado. Se a fila de instalação estiver rodando, ele espera e troca quando você fechar.
- **Rodando pelo código**: ele só avisa na barra da esquerda que tem versão nova (aí é `git pull` e `pip install .`).
- **Sem internet ou com erro**: abre normal e anota o motivo em `~/.cartucho/atualizacao.log`. A barra da esquerda mostra um link para baixar na página de Releases.
- **API do GitHub recusou (403)**: a API só aceita 60 consultas anônimas por hora para cada rede. Desde a v0.5.1, quando isso acontece o Cartucho tenta de novo pela página de Releases (`releases/latest` aponta para a versão mais nova), que não tem esse limite.

A consulta é anônima, sem token dentro do app. Por isso **só funciona com o repositório público**: com ele privado, o GitHub responde que não achou nada e o Cartucho só anota isso no log.

### Lançar uma versão nova

O Release sai sozinho. Basta subir para a `main` um commit que muda a versão em `src/cartucho/__init__.py` (e no `pyproject.toml`). Quando os testes passam, o GitHub Actions vê que essa versão ainda não tem Release, gera o .exe, calcula o SHA-256, cria a tag `v<versão>` e publica. Commits que não mudam a versão não geram Release.

Se precisar, o botão **Run workflow** do **app-windows**, com **publicar** marcado, ou uma tag criada na mão (`git tag v0.4.0` e `git push origin v0.4.0`) fazem a mesma coisa.

---

## Próximos passos

- Continuar um arquivo do ponto onde a conexão caiu, se um dia o DBI aceitar isso na porta de instalação.

---

## Licença

MIT. Veja [LICENSE](LICENSE).

---

<p align="center">
  Mantido por <a href="https://github.com/brendonpereiradev">Brendon Pereira de Souza</a>
</p>
