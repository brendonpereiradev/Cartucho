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

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QGridLayout,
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
    QSpinBox,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import __version__, settings, updater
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
from .icons import brand_icon, brand_pixmap, icon, pixmap
from .install import (
    BASE,
    DEFAULT_STATE_FILE,
    DLC,
    FAILED,
    PENDING,
    RETRYING,
    SENDING,
    SENT,
    SKIPPED,
    STOPPED,
    UPDATE,
    InstallState,
    find_installables,
    group_queue,
    install_queue,
    wait_for_switch,
)
from .serve import dbi_config_line, local_ip, make_server

# ----------------------------------------------------------------------
# Visual
# ----------------------------------------------------------------------
BG = "#0f1115"
SURFACE = "#171a20"
SURFACE_2 = "#1e222a"
BORDER = "#272c35"
TEXT = "#e8eaed"
MUTED = "#8b929e"
RED = "#ff3b47"  # vermelho do Joy-Con, um pouco mais suave
BLUE = "#19c3e6"  # azul do Joy-Con
GREEN = "#36d07f"
AMBER = "#f5b14c"
PURPLE = "#a78bfa"

KIND_COLORS = {BASE: BLUE, UPDATE: AMBER, DLC: PURPLE}
STATUS_COLORS = {
    PENDING: MUTED,
    SENDING: BLUE,
    RETRYING: AMBER,
    SENT: GREEN,
    SKIPPED: MUTED,
    FAILED: RED,
    STOPPED: AMBER,
}

STYLE = f"""
* {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, #root {{ background: {BG}; }}
#sidebar {{ background: {SURFACE}; border-right: 1px solid {BORDER}; }}
#brand {{ font-size: 20px; font-weight: 700; }}
#brandSub {{ color: {MUTED}; font-size: 11px; }}
#updateLine {{ color: {MUTED}; font-size: 11px; padding: 2px 2px; }}
#updateLine[kind="ok"] {{ color: {GREEN}; }}
#updateLine[kind="info"] {{ color: {BLUE}; }}
#updateLine[kind="bad"] {{ color: {AMBER}; }}
#navButton {{
    text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
    background: transparent; color: {MUTED}; font-weight: 600;
}}
#navButton:hover {{ background: {SURFACE_2}; color: {TEXT}; }}
#navButton:checked {{ background: {SURFACE_2}; color: {TEXT}; }}
#pageTitle {{ font-size: 24px; font-weight: 700; }}
#pageSub {{ color: {MUTED}; }}
#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
#cardTitle {{ font-weight: 700; font-size: 14px; }}
#hint {{ color: {MUTED}; font-size: 12px; }}
#chip {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 12px;
    padding: 4px 12px; color: {MUTED}; font-size: 12px;
}}
#pillOk {{ background: rgba(54,208,127,0.14); color: {GREEN}; border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 12px; }}
#pillOff {{ background: rgba(139,146,158,0.14); color: {MUTED}; border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 12px; }}
#pillBad {{ background: rgba(255,59,71,0.14); color: {RED}; border-radius: 11px; padding: 3px 10px; font-weight: 600; font-size: 12px; }}
QLineEdit, QSpinBox {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 9px;
    padding: 7px 10px; selection-background-color: {BLUE};
}}
QLineEdit:focus, QSpinBox:focus {{ border: 1px solid {BLUE}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QPushButton {{
    background: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 9px;
    padding: 8px 14px; font-weight: 600;
}}
QPushButton:hover {{ border-color: #3a414d; background: #232832; }}
QPushButton:pressed {{ background: #1a1e25; }}
QPushButton:disabled {{ color: #5b616b; background: {SURFACE}; }}
QPushButton#primary {{ background: {RED}; border: none; color: white; padding: 10px 22px; }}
QPushButton#primary:hover {{ background: #ff525c; }}
QPushButton#primary:disabled {{ background: #4a2529; color: #b98f93; }}
QPushButton#accent {{ background: {BLUE}; border: none; color: #04222a; padding: 10px 22px; }}
QPushButton#accent:hover {{ background: #3fd0ee; }}
QPushButton#accent:disabled {{ background: #1d4a55; color: #7fa9b3; }}
QCheckBox {{ spacing: 8px; color: {MUTED}; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid #3a414d; background: {SURFACE_2}; }}
QCheckBox::indicator:checked {{ background: {BLUE}; border-color: {BLUE}; }}
QTreeWidget, QListWidget {{ background: transparent; border: none; outline: none; }}
QTreeWidget::item, QListWidget::item {{ padding: 6px 4px; }}
QTreeWidget::item:selected, QListWidget::item:selected {{ background: #243042; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{
    background: transparent; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER};
    padding: 8px 6px; font-size: 11px; font-weight: 700;
}}
QProgressBar {{ background: {SURFACE_2}; border: none; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ border-radius: 4px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {BLUE}, stop:1 #6ee7ff); }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px; }}
QScrollBar::handle:vertical {{ background: #2c323c; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
#dropZone {{ border: 2px dashed #2a303a; border-radius: 14px; background: {SURFACE}; }}
#dropZone[active="true"] {{ border-color: {BLUE}; background: #13232a; }}
#banner {{ border-radius: 12px; padding: 12px 16px; font-weight: 600; }}
#banner[kind="ok"] {{ background: rgba(54,208,127,0.12); color: {GREEN}; border: 1px solid rgba(54,208,127,0.35); }}
#banner[kind="bad"] {{ background: rgba(255,59,71,0.12); color: {RED}; border: 1px solid rgba(255,59,71,0.35); }}
#banner[kind="info"] {{ background: rgba(25,195,230,0.10); color: {BLUE}; border: 1px solid rgba(25,195,230,0.30); }}
QToolTip {{ background: {SURFACE_2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
"""


