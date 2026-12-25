"""Ícones da interface, desenhados em SVG (traço simples, estilo linha)."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_PATHS = {
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "folder-plus": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    '<path d="M12 10v6M9 13h6"/>',
    "file": '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8z"/><path d="M14 3v5h5"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "wifi": '<path d="M4 10a12 12 0 0 1 16 0M7.5 13.5a7 7 0 0 1 9 0M12 18h.01"/>',
    "stop": '<rect x="6" y="6" width="12" height="12" rx="2"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.4-5.7L20 8.6M20 4v4.6h-4.6"/>',
    "up": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "alert": '<path d="M12 4l9 16H3z"/><path d="M12 10v4.5M12 17.2h.01"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11.5V16M12 8h.01"/>',
    "cartridge": '<path d="M5 3h9.5L19 7.5V21H5z"/><path d="M12 9.5v6.5M9 13.2l3 3 3-3"/>',
}


def _svg(name: str, color: str, stroke: float) -> bytes:
    body = _PATHS[name]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round">'
        f"{body}</svg>"
    ).encode()


@lru_cache(maxsize=None)
def pixmap(name: str, color: str = "#FFFFFF", size: int = 18, stroke: float = 2.0) -> QPixmap:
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


def icon(name: str, color: str = "#FFFFFF", size: int = 18) -> QIcon:
    return QIcon(pixmap(name, color, size))


# Logo do Cartucho: o cartucho escuro entre o azul e o vermelho dos Joy-Con.
# Três desenhos: o completo a partir de 40 px, um mais simples de 21 a 40 px
# e um para 16 a 20 px. ``packaging/gerar_marca.py`` gera docs/brand e o .ico daqui.
BRAND_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <path d="M64 0H30A30 30 0 0 0 0 30V98A30 30 0 0 0 30 128H64Z" fill="#0AB9E6"/>
  <path d="M64 0H98A30 30 0 0 1 128 30V98A30 30 0 0 1 98 128H64Z" fill="#FF3C28"/>
  <path d="M30 20H80L98 38V108H30Z" fill="#17181A"/>
  <path d="M64 38V72M49 58L64 73L79 58" fill="none" stroke="#FFFFFF" stroke-width="8"/>
  <path d="M43 88h7v20h-7zM60.5 88h7v20h-7zM78 88h7v20h-7z" fill="#FFFFFF"/>
</svg>"""

BRAND_SMALL_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <path d="M16 0H7.5A7.5 7.5 0 0 0 0 7.5V24.5A7.5 7.5 0 0 0 7.5 32H16Z" fill="#0AB9E6"/>
  <path d="M16 0H24.5A7.5 7.5 0 0 1 32 7.5V24.5A7.5 7.5 0 0 1 24.5 32H16Z" fill="#FF3C28"/>
  <path d="M7 4H20L25 9V28H7Z" fill="#17181A"/>
  <path d="M16 10V21M11 16.5L16 21.5L21 16.5" fill="none" stroke="#FFFFFF" stroke-width="2.6"/>
</svg>"""

BRAND_TINY_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <path d="M8 0H4A4 4 0 0 0 0 4V12A4 4 0 0 0 4 16H8Z" fill="#0AB9E6"/>
  <path d="M8 0H12A4 4 0 0 1 16 4V12A4 4 0 0 1 12 16H8Z" fill="#FF3C28"/>
  <path d="M3 2H10L13 5V14H3Z" fill="#17181A"/>
  <path d="M7 5h2v3h2L8 11.5L5 8h2z" fill="#FFFFFF"/>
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
