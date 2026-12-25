"""A janela principal: a barra do alto, as telas, a configuração e a atualização."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QByteArray, QEvent, QMargins, QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
)

from .. import __version__, settings, updater
from ..client import normalize_remote
from ..discover import find_switches
from ..icons import brand_icon
from . import frame
from .connection import ConnectionPanel
from .files_page import FilesPage
from .history_page import HistoryPage
from .install_page import InstallPage
from .page import SIDE, Page
from .saves_page import SavesPage
from .shell import BAR, Body, ConnectionButton, MainButton, Sheet, Tabs, WindowButton
from .sounds import Sounds
from .theme import BLUE
from .widgets import ask, label

LOG_MAX_BYTES = 2 * 1024 * 1024
UPDATE_FAILED = (
    "Não deu para procurar atualização agora. "
    f'<a href="{updater.RELEASES_PAGE}" style="color: {BLUE};">Baixar</a>'
)


class UpdateSignals(QObject):
    status = Signal(str, str)  # texto, tipo (ok, info, bad)
    ready = Signal(str, str)  # arquivo baixado, versão


class MainWindow(QMainWindow):
    def __init__(self, config_path: Optional[Path] = None):
        super().__init__()
        self.config_path = config_path
        self.config = settings.load(config_path)
        self.data_dir: Optional[Path] = config_path.parent if config_path else None
        self.discover = find_switches
        # O registro da fila (quedas, tentativas, erros) vai para um arquivo,
        # para dar para ver o que aconteceu depois de fechar.
        self.log_path = (self.data_dir or settings.CONFIG_DIR) / "cartucho.log"
        self.log_lock = threading.Lock()
        self.ready = False  # as telas ainda estão sendo montadas
        self.setWindowTitle("Cartucho")
        self.setWindowIcon(brand_icon())
        self.setMinimumSize(640, 420)
        self.frame: Optional[frame.NativeFrame] = None
        self.shaped = frame.usable()  # sem a moldura do sistema, com os cantos redondos
        if self.shaped:
            self.setWindowFlags(
                Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
            )
            self.setAttribute(Qt.WA_TranslucentBackground)

        self.sounds = Sounds(self.config["sounds"])
        self.connection = ConnectionPanel(self)
        self.install_page = InstallPage(self)
        self.files_page = FilesPage(self)
        self.saves_page = SavesPage(self)
        self.history_page = HistoryPage(self)

        self.pages = QStackedWidget()
        for page in (self.install_page, self.files_page, self.saves_page, self.history_page):
            self.pages.addWidget(page)
        self.body = Body(self.shaped)
        self.body.column.addLayout(self._build_bar())
        self.update_line = label("", "updateLine", wrap=True)
        self.update_line.setOpenExternalLinks(True)
        self.update_line.setContentsMargins(SIDE, 0, SIDE, 8)
        self.update_line.hide()
        self.body.column.addWidget(self.update_line)
        self.body.column.addWidget(self.pages, 1)
        self.setCentralWidget(self.body)
        self.sheet = Sheet(self.body, self.connection, self.btn_connection)
        self.options_sheet = Sheet(self.body, self.install_page.options, self.install_page.btn_options)
        self.connection.told.connect(self._show_connection)
        self.connection.ready_changed.connect(self.body.set_attached)
        self.install_page.progress.changed.connect(self._show_queue)
        if frame.usable():
            # Antes de restaurar a posição: se ela for maximizada, o tamanho já sai certo.
            self.frame = frame.NativeFrame(lambda: QRectF(self.rect()), self._grabbable, self.devicePixelRatioF)
            self.frame.attach(int(self.winId()))
        if not self.restoreGeometry(QByteArray.fromBase64(self.config["geometry"].encode())):
            room = self.screen().availableGeometry()
            self.resize(min(720, room.width() - 40), min(500, room.height() - 40))
            self.move(room.center() - self.rect().center())

        self.connection.method_changed.connect(self._on_method)
        self.connection.ready_changed.connect(self._on_ready)
        self.update_signals = UpdateSignals()
        self.update_signals.status.connect(self.on_update_status)
        self.update_signals.ready.connect(self.on_update_ready)
        self.pending_update: Optional[Path] = None
        self.update_target: Optional[Path] = None
        self.update_thread: Optional[threading.Thread] = None

        # Atalhos para o que é usado de fora do painel da conexão.
        self.host_edit = self.connection.host_edit
        self.btn_find, self.btn_test = self.connection.btn_find, self.connection.btn_test
        self.pill, self.conn_hint = self.connection.pill, self.connection.hint
        self.mark_connected = self.connection.mark_connected

        self.ready = True
        self._on_method()
        self._show_connection()
        self.go_to(0)

    # ------------------------------------------------------------------
    # A barra do alto
    # ------------------------------------------------------------------
    def _build_bar(self) -> QHBoxLayout:
        bar = QHBoxLayout()
        bar.setContentsMargins(SIDE - 10, 8, 8, 8)
        bar.setSpacing(0)
        self.tabs = Tabs(["Instalar", "Arquivos", "Saves", "Histórico"])
        self.tabs.chosen.connect(self._on_tab)
        self.nav_buttons = self.tabs.buttons
        for index in range(len(self.nav_buttons)):
            QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self, lambda index=index: self._on_tab(index))
        QShortcut(QKeySequence("Ctrl+Return"), self, lambda: self.main_button.click())
        bar.addWidget(self.tabs)
        bar.addStretch()
        self.btn_connection = ConnectionButton()
        bar.addWidget(self.btn_connection)
        if self.shaped:
            bar.addSpacing(8)
            for kind, tip, slot in (
                ("min", "Minimizar", self.showMinimized),
                ("max", "Maximizar", self.toggle_maximized),
                ("close", "Fechar", self.close),
            ):
                btn = WindowButton(kind, tip)
                btn.clicked.connect(slot)
                bar.addWidget(btn)
        return bar

    @property
    def main_button(self) -> MainButton:
        """O botão principal da tela aberta."""
        return self.pages.currentWidget().main_button

    def open_connection(self) -> None:
        self.btn_connection.setChecked(True)

    def _show_connection(self) -> None:
        text, kind, advice = self.connection.situation()
        self.btn_connection.tell(text, kind)
        self.btn_connection.setToolTip(advice or "Conexão com o Switch")
        self.install_page.show_tip()
        self.saves_page.on_connection()

    def _on_tab(self, index: int) -> None:
        if index != self.pages.currentIndex():
            self.sounds.play("tap")
        self.go_to(index)

    def go_to(self, index: int) -> None:
        nav = self.nav_buttons[index]
        if not nav.hasFocus():  # senão o foco cairia em algum campo da tela nova
            nav.setFocus()
        self.options_sheet.close_sheet()  # é da tela Instalar
        self.pages.setCurrentIndex(index)
        nav.setChecked(True)
        page: Page = self.pages.currentWidget()
        self.connection.set_installing(page not in (self.files_page, self.saves_page))
        if page is self.files_page:
            self.files_page.open_card()
        if page is self.saves_page:
            self.saves_page.open_list()
        self._show_queue()
        if page is self.history_page:
            self.history_page.reload()

    def _show_queue(self) -> None:
        """Nas outras telas, o botão Instalar mostra quanto da fila já foi."""
        page = self.install_page
        elsewhere = page.running and self.pages.currentWidget() is not page
        self.nav_buttons[0].set_share(page.progress.value() / 1000 if elsewhere else None)

    # ------------------------------------------------------------------
    # Moldura
    # ------------------------------------------------------------------
    def showEvent(self, event):  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        self._fit()

    def moveEvent(self, event):  # noqa: N802 (nome do Qt)
        super().moveEvent(event)
        if self.ready and self.isMaximized():
            self._fit()

    def nativeEvent(self, kind, message):  # noqa: N802 (nome do Qt)
        if self.frame is not None:
            answer = self.frame.handle(int(message))
            if answer is not None:
                return True, answer
        return super().nativeEvent(kind, message)

    def resizeEvent(self, event):  # noqa: N802 (nome do Qt)
        super().resizeEvent(event)
        if self.ready:
            self._fit()

    def _fit(self) -> None:
        """Maximizada, o Windows deixa a janela passar um pouco da tela: o conteúdo fica na parte visível."""
        full = self.isMaximized() or self.isFullScreen()
        over = QMargins()
        if full and self.frame is not None:
            room, mine = self.screen().availableGeometry(), self.geometry()
            over = QMargins(
                max(room.left() - mine.left(), 0), max(room.top() - mine.top(), 0),
                max(mine.right() - room.right(), 0), max(mine.bottom() - room.bottom(), 0),
            )
        self.body.set_flat(full, over)
        for sheet in (self.sheet, self.options_sheet):
            if not sheet.isHidden():
                sheet.place()

    def toggle_maximized(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _grabbable(self, point: QPointF) -> bool:
        """O alto da janela arrasta, como uma barra de título."""
        spot = point.toPoint()
        return spot.y() < BAR and not isinstance(self.childAt(spot), QAbstractButton)

    def _on_method(self) -> None:
        self.install_page.show_method(self.connection.uses_cable)
        self.files_page.show_method(self.connection.uses_cable)
        self.update_locks()

    def using_switch(self, asking: Optional[Page] = None) -> str:
        """Quem está usando o Switch, sem contar quem pergunta. O DBI só atende uma coisa por vez."""
        if self.install_page.running and asking is not self.install_page:
            return "A fila de instalação"
        for name, text in (("files_page", "A tela Arquivos"), ("saves_page", "A tela Saves")):
            page = getattr(self, name, None)  # as telas ainda podem estar sendo montadas
            if page is not None and page is not asking and page.busy:
                return text
        return ""

    def update_locks(self) -> None:
        self.files_page.update_lock()
        self.saves_page.update_lock()
        self.connection.method.setEnabled(not self.using_switch())  # trocar no meio misturaria as listas

    def _on_ready(self, ready: bool) -> None:
        """O Switch chegou ou saiu. No cabo, com a tela Arquivos aberta, já mostra o cartão."""
        if ready:
            self.sounds.play("connect")
        elif self.connection.uses_cable:
            self.sounds.play("disconnect")
        if ready and self.pages.currentWidget() is self.files_page:
            self.files_page.open_card()

    def host(self) -> str:
        return self.connection.host()

    def log(self, text: str) -> None:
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
        if not self.ready:
            return
        self.config.update(
            method=self.connection.method.value(),
            cable_destination=self.connection.destination.value(),
            host=self.host(),
            send_port=self.files_page.port.value(),
            send_dest=normalize_remote(self.files_page.path.text()),
            install_port=self.install_page.port.value(),
            skip_installed=self.install_page.skip_installed.isChecked(),
            sounds=self.sounds.on,
            wait_minutes=self.install_page.wait.value(),
            retries=self.install_page.retries.value(),
            geometry=bytes(self.saveGeometry().toBase64()).decode(),
        )
        settings.save(self.config, self.config_path)

    def changeEvent(self, event):  # noqa: N802 (nome do Qt)
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and self.ready:
            self._fit()
        # Voltou do Explorer: algum jogo da fila pode ter sido apagado ou movido.
        if event.type() == QEvent.ActivationChange and self.ready and self.isActiveWindow():
            self.install_page.rescan()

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
        signals = self.update_signals

        def work():
            try:
                release = updater.check(api_url=api_url, allowed_hosts=allowed_hosts, web_url=web_url)
                if release is None:
                    updater.log(f"Versão {__version__} já é a mais nova.")
                    signals.status.emit("Você está na versão mais nova", "ok")
                    return
                if target is None:
                    updater.log(f"Versão {release.version_text} disponível (rodando pelo código).")
                    signals.status.emit(
                        f"Versão {release.version_text} disponível no GitHub (git pull e pip install .)", "info"
                    )
                    return
                signals.status.emit(f"Baixando a versão {release.version_text}...", "info")
                new_file = updater.download(release, target.parent, allowed_hosts=allowed_hosts)
                updater.log(f"Versão {release.version_text} baixada e conferida (SHA-256).")
                signals.ready.emit(str(new_file), release.version_text)
            except updater.UpdateError as exc:
                updater.log(f"Atualização: {exc}")
                signals.status.emit(UPDATE_FAILED, "bad")
            except Exception as exc:  # nunca deixa a atualização derrubar o app
                updater.log(f"Atualização, erro inesperado: {exc!r}")
                signals.status.emit(UPDATE_FAILED, "bad")

        self.update_thread = threading.Thread(target=work, daemon=True)
        self.update_thread.start()

    def on_update_status(self, text: str, kind: str) -> None:
        self.update_line.setText(text)
        self.update_line.setVisible(kind != "ok")  # estar em dia não é notícia

    def on_update_ready(self, path: str, version: str) -> None:
        self.pending_update = Path(path)
        if self.using_switch() or self.install_page.files:
            # Reabrir agora interromperia o envio ou perderia a lista montada: troca quando fechar.
            self.on_update_status(f"Versão {version} pronta, entra quando você fechar o Cartucho", "info")
            return
        self.on_update_status(f"Atualizando para a versão {version}...", "info")
        if self.install_update(relaunch=True):
            QApplication.instance().quit()

    def install_update(self, relaunch: bool) -> bool:
        """Troca o .exe pela versão baixada. Devolve True se trocou."""
        new_file, target = self.pending_update, self.update_target
        if new_file is None or target is None:
            return False
        self.pending_update = None
        try:
            updater.apply(new_file, target)
            updater.log(f"Executável trocado em {target}.")
            if relaunch:
                self.save_config()
                updater.relaunch(target)
            return True
        except (updater.UpdateError, OSError) as exc:
            updater.log(f"Atualização: {exc}")
            self.on_update_status("Não consegui aplicar a atualização, tento de novo na próxima vez", "bad")
            return False

    def closeEvent(self, event):  # noqa: N802 (nome do Qt)
        busy = "A fila ainda está rodando" if self.install_page.running else ""
        if not busy and self.files_page.sending:
            busy = "Ainda há arquivos indo para o Switch"
        if self.saves_page.working:
            leave = ask(self, *self.saves_page.closing(), "Fechar mesmo assim", "Esperar")
            if not leave:
                event.ignore()
                return
            self.saves_page.stop_flag.set()
        elif busy:
            leave = ask(
                self, busy, "Se fechar agora, o arquivo que está indo é cortado. O que falta da fila de instalação "
                "fica guardado para a próxima vez.", "Fechar mesmo assim", "Continuar enviando",
            )
            if not leave:
                event.ignore()
                return
            self.install_page.stop_flag.set()
            self.files_page.stop_flag.set()
        self.save_config()
        self.connection.close_watcher()
        if self.pending_update is not None:
            self.install_update(relaunch=False)
        event.accept()
