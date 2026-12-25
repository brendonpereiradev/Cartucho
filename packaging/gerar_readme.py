"""Gera as ilustrações do README (docs/readme) com as cores e a fonte da janela.

Uso: python packaging/gerar_readme.py
Só precisa do PySide6. O texto vira contorno, então o SVG não depende de fonte
instalada. As fotos das telas (docs/tela-*.png) são feitas à parte.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from PySide6.QtGui import QFontMetricsF, QPainterPath  # noqa: E402

from cartucho.gui import create_app  # noqa: E402
from cartucho.ui.theme import (  # noqa: E402
    ATTENTION, BLUE, FAINT, INK, LINE, MUTED, RED, SCREEN, TEXT, TEXT_SOFT, font,
)

WIDTH, EDGE, SIDE = 1200, 8, 64
CARTRIDGE = "M0 0H13L18 5V22H0Z"  # o mesmo desenho das linhas da janela, em 18 x 22
GOES = 'class="anda"'
CHECK, WARNING = "M5 12.4L7.9 15.3L13.2 8.8", "M9 6.8V12.6M9 16.4V16.5"


def outline(text: str, x: float, y: float, color: str, size: float, weight: int = 400, mono: bool = False,
            anchor: str = "start", extra: str = "") -> str:
    """O texto em contorno. ``anchor`` é o lado que fica em ``x``."""
    face = font(size, weight, mono)
    wide = QFontMetricsF(face).horizontalAdvance(text)
    path = QPainterPath()
    path.addText(x - {"start": 0, "middle": wide / 2, "end": wide}[anchor], y, face, text)
    kinds = {QPainterPath.MoveToElement: "M", QPainterPath.LineToElement: "L", QPainterPath.CurveToElement: "C"}
    parts = []
    for index in range(path.elementCount()):
        element = path.elementAt(index)
        parts.append(f"{kinds.get(element.type, '')}{element.x:.1f} {element.y:.1f}")
    return f'<path fill="{color}" {extra}d="{" ".join(parts)}"/>'


def cartridge(x: float, y: float, height: float, kind: str, share: float = 0.0) -> str:
    """Um cartucho como os da lista: ``waiting``, ``going``, ``done`` ou ``trouble``."""
    color = {"waiting": LINE, "going": BLUE, "done": TEXT, "trouble": ATTENTION}[kind]
    inside = f'<path d="{CARTRIDGE}" fill="{color if kind in ("done", "trouble") else "none"}" stroke="{color}"/>'
    if kind == "going":
        top = 22 * (1 - share)
        inside += f'<path d="M0 {max(top, 5):.1f}H18V22H0Z" fill="{color}"/>'
    if kind in ("done", "trouble"):
        mark = CHECK if kind == "done" else WARNING
        inside += f'<path d="{mark}" fill="none" stroke="{INK}" stroke-width="2" stroke-linecap="round"/>'
    return f'<g transform="translate({x} {y}) scale({height / 22:.3f})" stroke-width="1.4" stroke-linejoin="round">{inside}</g>'


def trail(x: float, y: float, to: float, color: str, extra: str = "") -> str:
    return f'<path d="M{x} {y}H{to}" stroke="{color}" stroke-width="4" {extra}/>'


def panel(height: int, title: str, body: str, style: str = "", lit: str = "") -> str:
    """A janela: placa cinza, o PC na borda azul e o Switch na vermelha."""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="t">
<title id="t">{title}</title>
{f"<style>{style}</style>" if style else ""}
<defs><clipPath id="placa"><rect width="{WIDTH}" height="{height}" rx="22"/></clipPath></defs>
<g clip-path="url(#placa)">
<rect width="{WIDTH}" height="{height}" fill="{SCREEN}"/>
<rect width="{EDGE}" height="{height}" fill="{BLUE}"/>
<rect x="{WIDTH - EDGE}" width="{EDGE}" height="{height}" fill="{LINE}"/>
<rect {lit}x="{WIDTH - EDGE}" width="{EDGE}" height="{height}" fill="{RED}"/>
{body}
</g>
</svg>
'''


def hero() -> str:
    """O cartucho enche junto com a linha. Quando chega, a borda do Switch acende.

    Sem animação (ou com menos movimento pedido no sistema) fica no fim: tudo enviado.
    """
    style = (
        "@keyframes enche{0%,6%{transform:translateY(22px)}58%,100%{transform:none}}"
        "@keyframes anda{0%,6%{transform:scaleX(0)}58%,100%{transform:none}}"
        "@keyframes chega{0%,58%{opacity:0}60%,96%{opacity:1}100%{opacity:0}}"
        "@keyframes some{0%,96%{opacity:1}100%{opacity:0}}"
        ".enche{animation:enche 9s linear infinite}.anda{transform-origin:8px 0;animation:anda 9s linear infinite}"
        ".chega{animation:chega 9s linear infinite}.some{animation:some 9s linear infinite}"
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
    )
    y = 262
    body = [
        outline("Cartucho", SIDE - 4, 132, TEXT, 92, 600),
        outline("Manda seus jogos do PC para o Switch,", SIDE, 180, MUTED, 28),
        outline("pela rede ou pelo cabo USB", SIDE, 216, MUTED, 28),
        trail(EDGE, y, WIDTH - EDGE, LINE),
        f'<g class="some">{trail(EDGE, y, WIDTH - EDGE, BLUE, GOES)}</g>',
        f'<g class="chega">{trail(EDGE, y, WIDTH - EDGE, TEXT)}</g>',
        '<g transform="translate(1008 62) scale(7)" stroke-width="1" stroke-linejoin="round">',
        f'<defs><clipPath id="c"><path d="{CARTRIDGE}"/></clipPath></defs>',
        f'<path d="{CARTRIDGE}" fill="none" stroke="{LINE}"/>',
        f'<g class="some"><g clip-path="url(#c)"><rect class="enche" width="18" height="22" fill="{BLUE}"/></g>',
        f'<path d="{CARTRIDGE}" fill="none" stroke="{BLUE}"/></g>',
        f'<g class="chega"><path d="{CARTRIDGE}" fill="{TEXT}" stroke="{TEXT}"/>',
        f'<path d="{CHECK}" fill="none" stroke="{INK}" stroke-width="1.8" stroke-linecap="round"/></g></g>',
    ]
    return panel(300, "Cartucho: manda seus jogos do PC para o Switch, pela rede ou pelo cabo USB", "\n".join(body), style,
                 'class="chega" ')


def order() -> str:
    """A ordem da fila, com a mesma leitura da lista: o que já foi, o que está indo e o que espera."""
    steps = (
        ("Jogo", "…000", "vai primeiro", "done", TEXT), ("Atualização", "…800", "vai em seguida", "going", BLUE),
        ("DLC", "…001 em diante", "vão por último, na ordem", "waiting", LINE),
    )
    body, start, wide = [], SIDE, 372
    for index, (name, ending, when, kind, color) in enumerate(steps):
        x = start + index * wide
        body += [
            cartridge(x, 52, 92, kind, 0.5), outline(name, x + 100, 80, TEXT, 30, 600),
            outline(ending, x + 100, 112, TEXT_SOFT, 22, 500, True), outline(when, x + 100, 142, MUTED, 20),
        ]
        left, right = (EDGE, *(start + n * wide - 12 for n in (1, 2)), WIDTH - EDGE)[index:index + 2]
        body.append(trail(left, 190, right - (5 if index < 2 else 0), LINE))
        if color != LINE:
            body.append(trail(left, 190, right - 5 if index == 0 else left + (right - left) / 2, color))
    body.append(outline("Final do title ID, que vem no nome do arquivo", SIDE, 230, FAINT, 20))
    return panel(260, "Ordem da fila: o jogo, depois a atualização, depois as DLCs", "\n".join(body))


def night() -> str:
    """Uma noite de fila, com uma queda de conexão no meio."""
    y, last = 116, WIDTH - SIDE
    stops = (
        (SIDE, "start", "23:00", ("Você clica", "em Instalar"), "going", TEXT),
        (400, "start", "01:10", ("A conexão cai e", "ele espera o DBI"), "trouble", ATTENTION),
        (690, "start", "01:25", ("Volta e reenvia", "só aquele arquivo"), "going", TEXT),
        (last, "end", "06:40", ("Fila pronta", "quando você acorda"), "done", TEXT),
    )
    body = [
        trail(EDGE, y, 400, TEXT), trail(406, y, 684, ATTENTION, 'stroke-dasharray="4 10" stroke-linecap="round"'),
        trail(690, y, WIDTH - EDGE, TEXT),
    ]
    for x, anchor, hour, lines, kind, color in stops:
        body.append(cartridge(x if anchor == "start" else x - 36, y - 68, 44, kind, 0.5))
        body.append(outline(hour, x, y + 48, color, 30, 600, True, anchor))
        body += [outline(line, x, y + 80 + 26 * n, MUTED, 20, anchor=anchor) for n, line in enumerate(lines)]
    return panel(256, "Uma noite de fila, com uma queda de conexão no meio", "\n".join(body))


def main() -> None:
    app = create_app([])
    folder = REPO / "docs/readme"
    folder.mkdir(parents=True, exist_ok=True)
    for name, art in (("hero", hero()), ("ordem", order()), ("noite", night())):
        (folder / f"{name}.svg").write_text(art, encoding="utf-8", newline="\n")
    del app


if __name__ == "__main__":
    main()
