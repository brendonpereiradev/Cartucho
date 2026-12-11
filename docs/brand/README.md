# Marca do Cartucho

| Arquivo | Uso |
| --- | --- |
| `cartucho-mark.svg` | Logo quadrada (ícone do app, avatar). Usada de 40 px para cima. |
| `cartucho-mark-small.svg` | Versão simplificada para 16 a 32 px (cartucho maior, sem pinos nem barra). |
| `cartucho-mark-256.png` | A logo em PNG, 256 px. |
| `cartucho-logo-animated.svg` | Logo animada do topo do README, sobre fundo escuro `#0f1115` (~2,6 s, toca uma vez). Com `prefers-reduced-motion`, ou num leitor que não anima SVG, mostra a logo pronta. |

## Conceito

- **Cartucho de jogo com o canto cortado**: o arquivo que vai para o Switch. Na animação ele desce e encaixa.
- **Etiqueta vermelha e azul**: as cores dos dois Joy-Con, as mesmas da janela do app.
- **Barra de instalação**: enche do azul para o vermelho, como a fila do DBI.
- **Ladrilho grafite com borda azul e vermelha**: o mesmo fundo da barra lateral do app.

## Cores e tipografia

| Cor | Uso |
| --- | --- |
| `#0f1115` | Fundo |
| `#e8eaed` | Nome e cartucho |
| `#ff3b47` | Vermelho (Joy-Con esquerdo na etiqueta, destaque do app) |
| `#19c3e6` | Azul (Joy-Con direito, subtítulo) |

O nome usa Bahnschrift (com Barlow Condensed e Segoe UI de reserva) e o subtítulo usa Consolas, as mesmas famílias da logo do Hermes.

## No app

`packaging/cartucho.ico` tem a logo em 16, 20, 24, 32, 40, 48, 64, 128 e 256 px (até 32 px usa a versão simplificada) e vira o ícone do `Cartucho.exe`. A janela e a barra de tarefas usam o mesmo desenho, guardado em `src/cartucho/icons.py` (`BRAND_SVG` e `BRAND_SMALL_SVG`). Se mudar a logo, mude os SVGs daqui, copie para o `icons.py` e gere o `.ico` de novo.
