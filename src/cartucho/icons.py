"""Ícones da interface, desenhados em SVG (traço simples, estilo linha)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATHS = {
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "folder-plus": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    '<path d="M12 10v6M9 13h6"/>',
    "file": '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5"/>',
    "trash": '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "download": '<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
    "upload": '<path d="M12 20V9M7 14l5-5 5 5M5 4h14"/>',
    "server": '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/>'
    '<path d="M7 7.5h.01M7 16.5h.01"/>',
    "wifi": '<path d="M4 10a12 12 0 0 1 16 0M7.5 13.5a7 7 0 0 1 9 0M12 18h.01"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.4-5.7L20 8.6M20 4v4.6h-4.6"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M15 9V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h3"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "cartridge": '<path d="M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/>'
    '<rect x="8" y="6" width="8" height="7" rx="1"/><path d="M9 17v1M12 17v1M15 17v1"/>',
}


def _svg(name: str, color: str, stroke: float) -> bytes:
    body = _PATHS[name]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    ).encode()


@lru_cache(maxsize=None)
def pixmap(name: str, color: str = "#e8eaed", size: int = 18, stroke: float = 2.0) -> QPixmap:
    # Desenha em dobro para ficar nítido em telas de alta densidade.
    scale = 2
    renderer = QSvgRenderer(QByteArray(_svg(name, color, stroke)))
    image = QPixmap(QSize(size * scale, size * scale))
    image.fill(Qt.transparent)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    image.setDevicePixelRatio(scale)
    return image


def icon(name: str, color: str = "#e8eaed", size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))


# Logo do Cartucho (mesmo desenho de docs/brand/cartucho-mark.svg e
# cartucho-mark-small.svg; a versão pequena fica legível em 16 a 32 px).
BRAND_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" role="img" aria-labelledby="t">
  <title id="t">Cartucho</title>
  <defs>
    <linearGradient id="ct-tile" x1="0" y1="0" x2="0" y2="128" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#1e222a"/>
      <stop offset="1" stop-color="#0f1115"/>
    </linearGradient>
    <linearGradient id="ct-edge" x1="0" y1="0" x2="128" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0" stop-color="#19c3e6"/>
      <stop offset="1" stop-color="#ff3b47"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="url(#ct-tile)"/>
  <path d="M40 18 H78 L90 30 V94 A6 6 0 0 1 84 100 H44 A6 6 0 0 1 38 94 V24 A6 6 0 0 1 44 18 Z" fill="#e8eaed"/>
  <rect x="45" y="30" width="38" height="40" rx="4" fill="#272c35"/>
  <rect x="49" y="36" width="15" height="28" rx="3" fill="#ff3b47"/>
  <rect x="64" y="36" width="15" height="28" rx="3" fill="#19c3e6"/>
  <g fill="#8b929e">
    <rect x="47" y="84" width="4" height="9" rx="1.5"/>
    <rect x="55" y="84" width="4" height="9" rx="1.5"/>
    <rect x="63" y="84" width="4" height="9" rx="1.5"/>
    <rect x="71" y="84" width="4" height="9" rx="1.5"/>
    <rect x="79" y="84" width="4" height="9" rx="1.5"/>
  </g>
  <rect x="30" y="110" width="68" height="6" rx="3" fill="url(#ct-edge)"/>
  <rect x="1.5" y="1.5" width="125" height="125" rx="26.5" fill="none" stroke="url(#ct-edge)" stroke-opacity="0.55" stroke-width="3"/>
</svg>"""

BRAND_SMALL_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" role="img" aria-labelledby="t">
  <title id="t">Cartucho</title>
  <rect width="128" height="128" rx="26" fill="#171a20"/>
  <path d="M30 10 H82 L100 28 V110 A8 8 0 0 1 92 118 H36 A8 8 0 0 1 28 110 V18 A8 8 0 0 1 36 10 Z" fill="#e8eaed"/>
  <rect x="38" y="30" width="26" height="52" rx="5" fill="#ff3b47"/>
  <rect x="64" y="30" width="26" height="52" rx="5" fill="#19c3e6"/>
  <rect x="40" y="96" width="48" height="10" rx="5" fill="#8b929e"/>
</svg>"""


def _render(svg: str, size: int) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    image = QPixmap(QSize(size, size))
    image.fill(Qt.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter)
    painter.end()
    return image


@lru_cache(maxsize=None)
def brand_pixmap(size: int) -> QPixmap:
    """Logo do Cartucho no tamanho pedido, nítida em telas de alta densidade."""
    scale = 2
    image = _render(BRAND_SMALL_SVG if size <= 32 else BRAND_SVG, size * scale)
    image.setDevicePixelRatio(scale)
    return image


def brand_icon() -> QIcon:
    """Ícone da janela e da barra de tarefas, com vários tamanhos."""
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        result.addPixmap(_render(BRAND_SMALL_SVG if size <= 32 else BRAND_SVG, size))
    return result
