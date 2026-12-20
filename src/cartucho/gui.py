"""Janela do Cartucho (PySide6 / Qt).

Três telas:

* **Instalar jogos**: fila que vai para a porta de instalação do DBI,
  agrupada por jogo na ordem base, atualização, DLC.
* **Arquivos no SD**: navega no cartão SD e envia arquivos comuns pelo FTP.
* **Home server**: serve uma pasta do PC por HTTP para o DBI.
"""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QFontDatabase, QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import __version__, settings, updater
from .discover import find_switches, port_open
from .ftp_transport import FtpTransport
from .history import DEFAULT_HISTORY_FILE, History, human_duration
from .client import (
    PROBE_BAD_HOST,
    PROBE_CLOSED,
    PROBE_NO_ROUTE,
    PROBE_OK,
    CartuchoError,
    RemoteEntry,
    SwitchFTP,
    clean_host,
    human_size,
    normalize_remote,
    plan_uploads,
    probe,
)
from .icons import brand_icon, brand_pixmap, icon
from .install import (
    COPIED,
    DBI_INSTALL_PORT,
    DEFAULT_QUEUE_FILE,
    DEFAULT_STATE_FILE,
    FAILED,
    FINISHING,
    INSTALLABLE_EXTENSIONS,
    PENDING,
    RETRYING,
    SENDING,
    SENT,
    SKIPPED,
    STOPPED,
    InstallState,
    LiveQueue,
    SavedQueue,
    copy_warning,
    find_installables,
    group_queue,
    only_copies,
    run_queue,
)
from .power import keep_awake
from .rate import RateMeter
from .serve import dbi_config_line, local_ip, make_server
from .transport import Transport

# ----------------------------------------------------------------------
# Visual
# ----------------------------------------------------------------------
# Uma cor de destaque só (laranja de sinal) sobre grafite quente. Sem
# gradiente, sem sombra, sem cartão arredondado: linhas finas separam as
# partes, como numa etiqueta técnica. Números, tamanhos e situações vão em
# fonte mono; o resto em IBM Plex Sans (as duas vêm junto, licença OFL).
BG = "#131211"
SIDEBAR = "#0d0c0b"
RAISED = "#1b1a18"
SELECTED = "#23211e"
LINE = "#2a2826"
LINE_STRONG = "#3a3835"
TEXT = "#ecebe7"
TEXT_SOFT = "#c9c6bf"
MUTED = "#8f8b84"
FAINT = "#5f5b55"
ACCENT = "#ff4f28"
ACCENT_HOVER = "#ff6a48"
ON_ACCENT = "#160b07"
OK = "#9ccf7f"

PROBE_COPIES = "so_copia"  # FTP ok, mas a porta de instalação mostra o SD
LOG_MAX_BYTES = 2 * 1024 * 1024
MISSING = "sumiu"
STATUS_COLORS = {
    PENDING: FAINT,
    SENDING: ACCENT,
    RETRYING: ACCENT,
    FINISHING: ACCENT,
    SENT: OK,
    COPIED: ACCENT,
    SKIPPED: FAINT,
    FAILED: ACCENT,
    STOPPED: MUTED,
    MISSING: ACCENT,
}

def file_size(path: Path) -> Optional[int]:
    """Tamanho do arquivo, ou None se ele sumiu do PC."""
    try:
        return path.stat().st_size
    except OSError:
        return None


FONT_DIR = Path(__file__).with_name("fonts")

SANS = "IBM Plex Sans"
MONO = "IBM Plex Mono"

UPDATE_FAILED = (
    "Não deu para procurar atualização agora. "
    f'<a href="{updater.RELEASES_PAGE}" style="color: {ACCENT};">Baixar</a>'
)

STYLE = f"""
QWidget {{ color: {TEXT}; }}
QMainWindow, #root, QStackedWidget > QWidget {{ background: {BG}; }}
#sidebar {{ background: {SIDEBAR}; border-right: 1px solid {LINE}; }}
#pageSub, #hint {{ color: {MUTED}; }}
#eyebrow {{ color: {FAINT}; }}
#mono {{ color: {MUTED}; }}
#brandSub {{ color: {FAINT}; }}
#steps {{ color: {FAINT}; }}
#rule {{ background: {LINE}; border: none; }}
#updateLine {{ color: {FAINT}; }}
#updateLine[kind="info"] {{ color: {ACCENT}; }}
#updateLine[kind="bad"] {{ color: {MUTED}; }}

#navButton {{
    text-align: left; padding: 9px 14px 9px 16px; border: none; border-left: 2px solid transparent;
    border-radius: 0; background: transparent; color: {MUTED}; font-weight: 500;
}}
#navButton:hover {{ color: {TEXT}; background: {RAISED}; }}
#navButton:checked {{ color: {TEXT}; background: {RAISED}; border-left: 2px solid {ACCENT}; }}

#pillOk, #pillBad {{ color: {TEXT}; }}
#pillOff {{ color: {MUTED}; }}

QLineEdit, QSpinBox {{
    background: transparent; border: none; border-bottom: 1px solid {LINE_STRONG}; border-radius: 0;
    padding: 5px 1px; selection-background-color: {ACCENT}; selection-color: {ON_ACCENT};
}}
QLineEdit:hover, QSpinBox:hover {{ border-bottom-color: {FAINT}; }}
QLineEdit:focus, QSpinBox:focus {{ border-bottom: 1px solid {ACCENT}; }}
QLineEdit:disabled, QSpinBox:disabled {{ color: {FAINT}; border-bottom-color: {LINE}; }}
QLineEdit#readout {{ background: {RAISED}; border: 1px solid {LINE}; padding: 7px 10px; color: {TEXT_SOFT}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}

QPushButton {{
    background: transparent; border: 1px solid {LINE_STRONG}; border-radius: 3px;
    padding: 6px 12px; font-weight: 500; color: {TEXT};
}}
QPushButton:hover {{ border-color: {FAINT}; background: {RAISED}; }}
QPushButton:pressed {{ background: {SIDEBAR}; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {LINE}; background: transparent; }}
QPushButton#iconButton {{ padding: 5px; min-width: 18px; }}
QPushButton#primary {{
    background: {ACCENT}; border: 1px solid {ACCENT}; color: {ON_ACCENT};
    padding: 9px 18px; font-weight: 600;
}}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background: #e8431f; }}
QPushButton#primary:disabled {{ background: {RAISED}; border-color: {LINE}; color: {FAINT}; }}
QPushButton#link {{ border: none; padding: 2px 0; color: {ACCENT}; background: transparent; font-weight: 600; }}
QPushButton#link:hover {{ color: {ACCENT_HOVER}; text-decoration: underline; }}
QPushButton#link:disabled {{ color: {FAINT}; }}

QCheckBox {{ spacing: 8px; color: {MUTED}; }}
QCheckBox:hover {{ color: {TEXT}; }}
QCheckBox::indicator {{ width: 12px; height: 12px; border-radius: 0; border: 1px solid {FAINT}; background: transparent; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox::indicator:disabled {{ border-color: {LINE_STRONG}; }}
QCheckBox::indicator:checked:disabled {{ background: {FAINT}; border-color: {FAINT}; }}
QCheckBox:disabled {{ color: {FAINT}; }}

QTreeWidget, QListWidget {{ background: transparent; border: none; outline: none; }}
QTreeWidget::item, QListWidget::item {{ padding: 5px 4px; border: none; }}
QTreeWidget::item:hover, QListWidget::item:hover {{ background: {RAISED}; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: {SELECTED}; color: {TEXT}; }}
QTreeWidget::branch {{ background: transparent; border: none; image: none; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: transparent; color: {FAINT}; border: none; border-bottom: 1px solid {LINE};
    padding: 6px 4px 7px 4px;
}}

QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE_STRONG}; border-radius: 0; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

#dropZone {{ border: 1px solid transparent; background: transparent; }}
#dropZone[active="true"] {{ border: 1px solid {ACCENT}; background: #1a1311; }}

#banner {{ background: {RAISED}; padding: 10px 14px; border-left: 2px solid {MUTED}; }}
#banner[kind="ok"] {{ border-left-color: {OK}; }}
#banner[kind="bad"] {{ border-left-color: {ACCENT}; }}
#banner[kind="info"] {{ border-left-color: {MUTED}; }}

QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE_STRONG}; padding: 6px 8px; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE_STRONG}; }}
QMenu::item:selected {{ background: {SELECTED}; }}
"""


def dark_palette() -> QPalette:
    """Paleta escura para as partes que o estilo não cobre (diálogos, menus)."""
    palette = QPalette()
    for role, color in (
        (QPalette.Window, BG),
        (QPalette.WindowText, TEXT),
        (QPalette.Base, RAISED),
        (QPalette.AlternateBase, BG),
        (QPalette.Text, TEXT),
        (QPalette.Button, RAISED),
        (QPalette.ButtonText, TEXT),
        (QPalette.Highlight, ACCENT),
        (QPalette.HighlightedText, ON_ACCENT),
        (QPalette.ToolTipBase, RAISED),
        (QPalette.ToolTipText, TEXT),
        (QPalette.PlaceholderText, FAINT),
        (QPalette.Link, ACCENT),
    ):
        palette.setColor(role, QColor(color))
    return palette


