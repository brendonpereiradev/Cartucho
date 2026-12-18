<p align="center">
  <img src="docs/brand/cartucho-logo-animated.svg" width="480" alt="Cartucho, FTP e instalação no Switch">
</p>

<p align="center">
  App com janela para mandar e instalar arquivos no Nintendo Switch pela rede local, com fila de instalação pelo DBI.
</p>

---

## Sobre o projeto

O **Cartucho** manda arquivos do computador para o Nintendo Switch pela rede de casa. Você arrasta os jogos, ele organiza a fila por jogo (base, atualização e DLC) e manda tudo para o DBI instalar, um por um. Dá para deixar rodando de madrugada.

![Tela de instalação do Cartucho](docs/tela-instalar.png)

O Cartucho só transfere arquivos que você já tem no seu computador (seus dumps, saves, homebrew e mods). Ele não baixa, não indica e não distribui jogos.

## Funcionalidades

- **Instalar**: arraste arquivos ou pastas e ele monta a fila na ordem base, atualização e DLC.
- **Arquivos**: navega no cartão SD e envia homebrew, mods e saves.
- **Servidor**: modo "Home server" do DBI, com a linha pronta para o `dbi.config`.
- **Seu Switch**: acha o Switch na rede sozinho e testa se o FTP e o DBI respondem.
- **Fila resistente**: espera o DBI voltar se a conexão cair e continua de onde parou.
- **Atualização automática**: o `Cartucho.exe` se atualiza pelo último Release.

## Stack

- **Python 3.10+**: app inteiro, com `ftplib` e `http.server`.
- **PySide6 (Qt)**: interface com tema escuro.
- **PyInstaller**: geração do `Cartucho.exe`.
- **pytest, pytest-qt e pyftpdlib**: testes com servidor FTP falso.
- **GitHub Actions**: testes em cada push e publicação do Release.

## Como executar

**Pré-requisitos**

- No Switch, o DBI ou um servidor FTP homebrew (ftpd ou sys-ftpd).
- O PC e o Switch na mesma rede.

**Passo a passo (release)**

1. Baixe o `Cartucho.exe` na página de [Releases](https://github.com/brendonpereiradev/cartucho/releases/latest) e dê dois cliques. Ele se atualiza sozinho.
2. Coloque o IP do Switch na barra da esquerda, arraste os jogos para **Instalar** e clique em **Instalar**.
3. No Switch, abra o DBI em **Run FTP server**.

**Passo a passo (código-fonte)**

1. Clone e instale:

   ```bash
   git clone https://github.com/brendonpereiradev/cartucho.git
   cd cartucho
   python -m venv .venv
   # Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
   pip install .
   ```

2. Abra a janela com `cartucho` (ou `python -m cartucho`).

| Comando | O que faz |
|---|---|
| `pip install .` | Instala o Cartucho e o comando `cartucho`. |
| `cartucho` | Abre a janela. |
| `pip install -e ".[dev]"` | Instala em modo de desenvolvimento, com as bibliotecas de teste. |
| `pytest` | Executa os testes. |

## Documentação

- [Guia de uso](docs/USO.md): dicas da fila, title ID, o que fazer quando o Testar não responde, Home server, atualização automática e como lançar uma versão nova.

## Licença

MIT. Veja [LICENSE](LICENSE).

---

<p align="center">
  Mantido por <a href="https://github.com/brendonpereiradev">Brendon Pereira de Souza</a>
</p>