def dark_palette() -> QPalette:
    """Paleta escura para as partes que o estilo não cobre (diálogos, menus)."""
    palette = QPalette()
    for role, color in (
        (QPalette.Window, SURFACE),
        (QPalette.WindowText, TEXT),
        (QPalette.Base, SURFACE_2),
        (QPalette.AlternateBase, SURFACE),
        (QPalette.Text, TEXT),
        (QPalette.Button, SURFACE_2),
        (QPalette.ButtonText, TEXT),
        (QPalette.Highlight, BLUE),
        (QPalette.HighlightedText, "#04222a"),
        (QPalette.ToolTipBase, SURFACE_2),
        (QPalette.ToolTipText, TEXT),
        (QPalette.PlaceholderText, MUTED),
    ):
        palette.setColor(role, QColor(color))
    return palette


def pick_font() -> QFont:
    families = set(QFontDatabase.families())
    for name in ("Segoe UI Variable Text", "Segoe UI", "Inter", "SF Pro Text", "Roboto", "Noto Sans", "DejaVu Sans"):
        if name in families:
            return QFont(name)
    return QFont()


def card(*, margins: int = 16, spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(margins, margins, margins, margins)
    layout.setSpacing(spacing)
    return frame, layout


def button(text: str, icon_name: Optional[str] = None, *, kind: str = "", color: str = TEXT) -> QPushButton:
    btn = QPushButton(text)
    if kind:
        btn.setObjectName(kind)
    if icon_name:
        btn.setIcon(icon(icon_name, color))
        btn.setIconSize(QSize(16, 16))
    btn.setCursor(Qt.PointingHandCursor)
    return btn


def label(text: str = "", name: str = "") -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
    return widget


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


# ----------------------------------------------------------------------
# Ponte entre as threads de trabalho e a janela
# ----------------------------------------------------------------------
class Bridge(QObject):
    install_status = Signal(int, str)  # posição (1..n), situação
    install_progress = Signal(int, int, int)  # posição, enviados, total
    install_log = Signal(str)
    install_done = Signal(object)  # InstallReport ou mensagem de erro
    send_progress = Signal(str, int, int)
    send_done = Signal(str, bool)
    listing = Signal(str, object)
    connection = Signal(object)
    update_status = Signal(str, str)  # texto, tipo (ok, info, bad)
    update_ready = Signal(str, str)  # arquivo baixado, versão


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
        self.rows: dict[int, QTreeWidgetItem] = {}  # posição na fila -> linha
        self.sizes: dict[int, int] = {}
        self.done_bytes = 0
        self.total_bytes = 0
        self.running = False
        self.stop_flag = threading.Event()
        self.state_path = DEFAULT_STATE_FILE

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("Instalar jogos", "pageTitle"))
        titles.addWidget(
            label("Arraste os arquivos. O Cartucho organiza por jogo e o DBI instala um por um.", "pageSub")
        )
        head.addLayout(titles)
        head.addStretch()
        self.summary = label("Fila vazia", "chip")
        head.addWidget(self.summary, alignment=Qt.AlignBottom)
        root.addLayout(head)

        # Fila (área de soltar arquivos)
        self.drop = DropFrame()
        self.drop.dropped.connect(self.add_paths)
        drop_layout = QVBoxLayout(self.drop)
        drop_layout.setContentsMargins(8, 8, 8, 8)

        self.empty = QWidget()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(6)
        art = QLabel()
        art.setPixmap(pixmap("download", BLUE, 46, 1.6))
        art.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(art)
        empty_layout.addSpacing(6)
        empty_layout.addWidget(label("Solte aqui seus NSP, NSZ, XCI ou XCZ", "cardTitle"), alignment=Qt.AlignCenter)
        empty_layout.addWidget(
            label("Pode ser a pasta inteira: base, atualização e DLC entram na ordem certa.", "hint"),
            alignment=Qt.AlignCenter,
        )
        pick_row = QHBoxLayout()
        pick_row.setAlignment(Qt.AlignCenter)
        empty_files = button("Escolher arquivos", "plus")
        empty_files.clicked.connect(self.pick_files)
        empty_folder = button("Escolher pasta", "folder")
        empty_folder.clicked.connect(self.pick_folder)
        pick_row.addWidget(empty_files)
        pick_row.addWidget(empty_folder)
        empty_layout.addSpacing(10)
        empty_layout.addLayout(pick_row)

        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["JOGO / ARQUIVO", "TIPO", "TAMANHO", "SITUAÇÃO"])
        self.tree.setIndentation(18)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setUniformRowHeights(True)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setStretchLastSection(False)
        for col, width in ((1, 110), (2, 100), (3, 150)):
            header.setSectionResizeMode(col, QHeaderView.Fixed)
            header.resizeSection(col, width)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.tree)
        drop_layout.addWidget(self.stack)
        root.addWidget(self.drop, stretch=1)

        # Ações da fila
        actions = QHBoxLayout()
        self.btn_add = button("Arquivos", "plus")
        self.btn_add.clicked.connect(self.pick_files)
        self.btn_folder = button("Pasta", "folder")
        self.btn_folder.clicked.connect(self.pick_folder)
        self.btn_remove = button("Remover", "trash")
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear = button("Limpar", "x")
        self.btn_clear.clicked.connect(self.clear)
        for b in (self.btn_add, self.btn_folder, self.btn_remove, self.btn_clear):
            actions.addWidget(b)
        actions.addStretch()
        self.skip_installed = QCheckBox("Pular o que já foi instalado")
        self.skip_installed.setChecked(window.config["skip_installed"])
        self.skip_installed.toggled.connect(self.refresh_tree)
        actions.addWidget(self.skip_installed)
        root.addLayout(actions)

        self.banner = label("", "banner")
        self.banner.setWordWrap(True)
        self.banner.hide()
        root.addWidget(self.banner)

        # Opções + progresso
        bottom, bottom_layout = card(margins=18, spacing=12)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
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
        for col, (text, widget, tip) in enumerate(
            (
                ("Porta do DBI", self.port, "O DBI instala o que chega na porta 6000."),
                ("Esperar o DBI ligar", self.wait, "Dá para começar aqui antes de abrir o DBI no Switch."),
                ("Tentativas por arquivo", self.retries, "Se a conexão cair, tenta de novo."),
            )
        ):
            widget.setToolTip(tip)
            widget.setFixedWidth(140)
            grid.addWidget(label(text, "hint"), 0, col)
            grid.addWidget(widget, 1, col)
        grid.setColumnStretch(3, 1)

        self.btn_retry = button("Tentar de novo as falhas", "refresh")
        self.btn_retry.clicked.connect(self.retry_failed)
        self.btn_retry.hide()
        self.btn_stop = button("Parar", "stop")
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)
        self.btn_install = button("Instalar tudo", "play", kind="primary", color="#ffffff")
        self.btn_install.clicked.connect(lambda: self.start())
        self.btn_install.setEnabled(False)
        grid.addWidget(self.btn_retry, 1, 4)
        grid.addWidget(self.btn_stop, 1, 5)
        grid.addWidget(self.btn_install, 1, 6)
        bottom_layout.addLayout(grid)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        self.progress_label = label("Adicione jogos para montar a fila.", "hint")
        bottom_layout.addWidget(self.progress)
        bottom_layout.addWidget(self.progress_label)
        root.addWidget(bottom)

        self.bridge.install_status.connect(self.on_status)
        self.bridge.install_progress.connect(self.on_progress)
        self.bridge.install_log.connect(self.on_log)
        self.bridge.install_done.connect(self.on_done)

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
        if self.running:
            return
        try:
            new = find_installables(paths)
        except CartuchoError as exc:
            self.show_banner(str(exc), "bad")
            return
        if not new:
            self.show_banner("Não achei NSP, NSZ, XCI ou XCZ aí.", "bad")
            return
        # find_installables tira repetidos e ordena base, atualização, DLC.
        self.files = find_installables(list(self.files) + new)
        self.hide_banner()
        self.refresh_tree()

    def remove_selected(self) -> None:
        if self.running:
            return
        remove: set[Path] = set()
        for item in self.tree.selectedItems():
            path = item.data(0, Qt.UserRole)
            if path:
                remove.add(Path(path))
            else:  # linha do jogo: remove todos os arquivos dele
                for i in range(item.childCount()):
                    remove.add(Path(item.child(i).data(0, Qt.UserRole)))
        self.files = [f for f in self.files if f not in remove]
        self.refresh_tree()

    def clear(self) -> None:
        if self.running:
            return
        self.files = []
        self.hide_banner()
        self.refresh_tree()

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
        for group in group_queue(self.files):
            game = QTreeWidgetItem([group.title, "", "", ""])
            game.setIcon(0, icon("cartridge", RED, 16))
            font = game.font(0)
            font.setBold(True)
            game.setFont(0, font)
            group_size = 0
            for item in group.items:
                position += 1
                size = item.path.stat().st_size
                group_size += size
                done = state.is_done(item.path)
                status = SKIPPED if done else PENDING
                if not done:
                    pending += 1
                    total += size
                row = QTreeWidgetItem([item.path.name, item.kind, human_size(size), status])
                row.setData(0, Qt.UserRole, str(item.path))
                row.setToolTip(0, f"{item.path}\nTitle ID: {item.title_id_hex}")
                row.setIcon(0, icon("file", MUTED, 14))
                row.setForeground(1, brush(KIND_COLORS[item.kind]))
                row.setForeground(3, brush(STATUS_COLORS[status]))
                game.addChild(row)
                self.rows[position] = row
                self.sizes[position] = size
            count = len(group.items)
            game.setText(1, f"{count} arquivo" + ("s" if count > 1 else ""))
            game.setForeground(1, brush(MUTED))
            game.setText(2, human_size(group_size))
            game.setForeground(2, brush(MUTED))
            self.tree.addTopLevelItem(game)
            game.setExpanded(True)

        self.stack.setCurrentWidget(self.tree if self.files else self.empty)
        games = self.tree.topLevelItemCount()
        if self.files:
            self.summary.setText(
                f"{games} jogo{'s' if games != 1 else ''}  ·  {pending} para instalar  ·  {human_size(total)}"
            )
            self.progress_label.setText("Pronto para começar." if pending else "Nada novo para instalar.")
        else:
            self.summary.setText("Fila vazia")
            self.progress_label.setText("Adicione jogos para montar a fila.")
        self.btn_install.setEnabled(pending > 0 and not self.running)
        self.btn_retry.hide()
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
        self.done_bytes = 0
        self.total_bytes = sum(f.stat().st_size for f in files if not state.is_done(f))
        self.progress.setValue(0)
        port, wait, retries = self.port.value(), self.wait.value(), self.retries.value()
        positions = {Path(row.data(0, Qt.UserRole)): pos for pos, row in self.rows.items()}
        self.hide_banner()

        def work():
            try:
                if wait > 0:
                    self.bridge.install_log.emit(f"Esperando o DBI em {host}:{port}...")
                    if not wait_for_switch(host, port, max_wait=wait * 60, should_stop=self.stop_flag.is_set):
                        self.bridge.install_done.emit("Parado antes de começar.")
                        return

                def progress_factory(_index, _total, file):
                    pos = positions[file]
                    last = [0.0]

                    def callback(sent, total):
                        now = time.monotonic()
                        if sent >= total or now - last[0] > 0.08:
                            last[0] = now
                            self.bridge.install_progress.emit(pos, sent, total)

                    return callback

                report = install_queue(
                    files,
                    host=host,
                    port=port,
                    state=state,
                    retries=retries,
                    progress_factory=progress_factory,
                    on_status=lambda _i, file, text: self.bridge.install_status.emit(positions[file], text),
                    should_stop=self.stop_flag.is_set,
                    log=self.bridge.install_log.emit,
                )
                self.bridge.install_done.emit(report)
            except CartuchoError as exc:
                self.bridge.install_done.emit(str(exc))
            except Exception as exc:  # noqa: BLE001 - mostrar qualquer falha na janela
                self.bridge.install_done.emit(f"Erro inesperado: {exc}")

        threading.Thread(target=work, daemon=True, name="cartucho-install").start()

    def stop(self) -> None:
        self.stop_flag.set()
        self.btn_stop.setEnabled(False)
        self.progress_label.setText("Parando depois do arquivo atual...")

    def failed_files(self) -> list[Path]:
        return [
            Path(row.data(0, Qt.UserRole))
            for row in self.rows.values()
            if row.text(3) in (FAILED, STOPPED)
        ]

    def retry_failed(self) -> None:
        failed = self.failed_files()
        if not failed:
            return
        for row in self.rows.values():
            if row.text(3) in (FAILED, STOPPED):
                self._set_status(row, PENDING)
        self.start(failed)

    def set_running_ui(self, running: bool) -> None:
        for widget in (self.btn_add, self.btn_folder, self.btn_remove, self.btn_clear, self.skip_installed,
                       self.port, self.wait, self.retries, self.btn_install, self.btn_retry):
            widget.setEnabled(not running)
        self.btn_stop.setEnabled(running)
        self.drop.setAcceptDrops(not running)
        self.btn_install.setText("Instalando..." if running else "Instalar tudo")

    def _set_status(self, row: QTreeWidgetItem, text: str) -> None:
        row.setText(3, text)
        row.setForeground(3, brush(STATUS_COLORS.get(text, MUTED)))

    def on_status(self, pos: int, text: str) -> None:
        row = self.rows.get(pos)
        if row is None:
            return
        self._set_status(row, text)
        if text == SENDING:
            self.tree.scrollToItem(row)
        if text in (SENT, FAILED):
            self.done_bytes += self.sizes.get(pos, 0)
            self._update_total(0)

    def on_progress(self, pos: int, sent: int, total: int) -> None:
        row = self.rows.get(pos)
        if row is None:
            return
        if total and sent < total:
            row.setText(3, f"{SENDING} {sent * 100 // total}%")
            self._update_total(sent)
        self.progress_label.setText(f"{row.text(0)}  ·  {human_size(sent)} de {human_size(total)}")

    def _update_total(self, current: int) -> None:
        if self.total_bytes:
            self.progress.setValue(min(int((self.done_bytes + current) * 1000 / self.total_bytes), 1000))

    def on_log(self, text: str) -> None:
        self.main.log(text)
        if text.startswith("Esperando"):
            self.progress_label.setText(text + " Abra o DBI e escolha Run FTP server.")

    def on_done(self, result) -> None:
        self.running = False
        self.set_running_ui(False)
        self.btn_retry.setVisible(bool(self.failed_files()))
        self.btn_install.setEnabled(False)
        if isinstance(result, str):
            self.show_banner(result, "bad")
            self.progress_label.setText(result)
        elif result.stopped:
            self.show_banner(f"Fila parada. {len(result.installed)} arquivo(s) enviado(s) para instalar.", "info")
            self.progress_label.setText("Parado.")
        elif result.failed:
            self.show_banner(
                f"{len(result.installed)} enviado(s), {len(result.failed)} com erro. "
                "Confira se o DBI continua no modo FTP e use \"Tentar de novo as falhas\".",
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
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("Arquivos no SD", "pageTitle"))
        titles.addWidget(
            label("Homebrew, mods e saves direto no cartão SD (ftpd, sys-ftpd ou DBI na porta 5000).", "pageSub")
        )
        root.addLayout(titles)

        panes = QHBoxLayout()
        panes.setSpacing(16)

        # PC
        pc, pc_layout = card()
        pc_head = QHBoxLayout()
        pc_head.addWidget(label("No PC", "cardTitle"))
        pc_head.addStretch()
        for name, tip, slot in (("plus", "Adicionar arquivos", self.pick_files),
                                ("folder", "Adicionar pasta", self.pick_folder),
                                ("x", "Limpar", self.clear)):
            b = button("", name)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            pc_head.addWidget(b)
        pc_layout.addLayout(pc_head)
        self.drop = DropFrame()
        self.drop.dropped.connect(self.add_paths)
        drop_layout = QVBoxLayout(self.drop)
        drop_layout.setContentsMargins(6, 6, 6, 6)
        self.local_list = QListWidget()
        self.local_list.setSelectionMode(QAbstractItemView.NoSelection)
        drop_layout.addWidget(self.local_list)
        self.local_hint = label("Arraste arquivos ou pastas para cá", "hint")
        self.local_hint.setAlignment(Qt.AlignCenter)
        drop_layout.addWidget(self.local_hint)
        pc_layout.addWidget(self.drop, stretch=1)
        panes.addWidget(pc, stretch=1)

        # Switch
        sw, sw_layout = card()
        sw_head = QHBoxLayout()
        sw_head.addWidget(label("No Switch", "cardTitle"))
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
        self.path = QLineEdit(window.config["send_dest"])
        self.path.returnPressed.connect(self.refresh)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(window.config["send_port"])
        self.port.setFixedWidth(90)
        self.port.setToolTip("Porta do servidor FTP")
        path_row.addWidget(self.path, stretch=1)
        path_row.addWidget(self.port)
        sw_layout.addLayout(path_row)
        self.remote_list = QListWidget()
        self.remote_list.itemDoubleClicked.connect(self.open_item)
        sw_layout.addWidget(self.remote_list, stretch=1)
        panes.addWidget(sw, stretch=1)
        root.addLayout(panes, stretch=1)

        bottom, bottom_layout = card(margins=18)
        row = QHBoxLayout()
        col = QVBoxLayout()
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1000)
        self.status = label("Escolha os arquivos e a pasta de destino.", "hint")
        col.addWidget(self.progress)
        col.addWidget(self.status)
        row.addLayout(col, stretch=1)
        self.btn_send = button("Enviar para o Switch", "upload", kind="accent", color="#04222a")
        self.btn_send.clicked.connect(self.send)
        row.addWidget(self.btn_send)
        bottom_layout.addLayout(row)
        root.addWidget(bottom)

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
            item = QListWidgetItem(icon("folder" if is_dir else "file", BLUE if is_dir else MUTED, 16), p.name)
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
                icon("folder" if entry.is_dir else "file", BLUE if entry.is_dir else MUTED, 16), text
            )
            item.setData(Qt.UserRole, entry)
            self.remote_list.addItem(item)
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
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(label("Home server", "pageTitle"))
        titles.addWidget(
            label("Outra forma de instalar: o DBI navega numa pasta do PC e você escolhe na tela do Switch.", "pageSub")
        )
        root.addLayout(titles)

        box, layout = card(margins=20, spacing=14)
        layout.addWidget(label("Pasta servida", "cardTitle"))
        row = QHBoxLayout()
        self.folder = QLineEdit(window.config["http_folder"])
        self.folder.setPlaceholderText("Pasta com os jogos")
        pick = button("Escolher", "folder")
        pick.clicked.connect(self.pick)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(window.config["http_port"])
        self.port.setFixedWidth(100)
        self.port.setToolTip("Porta HTTP")
        row.addWidget(self.folder, stretch=1)
        row.addWidget(pick)
        row.addWidget(self.port)
        layout.addLayout(row)
        status_row = QHBoxLayout()
        self.pill = label("Desligado", "pillOff")
        status_row.addWidget(self.pill)
        status_row.addStretch()
        self.toggle = button("Ligar servidor", "server", kind="accent", color="#04222a")
        self.toggle.clicked.connect(self.toggle_server)
        status_row.addWidget(self.toggle)
        layout.addLayout(status_row)
        root.addWidget(box)

        cfg, cfg_layout = card(margins=20, spacing=10)
        cfg_layout.addWidget(label("Linha para o dbi.config", "cardTitle"))
        hint = label(
            "Coloque na seção [Network sources] do dbi.config, no Switch. Depois abra o DBI e escolha Home server.",
            "hint",
        )
        hint.setWordWrap(True)
        cfg_layout.addWidget(hint)
        line_row = QHBoxLayout()
        self.line = QLineEdit()
        self.line.setReadOnly(True)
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
        self.toggle.setText("Desligar servidor")
        self.toggle.setIcon(icon("stop", "#04222a"))

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        set_pill(self.pill, "Desligado", "pillOff")
        self.toggle.setText("Ligar servidor")
        self.toggle.setIcon(icon("server", "#04222a"))


