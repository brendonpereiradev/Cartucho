"""Cores, fontes e estilo da janela.

A janela é quase toda neutra, no cinza do tema preto do Switch. As cores dos
Joy-Con aparecem pouco e querem dizer sempre a mesma coisa: azul é o PC e o que
está saindo dele agora; vermelho é o Switch. Por isso vermelho nunca é erro. O
que precisa de você é amarelo.

IBM Plex Sans em tudo; a Mono fica só para endereços e para a marca (as duas
vêm junto, licença OFL).
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette

BLUE = "#0AB9E6"  # azul-neon do Joy-Con
RED = "#FF3C28"  # vermelho-neon do Joy-Con
INK = "#17181A"  # texto em cima do azul e do branco, menus
INK_SOFT = "#2E3034"
SCREEN = "#2D2D2D"  # o tema preto básico do Switch
RAISED = "#3A3A3B"
LINE = "#4B4B4D"
# Os tons de texto passam de 4,5:1 de contraste sobre SCREEN e RAISED.
TEXT = "#FFFFFF"
TEXT_SOFT = "#DCDCDD"
MUTED = "#B9BABD"
FAINT = "#A5A7AB"
DIM = "#717377"  # só para desenho e texto desligado
ATTENTION = "#FFC53D"

SANS = "IBM Plex Sans"
MONO = "IBM Plex Mono"
FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

STYLE = f"""
QWidget {{ color: {TEXT}; }}
#pageSub, #hint {{ color: {MUTED}; }}
#updateLine, #sheetText, #note {{ color: {MUTED}; }}
#nowTitle[bad="true"], #headline[bad="true"] {{ color: {ATTENTION}; }}

QLineEdit, QSpinBox {{
    background: {RAISED}; border: 2px solid {RAISED}; border-radius: 8px;
    padding: 2px 8px; min-height: 22px; selection-background-color: {BLUE}; selection-color: {INK};
}}
QLineEdit:focus, QSpinBox:focus {{ border-color: {BLUE}; }}
QLineEdit:disabled, QSpinBox:disabled {{ color: {DIM}; }}
QSpinBox {{ padding: 2px 6px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}

QPushButton {{
    background: {RAISED}; border: 2px solid transparent; border-radius: 8px; padding: 2px 12px; min-height: 24px;
    color: {TEXT};
}}
QPushButton:hover {{ background: {LINE}; }}
QPushButton:focus {{ border-color: {BLUE}; }}
QPushButton:checked {{ background: {TEXT}; color: {INK}; }}
QPushButton:disabled {{ color: {DIM}; }}
QPushButton#iconButton {{ padding: 2px 6px; }}
QPushButton#primary {{ background: {BLUE}; color: {INK}; }}
QPushButton#primary:hover {{ background: {TEXT}; }}
QPushButton#primary:focus {{ border-color: {TEXT}; }}
QPushButton#primary:disabled {{ background: {RAISED}; color: {DIM}; }}
QPushButton#primary[stops="true"] {{ background: {RAISED}; color: {TEXT}; }}
QPushButton#primary[stops="true"]:hover {{ background: {LINE}; }}
QPushButton#primary[stops="true"]:disabled {{ color: {DIM}; }}
QPushButton#quiet {{ background: transparent; color: {MUTED}; padding: 2px 8px; }}
QPushButton#quiet:hover, QPushButton#quiet:checked {{ color: {TEXT}; background: {RAISED}; }}

#sheet {{ background: {RAISED}; border: 1px solid {LINE}; border-radius: 12px; }}
#sheet QLineEdit, #sheet QSpinBox {{ background: {SCREEN}; border-color: {SCREEN}; }}
#sheet QLineEdit:focus, #sheet QSpinBox:focus {{ border-color: {BLUE}; }}
#sheet QPushButton {{ background: {LINE}; }}
#sheet QPushButton:hover {{ background: {DIM}; }}
#sheet QPushButton:disabled {{ background: {SCREEN}; }}

#choice {{ background: {SCREEN}; border-radius: 9px; }}
#sheet #choice QPushButton {{ background: transparent; border-radius: 7px; padding: 1px 6px; color: {MUTED}; }}
#sheet #choice QPushButton:hover {{ color: {TEXT}; }}
#sheet #choice QPushButton:focus {{ border-color: {BLUE}; }}
#sheet #choice QPushButton:checked {{ background: {LINE}; color: {TEXT}; }}
#sheet #choice QPushButton:disabled {{ color: {DIM}; }}
#sheet #choice QPushButton:checked:disabled {{ background: {LINE}; color: {MUTED}; }}

QCheckBox {{ spacing: 8px; color: {MUTED}; }}
QCheckBox:hover, QCheckBox:focus {{ color: {TEXT}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border-radius: 5px; border: 2px solid {FAINT}; }}
QCheckBox::indicator:checked {{ background: {BLUE}; border-color: {BLUE}; }}
QCheckBox::indicator:disabled {{ border-color: {DIM}; }}
QCheckBox::indicator:checked:disabled {{ background: {DIM}; }}
QCheckBox:disabled {{ color: {DIM}; }}

QTreeWidget, QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ padding: 4px 6px; border: none; border-radius: 6px; }}
QListWidget::item:hover {{ background: {RAISED}; }}
QListWidget::item:selected {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BLUE}; padding: 3px 5px; }}

