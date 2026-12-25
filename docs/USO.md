# Cartucho: guia de uso

Guia completo de uso do Cartucho. O resumo do projeto está no [README](../README.md).


## No Switch

Para instalar jogos, abra o DBI e escolha como eles vão:

- **Pela rede**: "Run FTP server". Segundo a [documentação do DBI](https://github.com/rashevskyv/dbi), a porta 5000 dá acesso aos arquivos do SD e a porta 6000 instala os arquivos recebidos. Em alguns DBI (visto no 921) é a 5000 que instala, e a 6000 nem abre. O Cartucho reconhece os dois casos sozinho.
- **Pelo cabo USB**: "Run MTP responder" (só com o Cartucho no Windows).

Para ver o microSD na tela **Arquivos**, só o cabo USB serve com o DBI. Quem usa o **ftpd** ou o **sys-ftpd** também consegue pela rede, normalmente na porta 5000.

O IP do Switch aparece na tela do DBI ou do ftpd, ou em Configurações > Internet.

## A janela

- **No alto**: as quatro telas (**Instalar**, **Arquivos**, **Saves** e **Histórico**) e, à direita, a **conexão**. Ela mostra se o DBI está pronto; clique nela para escolher **Rede** ou **Cabo USB**.
- **Bordas**: a azul é o seu PC e a vermelha é o Switch. A vermelha fica cinza até dar para mandar, e aí acende.
- **No pé**: o que está acontecendo, ou o que falta fazer no Switch, e a ação da tela aberta (Instalar, Enviar, Extrair). Durante a fila ela vira **Parar**, e a linha em cima mostra a fila toda, um trecho por arquivo.
- **Lista de jogos**: cada cartucho enche conforme o jogo vai. Branco com um certo é enviado; amarelo com exclamação precisa de você. A seta à direita mostra os arquivos do jogo. O **+** põe itens na lista e o **-** tira.
- **Sons** (Windows): um toque curto quando o Switch fica pronto, sai do cabo, a fila começa, termina ou precisa de você. Para desligar, abra **Opções** e desmarque **Sons**.

Para mover a janela, arraste pelo alto. Dois cliques ali maximizam.

| Atalho | O que faz |
| --- | --- |
| `Ctrl+1` a `Ctrl+4` | Troca de tela |
| `Ctrl+O` | Escolhe jogos. Dá para marcar arquivos e pastas juntos (o jogo, a atualização e a pasta de DLCs, por exemplo). Para pôr só uma pasta, marque e use **Adicionar o que está marcado**, porque **Abrir** entraria nela |
| `Ctrl+Shift+O` | Escolhe uma pasta inteira |
| `Ctrl+Enter` | O mesmo que clicar no botão do pé da tela |
| `Delete` | Tira da lista o que está selecionado |
| `F5` | Lê o Switch de novo (telas Arquivos e Saves) |

## Instalar pelo cabo USB

1. Clique na conexão, no alto da janela, e escolha **Cabo USB**.
2. Ligue o Switch no PC com um cabo de dados e, no DBI, escolha **Run MTP responder**. O aviso passa de "Nada no cabo" para **DBI pronto** sozinho e a borda vermelha acende.
3. Em **Instalar em**, escolha **Cartão SD** ou **Memória** (a memória interna do Switch). O espaço livre aparece embaixo, quando o DBI informa.
4. Arraste os jogos e clique em **Instalar**. Não precisa de IP nem de Wi-Fi.

O Cartucho manda cada jogo para os destinos "SD Card install" ou "NAND install" do DBI, que instalam o que chega em vez de guardar o arquivo. O número na frente do nome muda entre versões do DBI, então ele procura pelas palavras.

| Aviso | O que fazer |
| --- | --- |
| DBI pronto | Tudo certo, pode instalar. |
| Nada no cabo | Ligue o cabo e abra o **Run MTP responder**. Se já fez isso, troque o cabo (alguns só carregam) ou a porta USB. |
| DBI não achado | Tem um aparelho no cabo, mas não é o DBI no MTP. Pode ser um celular, ou o Windows ainda está lendo o Switch. |
| Destino desligado | O DBI está sem o destino de instalar. No `dbi.config`, na seção `[MTP Storages]`, ligue "SD Card install" ou "NAND install". |

## Ver e enviar arquivos para o microSD

**Com o DBI, a tela Arquivos só funciona pelo cabo USB**, com o **Run MTP responder** aberto. Pela rede, o servidor do DBI só recebe jogos para instalar e não mostra o cartão.

1. Ligue o cabo e abra **Run MTP responder** no DBI.
2. Clique na conexão, no alto da janela, e escolha **Cabo USB**.
3. Abra a tela **Arquivos**: as pastas do cartão aparecem sozinhas. Dois cliques abrem uma pasta.
4. Solte à esquerda o que quer enviar e clique em **Enviar**. Se um arquivo já existir no cartão, o Cartucho pergunta antes de trocar.

O arquivo antigo só sai do cartão depois que o novo chegou inteiro. Se o cabo cair no meio, o antigo continua lá. Só quando não há espaço para os dois é que ele sai antes.

Enquanto a fila de instalação roda, esta tela espera, porque o DBI só atende uma coisa por vez.

## Extrair e injetar saves

A tela **Saves** funciona **só pelo cabo USB**, com o **Run MTP responder** aberto. Ela mostra os saves de todos os jogos, um por usuário, até os de jogos que você já apagou (**Não instalado**). **Do console** é o save que vale para todos os usuários.

**Extrair** copia os saves para `Documentos\Cartucho\Saves`, numa pasta por jogo, com o usuário e a data. Sem escolher nenhum, vão todos: é um jeito rápido de ter uma cópia de segurança. O botão da pasta, no alto, abre esse lugar ou escolhe outro.

**Injetar save** troca um save por outro que está no PC:

1. Feche o jogo no Switch. O jogo precisa já ter um save: se for a primeira vez, abra ele e salve antes.
2. Escolha o save na lista e clique em **Injetar save** (ou solte o arquivo em cima dele).
3. Escolha a pasta do save, o `.zip` ou os arquivos soltos. O Cartucho acha onde o save começa, mesmo dentro de outras pastas. Um `.rar` ou `.7z` precisa ser extraído antes.
4. Confira a pergunta e confirme. Se nenhum nome de arquivo bater com o save atual, ele avisa que pode ser de outro jogo.

O que acontece depois:

- O save atual é copiado para o PC antes de qualquer mudança, numa pasta que termina em **antes de injetar**. Sem essa cópia, nada é trocado.
- O save novo é lido de volta e comparado com o do PC.
- Se algo falhar no meio, o anterior volta sozinho. Se nem isso der certo (o cabo saiu, por exemplo), aparece um aviso com a pasta dele, para injetar de volta.

Se o save atual tem arquivos que o novo não tem, você escolhe: **Trocar o save inteiro** (o certo para voltar uma cópia) ou **Manter esses arquivos** (para trocar só um pedaço).

Um save de outra pessoa ou editado pode causar punição da Nintendo nos jogos com parte online.

**Quando o DBI não confirma.** O Windows espera só um minuto pela resposta do DBI no fim de cada arquivo. Se ela não vem, o Cartucho olha no próprio Switch se o jogo ficou instalado:

- **Está lá**: conta como instalado e a fila segue.
- **Não está**: manda de novo, como em qualquer queda.
- **Não deu para olhar** (o "SD Card" ou o "Nand USER" está desligado em `[MTP Storages]`, por exemplo): o jogo aparece com falha e não é reenviado. Veja na tela do DBI se ele instalou.

**O final de cada jogo vai devagar de propósito.** O PC manda mais rápido do que o DBI instala. Se tudo chega de uma vez, o DBI fica alguns segundos calado, gravando, e o aviso de que terminou se perde: o jogo entra, mas o Windows espera mais um minuto. Por isso o Cartucho manda o começo na velocidade máxima e segura o final até o DBI alcançar. Ele ajusta esse tempo sozinho, pela demora de cada resposta.

**Quando está lento ou parado.** Abaixo de 4 MB/s no cabo (2 MB/s na rede), o Cartucho avisa uma vez por fila e diz o que tentar. Se nada andar por 20 segundos, aparece **O Switch parou de receber**. Se a tela do DBI também parou, use **Parar**, abra o DBI de novo e continue.

## Instalar de madrugada

1. Na conexão, no alto da janela, escolha **Rede** e coloque o IP do Switch (ou **Cabo USB**, como acima).
2. Arraste a pasta com os jogos para a tela **Instalar** e confira a lista.
3. Clique em **Instalar**.
4. No Switch, abra o DBI e escolha **Run FTP server** (ou **Run MTP responder**).

Dá para clicar em Instalar antes de abrir o DBI: o Cartucho espera o Switch aparecer (padrão 30 min). Esse tempo, o número de tentativas, a porta e o "Pular o que já foi instalado" ficam no botão **Opções**.

Durante a fila:

- Cada arquivo vai numa conexão própria, na rede e no cabo. Se cair, ele espera o DBI voltar a responder (até o tempo de "Esperar o DBI") e tenta de novo (padrão 3 tentativas). O motivo da falha aparece na linha do jogo e embaixo da tela.
- O DBI instala enquanto recebe e a documentação dele não fala em continuar um arquivo do meio, então a nova tentativa manda aquele arquivo inteiro de novo. Os que já terminaram não são reenviados.
- **Pular o que já foi instalado**: pelo cabo, o Cartucho pergunta ao próprio Switch o que está instalado, com a versão, então um jogo que você apagou volta a aparecer para instalar. Esses aparecem como **já instalado**. Pela rede o DBI não conta isso, e vale a anotação do que já foi enviado deste PC (`~/.cartucho/instalados.json`): aparecem como **já enviado**. Para mandar outra vez, clique com o botão direito no arquivo e use **Instalar de novo**.
- No mesmo menu, **Instalar primeiro** passa um jogo para o começo da fila.
- O DBI pode recusar nomes com acentos e símbolos (o erro "Nothing to install"). O nome que vai para o Switch perde esses caracteres; o arquivo no PC não muda.
- A fila que falta fica em `~/.cartucho/fila.json`. Se o Cartucho fechar ou o PC desligar no meio, na próxima vez aparece **Continuar**.
- Na rede, se o IP do Switch mudou, o Cartucho procura o DBI nos outros endereços da rede de casa e segue com o IP novo.
- Cada envio vai para a tela **Histórico** e para `~/.cartucho/historico.jsonl` (uma linha por arquivo).
- O registro da fila (velocidade, quedas com o motivo, tentativas) fica em `~/.cartucho/cartucho.log`, para dar para ver o que aconteceu depois de fechar o app.
- Se um arquivo da fila for apagado ou movido no PC, ele aparece como **sumiu** e a fila segue com os outros.
- Durante a fila, a conexão e as telas **Arquivos** e **Saves** ficam travadas, porque abririam outra conexão com o DBI no meio do envio.
- O botão **Parar** corta na hora o arquivo que está indo e para a fila. O DBI não guarda o arquivo pela metade, então esse jogo vai inteiro de novo na próxima vez (ele aparece como parado e o botão vira **Continuar**, que manda ele e o resto).
- Dá para **adicionar e remover jogos com a fila rodando**: o que entra vai para o fim da ordem e o que sai não é enviado. Só o arquivo que está indo naquela hora não sai da fila (para ele, use Parar).
- A lista acompanha o jogo que está indo. Se você rolar para ver outra parte, ela fica onde você deixou; volte até o jogo atual e ela segue de novo.
- Enquanto envia, o pé da tela mostra a velocidade dos últimos segundos e quanto falta para a fila. Quando tudo saiu do PC, aparece **finalizando** até o Switch terminar de gravar.
- O PC não entra em suspensão com a fila rodando (no Windows). A tela pode apagar.
- Se a porta mostrar o cartão SD, o Cartucho avisa e confere depois do envio. Se o arquivo ficou guardado no SD, ele aparece como **só copiado**, não entra nos instalados e a fila para. Nesse caso, confira a porta: a documentação do DBI diz que a 6000 instala e a 5000 só mostra os arquivos.
- O progresso também aparece no ícone da barra de tarefas (Windows). Nas outras telas, uma linha embaixo de **Instalar**, no alto, mostra quanto da fila já foi. No fim o pé da tela diz como terminou (em amarelo, se precisar de você) e a janela pisca.

## Jogo base, atualização e DLC

Um jogo muitas vezes vem em vários arquivos. Pode jogar tudo junto que o Cartucho manda primeiro o jogo base, depois a atualização, depois as DLCs (DLC 1, 2, 3...), e só então passa para o próximo jogo.

Para saber o que é cada arquivo, ele lê o title ID que costuma vir no nome, tipo `Jogo [0100AAAA00000000][v0].nsp`:

| Final do title ID | O que é |
| --- | --- |
| `...000` | jogo base |
| `...800` | atualização do mesmo jogo |
| outro (o ID base + `0x1000` + número da DLC) | DLC |

Se o nome não tiver title ID, ele procura palavras como `UPD`, `Update` ou `DLC` no nome, e o resto conta como jogo base. Nesse caso, arquivos da mesma pasta ficam juntos. A linha embaixo do nome do jogo mostra como cada arquivo foi entendido.

## Se o jogo pede um sistema mais novo

Todo jogo pede uma versão mínima do sistema do Switch. Num sistema mais antigo, o DBI recebe o arquivo inteiro e só no fim recusa. O Cartucho lê essa exigência no arquivo e avisa na lista antes do envio:

- **Pelo cabo USB**, o DBI informa o sistema do console. Se ele não basta, o aviso fica amarelo ("Precisa do sistema 23.0.0 ou mais novo") e, ao clicar em **Instalar**, dá para mandar só os outros jogos.
- **Pela rede**, não dá para saber o sistema do Switch. O aviso fica cinza e só diz o que o jogo pede. Compare com o que aparece em Configurações do console > Console.

O aviso vale para jogos que pedem o sistema 16.0.0 ou mais novo. Arquivos XCI e alguns NSP não trazem essa informação, então a falta do aviso não é garantia. Antes de atualizar o console, confira se a sua versão do Atmosphère já aceita o sistema novo.

## O que ainda depende de você

Não é 100% sem toque, então fica registrado:

- **Abrir o DBI e escolher o FTP ou o MTP** precisa ser feito no Switch. O Cartucho não consegue abrir o DBI sozinho.
- **O Switch não pode entrar em suspensão** durante a fila. Deixe no carregador ou no dock e confira a suspensão automática em Configurações. No `dbi.config`, a opção `TurnOffScreen=true` da seção `[FTP]` apaga a tela enquanto o FTP roda.
- **Espaço livre**: arquivos NSZ e XCZ são comprimidos e ocupam mais espaço depois de instalados.
- **Destino SD ou memória interna**: pelo cabo você escolhe no Cartucho. Pela rede, a documentação do DBI não detalha como escolher isso pela porta 6000, então confira no próprio DBI.
- O Cartucho foi testado com um servidor FTP e um cabo USB falsos no PC (veja os testes) e num Switch de verdade com o DBI 921, instalando no cartão SD pelo cabo e pela rede, e extraindo e injetando saves pelo cabo. A porta 6000 e o destino **Memória** ainda não foram confirmados num Switch de verdade. Vale testar com um arquivo pequeno antes de deixar uma fila grande rodando.

## Se o Testar não responder (rede)

Quando abre, o Cartucho já testa o último IP usado. O botão Testar tenta as portas 5000 (arquivos) e 6000 (instalação do DBI) e diz onde parou:

| Aviso | O que fazer |
| --- | --- |
| DBI pronto | Tudo certo, pode instalar. |
| FTP ok, DBI off | Só a porta 5000 respondeu. Para instalar, abra o DBI em **Run FTP server** (o ftpd sozinho não instala). |
| Porta só copia? | A porta de instalação mostra o cartão SD. Em **Opções**, na tela Instalar, use a 6000. |
| DBI fechado | O Switch respondeu, mas o FTP está desligado. Abra o DBI em **Run FTP server** e deixe nessa tela. |
| Sem resposta | Nada respondeu nesse IP. Use **Procurar** para achar o Switch, ou confira se o PC e o Switch estão no mesmo Wi-Fi (rede de visitante costuma isolar os aparelhos), se o IP é o que aparece na tela do DBI e se o Switch não entrou em suspensão. |
| Não achei | O Procurar não achou nenhum DBI na rede. Abra o DBI em **Run FTP server** e confira o Wi-Fi. |
| Redes diferentes | O PC e o Switch estão em redes diferentes, e um não enxerga o outro. Ligue os dois no mesmo Wi-Fi. |
| IP inválido | Use só os números do IP, ex: `192.168.0.50`. Se colar o endereço do DBI (`ftp://192.168.0.50:5000`), o Cartucho tira o resto sozinho. |

O Procurar testa os endereços da mesma rede do PC (ex: `192.168.0.1` a `192.168.0.254`) nas portas 6000 e 5000 e confirma que é FTP. Só olha redes de casa (`10.x`, `172.16.x` a `172.31.x`, `192.168.x`).

## Se um envio antigo não apareceu no Switch

Até a versão 0.6.0 dava para deixar a porta de instalação em 5000, que pela documentação do DBI só copia o arquivo para o cartão SD. Agora essa configuração antiga vira 6000 sozinha. Se um jogo consta como "já enviado" mas não está no Switch, veja no **Histórico** para que porta ele foi. Se foi para a 5000, use **Instalar de novo** e apague a cópia que ficou no cartão SD.

## Cartão SD em FAT32

Se o SD estiver em FAT32, nenhum arquivo maior que 4 GB cabe nele como um arquivo só. Isso vale para a tela Arquivos, que avisa antes de trocar um arquivo que já existe no Switch.

## Atualização automática

Toda vez que abre, o Cartucho pergunta ao GitHub qual é o último Release deste repositório. Não precisa clicar em nada:

- **No Cartucho.exe**: se tiver versão nova, ele baixa o .exe novo para a mesma pasta, confere o SHA-256 publicado no Release, troca o arquivo e abre de novo já atualizado. Se houver jogos na lista ou algo indo para o Switch, ele espera e troca quando você fechar.
- **Rodando pelo código**: ele só avisa no alto da janela que tem versão nova (aí é `git pull` e `pip install .`).
- **Sem internet ou com erro**: abre normal e anota o motivo em `~/.cartucho/atualizacao.log`. O alto da janela mostra um link para baixar na página de Releases.
- **API do GitHub recusou (403)**: a API só aceita 60 consultas anônimas por hora para cada rede. Desde a v0.5.1, quando isso acontece o Cartucho tenta de novo pela página de Releases (`releases/latest` aponta para a versão mais nova), que não tem esse limite.

A consulta é anônima, sem token dentro do app. Por isso **só funciona com o repositório público**: com ele privado, o GitHub responde que não achou nada e o Cartucho só anota isso no log.

## Lançar uma versão nova

O Release sai sozinho. Basta subir para a `main` um commit que muda a versão em `src/cartucho/__init__.py` (e no `pyproject.toml`). Quando os testes passam, o GitHub Actions vê que essa versão ainda não tem Release, gera o .exe, calcula o SHA-256, cria a tag `v<versão>` e publica. Commits que não mudam a versão não geram Release.

Se precisar, o botão **Run workflow** do **app-windows**, com **publicar** marcado, ou uma tag criada na mão (`git tag v0.4.0` e `git push origin v0.4.0`) fazem a mesma coisa.

## Próximos passos

- Continuar um arquivo do ponto onde a conexão caiu, se um dia o DBI aceitar isso na porta de instalação.