# ----------------------------------------------------------------------
# Janela principal
# ----------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self, config_path: Optional[Path] = None):
        super().__init__()
        self.config_path = config_path
        self.config = settings.load(config_path)
        self.bridge = Bridge()
        self.history: list[str] = []
        self.setWindowTitle("Cartucho")
        self.setWindowIcon(brand_icon())
        self.resize(1120, 740)
        self.setMinimumSize(960, 640)

        central = QWidget()
        central.setObjectName("root")
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Barra lateral
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(236)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(16, 22, 16, 18)
        side_layout.setSpacing(6)
        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(brand_pixmap(36))
        brand.addWidget(logo)
        brand_text = QVBoxLayout()
        brand_text.setSpacing(0)
        brand_text.addWidget(label("Cartucho", "brand"))
        brand_text.addWidget(label(f"v{__version__}  ·  FTP para Switch", "brandSub"))
        brand.addLayout(brand_text)
        brand.addStretch()
        side_layout.addLayout(brand)
        self.update_line = label("", "updateLine")
        self.update_line.setWordWrap(True)
        self.update_line.hide()
        side_layout.addWidget(self.update_line)
        side_layout.addSpacing(18)

        self.pages = QStackedWidget()
        self.install_page = InstallPage(self)
        self.files_page = FilesPage(self)
        self.server_page = ServerPage(self)
        self.nav = QButtonGroup(self)
        self.nav_buttons: list[QPushButton] = []
        for index, (text, icon_name, page) in enumerate(
            (
                ("Instalar jogos", "download", self.install_page),
                ("Arquivos no SD", "folder", self.files_page),
                ("Home server", "server", self.server_page),
            )
        ):
            self.pages.addWidget(page)
            nav = button(f"  {text}", icon_name, kind="navButton", color=MUTED)
            nav.setCheckable(True)
            nav.setProperty("icon_name", icon_name)
            self.nav.addButton(nav, index)
            self.nav_buttons.append(nav)
            side_layout.addWidget(nav)
        self.nav.idClicked.connect(self.go_to)
        side_layout.addStretch()

        # Conexão (vale para todas as telas)
        conn, conn_layout = card(margins=14, spacing=8)
        conn_layout.addWidget(label("Seu Switch", "cardTitle"))
        self.host_edit = QLineEdit(self.config["host"])
        self.host_edit.setPlaceholderText("IP, ex: 192.168.0.50")
        self.host_edit.editingFinished.connect(self.save_config)
        conn_layout.addWidget(self.host_edit)
        test_row = QHBoxLayout()
        self.pill = label("Não testado", "pillOff")
        test_row.addWidget(self.pill)
        test_row.addStretch()
        self.btn_test = button("Testar", "wifi")
        self.btn_test.setToolTip("Testa as portas de arquivos e de instalação do DBI")
        self.btn_test.clicked.connect(self.test_connection)
        test_row.addWidget(self.btn_test)
        conn_layout.addLayout(test_row)
        self.conn_hint = label("", "hint")
        self.conn_hint.setWordWrap(True)
        self.conn_hint.hide()
        conn_layout.addWidget(self.conn_hint)
        side_layout.addWidget(conn)

        outer.addWidget(side)
        outer.addWidget(self.pages, stretch=1)
        self.bridge.connection.connect(self.on_connection)
        self.bridge.update_status.connect(self.on_update_status)
        self.bridge.update_ready.connect(self.on_update_ready)
        self.pending_update: Optional[Path] = None
        self.update_thread: Optional[threading.Thread] = None
        self.go_to(0)

    def go_to(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for i, nav in enumerate(self.nav_buttons):
            nav.setChecked(i == index)
            nav.setIcon(icon(nav.property("icon_name"), RED if i == index else MUTED))

    def host(self) -> str:
        host = clean_host(self.host_edit.text())
        if host != self.host_edit.text():
            self.host_edit.setText(host)
        return host

    def log(self, text: str) -> None:
        self.history.append(f"{time.strftime('%H:%M:%S')}  {text}")
        del self.history[:-500]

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
                "se o IP é o que aparece na tela do DBI e se o Switch não entrou em suspensão."
            )
        else:
            set_pill(self.pill, "Sem resposta", "pillBad")
            hint = f"A porta respondeu, mas não aceitou a conexão FTP. Detalhe: {inst_detail or send_detail}"
        self.conn_hint.setText(hint)
        self.conn_hint.setVisible(bool(hint))
        names = {
            PROBE_OK: "ok",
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
    ) -> None:
        """Procura versão nova no GitHub sem travar a janela."""
        target = executable if executable is not None else updater.running_executable()
        self.update_target = target
        updater.cleanup_old(target)

        def work():
            try:
                release = updater.check(api_url=api_url, allowed_hosts=allowed_hosts)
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
                self.bridge.update_status.emit("Não deu para procurar atualização agora", "bad")
            except Exception as exc:  # nunca deixa a atualização derrubar o app
                updater.log(f"Atualização, erro inesperado: {exc!r}")
                self.bridge.update_status.emit("Não deu para procurar atualização agora", "bad")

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
