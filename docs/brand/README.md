# Marca do Cartucho

| Arquivo | Uso |
| --- | --- |
| `cartucho-mark.svg` | Logo quadrada (ícone do app, avatar). Usada acima de 40 px. |
| `cartucho-mark-small.svg` | Versão para 21 a 40 px (sem os pinos). |
| `cartucho-mark-tiny.svg` | Versão para 16 a 20 px (só o cartucho e a etiqueta). |
| `cartucho-mark-256.png` | A logo em PNG, 256 px. |
| `cartucho-logo-animated.svg` | Banner animado. A seta da etiqueta desce e a barra enche bloco por bloco, como a fila de instalação. Com `prefers-reduced-motion`, ou num leitor que não anima SVG, mostra o banner parado. |
| `../readme/hero.svg` | Topo do README: o cartucho preto sobre o laranja, entrando na base. |

## Conceito

- **Cartucho com o canto cortado e uma seta para baixo na etiqueta**: o jogo indo para o Switch.
- **Uma cor só de destaque**: laranja de sinal sobre grafite. Sem gradiente, sem brilho.
- **Barra em blocos**: a mesma barra de progresso da janela, um bloco por arquivo.

## Cores e tipografia

| Cor | Uso |
| --- | --- |
| `#131211` | Fundo (grafite quente) |
| `#0d0c0b` | Barra lateral |
| `#ecebe7` | Texto |
| `#8f8b84` | Texto secundário |
| `#ff4f28` | Destaque (botão principal, progresso, logo) |
| `#9ccf7f` | Só para "enviado" e "DBI pronto" |

Fontes: IBM Plex Sans na interface e IBM Plex Mono em números, tamanhos, situações e no nome `cartucho`. As duas têm licença OFL e vão junto no app (`src/cartucho/fonts/`). No banner o texto foi convertido em contorno, então não depende de fonte instalada.

## No app

`packaging/cartucho.ico` tem a logo em 16, 20, 24, 32, 40, 48, 64, 128 e 256 px, com o desenho certo para cada tamanho. A janela e a barra de tarefas usam os mesmos SVGs, copiados em `src/cartucho/icons.py` (`BRAND_SVG`, `BRAND_SMALL_SVG` e `BRAND_TINY_SVG`). Se mudar a logo, mude os SVGs daqui, copie para o `icons.py` e gere o `.ico` de novo com `python packaging/gerar_marca.py . src/cartucho/fonts`.