def load_fonts() -> set[str]:
    """Registra as fontes que vêm com o Cartucho. Devolve as famílias carregadas."""
    families: set[str] = set()
    for file in sorted(FONT_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(file))
        if font_id >= 0:
            families.update(QFontDatabase.applicationFontFamilies(font_id))
    return families


def font(size: float, weight: int = 400, *, mono: bool = False, spacing: float = 0.0) -> QFont:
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


def pick_font() -> QFont:
    return font(13)


def section(*, spacing: int = 12) -> tuple[QWidget, QVBoxLayout]:
    """Bloco sem moldura: as partes da tela se separam por linhas finas."""
    frame = QWidget()
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    return frame, layout


def rule(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setObjectName("rule")
    if vertical:
        line.setFixedWidth(1)
    else:
        line.setFixedHeight(1)
    return line


def button(text: str, icon_name: Optional[str] = None, *, kind: str = "", color: str = MUTED) -> QPushButton:
    btn = QPushButton(text)
    if kind:
        btn.setObjectName(kind)
    elif icon_name and not text:
        btn.setObjectName("iconButton")
    if icon_name:
        btn.setIcon(icon(icon_name, color))
        btn.setIconSize(QSize(15, 15))
    btn.setFont(font(13, 600 if kind in ("primary", "link") else 500))
    btn.setCursor(Qt.PointingHandCursor)
    return btn


# Tipos de texto: (tamanho, peso, mono, espaçamento entre letras)
TEXT_STYLES = {
    "pageTitle": (22, 600, False, -0.2),
    "pageSub": (13, 400, False, 0),
    "eyebrow": (10.5, 500, True, 1.4),
    "hint": (12, 400, False, 0),
    "mono": (12, 400, True, 0),
    "brand": (19, 600, True, -0.4),
    "brandSub": (11, 400, True, 0.4),
    "updateLine": (11, 400, True, 0),
    "banner": (13, 500, False, 0),
    "emptyTitle": (24, 500, False, -0.3),
    "steps": (11, 500, True, 1.0),
    "pillOk": (12, 500, True, 0),
    "pillOff": (12, 500, True, 0),
    "pillBad": (12, 500, True, 0),
}


class StatusLabel(QLabel):
    """Texto de situação com um quadradinho colorido na frente."""

    DOT = {"pillOk": OK, "pillOff": FAINT, "pillBad": ACCENT}

    def __init__(self, text: str = ""):
        super().__init__(text)
        self.setContentsMargins(15, 0, 0, 0)

    def paintEvent(self, event):  # noqa: N802 (nome do Qt)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.fillRect(QRectF(0, self.height() / 2 - 3.5, 7, 7), QColor(self.DOT.get(self.objectName(), FAINT)))
        painter.end()


def label(text: str = "", name: str = "") -> QLabel:
    widget = StatusLabel(text) if name in StatusLabel.DOT else QLabel(text)
    if name:
        widget.setObjectName(name)
        if name in TEXT_STYLES:
            size, weight, mono, spacing = TEXT_STYLES[name]
            widget.setFont(font(size, weight, mono=mono, spacing=spacing))
    return widget


def page_sub(text: str) -> QLabel:
    """Subtítulo da página. Quebra a linha em vez de passar por cima do resumo."""
    widget = label(text, "pageSub")
    widget.setWordWrap(True)
    widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return widget


def eyebrow(text: str) -> QLabel:
    """Título pequeno de seção, em mono e caixa alta."""
    return label(text.upper(), "eyebrow")


def restyle(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def set_prop(widget: QWidget, prop: str, value: str) -> None:
    widget.setProperty(prop, value)
    restyle(widget)


def set_pill(pill: QLabel, text: str, name: str) -> None:
    pill.setText(text)
    pill.setObjectName(name)
    restyle(pill)


def brush(color: str) -> QBrush:
    return QBrush(QColor(color))


class SegmentBar(QProgressBar):
    """Barra de progresso em blocos, um bloco por arquivo da fila.

    Mantém a interface do QProgressBar (setRange, setValue, value); só o
    desenho muda. Arquivo maior ganha bloco maior.
    """

    GAP = 3

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.weights: list[int] = []
        self.setTextVisible(False)
        self.setRange(0, 1000)
        self.setFixedHeight(6)

    def set_segments(self, weights: list[int]) -> None:
        self.weights = [max(int(w), 1) for w in weights][:80]
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (nome do Qt)
        painter = QPainter(self)
        rect = self.rect()
        span = max(self.maximum() - self.minimum(), 1)
        filled = (self.value() - self.minimum()) / span if self.value() >= self.minimum() else 0.0
        weights = self.weights or [1]
        count = len(weights)
        gap = self.GAP if count > 1 else 0
        usable = rect.width() - gap * (count - 1)
        total = float(sum(weights))
        # Bloco com pelo menos 4 px para arquivo pequeno não sumir.
        widths = [max(usable * w / total, 4.0) for w in weights]
        scale = usable / sum(widths)
        widths = [w * scale for w in widths]
        x = float(rect.left())
        before = 0.0
        for weight, width in zip(weights, widths):
            share = weight / total
            part = min(max((filled - before) / share, 0.0), 1.0) if share else 0.0
            painter.fillRect(QRectF(x, rect.top(), width, rect.height()), QColor(LINE))
            if part > 0:
                painter.fillRect(QRectF(x, rect.top(), width * part, rect.height()), QColor(ACCENT))
            x += width + gap
            before += share
        painter.end()


# ----------------------------------------------------------------------
# Ponte entre as threads de trabalho e a janela
# ----------------------------------------------------------------------
class Bridge(QObject):
    install_status = Signal(str, str)  # caminho do arquivo, situação
    install_progress = Signal(str, int, int)  # caminho do arquivo, enviados, total
    install_log = Signal(str)
    install_warning = Signal(str)
    install_done = Signal(object)  # InstallReport ou mensagem de erro
    send_progress = Signal(str, int, int)
    send_done = Signal(str, bool)
    listing = Signal(str, object)
    connection = Signal(object)
    update_status = Signal(str, str)  # texto, tipo (ok, info, bad)
    update_ready = Signal(str, str)  # arquivo baixado, versão
    host_found = Signal(str)  # IP novo do Switch achado na rede
    discovered = Signal(object)  # lista de (host, porta)


class DropFrame(QFrame):
    """Área que aceita arquivos e pastas arrastados do Explorer/Finder."""

    dropped = Signal(list)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):  # noqa: N802 (nome do Qt)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            set_prop(self, "active", "true")

    def dragLeaveEvent(self, event):  # noqa: N802
        set_prop(self, "active", "false")

    def dropEvent(self, event):  # noqa: N802
        set_prop(self, "active", "false")
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.dropped.emit(paths)
            event.acceptProposedAction()


# ----------------------------------------------------------------------
# Tela: Instalar jogos
# ----------------------------------------------------------------------
class InstallPage(QWidget):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.main = window
        self.bridge = window.bridge
        self.files: list[Path] = []
        self.rows: dict[str, QTreeWidgetItem] = {}  # caminho do arquivo -> linha
        self.sizes: dict[str, int] = {}
        # Situação de cada arquivo na fila que está rodando, para a lista
        # não perder o "Enviado" quando você mexe nela no meio do envio.
        self.run_status: dict[str, str] = {}
        self.live: Optional[LiveQueue] = None
        self.done_bytes = 0
        self.total_bytes = 0
        self.current_sent = 0
        self.rate = RateMeter()
        self.running = False
        self.stop_flag = threading.Event()
        self.state_path = DEFAULT_STATE_FILE
        data_dir = window.data_dir
        self.history = History(data_dir / DEFAULT_HISTORY_FILE.name if data_dir else DEFAULT_HISTORY_FILE)
        self.saved_queue = SavedQueue(data_dir / DEFAULT_QUEUE_FILE.name if data_dir else DEFAULT_QUEUE_FILE)
        self.queue: list[Path] = []  # o que foi mandado na última vez que apertou Instalar

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 26)
        root.setSpacing(0)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label("Instalar", "pageTitle"))
        titles.addWidget(page_sub("Arraste os jogos. O DBI instala um por um."))
        head.addLayout(titles, 1)
        head.addSpacing(24)
        self.summary = label("Vazia", "mono")
        head.addWidget(self.summary, alignment=Qt.AlignBottom)
        root.addLayout(head)
        root.addSpacing(20)

        # Ações da fila
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_add = button("Arquivos", "plus")
        self.btn_add.clicked.connect(self.pick_files)
        self.btn_folder = button("Pasta", "folder")
        self.btn_folder.clicked.connect(self.pick_folder)
        self.btn_remove = button("Remover", "trash")
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear = button("Limpar", "x")
        self.btn_clear.clicked.connect(self.clear)
        for b in (self.btn_add, self.btn_folder):
            actions.addWidget(b)
        actions.addSpacing(10)
        for b in (self.btn_remove, self.btn_clear):
            actions.addWidget(b)
        actions.addStretch()
        root.addLayout(actions)
        root.addSpacing(14)

        # Fila que sobrou da última vez (o app fechou ou o PC desligou no meio)
        self.resume_bar = QWidget()
        self.resume_bar.setObjectName("banner")
        self.resume_bar.setAttribute(Qt.WA_StyledBackground, True)
        set_prop(self.resume_bar, "kind", "bad")
        resume_layout = QHBoxLayout(self.resume_bar)
        resume_layout.setContentsMargins(14, 8, 10, 8)
        self.resume_text = label("", "banner")
        self.resume_text.setStyleSheet("background: transparent; border: none; padding: 0;")
        resume_layout.addWidget(self.resume_text, stretch=1)
        self.btn_discard = button("Descartar", kind="link")
        self.btn_discard.setStyleSheet(f"color: {MUTED};")
        self.btn_discard.clicked.connect(self.discard_saved_queue)
        self.btn_resume = button("Continuar", kind="primary")
        self.btn_resume.clicked.connect(self.resume_saved_queue)
        resume_layout.addWidget(self.btn_discard)
        resume_layout.addSpacing(12)
        resume_layout.addWidget(self.btn_resume)
        self.resume_bar.hide()
        root.addWidget(self.resume_bar)
        self.resume_gap = QWidget()
        self.resume_gap.setFixedHeight(12)
        self.resume_gap.hide()
        root.addWidget(self.resume_gap)

        # Fila (área de soltar arquivos)
        self.drop = DropFrame()
        self.drop.dropped.connect(self.add_paths)
        drop_layout = QVBoxLayout(self.drop)
        drop_layout.setContentsMargins(0, 0, 0, 0)

        self.empty = QWidget()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(0)
        empty_layout.addWidget(eyebrow("Fila vazia"), alignment=Qt.AlignCenter)
        empty_layout.addSpacing(12)
        empty_layout.addWidget(label("Solte os jogos aqui", "emptyTitle"), alignment=Qt.AlignCenter)
        empty_layout.addSpacing(8)
        sub = label("NSP, NSZ, XCI ou XCZ. Pode ser a pasta inteira:\nbase, atualização e DLC entram na ordem certa.", "hint")
        sub.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(sub, alignment=Qt.AlignCenter)
        empty_layout.addSpacing(22)
        pick_row = QHBoxLayout()
        pick_row.setAlignment(Qt.AlignCenter)
        pick_row.setSpacing(8)
        empty_files = button("Arquivos", "plus")
        empty_files.clicked.connect(self.pick_files)
        empty_folder = button("Pasta", "folder")
        empty_folder.clicked.connect(self.pick_folder)
        pick_row.addWidget(empty_files)
        pick_row.addWidget(empty_folder)
        empty_layout.addLayout(pick_row)
        empty_layout.addSpacing(40)
        steps = label("1  SOLTE OS JOGOS     2  DBI › RUN FTP SERVER     3  INSTALAR", "steps")
        empty_layout.addWidget(steps, alignment=Qt.AlignCenter)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["JOGO", "TIPO", "TAMANHO", "SITUAÇÃO"])
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(22)
        self.tree.setItemsExpandable(False)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setUniformRowHeights(True)
        self.tree.setFocusPolicy(Qt.NoFocus)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        header = self.tree.header()
        header.setFont(font(10.5, 500, mono=True, spacing=1.2))
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setStretchLastSection(False)
        for col, width in ((1, 120), (2, 104), (3, 150)):
            header.setSectionResizeMode(col, QHeaderView.Fixed)
            header.resizeSection(col, width)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.tree)
        drop_layout.addWidget(self.stack)
        root.addWidget(self.drop, stretch=1)

        self.banner = label("", "banner")
        self.banner.setWordWrap(True)
        self.banner.hide()
        root.addSpacing(12)
        root.addWidget(self.banner)
        root.addSpacing(14)
        root.addWidget(rule())
        root.addSpacing(16)

        # Opções, progresso e o botão principal
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(window.config["install_port"])
        self.wait = QSpinBox()
        self.wait.setRange(0, 600)
        self.wait.setSuffix(" min")
        self.wait.setValue(window.config["wait_minutes"])
        self.retries = QSpinBox()
        self.retries.setRange(1, 10)
        self.retries.setValue(window.config["retries"])
        self.skip_installed = QCheckBox("Pular instalados")
        self.skip_installed.setChecked(window.config["skip_installed"])
        self.skip_installed.toggled.connect(self.refresh_tree)

        options = QHBoxLayout()
        options.setSpacing(0)
        for text, widget, width, tip in (
            ("Porta", self.port, 52, "O DBI instala o que chega na porta 6000."),
            ("Espera", self.wait, 60, "Dá para começar aqui antes de abrir o DBI no Switch."),
            ("Tentativas", self.retries, 28, "Se a conexão cair, tenta de novo."),
        ):
            widget.setToolTip(tip)
            widget.setFixedWidth(width)
            widget.setFont(font(13, 500, mono=True))
            widget.setAlignment(Qt.AlignLeft)
            options.addWidget(label(text, "hint"))
            options.addSpacing(8)
            options.addWidget(widget)
            options.addSpacing(16)
        options.addWidget(self.skip_installed)
        options.addStretch()

        self.btn_retry = button("Repetir", "refresh")
        self.btn_retry.clicked.connect(self.retry_failed)
        self.btn_retry.hide()
        self.btn_stop = button("Parar", "stop")
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)
        self.btn_stop.hide()  # só aparece com a fila rodando
        self.btn_install = button("Instalar", kind="primary")
        self.btn_install.clicked.connect(lambda: self.start())
        self.btn_install.setEnabled(False)
        self.btn_install.setMinimumWidth(112)
        options.addWidget(self.btn_retry)
        options.addSpacing(8)
        options.addWidget(self.btn_stop)
        options.addSpacing(8)
        options.addWidget(self.btn_install)
        root.addLayout(options)
        root.addSpacing(16)

        self.progress = SegmentBar()
        root.addWidget(self.progress)
        root.addSpacing(8)
        self.progress_label = label("Adicione jogos.", "mono")
        root.addWidget(self.progress_label)

        self.bridge.install_status.connect(self.on_status)
        self.bridge.install_progress.connect(self.on_progress)
        self.bridge.install_log.connect(self.on_log)
        self.bridge.install_warning.connect(lambda text: self.show_banner(text, "bad"))
        self.bridge.install_done.connect(self.on_done)
        self.check_saved_queue()

    # --- Fila salva -----------------------------------------------------
    def check_saved_queue(self) -> None:
        pending = [f for f in self.saved_queue.load() if not self.state().is_done(f)]
        if not pending:
            self.saved_queue.clear()
            self.resume_bar.hide()
            self.resume_gap.hide()
            return
        size = human_size(sum(file_size(f) or 0 for f in pending))
        count = len(pending)
        self.resume_text.setText(
            f"Ficaram {count} arquivo{'s' if count > 1 else ''} ({size}) da última fila, que parou antes de terminar."
        )
        self.resume_bar.show()
        self.resume_gap.show()

    def resume_saved_queue(self) -> None:
        pending = self.saved_queue.load()
        self.resume_bar.hide()
        self.resume_gap.hide()
        if pending:
            self.add_paths([str(f) for f in pending])
            if self.main.host():
                self.start()

    def discard_saved_queue(self) -> None:
        self.saved_queue.clear()
        self.resume_bar.hide()
        self.resume_gap.hide()

    # --- Fila ------------------------------------------------------------
    def pick_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(
            self, "Escolha os jogos", "", "Jogos do Switch (*.nsp *.nsz *.xci *.xcz)"
        )
        if names:
            self.add_paths(names)

    def pick_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Escolha a pasta com os jogos")
        if name:
            self.add_paths([name])

    def add_paths(self, paths: list) -> None:
        # Soltar jogos junto com outros arquivos (um .txt, uma imagem) não
        # deve barrar tudo: os que não são jogo ficam de fora com um aviso.
        ignored = [
            Path(p) for p in paths
            if Path(p).is_file() and Path(p).suffix.lower() not in INSTALLABLE_EXTENSIONS
        ]
        wanted = [p for p in paths if Path(p) not in ignored]
        try:
            new = find_installables(wanted) if wanted else find_installables(paths[:1])
        except CartuchoError as exc:
            self.show_banner(str(exc), "bad")
            return
        if not new:
            self.show_banner("Não achei NSP, NSZ, XCI ou XCZ aí.", "bad")
            return
        # find_installables tira repetidos e ordena base, atualização, DLC.
        self.files = find_installables([f for f in self.files if f.is_file()] + new)
        if ignored:
            count = len(ignored)
            self.show_banner(
                f"Deixei de fora {count} arquivo{'s' if count > 1 else ''} que não "
                f"{'são' if count > 1 else 'é'} NSP, NSZ, XCI ou XCZ.", "info"
            )
        elif not self.running:
            self.hide_banner()
        self.refresh_tree()
        self.sync_live()

    def remove_selected(self) -> None:
        remove: set[Path] = set()
        for item in self.tree.selectedItems():
            path = item.data(0, Qt.UserRole)
            if path:
                remove.add(Path(path))
            else:  # linha do jogo: remove todos os arquivos dele
                for i in range(item.childCount()):
                    remove.add(Path(item.child(i).data(0, Qt.UserRole)))
        self.drop_files(remove)

    def clear(self) -> None:
        self.drop_files(set(self.files))

    def drop_files(self, remove: set[Path]) -> None:
        """Tira arquivos da fila. Com a fila rodando, o que está indo fica."""
        current = self.live.current if self.running and self.live else None
        if current in remove:
            remove.discard(current)
            self.show_banner(
                f"{current.name} está sendo enviado agora e ficou na fila. Para tirar, use Parar.", "info"
            )
        elif not self.running:
            self.hide_banner()
        self.files = [f for f in self.files if f not in remove]
        self.refresh_tree()
        self.sync_live()

    def sync_live(self) -> None:
        """Passa para a fila que está rodando o que você mudou na lista."""
        if not self.running or self.live is None:
            return
        state = self.state()
        current = self.live.current
        pending = [
            f for f in self.files
            if f != current
            and self.run_status.get(str(f), PENDING) == PENDING
            and not state.is_done(f)
            and f.is_file()
        ]
        self.live.set_pending(pending)
        self.queue = [f for f in self.files if not state.is_done(f) and self.run_status.get(str(f)) != SENT]
        self.saved_queue.save(self.queue)
        # A barra de progresso passa a contar o que entrou ou saiu.
        in_run = [
            f for f in self.files
            if f == current or f in pending or self.run_status.get(str(f)) in (SENT, FAILED, SENDING, RETRYING)
        ]
        weights = [self.sizes.get(str(f), 0) for f in in_run]
        self.total_bytes = sum(weights)
        self.progress.set_segments(weights)
        self._update_total(self.current_sent)

    def state(self) -> InstallState:
        return InstallState(self.state_path if self.skip_installed.isChecked() else None)

    def refresh_tree(self) -> None:
        """Monta a prévia da fila: jogos e seus arquivos, na ordem de instalação."""
        self.tree.clear()
        self.rows.clear()
        self.sizes.clear()
        state = self.state()
        position = 0
        total = 0
        pending = 0
        weights: list[int] = []
        game_font = font(13, 600)
        name_font = font(13)
        mono_font = font(12, 400, mono=True)
        status_font = font(12, 500, mono=True)
        for group in group_queue(self.files):
            game = QTreeWidgetItem([group.title, "", "", ""])
            game.setFont(0, game_font)
            game.setFlags(game.flags() | Qt.ItemIsSelectable)
            group_size = 0
            for item in group.items:
                position += 1
                found_size = file_size(item.path)
                size = found_size or 0
                group_size += size
                done = state.is_done(item.path)
                status = SKIPPED if done else PENDING
                if found_size is None:
                    status = MISSING
                if self.running:
                    status = self.run_status.get(str(item.path), status)
                if status == PENDING:
                    pending += 1
                    total += size
                    weights.append(size)
                row = QTreeWidgetItem([item.path.name, item.kind, human_size(found_size), status])
                row.setData(0, Qt.UserRole, str(item.path))
                row.setToolTip(0, f"{item.path}\nTitle ID: {item.title_id_hex}")
                row.setFont(0, name_font)
                row.setForeground(0, brush(TEXT_SOFT))
                for col in (1, 2):
                    row.setFont(col, mono_font)
                    row.setForeground(col, brush(MUTED))
                row.setFont(3, status_font)
                row.setForeground(3, brush(STATUS_COLORS.get(status, MUTED)))
                game.addChild(row)
                self.rows[str(item.path)] = row
                self.sizes[str(item.path)] = size
            count = len(group.items)
            game.setText(1, f"{count} arquivo" + ("s" if count > 1 else ""))
            game.setText(2, human_size(group_size))
            for col in (1, 2):
                game.setFont(col, mono_font)
                game.setForeground(col, brush(FAINT))
            self.tree.addTopLevelItem(game)
            game.setExpanded(True)

        self.stack.setCurrentWidget(self.tree if self.files else self.empty)
        games = self.tree.topLevelItemCount()
        if self.running:
            self.summary.setText(
                f"{games} jogo{'s' if games != 1 else ''}  ·  {pending} na fila  ·  {human_size(total)}"
            )
            return  # botões e barra de progresso seguem com a fila
        if self.files:
            self.summary.setText(
                f"{games} jogo{'s' if games != 1 else ''}  ·  {pending} para instalar  ·  {human_size(total)}"
            )
            self.progress_label.setText("Pronto." if pending else "Nada novo.")
        else:
            self.summary.setText("Vazia")
            self.progress_label.setText("Adicione jogos.")
        self.btn_install.setEnabled(pending > 0 and not self.running)
        self.btn_retry.hide()
        self.progress.set_segments(weights)
        self.progress.setValue(0)

    # --- Instalação ------------------------------------------------------
    def start(self, files: Optional[list[Path]] = None) -> None:
        host = self.main.host()
        if not host:
            self.main.host_edit.setFocus()
            self.show_banner("Coloque o IP do Switch na barra da esquerda.", "bad")
            return
        files = list(self.files) if files is None else files
        if not files:
            return
        self.main.save_config()
        self.running = True
        self.stop_flag.clear()
        self.set_running_ui(True)
        state = self.state()
        self.run_status = {}
        self.current_sent = 0
        self.done_bytes = 0
        self.rate.reset()
        files = [f for f in files if file_size(f) is not None]
        if not files:
            self.running = False
            self.set_running_ui(False)
            self.show_banner("Os arquivos da fila sumiram do PC.", "bad")
            return
        sizes = [file_size(f) or 0 for f in files if not state.is_done(f)]
        self.total_bytes = sum(sizes)
        self.progress.set_segments(sizes)
        self.progress.setValue(0)
        port, wait, retries = self.port.value(), self.wait.value(), self.retries.value()
        self.hide_banner()
        self.resume_bar.hide()
        self.resume_gap.hide()
        self.queue = [f for f in files if not state.is_done(f)]
        self.saved_queue.save(self.queue)
        self.live = live = LiveQueue(files)
        discover = self.main.discover

        def work():
            # O PC não pode dormir no meio da madrugada. O pedido vale para a
            # thread que chama, por isso fica aqui dentro.
            with keep_awake():
                run()

        def run():
            try:
                transport = self.connect_ftp(host, port, wait, discover)
                if transport is None:
                    return

                def progress_factory(_index, _total, file):
                    pos = str(file)
                    last = [0.0]

                    def callback(sent, total):
                        now = time.monotonic()
                        if sent >= total or now - last[0] > 0.08:
                            last[0] = now
                            self.bridge.install_progress.emit(pos, sent, total)

                    return callback

                report = run_queue(
                    live,
                    transport,
                    state=state,
                    retries=retries,
                    progress_factory=progress_factory,
                    on_status=lambda _i, file, text: self.bridge.install_status.emit(str(file), text),
                    should_stop=self.stop_flag.is_set,
                    log=self.bridge.install_log.emit,
                    history=self.history,
                    reconnect_wait=wait * 60,
                    on_warning=self.bridge.install_warning.emit,
                )
                self.bridge.install_done.emit(report)
            except CartuchoError as exc:
                self.bridge.install_done.emit(str(exc))
            except Exception as exc:  # noqa: BLE001 - mostrar qualquer falha na janela
                self.bridge.install_done.emit(f"Erro inesperado: {exc}")

        threading.Thread(target=work, daemon=True, name="cartucho-install").start()

    def connect_ftp(self, host: str, port: int, wait: int, discover) -> Optional[Transport]:
        """Acha o DBI na rede e espera ele responder. None se pararam antes."""
        found = self.find_host(host, port, wait, discover)
        if found is None:
            return None
        transport = FtpTransport(found, port)
        if wait > 0:
            self.bridge.install_log.emit(f"Esperando o DBI em {found}:{port}...")
            if not transport.wait_ready(wait * 60, self.stop_flag.is_set):
                self.bridge.install_done.emit("Parado antes de começar.")
                return None
        return transport

    def find_host(self, host: str, port: int, wait: int, discover) -> Optional[str]:
        """Confere se o DBI responde no IP salvo; se não, procura o Switch na rede.

        Roda na thread da fila. Devolve o IP para usar, ou None se parou.
        Com ``wait`` em minutos, continua procurando até o DBI aparecer.
        """
        if host.startswith("127.") or host == "localhost" or port_open(host, port, timeout=2):
            return host
        deadline = time.monotonic() + wait * 60
        while True:
            self.bridge.install_log.emit(f"O DBI não respondeu em {host}. Procurando o Switch na rede...")
            found = discover((port,), should_stop=self.stop_flag.is_set)
            if found:
                new_host = found[0][0]
                if new_host != host:
                    self.bridge.host_found.emit(new_host)
                    self.bridge.install_log.emit(f"Achei o DBI em {new_host}.")
                return new_host
            if self.stop_flag.is_set():
                self.bridge.install_done.emit("Parado antes de começar.")
                return None
            if time.monotonic() >= deadline:
                return host  # deixa a fila tentar e mostrar o erro de sempre
            self.bridge.install_log.emit(f"Esperando o DBI em {host}:{port}...")
            for _ in range(20):
                if self.stop_flag.is_set():
                    break
                time.sleep(1)
            if port_open(host, port, timeout=2):
                return host

    def stop(self) -> None:
        self.stop_flag.set()
        self.btn_stop.setEnabled(False)
        self.progress_label.setText("Parando...")

    def failed_files(self) -> list[Path]:
        return [
            Path(row.data(0, Qt.UserRole))
            for row in self.rows.values()
            if row.text(3) in (FAILED, STOPPED, COPIED)
        ]

    def retry_failed(self) -> None:
        failed = self.failed_files()
        if not failed:
            return
        for row in self.rows.values():
            if row.text(3) in (FAILED, STOPPED, COPIED):
                self._set_status(row, PENDING)
        self.start(failed)

    def set_running_ui(self, running: bool) -> None:
        # Adicionar e remover jogos continua liberado durante o envio.
        for widget in (self.skip_installed, self.port, self.wait, self.retries, self.btn_install, self.btn_retry):
            widget.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self.btn_stop.setVisible(running)
        if running:
            self.btn_retry.hide()
        # Testar e Procurar abrem outra conexão com o DBI, que atrapalharia o envio.
        self.main.btn_test.setEnabled(not running)
        self.main.btn_find.setEnabled(not running)
        self.btn_install.setText("Instalando..." if running else "Instalar")

    def _set_status(self, row: QTreeWidgetItem, text: str) -> None:
        row.setText(3, text)
        row.setForeground(3, brush(STATUS_COLORS.get(text, MUTED)))

    def on_status(self, path: str, text: str) -> None:
        if self.running:
            self.run_status[path] = text
        if text in (SENT, FAILED):
            self.done_bytes += self.sizes.get(path, 0)
            self.current_sent = 0
            self._update_total(0)
        row = self.rows.get(path)
        if row is None:
            return
        self._set_status(row, text)
        if text == SENDING:
            self.tree.scrollToItem(row)

    def on_progress(self, path: str, sent: int, total: int) -> None:
        row = self.rows.get(path)
        if row is None:
            return
        self.rate.add(time.monotonic(), sent)
        if total and sent < total:
            row.setText(3, f"{SENDING} {sent * 100 // total}%")
            self.current_sent = sent
            self._update_total(sent)
        elif total:
            # Tudo saiu do PC, mas o Switch ainda está gravando.
            self._set_status(row, FINISHING)
            self.progress_label.setText(f"{row.text(0)}  ·  Finalizando no Switch...")
            return
        text = f"{row.text(0)}  ·  {human_size(sent)} de {human_size(total)}"
        if self.rate.speed:
            text += f"  ·  {human_size(self.rate.speed)}/s"
            left = self.rate.eta(self.total_bytes - self.done_bytes - sent)
            if left is not None:
                text += f"  ·  faltam {human_duration(left)}"
        self.progress_label.setText(text)

    def _update_total(self, current: int) -> None:
        if self.total_bytes:
            self.progress.setValue(min(int((self.done_bytes + current) * 1000 / self.total_bytes), 1000))

    def on_log(self, text: str) -> None:
        self.main.log(text)
        if text.startswith("Esperando"):
            self.progress_label.setText(text + " Abra o DBI e escolha Run FTP server.")

    def on_done(self, result) -> None:
        self.running = False
        self.live = None
        self.set_running_ui(False)
        state = self.state()
        # O que foi enviado nesta fila não volta, mesmo com "pular o que já
        # foi instalado" desligado (aí o estado não guarda nada).
        left = [
            f for f in self.queue
            if not state.is_done(f) and self.run_status.get(str(f)) not in (SENT, SKIPPED)
        ]
        if isinstance(result, str) or result.stopped or result.failed:
            self.saved_queue.save(left)
        else:
            self.saved_queue.clear()
        self.main.history_page.reload()
        self.btn_retry.setVisible(bool(self.failed_files()))
        self.btn_install.setEnabled(False)
        if isinstance(result, str):
            self.show_banner(result, "bad")
            self.progress_label.setText(result)
        elif result.copied:
            self.show_banner(
                f"{result.copied[0].name} foi só copiado para o cartão SD, não instalado, e a fila parou. "
                f"No DBI, use a porta {DBI_INSTALL_PORT}. O arquivo continua no SD e pode ser apagado.",
                "bad",
            )
            self.progress_label.setText("A porta só copia arquivos.")
        elif result.stopped:
            self.show_banner(f"Fila parada. {len(result.installed)} arquivo(s) enviado(s) para instalar.", "info")
            self.progress_label.setText("Parado.")
        elif result.failed:
            self.show_banner(
                f"{len(result.installed)} enviado(s), {len(result.failed)} com erro. "
                "Confira se o DBI continua no modo FTP e use Repetir.",
                "bad",
            )
            self.progress_label.setText("Terminou com erros.")
        else:
            self.progress.setValue(1000)
            extra = f" {len(result.skipped)} já estava(m) instalado(s)." if result.skipped else ""
            self.show_banner(
                f"Pronto! {len(result.installed)} arquivo(s) enviado(s) para o DBI instalar.{extra}", "ok"
            )
            self.progress_label.setText("Tudo enviado.")
        QApplication.alert(self.main)

    def show_banner(self, text: str, kind: str) -> None:
        self.banner.setText(text)
        set_prop(self.banner, "kind", kind)
        self.banner.show()

    def hide_banner(self) -> None:
        self.banner.hide()


