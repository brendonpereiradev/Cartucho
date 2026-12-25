# Marca do Cartucho

| Arquivo | Uso |
| --- | --- |
| `cartucho-mark.svg` | Logo quadrada (ícone do app, avatar). Usada acima de 40 px. |
| `cartucho-mark-small.svg` | Versão para 21 a 40 px (sem os contatos). |
| `cartucho-mark-tiny.svg` | Versão para 16 a 20 px (seta cheia, sem detalhes). |
| `cartucho-mark-256.png` | A logo em PNG, 256 px. |
| `../readme/*.svg` | Ilustrações do README, com as cores e a fonte da janela. No topo, o cartucho enche até chegar no Switch. Com `prefers-reduced-motion`, ou num leitor que não anima SVG, aparece já enviado. |

## Conceito

- **O azul é o PC, o vermelho é o Switch.** Vale na logo, nas ilustrações do README e nas bordas da janela. O cartucho é o jogo indo de um para o outro.
- **A borda vermelha acende**: fica cinza até o DBI estar pronto para receber.
- **O cartucho enche**: vazio na fila, azul enquanto vai, branco com um certo quando chega.
- **Cor nunca fala sozinha**: enviado tem um certo, erro tem uma exclamação, e a conexão tem texto além da borda. Vermelho não quer dizer erro.
- Placas de cor chapada, sem gradiente, sem brilho e sem sombra.

## Cores e tipografia

| Cor | Uso |
| --- | --- |
| `#0AB9E6` | Azul do Joy-Con: o PC, e o que está saindo dele agora |
| `#FF3C28` | Vermelho do Joy-Con: o Switch |
| `#17181A` | Texto e sinais em cima do azul, do branco e do amarelo |
| `#2D2D2D` | A tela |
| `#3A3A3B` | Campos e linha selecionada |
| `#FFFFFF` | Texto, ação principal e o que já chegou |
| `#B9BABD` | Texto secundário |
| `#FFC53D` | O que precisa de você: falhas e avisos |

Todos os textos passam de 4,5:1 de contraste (há um teste para isso). As cores ficam em `src/cartucho/ui/theme.py`.

Fontes: IBM Plex Sans em tudo e IBM Plex Mono só em endereços e números de código. As duas têm licença OFL e vão junto no app (`src/cartucho/fonts/`). Nas ilustrações do README o texto foi convertido em contorno, então não depende de fonte instalada.

## No app

`packaging/cartucho.ico` tem a logo em 16, 20, 24, 32, 40, 48, 64, 128 e 256 px, com o desenho certo para cada tamanho. O original da logo fica em `src/cartucho/icons.py` (`BRAND_SVG`, `BRAND_SMALL_SVG` e `BRAND_TINY_SVG`). Se mudar lá, gere de novo os arquivos daqui e o `.ico` com `python packaging/gerar_marca.py`. As ilustrações do README saem de `python packaging/gerar_readme.py`. Os dois só precisam do PySide6.
