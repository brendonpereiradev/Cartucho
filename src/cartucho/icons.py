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
def pixmap(name: str, color: str = "#ecebe7", size: int = 18, stroke: float = 2.0) -> QPixmap:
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


def icon(name: str, color: str = "#ecebe7", size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))


# Logo do Cartucho (mesmo desenho de docs/brand/cartucho-mark*.svg).
# Três desenhos: o completo a partir de 40 px, um mais simples de 21 a 40 px
# e um só com o cartucho e a etiqueta para 16 a 20 px.
BRAND_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <rect width="128" height="128" rx="24" fill="#FF4F28"/>
  <path d="M28 18H82L100 36V110H28Z" fill="#131211"/>
  <rect x="38" y="30" width="48" height="50" fill="#FF4F28"/>
  <path d="M58 38H66V56H74L62 70L50 56H58Z" fill="#131211"/>
  <path d="M40 92h8v18h-8zM56 92h8v18h-8zM72 92h8v18h-8z" fill="#FF4F28"/>
</svg>"""

BRAND_SMALL_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <rect width="32" height="32" rx="6" fill="#FF4F28"/>
  <path d="M7 3H20L25 8V29H7Z" fill="#131211"/>
  <rect x="10" y="7" width="12" height="13" fill="#FF4F28"/>
  <path d="M14.5 9H17.5V13.5H20L16 18L12 13.5H14.5Z" fill="#131211"/>
</svg>"""

BRAND_TINY_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect width="16" height="16" rx="3" fill="#FF4F28"/>
  <path d="M3 1H10L13 4V15H3Z" fill="#131211"/>
  <rect x="5" y="3" width="6" height="6" fill="#FF4F28"/>
</svg>"""


def _brand_svg(size: int) -> str:
    if size <= 20:
        return BRAND_TINY_SVG
    return BRAND_SMALL_SVG if size <= 40 else BRAND_SVG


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
    image = _render(_brand_svg(size), size * scale)
    image.setDevicePixelRatio(scale)
    return image


def brand_icon() -> QIcon:
    """Ícone da janela e da barra de tarefas, com vários tamanhos."""
    result = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        result.addPixmap(_render(_brand_svg(size), size))
    return result