# ----------------------------------------------------------------------
# Tela: Arquivos no SD (FTP comum)
# ----------------------------------------------------------------------
class FilesPage(QWidget):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.main = window
        self.bridge = window.bridge
        self.local: list[Path] = []
        self.busy = False

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 26)
        root.setSpacing(0)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label("Arquivos", "pageTitle"))
        titles.addWidget(
            page_sub("Homebrew, mods e saves no cartão SD (ftpd, sys-ftpd ou DBI na porta 5000).")
        )
        root.addLayout(titles)
        root.addSpacing(22)

        panes = QHBoxLayout()
        panes.setSpacing(0)

        # PC
        pc, pc_layout = section(spacing=10)
        pc_head = QHBoxLayout()
        pc_head.setSpacing(6)
        pc_head.addWidget(eyebrow("No PC"))
        pc_head.addStretch()
        for name, tip, slot in (("plus", "Adicionar arquivos", self.pick_files),
                                ("folder", "Adicionar pasta", self.pick_folder),
                                ("x", "Limpar", self.clear)):
            b = button("", name)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            pc_head.addWidget(b)
        pc_layout.addLayout(pc_head)
        pc_layout.addWidget(rule())
        self.drop = DropFrame()
        self.drop.dropped.connect(self.add_paths)
        drop_layout = QVBoxLayout(self.drop)
        drop_layout.setContentsMargins(0, 0, 0, 0)
        self.local_list = QListWidget()
        self.local_list.setSelectionMode(QAbstractItemView.NoSelection)
        self.local_list.setFont(font(13))
        drop_layout.addWidget(self.local_list)
        self.local_hint = label("Arraste arquivos ou pastas para cá", "hint")
        self.local_hint.setAlignment(Qt.AlignCenter)
        drop_layout.addWidget(self.local_hint)
        drop_layout.addStretch()
        pc_layout.addWidget(self.drop, stretch=1)
        panes.addWidget(pc, stretch=1)
        panes.addSpacing(24)
        panes.addWidget(rule(vertical=True))
        panes.addSpacing(24)

        # Switch
        sw, sw_layout = section(spacing=10)
        sw_head = QHBoxLayout()
        sw_head.setSpacing(6)
        sw_head.addWidget(eyebrow("No Switch"))
        sw_head.addStretch()
        self.btn_up = button("", "up")
        self.btn_up.setToolTip("Pasta acima")
        self.btn_up.clicked.connect(self.go_up)
        self.btn_refresh = button("", "refresh")
        self.btn_refresh.setToolTip("Atualizar")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_mkdir = button("", "folder-plus")
        self.btn_mkdir.setToolTip("Nova pasta")
        self.btn_mkdir.clicked.connect(self.new_folder)
        for b in (self.btn_up, self.btn_refresh, self.btn_mkdir):
            sw_head.addWidget(b)
        sw_layout.addLayout(sw_head)
        path_row = QHBoxLayout()
        path_row.setSpacing(16)
        self.path = QLineEdit(window.config["send_dest"])
        self.path.setFont(font(13, 500, mono=True))
        self.path.returnPressed.connect(self.refresh)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(window.config["send_port"])
        self.port.setFixedWidth(56)
        self.port.setFont(font(13, 500, mono=True))
        self.port.setToolTip("Porta do servidor FTP")
        path_row.addWidget(self.path, stretch=1)
        path_row.addWidget(label("Porta", "hint"))
        path_row.addWidget(self.port)
        sw_layout.addLayout(path_row)
        self.remote_list = QListWidget()
        self.remote_list.setFont(font(13))
        self.remote_list.itemDoubleClicked.connect(self.open_item)
        self.remote_list.hide()
        sw_layout.addWidget(self.remote_list, stretch=1)
        self.remote_hint = label("Clique em atualizar para ver as pastas", "hint")
        self.remote_hint.setAlignment(Qt.AlignCenter)
        self.remote_hint.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        sw_layout.addWidget(self.remote_hint, stretch=1)
        panes.addWidget(sw, stretch=1)
        root.addLayout(panes, stretch=1)

        root.addSpacing(14)
        root.addWidget(rule())
        root.addSpacing(16)
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(8)
        self.progress = SegmentBar()
        self.status = label("Escolha os arquivos e o destino.", "mono")
        col.addWidget(self.progress)
        col.addWidget(self.status)
        row.addLayout(col, stretch=1)
        row.addSpacing(24)
        self.btn_send = button("Enviar", kind="primary")
        self.btn_send.clicked.connect(self.send)
        row.addWidget(self.btn_send, alignment=Qt.AlignTop)
        root.addLayout(row)

        self.bridge.listing.connect(self.on_listing)
        self.bridge.send_progress.connect(self.on_progress)
        self.bridge.send_done.connect(self.on_done)
        self.update_local()

    def client(self) -> SwitchFTP:
        host = self.main.host()
        if not host:
            raise CartuchoError("Coloque o IP do Switch na barra da esquerda.")
        return SwitchFTP(host, port=self.port.value(), timeout=20)

    def pick_files(self) -> None:
        names, _ = QFileDialog.getOpenFileNames(self, "Escolha os arquivos")
        if names:
            self.add_paths(names)

    def pick_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Escolha a pasta")
        if name:
            self.add_paths([name])

    def add_paths(self, paths: list) -> None:
        for p in map(Path, paths):
            if p.exists() and p not in self.local:
                self.local.append(p)
        self.update_local()

    def clear(self) -> None:
        self.local = []
        self.update_local()

    def update_local(self) -> None:
        self.local_list.clear()
        for p in self.local:
            is_dir = p.is_dir()
            item = QListWidgetItem(icon("folder" if is_dir else "file", TEXT_SOFT if is_dir else FAINT, 16), p.name)
            item.setToolTip(str(p))
            self.local_list.addItem(item)
        self.local_hint.setVisible(not self.local)
        self.btn_send.setEnabled(bool(self.local) and not self.busy)

    def go_up(self) -> None:
        current = normalize_remote(self.path.text())
        self.path.setText(normalize_remote(current.rsplit("/", 1)[0] or "/"))
        self.refresh()

    def open_item(self, item: QListWidgetItem) -> None:
        entry: RemoteEntry = item.data(Qt.UserRole)
        if entry and entry.is_dir:
            self.path.setText(normalize_remote(f"{self.path.text()}/{entry.name}"))
            self.refresh()

    def run(self, work) -> None:
        def target():
            try:
                work()
            except CartuchoError as exc:
                self.bridge.send_done.emit(str(exc), False)
            except Exception as exc:  # noqa: BLE001
                self.bridge.send_done.emit(f"Erro inesperado: {exc}", False)

        self.set_busy(True)
        threading.Thread(target=target, daemon=True).start()

    def refresh(self) -> None:
        if self.busy:
            return
        path = normalize_remote(self.path.text())
        self.path.setText(path)
        try:
            client = self.client()
        except CartuchoError as exc:
            self.status.setText(str(exc))
            return

        def work():
            with client as sw:
                entries = sw.listdir(path)
            self.bridge.listing.emit(path, entries)
            self.bridge.send_done.emit(f"{len(entries)} item(ns) em {path}", True)

        self.run(work)

    def new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "Nova pasta", "Nome da pasta:")
        if ok and name.strip():
            self.make_folder(name.strip())

    def make_folder(self, name: str) -> None:
        if self.busy:
            return
        base = normalize_remote(self.path.text())
        target = normalize_remote(f"{base}/{name}")
        try:
            client = self.client()
        except CartuchoError as exc:
            self.status.setText(str(exc))
            return

        def work():
            with client as sw:
                sw.mkdir(target)
                entries = sw.listdir(base)
            self.bridge.listing.emit(base, entries)
            self.bridge.send_done.emit(f"Pasta criada: {target}", True)

        self.run(work)

    def send(self) -> None:
        if self.busy:
            return
        try:
            client = self.client()
        except CartuchoError as exc:
            self.status.setText(str(exc))
            return
        self.main.save_config()
        dest = normalize_remote(self.path.text())
        chosen = list(self.local)

        def work():
            plan = plan_uploads(chosen, dest)
            with client as sw:
                for index, (local, remote_dir) in enumerate(plan, start=1):
                    text = f"[{index}/{len(plan)}] {local.name}"
                    sw.upload(
                        local,
                        remote_dir,
                        progress=lambda s, t, text=text: self.bridge.send_progress.emit(text, s, t),
                    )
                entries = sw.listdir(dest)
            self.bridge.listing.emit(dest, entries)
            self.bridge.send_done.emit(f"Pronto: {len(plan)} arquivo(s) enviado(s).", True)

        self.run(work)

    def set_busy(self, busy: bool) -> None:
        self.busy = busy
        for b in (self.btn_up, self.btn_refresh, self.btn_mkdir):
            b.setEnabled(not busy)
        self.btn_send.setEnabled(bool(self.local) and not busy)

    def on_listing(self, path: str, entries) -> None:
        self.remote_list.clear()
        for entry in entries:
            text = entry.name if entry.is_dir else f"{entry.name}    {human_size(entry.size)}"
            item = QListWidgetItem(
                icon("folder" if entry.is_dir else "file", TEXT_SOFT if entry.is_dir else FAINT, 16), text
            )
            item.setData(Qt.UserRole, entry)
            self.remote_list.addItem(item)
        self.remote_list.setVisible(bool(entries))
        self.remote_hint.setText("Pasta vazia")
        self.remote_hint.setVisible(not entries)
        self.main.mark_connected()

    def on_progress(self, text: str, sent: int, total: int) -> None:
        self.progress.setValue(1000 if not total else sent * 1000 // total)
        self.status.setText(f"{text}  ·  {human_size(sent)} de {human_size(total)}")

    def on_done(self, text: str, ok: bool) -> None:
        self.set_busy(False)
        self.status.setText(text)
        if ok and text.startswith("Pronto"):
            self.progress.setValue(1000)
            self.local = []
            self.update_local()


# ----------------------------------------------------------------------
# Tela: Home server
# ----------------------------------------------------------------------
class ServerPage(QWidget):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.main = window
        self.server = None

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 26)
        root.setSpacing(0)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label("Servidor", "pageTitle"))
        titles.addWidget(
            page_sub("Home server do DBI: você escolhe os jogos na tela do Switch.")
        )
        root.addLayout(titles)
        root.addSpacing(28)

        box, layout = section(spacing=12)
        layout.addWidget(eyebrow("Pasta"))
        row = QHBoxLayout()
        row.setSpacing(16)
        self.folder = QLineEdit(window.config["http_folder"])
        self.folder.setPlaceholderText("Pasta com os jogos")
        self.folder.setFont(font(13, 500, mono=True))
        pick = button("Escolher", "folder")
        pick.clicked.connect(self.pick)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(window.config["http_port"])
        self.port.setFixedWidth(56)
        self.port.setFont(font(13, 500, mono=True))
        self.port.setToolTip("Porta HTTP")
        row.addWidget(self.folder, stretch=1)
        row.addWidget(pick)
        row.addSpacing(8)
        row.addWidget(label("Porta", "hint"))
        row.addWidget(self.port)
        layout.addLayout(row)
        layout.addSpacing(10)
        status_row = QHBoxLayout()
        self.pill = label("Desligado", "pillOff")
        status_row.addWidget(self.pill)
        status_row.addStretch()
        self.toggle = button("Ligar", kind="primary")
        self.toggle.clicked.connect(self.toggle_server)
        status_row.addWidget(self.toggle)
        layout.addLayout(status_row)
        root.addWidget(box)

        root.addSpacing(26)
        root.addWidget(rule())
        root.addSpacing(26)

        cfg, cfg_layout = section(spacing=10)
        cfg_layout.addWidget(eyebrow("dbi.config"))
        hint = label(
            "Coloque na seção [Network sources] do dbi.config, no Switch. Depois abra o DBI e escolha Home server.",
            "hint",
        )
        hint.setWordWrap(True)
        cfg_layout.addWidget(hint)
        line_row = QHBoxLayout()
        line_row.setSpacing(8)
        self.line = QLineEdit()
        self.line.setObjectName("readout")
        self.line.setReadOnly(True)
        self.line.setFont(font(13, 400, mono=True))
        copy = button("Copiar", "copy")
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.line.text()))
        line_row.addWidget(self.line, stretch=1)
        line_row.addWidget(copy)
        cfg_layout.addLayout(line_row)
        cfg_layout.addWidget(label("Esse servidor não tem senha. Use só na rede da sua casa.", "hint"))
        root.addWidget(cfg)
        root.addStretch()
        self.port.valueChanged.connect(self.update_line)
        self.update_line()

    def update_line(self) -> None:
        self.line.setText(dbi_config_line(local_ip(), self.port.value()))

    def pick(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Escolha a pasta com os jogos")
        if name:
            self.folder.setText(name)

    def toggle_server(self) -> None:
        if self.server:
            self.stop()
            return
        try:
            self.server = make_server(Path(self.folder.text()), self.port.value())
        except CartuchoError as exc:
            set_pill(self.pill, str(exc), "pillBad")
            return
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.main.save_config()
        set_pill(self.pill, f"Ligado em http://{local_ip()}:{self.server.server_address[1]}/", "pillOk")
        self.toggle.setText("Desligar")

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        set_pill(self.pill, "Desligado", "pillOff")
        self.toggle.setText("Ligar")


# ----------------------------------------------------------------------
# Tela: Histórico
# ----------------------------------------------------------------------
class HistoryPage(QWidget):
    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.main = window

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 26)
        root.setSpacing(0)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(4)
        titles.addWidget(label("Histórico", "pageTitle"))
        titles.addWidget(page_sub("Envios para o DBI, do mais novo ao mais antigo."))
        head.addLayout(titles, 1)
        head.addSpacing(24)
        self.summary = label("", "mono")
        head.addWidget(self.summary, alignment=Qt.AlignBottom)
        root.addLayout(head)
        root.addSpacing(20)

        self.table = QTreeWidget()
        self.table.setColumnCount(5)
        self.table.setHeaderLabels(["QUANDO", "ARQUIVO", "TAMANHO", "TEMPO", "RESULTADO"])
        self.table.setRootIsDecorated(False)
        self.table.setIndentation(0)
        self.table.setUniformRowHeights(True)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.setTextElideMode(Qt.ElideMiddle)
        header = self.table.header()
        header.setFont(font(10.5, 500, mono=True, spacing=1.2))
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        for col, width in ((0, 140), (2, 92), (3, 160), (4, 100)):
            header.setSectionResizeMode(col, QHeaderView.Fixed)
            header.resizeSection(col, width)
        self.empty = label("Nada enviado ainda. Cada jogo que for para o DBI aparece aqui.", "hint")
        self.empty.setAlignment(Qt.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        root.addWidget(self.stack, stretch=1)

        root.addSpacing(14)
        root.addWidget(rule())
        root.addSpacing(14)
        bottom = QHBoxLayout()
        path = self.main.install_page.history.path
        self.path_label = label(str(path) if path else "", "mono")
        bottom.addWidget(self.path_label, stretch=1)
        self.btn_open = button("Abrir", "folder")
        self.btn_open.clicked.connect(self.open_folder)
        bottom.addWidget(self.btn_open)
        root.addLayout(bottom)

    def reload(self) -> None:
        entries = self.main.install_page.history.load()
        self.table.clear()
        mono_font = font(12, 400, mono=True)
        name_font = font(13)
        status_font = font(12, 500, mono=True)
        ok_count = 0
        for entry in entries:
            ok_count += entry.ok
            speed = entry.speed
            took = human_duration(entry.segundos)
            if speed:
                took += f"  {human_size(speed)}/s"
            row = QTreeWidgetItem([entry.quando[:16], entry.arquivo, human_size(entry.tamanho), took, entry.resultado])
            row.setToolTip(1, entry.caminho)
            tip = f"Tentativas: {entry.tentativas}\nSwitch: {entry.host}:{entry.porta}"
            if entry.erro:
                tip += f"\nErro: {entry.erro}"
            row.setToolTip(4, tip)
            row.setFont(1, name_font)
            row.setForeground(1, brush(TEXT_SOFT))
            for col in (0, 2, 3):
                row.setFont(col, mono_font)
                row.setForeground(col, brush(MUTED))
            row.setFont(4, status_font)
            row.setForeground(4, brush(OK if entry.ok else ACCENT))
            self.table.addTopLevelItem(row)
        self.stack.setCurrentWidget(self.table if entries else self.empty)
        failed = len(entries) - ok_count
        if entries:
            text = f"{len(entries)} envio{'s' if len(entries) != 1 else ''}  ·  {ok_count} ok"
            if failed:
                text += f"  ·  {failed} falhou" if failed == 1 else f"  ·  {failed} falharam"
            self.summary.setText(text)
        else:
            self.summary.setText("")

    def open_folder(self) -> None:
        path = self.main.install_page.history.path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))


