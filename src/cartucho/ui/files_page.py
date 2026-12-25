"""Tela Arquivos: homebrew, mods e saves no cartão SD, pelo cabo ou pelo FTP comum."""

from __future__ import annotations

import ftplib
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Union

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import mtp
from ..cable_card import CableCard
from ..client import CartuchoError, RemoteEntry, StoppedError, SwitchFTP, normalize_remote, plan_uploads
from ..files import file_size
from ..icons import icon
from ..power import keep_awake
from ..rate import RateMeter
from ..settings import CABLE
from ..text import human_duration, human_size, plural
from .page import Page
from .pick import pick_items
from .shell import MenuButton
from .theme import FAINT, TEXT_SOFT, font
from .widgets import DropFrame, action, ask, background, button, label, number

if TYPE_CHECKING:
    from .window import MainWindow

PROGRESS_INTERVAL = 0.08

IDLE = "Escolha os arquivos e a pasta de destino."

Plan = list[tuple[Path, str]]
Card = Union[SwitchFTP, CableCard]

CHOOSE = "Escolha a pasta de destino no cartão SD."
CABLE_ONLY = (
    "Com o DBI, o cartão SD só aparece pelo cabo USB.\n\n"
    "Ligue o cabo, abra Run MTP responder no DBI e escolha Cabo USB na conexão."
)
ONLY_INSTALLS = "Pela rede, este DBI só instala. Para ver o cartão SD, use o cabo USB."


def already_there(sw: Card, plan: Plan) -> list[str]:
    """Arquivos do envio que já existem no Switch e seriam trocados."""
    existing: set[str] = set()
    missing: tuple[str, ...] = ()
    for folder in sorted({folder for _, folder in plan}):  # a pasta-mãe vem antes das de dentro
        if folder.startswith(missing):
            continue
        if folder != "/" and not sw.exists_dir(folder):
            missing += (f"{folder}/",)  # nada dentro dela existe: não precisa perguntar
            continue
        existing.update(f"{folder.rstrip('/')}/{e.name}".lower() for e in sw.listdir(folder) if not e.is_dir)
    names = (f"{folder.rstrip('/')}/{file.name}" for file, folder in plan)
    return [name for name in names if name.lower() in existing]  # no cartão, Save.bin e save.bin são o mesmo


class SendSignals(QObject):
    progress = Signal(str, object, object)  # texto, enviados e total de todo o envio


