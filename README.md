<p align="center">
  <img src="docs/readme/hero.svg" width="100%" alt="cartucho: manda seus jogos do PC para o Switch pela rede. Um cartucho preto entra na base e uma barra enche bloco por bloco.">
</p>

<p align="center">
  <a href="https://github.com/brendonpereiradev/cartucho/releases/latest"><strong>Baixar o Cartucho.exe</strong></a>
  &nbsp;&nbsp;/&nbsp;&nbsp;
  <a href="docs/USO.md">Guia de uso</a>
  &nbsp;&nbsp;/&nbsp;&nbsp;
  <a href="https://github.com/brendonpereiradev/cartucho/actions/workflows/tests.yml"><img src="https://github.com/brendonpereiradev/cartucho/actions/workflows/tests.yml/badge.svg" alt="Situação dos testes" height="20" align="top"></a>
</p>

Você arrasta os jogos para a janela. O Cartucho monta a fila, manda tudo pela rede de casa e o DBI instala, um por um. Dá para deixar rodando de madrugada.

![Tela de instalação do Cartucho, com a fila organizada por jogo e a barra de progresso](docs/tela-instalar.png)

## A ordem certa, sozinho

Pode jogar tudo junto. O Cartucho lê o title ID no nome de cada arquivo, junta o que é do mesmo jogo e só passa para o próximo quando termina.

<img src="docs/readme/ordem.svg" width="100%" alt="Ordem da fila: primeiro a base, com final 000, depois a atualização, com final 800, e então as DLCs, com final 001 em diante.">

## Uma noite de fila

<img src="docs/readme/noite.svg" width="100%" alt="Exemplo de uma noite. Às 23:00 você clica em Instalar. À 01:10 a rede cai e ele espera o DBI. À 01:25 volta e reenvia só aquele arquivo. Às 06:40 a fila está pronta.">

A conexão caiu? Ele espera o DBI voltar e reenvia só o arquivo que parou. O PC desligou? Na próxima vez aparece **Continuar**. O Switch mudou de IP? Ele procura na rede e segue com o novo.

## Primeira fila

O PC e o Switch precisam estar na mesma rede, e o Switch precisa do DBI.

1. Abra o `Cartucho.exe`. Não tem instalador e ele se atualiza sozinho.
2. Coloque o IP do Switch na barra da esquerda, ou use **Procurar**.
3. Arraste os jogos para **Instalar** e clique em **Instalar**.
4. No Switch, abra o DBI em **Run FTP server** e deixe nessa tela.

> [!TIP]
> Comece com um arquivo pequeno antes de deixar uma fila grande rodando. O guia explica [o que ainda depende de você](docs/USO.md#o-que-ainda-depende-de-você) e [o que fazer se o Testar não responder](docs/USO.md#se-o-testar-não-responder).

## Também faz

| Tela | Para quê |
|:--|:--|
| **Arquivos** | Navegar no cartão SD e mandar homebrew, mods e saves, com o DBI, o ftpd ou o sys-ftpd |
| **Servidor** | Ligar o modo Home server do DBI, com a linha pronta para o `dbi.config` |
| **Histórico** | Ver tudo o que já foi enviado |

## Rodar pelo código

Precisa do Python 3.10 ou mais novo. A janela é feita em PySide6, e o envio usa só a biblioteca padrão.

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

Para mexer no código, instale com as bibliotecas de teste e rode o `pytest`. Os testes usam um servidor FTP falso, então não precisam de um Switch.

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
