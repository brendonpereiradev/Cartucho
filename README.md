<p align="center">
  <img src="docs/readme/hero.svg" width="100%" alt="Cartucho: manda seus jogos do PC para o Switch, pela rede ou pelo cabo USB. Um cartucho enche de azul e, quando chega, ganha um certo.">
</p>

<p align="center">
  <a href="https://github.com/brendonpereiradev/cartucho/releases/latest"><strong>Baixar o Cartucho.exe</strong></a>
  &nbsp;&nbsp;/&nbsp;&nbsp;
  <a href="docs/USO.md">Guia de uso</a>
  &nbsp;&nbsp;/&nbsp;&nbsp;
  <a href="https://github.com/brendonpereiradev/cartucho/actions/workflows/tests.yml"><img src="https://github.com/brendonpereiradev/cartucho/actions/workflows/tests.yml/badge.svg" alt="Situação dos testes" height="20" align="top"></a>
</p>

Você arrasta os jogos para a janela. O Cartucho monta a fila, manda tudo pela rede de casa ou pelo cabo USB e o DBI instala, um por um. Dá para deixar rodando de madrugada.

![Tela Instalar do Cartucho: um jogo já enviado, outro em 41% e outro esperando, com o progresso da fila embaixo](docs/tela-instalar.png)

A borda azul é o seu PC e a vermelha é o Switch. A vermelha só acende quando o DBI está pronto para receber.

## A ordem certa, sozinho

Pode jogar tudo junto. O Cartucho lê o title ID no nome de cada arquivo, junta o que é do mesmo jogo e só passa para o próximo quando termina.

<img src="docs/readme/ordem.svg" width="100%" alt="Ordem da fila: primeiro o jogo, com final 000, depois a atualização, com final 800, e então as DLCs, com final 001 em diante.">

Se um jogo pede um sistema mais novo que o do seu Switch, ele [avisa na lista](docs/USO.md#se-o-jogo-pede-um-sistema-mais-novo), antes de você gastar tempo enviando.

## Uma noite de fila

<img src="docs/readme/noite.svg" width="100%" alt="Exemplo de uma noite. Às 23:00 você clica em Instalar. À 01:10 a conexão cai e ele espera o DBI. À 01:25 volta e reenvia só aquele arquivo. Às 06:40 a fila está pronta.">

A conexão caiu? Ele espera o DBI voltar e reenvia só o arquivo que parou. O PC desligou? Na próxima vez aparece **Continuar**. O Switch mudou de IP? Ele procura na rede e segue com o novo.

## Primeira fila

O Switch precisa do DBI. Para ligar os dois, use a mesma rede ou um cabo USB de dados (o cabo só funciona no Windows).

1. Abra o `Cartucho.exe`. Não tem instalador e ele se atualiza sozinho.
2. No alto da janela, clique na conexão e escolha **Rede** ou **Cabo USB**. Na rede, coloque o IP do Switch ou use **Procurar**.
3. No Switch, abra o DBI em **Run FTP server** para a rede ou em **Run MTP responder** para o cabo, e deixe nessa tela.
4. Arraste os jogos para a janela e clique em **Instalar**.

> [!TIP]
> Comece com um arquivo pequeno antes de deixar uma fila grande rodando. O guia explica [o que ainda depende de você](docs/USO.md#o-que-ainda-depende-de-você) e [o que fazer se o Testar não responder](docs/USO.md#se-o-testar-não-responder-rede).

## Seus saves, nos dois sentidos

![Tela Saves do Cartucho: a lista de saves do Switch por jogo e por usuário, com os botões Injetar save e Extrair](docs/tela-saves.png)

Extraia para o PC os saves que estão no Switch, um ou todos. Ou injete um save baixado no lugar do atual: o Cartucho guarda o anterior no PC antes de trocar. Só pelo cabo USB. Veja [como extrair e injetar](docs/USO.md#extrair-e-injetar-saves).

## Também faz

| Tela | Para quê |
|:--|:--|
| **Arquivos** | Navegar no cartão SD e mandar homebrew e mods. Com o DBI, pelo cabo USB. Com o ftpd ou o sys-ftpd, pela rede |
| **Histórico** | Ver tudo o que já foi enviado |

## Rodar pelo código

Precisa do Python 3.10 ou mais novo. A janela é feita em PySide6. O envio usa só a biblioteca padrão, e o cabo USB fala direto com o Windows.

```bash
git clone https://github.com/brendonpereiradev/cartucho.git
cd cartucho
python -m venv .venv
```

Ative o ambiente com `.venv\Scripts\activate` no Windows ou `source .venv/bin/activate` no Linux e no macOS. Depois instale e abra:

```bash
pip install .
```

```bash
cartucho
```

Para mexer no código, instale com as bibliotecas de teste e rode o `pytest`. Os testes usam um servidor FTP e um cabo USB falsos, então não precisam de um Switch.

```bash
pip install -e ".[dev]"
```

```bash
pytest
```

## Só o que é seu

O Cartucho transfere arquivos que você já tem no computador, como seus dumps, saves, homebrew e mods. Ele não baixa, não indica e não distribui jogos. O projeto não tem ligação com a Nintendo nem com o DBI.

---

<p align="center">
  <sub>Licença <a href="LICENSE">MIT</a>. Feito por <a href="https://github.com/brendonpereiradev">Brendon Pereira de Souza</a>.</sub>
</p>