class FilesPage(Page):
    def __init__(self, window: "MainWindow"):
        super().__init__("Arquivos", "Homebrew e mods no cartão SD, só pelo cabo USB.")
        self.main = window
        self.local: list[Path] = []
        self.busy = False
        self.sending = False
        self.stop_flag = threading.Event()
        self.rate = RateMeter()
        self.signals = SendSignals()
        self.signals.progress.connect(self.on_progress)

        self.status = self.note
        self.act_add = action(self, "Escolher arquivos", self.pick_files, keys="Ctrl+O")
        self.act_folder = action(self, "Escolher pasta", self.pick_folder, keys="Ctrl+Shift+O")
        self.act_remove = action(self, "Tirar da lista", self.remove_selected)
        self.act_clear = action(self, "Limpar a lista", self.clear)
        self.act_stop = action(self, "Parar", self.stop, stops=True)
        self.act_send = action(self, "Enviar", self.send)
        self.minus = MenuButton("minus", "Tirar da lista", [self.act_remove, self.act_clear])
        self.plus = MenuButton("plus", "Pôr na lista", [self.act_add, self.act_folder])
        self.main_button.offer([self.act_stop, self.act_send])

        panes = QHBoxLayout()
        panes.setSpacing(24)
        panes.addLayout(self._build_local(), 1)
        panes.addLayout(self._build_remote(), 1)
        self.body.addLayout(panes, 1)
        self.path.textChanged.connect(self._show_plan)
        self.status.setText(IDLE)
        self.update_local()

    def _build_local(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(2)
        title = label("No PC", "section")
        title.setMinimumHeight(32)
        head.addWidget(title, 1)
        head.addWidget(self.minus)
        head.addWidget(self.plus)
        layout.addLayout(head)
        self.drop = DropFrame()
        self.drop.dropped.connect(self.add_paths)
        inside = QVBoxLayout(self.drop)
        inside.setContentsMargins(0, 0, 0, 0)
        self.local_list = QListWidget()
        self.local_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.local_list.setFont(font(13))
        self.local_list.setAccessibleName("Arquivos do PC para enviar")
        QShortcut(QKeySequence(Qt.Key_Delete), self.local_list, self.remove_selected, context=Qt.WidgetShortcut)
        self.local_list.itemSelectionChanged.connect(self.update_lock)
        self.local_hint = label("Solte arquivos ou pastas aqui", "hint", wrap=True)
        self.local_hint.setAlignment(Qt.AlignCenter)
        self.local_stack = QStackedWidget()
        self.local_stack.addWidget(self.local_hint)
        self.local_stack.addWidget(self.local_list)
        inside.addWidget(self.local_stack)
        layout.addWidget(self.drop, 1)
        return layout

    def _build_remote(self) -> QVBoxLayout:
        config = self.main.config
        layout = QVBoxLayout()
        layout.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(2)
        head.addWidget(label("No Switch", "section"))
        head.addStretch()
        self.btn_up = button("", "up", tip="Pasta acima")
        self.btn_up.clicked.connect(self.go_up)
        self.btn_refresh = button("", "refresh", tip="Atualizar (F5)")
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_mkdir = button("", "folder-plus", tip="Nova pasta")
        self.btn_mkdir.clicked.connect(self.new_folder)
        QShortcut(QKeySequence(Qt.Key_F5), self, self.refresh)
        for btn in (self.btn_up, self.btn_refresh, self.btn_mkdir):
            btn.setObjectName("quiet")
            head.addWidget(btn)
        layout.addLayout(head)
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.path = QLineEdit(config["send_dest"])
        self.path.setFont(font(13, 500, mono=True))
        self.path.setAccessibleName("Pasta no Switch")
        self.path.returnPressed.connect(self.refresh)
        self.port = number(config["send_port"], 1, 65535, 64, "Porta do servidor FTP")
        self.port.setAccessibleName("Porta do servidor FTP")
        path_row.addWidget(self.path, 1)
        path_row.addWidget(self.port)
        layout.addLayout(path_row)

        self.remote_list = QListWidget()
        self.remote_list.setFont(font(13))
        self.remote_list.setAccessibleName("Pasta do Switch")
        self.remote_list.itemActivated.connect(self.open_item)  # dois cliques ou Enter
        self.remote_hint = label(CHOOSE, "hint", wrap=True)
        self.remote_hint.setAlignment(Qt.AlignCenter)
        self.remote_hint.setMinimumWidth(240)
        self.btn_open = button("Abrir o cartão SD")
        self.btn_open.clicked.connect(self.open_or_switch)
        hint = QWidget()
        hint_layout = QVBoxLayout(hint)
        hint_layout.setAlignment(Qt.AlignCenter)
        hint_layout.setSpacing(14)
        hint_layout.addWidget(self.remote_hint)
        hint_layout.addWidget(self.btn_open, alignment=Qt.AlignCenter)
        self.remote_stack = QStackedWidget()
        self.remote_stack.addWidget(hint)
        self.remote_stack.addWidget(self.remote_list)
        layout.addWidget(self.remote_stack, 1)
        return layout

    # --- Lista do PC -----------------------------------------------------
    def pick_files(self) -> None:
        names = pick_items(self, "Escolha os arquivos, e pastas também")
        if names:
            self.add_paths(names)

    def pick_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Escolha a pasta")
        if name:
            self.add_paths([name])

    def add_paths(self, paths: list) -> None:
        for path in map(Path, paths):
            if path.exists() and path not in self.local:
                self.local.append(path)
        self.update_local()

    def remove_selected(self) -> None:
        chosen = {item.data(Qt.UserRole) for item in self.local_list.selectedItems()}
        self.local = [path for path in self.local if str(path) not in chosen]
        self.update_local()

    def clear(self) -> None:
        self.local = []
        self.update_local()

    def update_local(self) -> None:
        self.local_list.clear()
        for path in self.local:
            is_dir = path.is_dir()
            item = QListWidgetItem(icon("folder" if is_dir else "file", TEXT_SOFT if is_dir else FAINT, 16), path.name)
            item.setToolTip(str(path))
            item.setData(Qt.UserRole, str(path))
            self.local_list.addItem(item)
        self.local_stack.setCurrentIndex(1 if self.local else 0)
        self.update_lock()

    # --- Conexão ---------------------------------------------------------
    def update_lock(self) -> None:
        """Liga e desliga os botões. O DBI não atende dois envios de uma vez."""
        who = self.main.using_switch(self)
        free = not self.busy and not who
        for btn in (self.btn_up, self.btn_refresh, self.btn_mkdir, self.btn_open):
            btn.setEnabled(free)
        self.act_send.setVisible(not self.sending)
        self.act_send.setEnabled(free and bool(self.local))
        self.act_stop.setVisible(self.sending)
        self.act_remove.setEnabled(bool(self.local_list.selectedItems()))
        self.act_clear.setEnabled(bool(self.local))
        self._show_plan()
        if who:
            self.status.setText(f"{who} está usando a conexão com o DBI. Espere ela terminar.")
        elif "está usando a conexão" in self.status.text():
            self.status.setText(IDLE)

    def _show_plan(self) -> None:
        """O que o botão Enviar vai fazer: quantos itens e para onde."""
        what = plural(len(self.local), "item", "itens")
        self.now.tell(f"{what} para {normalize_remote(self.path.text())}" if self.local else "")

    def show_method(self, cable: bool) -> None:
        """O que estava na lista veio pelo outro caminho: começa de novo."""
        self.port.setVisible(not cable)
        self._show_hint(CHOOSE if cable else CABLE_ONLY)
        self.btn_open.setText("Abrir o cartão SD" if cable or not mtp.AVAILABLE else "Usar o cabo USB")
        self.status.setText(IDLE)

    def open_or_switch(self) -> None:
        """Pela rede só o ftpd mostra o cartão (F5 abre); com o DBI, o caminho é o cabo."""
        if self.main.connection.uses_cable or not mtp.AVAILABLE:
            self.refresh()
        else:
            self.main.connection.method.choose(CABLE)

    def open_card(self) -> None:
        """Com o Switch pronto no cabo, o cartão já aparece."""
        panel = self.main.connection
        if panel.uses_cable and panel.ready and self.remote_stack.currentIndex() == 0 and self.btn_open.isEnabled():
            self.refresh()

    def _show_hint(self, text: str) -> None:
        self.remote_list.clear()
        self.remote_stack.setCurrentIndex(0)
        self.remote_hint.setText(text)
        self.btn_open.show()

    def _client(self) -> Card:
        if self.main.connection.uses_cable:
            return CableCard()
        host = self.main.host()
        if not host:
            raise CartuchoError("Falta o IP do Switch. Coloque na conexão, no alto da janela, ou use Procurar.")
        return SwitchFTP(host, port=self.port.value(), timeout=20)

    def _run(self, text: str, work: Callable[[Card], object], then: Callable[[object], None]) -> None:
        """Conecta e roda ``work`` numa thread. Uma conexão por vez, contando as outras telas."""
        if self.busy or self.main.using_switch(self):
            return
        try:
            client = self._client()
        except CartuchoError as exc:
            self.status.setText(str(exc))
            return
        self.busy = True
        self.status.setText(text)
        self.main.update_locks()

        def connected() -> object:
            with client as sw:
                if isinstance(sw, SwitchFTP) and sw.shows_install_drop():
                    raise CartuchoError(ONLY_INSTALLS)
                with keep_awake():
                    return work(sw)

        def done(result: object, error: Optional[Exception]) -> None:
            self.busy = self.sending = False
            self.main.update_locks()
            if error is None:
                if isinstance(client, SwitchFTP):
                    self.main.mark_connected()
                then(result)
            elif isinstance(error, StoppedError):
                self.status.setText("Envio parado. O arquivo cortado pode ter ficado incompleto no Switch.")
            elif isinstance(error, CartuchoError):
                self.status.setText(str(error))
                if str(error) == ONLY_INSTALLS:
                    self._show_hint(CABLE_ONLY)
            elif isinstance(error, (OSError, EOFError, ftplib.Error)):
                self.status.setText(f"A conexão com o Switch caiu ou ele recusou o pedido. Detalhe: {error}")
            else:
                self.status.setText(f"Erro inesperado: {error}")

        background(self, connected, done)

    # --- Pastas do Switch ------------------------------------------------
    def go_up(self) -> None:
        current = normalize_remote(self.path.text())
        self.path.setText(normalize_remote(current.rsplit("/", 1)[0] or "/"))
        self.refresh()

    def open_item(self, item: QListWidgetItem) -> None:
        entry: RemoteEntry = item.data(Qt.UserRole)
        if entry and entry.is_dir and not self.busy:
            self.path.setText(normalize_remote(f"{self.path.text()}/{entry.name}"))
            self.refresh()

    def refresh(self) -> None:
        path = normalize_remote(self.path.text())
        self.path.setText(path)
        self._run(f"Abrindo {path}", lambda sw: sw.listdir(path), self.show_listing)

    def show_listing(self, entries: list[RemoteEntry]) -> None:
        self.remote_list.clear()
        for entry in entries:
            text = entry.name if entry.is_dir else f"{entry.name}    {human_size(entry.size)}"
            item = QListWidgetItem(
                icon("folder" if entry.is_dir else "file", TEXT_SOFT if entry.is_dir else FAINT, 16), text
            )
            item.setData(Qt.UserRole, entry)
            self.remote_list.addItem(item)
        self.remote_stack.setCurrentIndex(1 if entries else 0)
        self.remote_hint.setText("Pasta vazia")
        self.btn_open.hide()
        self.status.setText(f"{plural(len(entries), 'item', 'itens')} em {normalize_remote(self.path.text())}")

    def new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "Nova pasta", "Nome da pasta:")
        if ok and name.strip():
            self.make_folder(name.strip())

    def make_folder(self, name: str) -> None:
        base = normalize_remote(self.path.text())
        target = normalize_remote(f"{base}/{name}")

        def work(sw: Card) -> list[RemoteEntry]:
            sw.mkdir(target)
            return sw.listdir(base)

        def done(entries: list[RemoteEntry]) -> None:
            self.show_listing(entries)
            self.status.setText(f"Pasta criada: {target}")

        self._run(f"Criando {target}", work, done)

    # --- Envio -----------------------------------------------------------
    def send(self) -> None:
        """Vê o que já existe no destino, pergunta se for trocar algo e envia."""
        self.main.save_config()
        dest, chosen = normalize_remote(self.path.text()), list(self.local)

        def look(sw: Card) -> tuple[Plan, list[str]]:
            plan = plan_uploads(chosen, dest)
            return plan, already_there(sw, plan)

        def decide(result: tuple[Plan, list[str]]) -> None:
            plan, existing = result
            if existing:
                names = "\n".join(existing[:6]) + (f"\ne mais {len(existing) - 6}" if len(existing) > 6 else "")
                replace = ask(
                    self,
                    f"{plural(len(existing), 'arquivo já existe', 'arquivos já existem')} no Switch",
                    f"{names}\n\nSe continuar, o que está no Switch é trocado e não tem como voltar.",
                    "Trocar", "Cancelar",
                )
                if not replace:
                    self.status.setText("Nada foi enviado.")
                    return
            self._upload(plan, dest)

        self._run("Vendo o que já está no Switch", look, decide)

    def _upload(self, plan: Plan, dest: str) -> None:
        sizes = [file_size(file) or 0 for file, _ in plan]
        everything = sum(sizes)
        self.stop_flag.clear()
        self.rate.reset()
        self.progress.set_segments(sizes)
        self.progress.setValue(0)

        def work(sw: Card) -> list[RemoteEntry]:
            before, last = 0, [0.0]
            for index, ((local, folder), size) in enumerate(zip(plan, sizes), start=1):
                text = f"{index} de {len(plan)}: {local.name}"

                def progress(sent: int, _total: int, text: str = text, before: int = before) -> None:
                    now = time.monotonic()
                    if now - last[0] > PROGRESS_INTERVAL:
                        last[0] = now
                        self.signals.progress.emit(text, before + sent, everything)

                sw.upload(local, folder, progress=progress, should_stop=self.stop_flag.is_set)
                before += size
            return sw.listdir(dest)

        def done(entries: list[RemoteEntry]) -> None:
            self.show_listing(entries)
            self.progress.setValue(1000)
            self.clear()
            self.main.sounds.play("done")
            self.status.setText(f"Pronto: {plural(len(plan), 'arquivo enviado', 'arquivos enviados')} para {dest}")

        self.sending = True
        self._run("Enviando", work, done)
        self.sending = self.busy  # não começou se faltou o IP
        self.update_lock()

    def stop(self) -> None:
        self.stop_flag.set()
        self.status.setText("Parando")

    def on_progress(self, text: str, sent: int, total: int) -> None:
        if not self.sending or self.stop_flag.is_set():
            return
        self.rate.add(time.monotonic(), sent)
        share = sent / total if total else 1.0
        self.progress.setValue(int(share * 1000))
        parts = [text, f"{human_size(sent)} de {human_size(total)}"]
        left = self.rate.eta(total - sent)
        if self.rate.speed and left is not None:
            parts.append(f"{human_size(self.rate.speed)}/s   faltam {human_duration(left)}")
        self.status.setText("   ".join(parts))
