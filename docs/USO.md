# Cartucho: guia de uso

Guia completo de uso do Cartucho. O resumo do projeto está no [README](../README.md).


## No Switch

Funciona com servidores FTP homebrew:

- **DBI**: no menu principal, "Run FTP server". Segundo a [documentação do DBI](https://github.com/rashevskyv/dbi), a porta 5000 dá acesso aos arquivos do SD e a porta 6000 instala os arquivos recebidos.
- **ftpd ou sys-ftpd**: acesso ao cartão SD, normalmente na porta 5000 (só para a tela Arquivos).

O IP do Switch aparece na tela do DBI ou do ftpd, ou em Configurações > Internet.

## Instalar de madrugada

1. Abra o Cartucho e coloque o IP do Switch na barra da esquerda.
2. Arraste a pasta com os jogos para a tela **Instalar** e confira a prévia.
3. Clique em **Instalar**.
4. No Switch, abra o DBI e escolha **Run FTP server**.

Com a opção "Espera" (padrão 30 min), dá para clicar em Instalar antes de abrir o DBI: o Cartucho fica esperando o Switch aparecer na rede.

Durante a fila:

- Cada arquivo vai numa conexão própria. Se cair, ele espera o DBI voltar a responder (até o tempo de "Esperar o DBI") e tenta de novo (padrão 3 tentativas).
- O DBI instala enquanto recebe e a documentação dele não fala em continuar um arquivo do meio, então a nova tentativa manda aquele arquivo inteiro de novo. Os que já terminaram não são reenviados.
- O que já foi instalado fica anotado em `~/.cartucho/instalados.json`. "Pular instalados" vem ligado.
- A fila que falta fica em `~/.cartucho/fila.json`. Se o Cartucho fechar ou o PC desligar no meio, na próxima vez aparece **Continuar**.
- Se o IP do Switch mudou, o Cartucho procura o DBI nos outros endereços da rede de casa e segue com o IP novo.
- Cada envio vai para a tela **Histórico** e para `~/.cartucho/historico.jsonl` (uma linha por arquivo).
- O registro da fila (quedas, tentativas, erros) fica em `~/.cartucho/cartucho.log`, para dar para ver o que aconteceu depois de fechar o app.
- Se um arquivo da fila for apagado ou movido no PC, ele aparece como **sumiu** e a fila segue com os outros.
- Durante a fila, **Testar** e **Procurar** ficam desligados, porque abririam outra conexão com o DBI no meio do envio.
- O botão **Parar** corta na hora o arquivo que está indo e para a fila. O DBI não guarda o arquivo pela metade, então esse jogo vai inteiro de novo na próxima vez (ele aparece como parado e o botão de tentar de novo manda ele e o resto).
- Dá para **adicionar e remover jogos com a fila rodando**: o que entra vai para o fim da ordem e o que sai não é enviado. Só o arquivo que está indo naquela hora não sai da fila (para ele, use Parar).
- Enquanto envia, a linha de baixo mostra a velocidade dos últimos segundos e quanto falta para a fila. Quando tudo saiu do PC, aparece **finalizando** até o Switch terminar de gravar.
- O PC não entra em suspensão com a fila rodando (no Windows). A tela pode apagar.
- Se a porta mostrar o cartão SD, o Cartucho avisa e confere depois do envio. Se o arquivo ficou guardado no SD, ele aparece como **só copiado**, não entra nos instalados e a fila para. Nesse caso, confira a porta: a documentação do DBI diz que a 6000 instala e a 5000 só mostra os arquivos.
- No fim aparece um aviso verde (tudo certo) ou vermelho (com erro), e a janela pisca na barra de tarefas.

## Jogo base, atualização e DLC

Um jogo muitas vezes vem em vários arquivos. Pode jogar tudo junto que o Cartucho manda primeiro o jogo base, depois a atualização, depois as DLCs (DLC 1, 2, 3...), e só então passa para o próximo jogo.

Para saber o que é cada arquivo, ele lê o title ID que costuma vir no nome, tipo `Jogo [0100AAAA00000000][v0].nsp`:

| Final do title ID | O que é |
| --- | --- |
| `...000` | jogo base |
| `...800` | atualização do mesmo jogo |
| outro (o ID base + `0x1000` + número da DLC) | DLC |

Se o nome não tiver title ID, ele procura palavras como `UPD`, `Update` ou `DLC` no nome, e o resto conta como jogo base. Nesse caso, arquivos da mesma pasta ficam juntos. A coluna "Tipo" da prévia mostra como cada arquivo foi entendido.

## O que ainda depende de você

Não é 100% sem toque, então fica registrado:

- **Abrir o DBI e ligar o FTP** precisa ser feito no Switch. O Cartucho não consegue abrir o DBI sozinho.
- **O Switch não pode entrar em suspensão** durante a fila. Deixe no carregador ou no dock e confira a suspensão automática em Configurações. No `dbi.config`, a opção `TurnOffScreen=true` da seção `[FTP]` apaga a tela enquanto o FTP roda.
- **Espaço livre**: arquivos NSZ e XCZ são comprimidos e ocupam mais espaço depois de instalados.
- **Destino SD ou memória interna** e outras opções de instalação são as do DBI. A documentação do DBI não detalha como escolher isso pela porta 6000, então confira no próprio DBI.
- O Cartucho foi testado com um servidor FTP falso no PC (veja os testes), não com um Switch de verdade. O comportamento da porta 6000 vem da documentação do DBI. Vale testar com um arquivo pequeno antes de deixar uma fila grande rodando.

## Se o Testar não responder

O botão Testar tenta as portas 5000 (arquivos) e 6000 (instalação do DBI) e diz onde parou:

| Aviso | O que fazer |
| --- | --- |
| DBI pronto | Tudo certo, pode instalar. |
| FTP ok, DBI off | Só a porta 5000 respondeu. Para instalar, abra o DBI em **Run FTP server** (o ftpd sozinho não instala). |
| Porta só copia? | A porta de instalação mostra o cartão SD. No DBI, use a 6000. |
| DBI fechado | O Switch respondeu, mas o FTP está desligado. Abra o DBI em **Run FTP server** e deixe nessa tela. |
| Sem resposta | Nada respondeu nesse IP. Use **Procurar** para achar o Switch, ou confira se o PC e o Switch estão no mesmo Wi-Fi (rede de visitante costuma isolar os aparelhos), se o IP é o que aparece na tela do DBI e se o Switch não entrou em suspensão. |
| Não achei | O Procurar não achou nenhum DBI na rede. Abra o DBI em **Run FTP server** e confira o Wi-Fi. |
| IP inválido | Use só os números do IP, ex: `192.168.0.50`. Se colar o endereço do DBI (`ftp://192.168.0.50:5000`), o Cartucho tira o resto sozinho. |

O Procurar testa os endereços da mesma rede do PC (ex: `192.168.0.1` a `192.168.0.254`) nas portas 6000 e 5000 e confirma que é FTP. Só olha redes de casa (`10.x`, `172.16.x` a `172.31.x`, `192.168.x`).

## Home server (alternativa)

Na tela **Servidor**, escolha a pasta e clique em **Ligar**. Copie a linha que aparece para a seção `[Network sources]` do `dbi.config`, abra o DBI e escolha **Home server**. Nesse modo você escolhe os arquivos na tela do Switch, então é menos automático. O servidor não tem senha, use só na rede de casa. Ele aceita leitura por partes (`Range`), então dá para ler só o índice de um arquivo ou continuar de um ponto.

## Cartão SD em FAT32

Se o SD estiver em FAT32, nenhum arquivo maior que 4 GB cabe nele como um arquivo só. Isso vale para a tela Arquivos.

## Atualização automática

Toda vez que abre, o Cartucho pergunta ao GitHub qual é o último Release deste repositório. Não precisa clicar em nada:

- **No Cartucho.exe**: se tiver versão nova, ele baixa o .exe novo para a mesma pasta, confere o SHA-256 publicado no Release, troca o arquivo e abre de novo já atualizado. Se a fila de instalação estiver rodando, ele espera e troca quando você fechar.
- **Rodando pelo código**: ele só avisa na barra da esquerda que tem versão nova (aí é `git pull` e `pip install .`).
- **Sem internet ou com erro**: abre normal e anota o motivo em `~/.cartucho/atualizacao.log`. A barra da esquerda mostra um link para baixar na página de Releases.
- **API do GitHub recusou (403)**: a API só aceita 60 consultas anônimas por hora para cada rede. Desde a v0.5.1, quando isso acontece o Cartucho tenta de novo pela página de Releases (`releases/latest` aponta para a versão mais nova), que não tem esse limite.

A consulta é anônima, sem token dentro do app. Por isso **só funciona com o repositório público**: com ele privado, o GitHub responde que não achou nada e o Cartucho só anota isso no log.

## Lançar uma versão nova

O Release sai sozinho. Basta subir para a `main` um commit que muda a versão em `src/cartucho/__init__.py` (e no `pyproject.toml`). Quando os testes passam, o GitHub Actions vê que essa versão ainda não tem Release, gera o .exe, calcula o SHA-256, cria a tag `v<versão>` e publica. Commits que não mudam a versão não geram Release.

Se precisar, o botão **Run workflow** do **app-windows**, com **publicar** marcado, ou uma tag criada na mão (`git tag v0.4.0` e `git push origin v0.4.0`) fazem a mesma coisa.

## Próximos passos

- Continuar um arquivo do ponto onde a conexão caiu, se um dia o DBI aceitar isso na porta de instalação.