QScrollBar:vertical {{ background: transparent; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {DIM}; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

#banner {{ background: {RAISED}; border-radius: 10px; }}

QToolTip {{ background: {INK}; color: {TEXT}; border: 1px solid {LINE}; padding: 6px 8px; }}
QFrame#dropOutline {{ background: transparent; border: 2px solid {BLUE}; border-radius: 10px; }}
QMenu {{ background: {INK}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {INK_SOFT}; }}
QMenu::item:disabled {{ color: {DIM}; }}
QMenu::separator {{ height: 1px; background: {INK_SOFT}; margin: 5px 8px; }}
QDialog {{ background: {SCREEN}; }}
"""

# Tipos de texto: (tamanho, peso, mono, espaçamento entre letras)
TEXT_STYLES = {
    "updateLine": (12, 400, False, 0),
    "headline": (15, 600, False, 0),
    "sheetText": (12, 400, False, 0),
    "pageSub": (13, 400, False, 0),
    "section": (13, 600, False, 0),
    "hint": (13, 400, False, 0),
    "note": (12, 400, False, 0),
    "percent": (20, 600, False, -0.3),
    "bannerText": (12, 400, False, 0),
    "emptyTitle": (17, 600, False, -0.2),
    "nowTitle": (13, 600, False, 0),
}


def load_fonts() -> set[str]:
    """Registra as fontes que vêm com o Cartucho. Devolve as famílias carregadas."""
    families: set[str] = set()
    for file in sorted(FONT_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(file))
        if font_id >= 0:
            families.update(QFontDatabase.applicationFontFamilies(font_id))
    return families


@lru_cache(maxsize=None)
def font(size: float, weight: int = 400, mono: bool = False, spacing: float = 0.0) -> QFont:
    """Fonte da interface em pixels. weight segue o CSS (400, 500, 600)."""
    result = QFont()
    result.setFamilies([MONO, "Cascadia Mono", "Consolas", "DejaVu Sans Mono"] if mono
                       else [SANS, "Segoe UI", "Noto Sans", "DejaVu Sans"])
    result.setPixelSize(round(size))
    result.setWeight(QFont.Weight(weight))
    if spacing:
        result.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    result.setHintingPreference(QFont.PreferNoHinting)
    return result


def dark_palette() -> QPalette:
    """Paleta escura para as partes que o estilo não cobre (diálogos, menus)."""
    palette = QPalette()
    for role, color in (
        (QPalette.Window, SCREEN),
        (QPalette.WindowText, TEXT),
        (QPalette.Base, RAISED),
        (QPalette.AlternateBase, SCREEN),
        (QPalette.Text, TEXT),
        (QPalette.Button, RAISED),
        (QPalette.ButtonText, TEXT),
        (QPalette.Highlight, BLUE),
        (QPalette.HighlightedText, INK),
        (QPalette.ToolTipBase, INK),
        (QPalette.ToolTipText, TEXT),
        (QPalette.PlaceholderText, FAINT),
        (QPalette.Link, BLUE),
    ):
        palette.setColor(role, QColor(color))
    return palette


@lru_cache(maxsize=None)
def motion() -> bool:
    """Falso se a pessoa desligou as animações no Windows."""
    if sys.platform != "win32":
        return True
    import ctypes

    enabled = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(enabled.value)