# ----------------------------------------------------------------------
# Janela principal
# ----------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, config_path: Optional[Path] = None):
        super().__init__()
        self.config_path = config_path
        self.config = settings.load(config_path)
        self.data_dir: Optional[Path] = config_path.parent if config_path else None
        self.discover = find_switches
        self.bridge = Bridge()
        self.history: list[str] = []
        # O registro da fila (quedas, tentativas, erros) também vai para um
        # arquivo, para dar para ver o que aconteceu depois de fechar.
        self.log_path = (self.data_dir or settings.CONFIG_DIR) / "cartucho.log"
        self.log_lock = threading.Lock()
        self.setWindowTitle("Cartucho")
        self.setWindowIcon(brand_icon())
        self.resize(1140, 740)
        self.setMinimumSize(980, 640)

        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Barra lateral
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(240)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 26, 0, 22)
        side_layout.setSpacing(0)
        brand = QHBoxLayout()
        brand.setContentsMargins(20, 0, 20, 0)
        brand.setSpacing(11)
        logo = QLabel()
        logo.setPixmap(brand_pixmap(30))
        brand.addWidget(logo)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        brand_text.addWidget(label("cartucho", "brand"))
        brand_text.addWidget(label(f"v{__version__}", "brandSub"))
        brand.addLayout(brand_text)
        brand.addStretch()
        side_layout.addLayout(brand)
        self.update_line = label("", "updateLine")
        self.update_line.setWordWrap(True)
        self.update_line.setOpenExternalLinks(True)
        self.update_line.setContentsMargins(20, 10, 20, 0)
        self.update_line.hide()
        side_layout.addWidget(self.update_line)
        side_layout.addSpacing(28)

        self.pages = QStackedWidget()
        self.install_page = InstallPage(self)
        self.files_page = FilesPage(self)
        self.server_page = ServerPage(self)
        self.history_page = HistoryPage(self)
        self.nav = QButtonGroup(self)
        self.nav_buttons: list[QPushButton] = []
        for index, (text, page) in enumerate(
            (
                ("Instalar", self.install_page),
                ("Arquivos", self.files_page),
                ("Servidor", self.server_page),
                ("Histórico", self.history_page),
            )
        ):
            self.pages.addWidget(page)
            nav = button(text, kind="navButton")
            nav.setFont(font(13.5, 500))
            nav.setCheckable(True)
            self.nav.addButton(nav, index)
            self.nav_buttons.append(nav)
            side_layout.addWidget(nav)
        self.nav.idClicked.connect(self.go_to)
        side_layout.addStretch()

        # Conexão (vale para todas as telas)
        conn = QWidget()
        conn_layout = QVBoxLayout(conn)
        conn_layout.setContentsMargins(20, 18, 20, 0)
        conn_layout.setSpacing(8)
        conn_head = QHBoxLayout()
        conn_head.setSpacing(14)
        conn_head.addWidget(eyebrow("Seu Switch"))
        conn_head.addStretch()
        self.btn_find = button("Procurar", kind="link")
        self.btn_find.setToolTip("Procura o Switch na rede (o DBI precisa estar em Run FTP server)")
        self.btn_find.clicked.connect(self.find_switch)
        self.btn_test = button("Testar", kind="link")
        self.btn_test.setToolTip("Testa as portas de arquivos e de instalação do DBI")
        self.btn_test.clicked.connect(self.test_connection)
        for b in (self.btn_find, self.btn_test):
            b.setFont(font(12, 600))
            conn_head.addWidget(b)
        conn_layout.addLayout(conn_head)
        self.host_edit = QLineEdit(self.config["host"])
        self.host_edit.setPlaceholderText("192.168.0.50")
        self.host_edit.setFont(font(15, 500, mono=True))
        self.host_edit.editingFinished.connect(self.save_config)
        conn_layout.addWidget(self.host_edit)
        conn_layout.addSpacing(4)
        self.pill = label("Sem teste", "pillOff")
        conn_layout.addWidget(self.pill)
        self.conn_hint = label("", "hint")
        self.conn_hint.setWordWrap(True)
        self.conn_hint.hide()
        conn_layout.addWidget(self.conn_hint)
        side_layout.addWidget(rule())
        side_layout.addWidget(conn)

        outer.addWidget(side)
        outer.addWidget(self.pages, stretch=1)
        self.bridge.connection.connect(self.on_connection)
        self.bridge.update_status.connect(self.on_update_status)
        self.bridge.update_ready.connect(self.on_update_ready)
        self.bridge.host_found.connect(self.on_host_found)
        self.bridge.discovered.connect(self.on_discovered)
        self.pending_update: Optional[Path] = None
        self.update_thread: Optional[threading.Thread] = None
        self.go_to(0)

    def go_to(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, nav in enumerate(self.nav_buttons):
            nav.setChecked(i == index)
        if self.pages.currentWidget() is self.history_page:
            self.history_page.reload()

    # --- Achar o Switch na rede -----------------------------------------
    def find_switch(self) -> None:
        if self.install_page.running:
            return  # não abre outra conexão com o DBI no meio do envio
        set_pill(self.pill, "Procurando...", "pillOff")
        self.conn_hint.hide()
        self.btn_find.setEnabled(False)
        self.btn_test.setEnabled(False)
        ports = (self.install_page.port.value(), self.files_page.port.value())
        discover = self.discover

        def work():
            try:
                found = discover(ports)
            except Exception as exc:  # noqa: BLE001
                self.log(f"Procurar: {exc!r}")
                found = []
            self.bridge.discovered.emit(found)

        threading.Thread(target=work, daemon=True).start()

    def on_discovered(self, found: list) -> None:
        self.btn_find.setEnabled(True)
        self.btn_test.setEnabled(True)
        if not found:
            set_pill(self.pill, "Não achei", "pillBad")
            self.conn_hint.setText(
                "Nenhum Switch com o DBI aberto nessa rede. Abra o DBI, escolha Run FTP server "
                "e confira se o PC e o Switch estão no mesmo Wi-Fi."
            )
            self.conn_hint.show()
            return
        host = found[0][0]
        others = sorted({h for h, _ in found if h != host})
        self.host_edit.setText(host)
        self.save_config()
        self.log(f"Procurar: achei {', '.join(f'{h}:{p}' for h, p in found)}")
        self.test_connection()
        if others:
            self.conn_hint.setText(f"Também respondeu: {', '.join(others)}.")
            self.conn_hint.show()

    def on_host_found(self, host: str) -> None:
        self.host_edit.setText(host)
        self.save_config()
        set_pill(self.pill, "DBI pronto", "pillOk")
        self.conn_hint.setText(f"O IP do Switch mudou. Achei o DBI em {host} e já troquei.")
        self.conn_hint.show()

    def host(self) -> str:
        host = clean_host(self.host_edit.text())
        if host != self.host_edit.text():
            self.host_edit.setText(host)
        return host

    def log(self, text: str) -> None:
        self.history.append(f"{time.strftime('%H:%M:%S')}  {text}")
        del self.history[:-500]
        with self.log_lock:
            try:
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                if self.log_path.exists() and self.log_path.stat().st_size > LOG_MAX_BYTES:
                    self.log_path.replace(self.log_path.with_suffix(".log.1"))
                with self.log_path.open("a", encoding="utf-8") as handle:
                    handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
            except OSError:
                pass  # sem permissão para gravar não pode atrapalhar a janela

    def save_config(self) -> None:
        self.config.update(
            host=self.host(),
            send_port=self.files_page.port.value(),
            send_dest=normalize_remote(self.files_page.path.text()),
            install_port=self.install_page.port.value(),
            skip_installed=self.install_page.skip_installed.isChecked(),
            wait_minutes=self.install_page.wait.value(),
            retries=self.install_page.retries.value(),
            http_port=self.server_page.port.value(),
            http_folder=self.server_page.folder.text(),
        )
        settings.save(self.config, self.config_path)

    def mark_connected(self) -> None:
        if self.pill.objectName() != "pillOk":
            set_pill(self.pill, "Conectado", "pillOk")

    def test_connection(self) -> None:
        if self.install_page.running:
            return  # não abre outra conexão com o DBI no meio do envio
        host = self.host()
        if not host:
            set_pill(self.pill, "Sem IP", "pillBad")
            return
        self.save_config()
        set_pill(self.pill, "Testando...", "pillOff")
        self.btn_test.setEnabled(False)
        ports = (self.files_page.port.value(), self.install_page.port.value())

        def work():
            result = {port: probe(host, port) for port in ports}
            install_port = ports[1]
            if result[install_port][0] == PROBE_OK and only_copies(host, install_port):
                result[install_port] = (PROBE_COPIES, "a raiz é o cartão SD")
            self.bridge.connection.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def on_connection(self, result: dict) -> None:
        self.btn_test.setEnabled(True)
        send_port, install_port = self.files_page.port.value(), self.install_page.port.value()
        send, send_detail = result.get(send_port, (PROBE_NO_ROUTE, ""))
        inst, inst_detail = result.get(install_port, (PROBE_NO_ROUTE, ""))
        for port, (kind, detail) in sorted(result.items()):
            self.log(f"Teste porta {port}: {kind} ({detail})")
        if inst == PROBE_OK:
            set_pill(self.pill, "DBI pronto", "pillOk")
            hint = ""
        elif inst == PROBE_COPIES:
            set_pill(self.pill, "Porta só copia?", "pillBad")
            hint = copy_warning(install_port)
        elif send == PROBE_OK:
            set_pill(self.pill, "FTP ok, DBI off", "pillOff")
            hint = (
                f"A porta {send_port} respondeu, mas a {install_port} não. "
                "Para instalar, abra o DBI e escolha Run FTP server (o ftpd sozinho não instala)."
            )
        elif PROBE_BAD_HOST in (send, inst):
            set_pill(self.pill, "IP inválido", "pillBad")
            hint = "Esse IP não parece certo. Use só os números, ex: 192.168.0.50."
        elif send == PROBE_CLOSED and inst == PROBE_CLOSED:
            set_pill(self.pill, "DBI fechado", "pillBad")
            hint = (
                "O Switch respondeu, mas o FTP está desligado. "
                "Abra o DBI e escolha Run FTP server, e deixe nessa tela."
            )
        elif PROBE_NO_ROUTE in (send, inst) and send != PROBE_CLOSED and inst != PROBE_CLOSED:
            set_pill(self.pill, "Sem resposta", "pillBad")
            hint = (
                "Nada respondeu nesse IP. Confira se o PC e o Switch estão no mesmo Wi-Fi, "
                "se o IP é o que aparece na tela do DBI e se o Switch não entrou em suspensão. "
                "O Procurar acha o Switch na rede sozinho."
            )
        else:
            set_pill(self.pill, "Sem resposta", "pillBad")
            hint = f"A porta respondeu, mas não aceitou a conexão FTP. Detalhe: {inst_detail or send_detail}"
        self.conn_hint.setText(hint)
        self.conn_hint.setVisible(bool(hint))
        names = {
            PROBE_OK: "ok",
            PROBE_COPIES: "mostra o cartão SD",
            PROBE_CLOSED: "fechada",
            PROBE_NO_ROUTE: "sem resposta",
            PROBE_BAD_HOST: "IP inválido",
        }
        self.pill.setToolTip(
            f"Porta {send_port} (arquivos): {names.get(send, 'não é FTP')}\n"
            f"Porta {install_port} (instalação do DBI): {names.get(inst, 'não é FTP')}"
        )

    # ------------------------------------------------------------------
    # Atualização automática
    # ------------------------------------------------------------------
    def start_update_check(
        self,
        api_url: str = updater.API_URL,
        allowed_hosts: frozenset[str] = updater.ALLOWED_HOSTS,
        executable: Optional[Path] = None,
        web_url: Optional[str] = updater.WEB_URL,
    ) -> None:
        """Procura versão nova no GitHub sem travar a janela."""
        target = executable if executable is not None else updater.running_executable()
        self.update_target = target
        updater.cleanup_old(target)

        def work():
            try:
                release = updater.check(api_url=api_url, allowed_hosts=allowed_hosts, web_url=web_url)
                if release is None:
                    updater.log(f"Versão {__version__} já é a mais nova.")
                    self.bridge.update_status.emit("Você está na versão mais nova", "ok")
                    return
                if target is None:
                    updater.log(f"Versão {release.version_text} disponível (rodando pelo código).")
                    self.bridge.update_status.emit(
                        f"Versão {release.version_text} disponível no GitHub (git pull e pip install .)", "info"
                    )
                    return
                self.bridge.update_status.emit(f"Baixando a versão {release.version_text}...", "info")
                new_file = updater.download(release, target.parent, allowed_hosts=allowed_hosts)
                updater.log(f"Versão {release.version_text} baixada e conferida (SHA-256).")
                self.bridge.update_ready.emit(str(new_file), release.version_text)
            except updater.UpdateError as exc:
                updater.log(f"Atualização: {exc}")
                self.bridge.update_status.emit(UPDATE_FAILED, "bad")
            except Exception as exc:  # nunca deixa a atualização derrubar o app
                updater.log(f"Atualização, erro inesperado: {exc!r}")
                self.bridge.update_status.emit(UPDATE_FAILED, "bad")

        self.update_thread = threading.Thread(target=work, daemon=True)
        self.update_thread.start()

    def on_update_status(self, text: str, kind: str) -> None:
        self.update_line.setText(text)
        set_prop(self.update_line, "kind", kind)
        self.update_line.show()

    def on_update_ready(self, path: str, version: str) -> None:
        self.pending_update = Path(path)
        if self.install_page.running or self.files_page_busy():
            # Não interrompe a fila: troca quando fechar.
            self.on_update_status(f"Versão {version} pronta, entra quando você fechar o Cartucho", "info")
            return
        self.on_update_status(f"Atualizando para a versão {version}...", "info")
        if self.install_update(relaunch=True):
            QApplication.instance().quit()

    def files_page_busy(self) -> bool:
        return bool(getattr(self.files_page, "busy", False))

    def install_update(self, relaunch: bool) -> bool:
        """Troca o .exe pela versão baixada. Devolve True se trocou."""
        new_file, target = self.pending_update, getattr(self, "update_target", None)
        if new_file is None or target is None:
            return False
        self.pending_update = None
        try:
            updater.apply(new_file, target)
            updater.log(f"Executável trocado em {target}.")
            if relaunch:
                self.save_config()
                self.server_page.stop()
                updater.relaunch(target)
            return True
        except (updater.UpdateError, OSError) as exc:
            updater.log(f"Atualização: {exc}")
            self.on_update_status("Não consegui aplicar a atualização, tento de novo na próxima vez", "bad")
            return False

    def closeEvent(self, event):  # noqa: N802
        if self.install_page.running:
            answer = QMessageBox.question(self, "Cartucho", "A fila ainda está rodando. Fechar mesmo assim?")
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.install_page.stop_flag.set()
        self.save_config()
        self.server_page.stop()
        if self.pending_update is not None:
            self.install_update(relaunch=False)
        event.accept()


def create_app(argv: Optional[list[str]] = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Cartucho")
    app.setWindowIcon(brand_icon())
    app.setStyle("Fusion")
    load_fonts()
    app.setPalette(dark_palette())
    app.setFont(pick_font())
    app.setStyleSheet(STYLE)
    return app


def main() -> int:
    if sys.platform == "win32":
        # Faz o Windows usar o ícone do Cartucho na barra de tarefas, e não o do Python.
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Cartucho.App")
        except (AttributeError, OSError):
            pass
    app = create_app()
    window = MainWindow()
    window.show()
    window.start_update_check()
    return app.exec()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
