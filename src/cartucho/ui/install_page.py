"""Tela Instalar: a fila de jogos que vai para o DBI."""

from __future__ import annotations

import threading
import time
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QMenu,
    QStackedWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, connect, taskbar
from ..client import CartuchoError
from ..contents import system_needed
from ..files import file_size
from ..ftp_transport import DBI_INSTALL_PORT
from ..history import DEFAULT_HISTORY_FILE, History
from ..install import (
    BASE,
    COPIED,
    DEFAULT_QUEUE_FILE,
    DEFAULT_STATE_FILE,
    FAILED,
    FINISHING,
    PENDING,
    RETRYING,
    SENDING,
    SENT,
    NOTED,
    SKIPPED,
    STOPPED,
    InstallReport,
    InstallState,
    LiveQueue,
    SavedQueue,
    Scan,
    game_title,
    group_queue,
    run_queue,
    scan,
)
from ..mtp import MtpTransport, why_refused
from ..power import keep_awake
from ..rate import RateMeter
from ..rhythm import FINAL_SPEED, LONGEST_FINAL
from ..text import human_duration, human_size, plural
from ..transport import Transport
from .draw import BigCartridge
from .page import Page
from .pick import pick_items
from .rows import Row, RowTree
from .shell import MenuButton
from .theme import ATTENTION, BLUE, MUTED, TEXT
from .widgets import Banner, Check, DropFrame, action, background, button, choose, label, number

if TYPE_CHECKING:
    from .window import MainWindow

MISSING = "sumiu"
STATUS_COLORS = {
    SENDING: BLUE,
    FINISHING: BLUE,
    RETRYING: ATTENTION,
    SENT: TEXT,
    COPIED: ATTENTION,
    FAILED: ATTENTION,
    MISSING: ATTENTION,
}  # o resto é MUTED
ENDED = (SENT, SKIPPED, NOTED)
TO_REPEAT = (FAILED, STOPPED, COPIED)
TROUBLE = (FAILED, COPIED, MISSING)
PROGRESS_INTERVAL = 0.08  # segundos entre dois avisos de progresso
# Abaixo disso, em média no último minuto, vale dizer o que tentar.
SLOW_CABLE = 4 << 20  # bytes por segundo; um NSZ num Switch bom fica perto de 6
SLOW_NETWORK = 2 << 20
STOPPED_AFTER = 20  # segundos sem andar nada até avisar
PATH, SHARE = Qt.UserRole, Qt.UserRole + 1  # caminho do arquivo; quanto do jogo já foi


class QueueSignals(QObject):
    """O que a thread da fila conta para a janela."""

    status = Signal(str, str)  # caminho do arquivo, situação
    progress = Signal(str, object, object)  # caminho, enviados, total (podem passar de 2 GB)
    problem = Signal(str, str)  # caminho, motivo
    log = Signal(str)
    waiting = Signal(str)  # o que fazer no Switch enquanto a fila espera
    warning = Signal(str)
    host_found = Signal(str)
    done = Signal(object)  # InstallReport ou mensagem de erro


def color_of(status: str) -> str:
    return STATUS_COLORS.get(status.split(" ")[0] if status.startswith(SENDING) else status, MUTED)


def describe_kinds(kinds: list[str]) -> str:
    """['base', 'atualização', 'DLC', 'DLC'] -> 'Jogo, atualização e 2 DLCs'."""
    names = ["jogo" if kind == BASE else kind for kind in kinds]
    parts = [name if names.count(name) == 1 else plural(names.count(name), name, {
        "atualização": "atualizações", "jogo": "jogos"}.get(name, "DLCs")) for name in dict.fromkeys(names)]
    text = " e ".join(filter(None, (", ".join(parts[:-1]), parts[-1])))
    return text[:1].upper() + text[1:]


class InstallPage(Page):
    def __init__(self, window: "MainWindow"):
        super().__init__("Instalar")
        self.main = window
        self.files: list[Path] = []
        self.sizes: dict[Path, Optional[int]] = {}
        self.rows: dict[str, QTreeWidgetItem] = {}  # caminho do arquivo -> linha
        # Situação de cada arquivo desde que entrou na fila, para a lista não
        # perder o "enviado" quando você mexe nela.
        self.run_status: dict[str, str] = {}
        self.problems: dict[str, str] = {}  # caminho -> motivo da última falha
        self.generations: dict[Path, int] = {}  # a chave que cada jogo pede
        self.live: Optional[LiveQueue] = None
        self.live_state = InstallState(None)  # os instalados que a thread da fila consulta
        self.again: set[Path] = set()  # os que você mandou instalar de novo
        self.left_over: list[Path] = []  # o que sobrou da última vez que o app abriu
        self.queue: list[Path] = []  # o que foi mandado na última vez que apertou Instalar
        self.done_bytes = self.total_bytes = self.current_sent = 0
        self.current_path = ""
        self.started_at = 0.0
        self.followed = ""  # o último jogo que a lista acompanhou
        self.quiet = True  # nada para contar no pé da tela
        self.pending_size = 0
        self.rate = RateMeter()
        self.minute = RateMeter(window=60, minimum=45)
        self.last_move: Optional[float] = None  # None: nada indo agora
        self.told_stopped = False
        self.still_timer = QTimer(self, interval=5000, timeout=self._tell_if_stopped)
        self.told_slow = False
        self.running = False
        self.scanning = False
        self._scan_again: list[tuple[list, Optional[Callable[[], None]]]] = []
        self.stop_flag = threading.Event()
        self.state_path = DEFAULT_STATE_FILE
        data_dir = window.data_dir
        self.history = History(data_dir / DEFAULT_HISTORY_FILE.name if data_dir else DEFAULT_HISTORY_FILE)
        self.saved_queue = SavedQueue(data_dir / DEFAULT_QUEUE_FILE.name if data_dir else DEFAULT_QUEUE_FILE)
        self.taskbar: Optional[taskbar.Taskbar] = None

        self.now_title, self.progress_label = self.now, self.note
        self._build_actions()
        self._build_options()
        self.resume_bar = Banner()
        self.resume_text = self.resume_bar.message
        self.btn_discard = button("Descartar", kind="quiet")
        self.btn_discard.clicked.connect(self.discard_saved_queue)
        self.btn_resume = button("Continuar", kind="primary")
        self.btn_resume.clicked.connect(self.resume_saved_queue)
        self.resume_bar.actions.addWidget(self.btn_discard)
        self.resume_bar.actions.addWidget(self.btn_resume)
        self.resume_bar.btn_close.hide()
        self.body.addWidget(self.resume_bar)
        self.add_list(self._build_list())
        self.banner = Banner()
        self.below.addWidget(self.banner)

        self.signals = QueueSignals()
        self.signals.status.connect(self.on_status)
        self.signals.progress.connect(self.on_progress)
        self.signals.problem.connect(self.on_problem)
        self.signals.log.connect(window.log)
        self.signals.waiting.connect(self.on_waiting)
        self.signals.warning.connect(lambda text: self.banner.show_text(text, "bad"))
        self.signals.host_found.connect(lambda host: window.connection.on_host_found(host))
        self.signals.done.connect(self.on_done)
        window.connection.games_read.connect(self.on_games_read)
        self.refresh_tree()
        self.check_saved_queue()

    # ------------------------------------------------------------------
    # Montagem
    # ------------------------------------------------------------------
    def _build_actions(self) -> None:
        self.act_add = action(self, "Escolher arquivos", self.pick_files, keys="Ctrl+O")
        self.act_folder = action(self, "Escolher pasta", self.pick_folder, keys="Ctrl+Shift+O")
        self.act_remove = action(self, "Tirar da fila", self.remove_selected)
        self.act_clear = action(self, "Limpar a fila", self.clear)
        self.act_stop = action(self, "Parar", self.stop, stops=True)
        self.act_retry = action(self, "Tentar de novo", self.retry_failed)
        self.act_install = action(self, "Instalar", self.start)
        self.minus = MenuButton("minus", "Tirar da lista", [self.act_remove, self.act_clear])
        self.plus = MenuButton("plus", "Pôr na lista", [self.act_add, self.act_folder])
        self.corner.addWidget(self.minus)
        self.corner.addWidget(self.plus)
        self.main_button.offer([self.act_stop, self.act_retry, self.act_install])

    def _build_list(self) -> DropFrame:
        self.drop = DropFrame()
        self.drop.dropped.connect(self.add_paths)
        layout = QVBoxLayout(self.drop)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tree = RowTree(4, self.describe, "Fila de jogos")
        self.tree.rows.arrows = True
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.open_menu)
        self.tree.itemSelectionChanged.connect(self._update_buttons)
        QShortcut(QKeySequence(Qt.Key_Delete), self.tree, self.remove_selected, context=Qt.WidgetShortcut)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_empty())
        self.stack.addWidget(self.tree)
        layout.addWidget(self.stack)
        return self.drop

    def _build_empty(self) -> QWidget:
        self.empty = QWidget()
        layout = QVBoxLayout(self.empty)
        layout.setAlignment(Qt.AlignCenter)
        layout.setSpacing(0)
        picture = BigCartridge()
        self.drop.hovering.connect(picture.set_active)
        layout.addWidget(picture, alignment=Qt.AlignCenter)
        layout.addSpacing(12)
        layout.addWidget(label("Solte os jogos aqui", "emptyTitle"), alignment=Qt.AlignCenter)
        layout.addSpacing(2)
        layout.addWidget(label("NSP, NSZ, XCI, XCZ ou uma pasta inteira", "hint"), alignment=Qt.AlignCenter)
        layout.addSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(8)
        for pick in (self.act_add, self.act_folder):
            btn = button(pick.text())
            btn.clicked.connect(pick.trigger)
            row.addWidget(btn)
        layout.addLayout(row)
        return self.empty

    def _build_options(self) -> None:
        """O conteúdo do painel que a janela abre embaixo do botão Opções."""
        config = self.main.config
        self.port = number(config["install_port"], 1, 65535, 76, "O DBI instala o que chega na porta 6000. A 5000 só copia.")
        self.wait = number(
            config["wait_minutes"], 0, 600, 76, "Dá para começar aqui antes de abrir o DBI no Switch.", " min"
        )
        self.retries = number(config["retries"], 1, 10, 76, "Se a conexão cair, tenta de novo.")
        self.skip_installed = Check("Pular o que já foi instalado")
        self.skip_installed.setChecked(config["skip_installed"])
        self.skip_installed.toggled.connect(self.refresh_tree)

        self.sounds = Check("Sons")
        self.sounds.setChecked(config["sounds"])
        self.sounds.toggled.connect(self._turn_sounds)

        self.options = QWidget()
        layout = QVBoxLayout(self.options)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.port_field = self._field("Porta", self.port)
        for field in (self.port_field, self._field("Esperar o DBI", self.wait), self._field("Tentativas", self.retries)):
            layout.addWidget(field)
        layout.addSpacing(4)
        layout.addWidget(self.skip_installed)
        layout.addWidget(self.sounds)
        layout.addSpacing(4)
        layout.addWidget(label(f"Versão {__version__}", "note"))
        self.btn_options = button("Opções", kind="quiet")
        self.btn_options.setCheckable(True)
        self.corner.insertWidget(0, self.btn_options)

    @staticmethod
    def _field(text: str, widget: QWidget) -> QWidget:
        """O nome à esquerda e o campo à direita, todos na mesma coluna."""
        field = QWidget()
        row = QHBoxLayout(field)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(label(text, "hint"), 1)
        row.addWidget(widget)
        return field

    def show_method(self, cable: bool) -> None:
        self.port_field.setVisible(not cable)
        self.on_games_read()  # pela rede não dá para perguntar ao Switch

    def _turn_sounds(self, on: bool) -> None:
        self.main.sounds.on = on
        self.main.sounds.play("connect")  # ao ligar, já dá para ouvir como é
        self.main.save_config()

    # ------------------------------------------------------------------
    # Fila que sobrou da última vez (o app fechou ou o PC desligou no meio)
    # ------------------------------------------------------------------
    def check_saved_queue(self) -> None:
        # Os jogos podem estar num HD que demora a acordar: olha numa thread.
        state = self.state()

        def work() -> tuple[list[tuple[Path, int]], list[Path]]:
            pending = [(f, file_size(f) or 0) for f in self.saved_queue.load() if not state.is_done(f)]
            return pending, self.saved_queue.away()

        def done(result: Optional[tuple], _error: Optional[Exception]) -> None:
            if self.running or self.files or result is None:
                return
            pending, away = result
            if not pending:
                self.resume_bar.hide()
                if away:
                    self.banner.show_text(
                        f"A última fila parou antes do fim, mas {plural(len(away), 'jogo')} "
                        f"{'está' if len(away) == 1 else 'estão'} em {away[0].anchor}, que não está ligado. "
                        "Ligue o disco e abra o Cartucho de novo para continuar.", "info"
                    )
                else:
                    self.saved_queue.clear()
                return
            self.left_over = [file for file, _ in pending]
            size = human_size(sum(size for _, size in pending))
            self.resume_bar.show_text(
                f"A última fila parou antes do fim. Falta{'m' if len(pending) > 1 else ''} "
                f"{plural(len(pending), 'arquivo')} ({size}).", "bad"
            )

        background(self, work, done)

    def resume_saved_queue(self) -> None:
        self.resume_bar.hide()
        self.add_paths(self.left_over, then=self.start)

    def discard_saved_queue(self) -> None:
        self.saved_queue.clear()
        self.resume_bar.hide()

    # ------------------------------------------------------------------
    # Montar a fila
    # ------------------------------------------------------------------
    def pick_files(self) -> None:
        names = pick_items(
            self, "Escolha os jogos, e pastas também", self._last_folder(), ("Jogos do Switch", "*.nsp;*.nsz;*.xci;*.xcz")
        )
        if names:
            self.add_paths(names)

    def pick_folder(self) -> None:
        # Esta janela do Windows só lista pastas: uma cheia de jogos parece vazia.
        name = QFileDialog.getExistingDirectory(
            self, "Escolha a pasta com os jogos (os arquivos dentro dela não aparecem aqui)", self._last_folder()
        )
        if name:
            self.add_paths([name])

    def _last_folder(self) -> str:
        """Onde está o último jogo da fila, para não começar a procurar do zero."""
        return str(self.files[-1].parent) if self.files else ""

    def add_paths(self, paths: Iterable, then: Optional[Callable[[], None]] = None) -> None:
        """Lê os jogos numa thread e põe na fila. ``then`` roda depois."""
        paths = list(paths)
        if self.scanning:  # uma leitura de cada vez, para a ordem não embaralhar
            self._scan_again.append((paths, then))
            return
        self.scanning = True
        current = list(self.files)
        if paths:
            self.summary.setText("Lendo os arquivos...")
        background(self, lambda: scan(paths, current), partial(self._on_scan, paths, current, then))

    def rescan(self) -> None:
        """Confere de novo se os arquivos da fila continuam no PC."""
        if self.files and not self.running and not self.scanning:
            self.add_paths([])

    def _on_scan(
        self, paths: list, before: list[Path], then: Optional[Callable[[], None]],
        found: Optional[Scan], error: Optional[Exception],
    ) -> None:
        self.scanning = False
        if found is None:
            self.banner.show_text(str(error) if isinstance(error, CartuchoError) else f"Erro inesperado: {error}", "bad")
            then = None
        else:
            # O que saiu da fila durante a leitura continua fora.
            removed = set(before) - set(self.files)
            changed = found.files != self.files or any(self.sizes.get(f) != found.sizes[f] for f in found.files)
            if len(found.files) > len(before) and not self.running:
                self.main.sounds.play("add")
            self.files = [f for f in found.files if f not in removed]
            self.sizes.update(found.sizes)
            self.generations.update(found.generations)
            if found.ignored:
                self.banner.show_text(
                    f"Deixei de fora {plural(found.ignored, 'arquivo')} que não "
                    f"{'é' if found.ignored == 1 else 'são'} NSP, NSZ, XCI ou XCZ.", "info"
                )
            elif paths and not self.running:
                self.banner.hide()
            if not paths and not changed:
                return self._next_scan(then)
        self.refresh_tree()
        self.sync_live()
        self._next_scan(then)

    def _next_scan(self, then: Optional[Callable[[], None]]) -> None:
        if then:
            then()
        if self._scan_again:
            self.add_paths(*self._scan_again.pop(0))

    def selected_files(self) -> list[Path]:
        """Arquivos selecionados; a linha do jogo vale por todos os dele."""
        chosen: dict[Path, None] = {}
        for item in self.tree.selectedItems():
            for row in [item] if item.data(0, PATH) else [item.child(i) for i in range(item.childCount())]:
                chosen[Path(row.data(0, PATH))] = None
        return list(chosen)

    def remove_selected(self) -> None:
        self.drop_files(set(self.selected_files()))

    def clear(self) -> None:
        self.drop_files(set(self.files))

    def drop_files(self, remove: set[Path]) -> None:
        """Tira arquivos da fila. Com a fila rodando, o que está indo fica."""
        current = self.live.current if self.running and self.live else None
        if current in remove:
            remove.discard(current)
            self.banner.show_text(
                f"{current.name} está sendo enviado agora e ficou na fila. Para tirar, use Parar.", "info"
            )
        elif not self.running:
            self.banner.hide()
        if not remove:
            return
        self.files = [f for f in self.files if f not in remove]
        self.again -= remove
        for file in remove:
            self.sizes.pop(file, None)
            self.problems.pop(str(file), None)
            if not self.running:
                self.run_status.pop(str(file), None)
        self.refresh_tree()
        self.sync_live()

    def move_first(self, chosen: list[Path]) -> None:
        """Põe os jogos dos arquivos escolhidos no começo da fila."""
        groups = [[item.path for item in group.items] for group in group_queue(self.files)]
        groups.sort(key=lambda paths: not any(path in chosen for path in paths))  # mantém a ordem do resto
        self.files = [path for paths in groups for path in paths]
        self.refresh_tree()
        self.sync_live()

    def install_again(self, chosen: list[Path]) -> None:
        """Tira a marca de instalado, para o arquivo ir de novo."""
        InstallState(self.state_path, again=self.again).forget(chosen)
        if self.running:
            self.live_state.forget(chosen)
        for file in chosen:
            self.run_status.pop(str(file), None)
        self.refresh_tree()
        self.sync_live()

    def open_menu(self, position) -> None:
        item = self.tree.itemAt(position)
        if item is None:
            return
        chosen = self.selected_files()
        done = [f for f in chosen if self.rows[str(f)].text(3) in ENDED]
        menu = QMenu(self)
        first = menu.addAction("Instalar primeiro", lambda: self.move_first(chosen))
        first.setEnabled(len(self.tree.selectedItems()) > 0 and self.tree.topLevelItemCount() > 1)
        again = menu.addAction("Instalar de novo", lambda: self.install_again(done))
        again.setEnabled(bool(done))
        menu.addAction("Mostrar na pasta", lambda: self.show_in_folder(chosen[0])).setEnabled(bool(chosen))
        menu.addSeparator()
        menu.addAction(self.act_remove)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    @staticmethod
    def show_in_folder(file: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(file.parent)))

    # ------------------------------------------------------------------
    # Mostrar a fila
    # ------------------------------------------------------------------
    def state(self) -> InstallState:
        return InstallState(
            self.state_path, self.main.connection.on_switch, self.again, skip=self.skip_installed.isChecked()
        )

    def on_games_read(self) -> None:
        """O Switch contou o que tem, e isso vale mais do que o que a fila achou.

        O "enviado" de um jogo que você já apagou cai, e o "falhou" de um que
        entrou mesmo sem o DBI confirmar também.
        """
        if self.running:
            return
        state = InstallState(self.state_path, self.main.connection.on_switch, self.again)
        for file in self.files:
            known, key = self.run_status.get(str(file)), str(file)
            gone = known in ENDED and not state.is_done(file, self.sizes.get(file))
            if gone or (known in TO_REPEAT and state.confirmed(file)):
                self.run_status.pop(key)
                self.problems.pop(key, None)
        self.refresh_tree()

    def _status_of(self, file: Path, state: InstallState) -> str:
        """Situação de um arquivo sem tocar no disco."""
        size = self.sizes.get(file)
        known = self.run_status.get(str(file))
        if known and (self.running or known in (*ENDED, *TO_REPEAT)):
            return known
        if size is None:
            return MISSING
        if not state.is_done(file, size):
            return PENDING
        return SKIPPED if state.confirmed(file) else NOTED

    def refresh_tree(self) -> None:
        """Monta a lista: jogos e seus arquivos, na ordem de instalação."""
        chosen = self.tree.selectedItems()
        selected = {item.data(0, PATH) or item.text(0) for item in chosen}
        opened = {game.text(0) for game in self._games() if game.isExpanded()}
        scroll = self.tree.verticalScrollBar().value()
        self.tree.setUpdatesEnabled(False)
        self.tree.blockSignals(True)
        self.tree.clear()
        self.rows.clear()
        state = self.state()
        games = []
        for group in group_queue(self.files):
            game = QTreeWidgetItem([group.title, describe_kinds([item.kind for item in group.items])])
            game.setText(2, human_size(sum(self.sizes.get(item.path) or 0 for item in group.items)))
            for item in group.items:
                key = str(item.path)
                row = QTreeWidgetItem([item.path.name, item.kind, human_size(self.sizes.get(item.path))])
                row.setData(0, PATH, key)
                why = why_refused(self.generations.get(item.path, 0), self.main.connection.system)
                row.setToolTip(0, f"{key}\nTitle ID: {item.title_id_hex}\n{why}".strip())
                self._set_status(row, self._status_of(item.path, state))
                game.addChild(row)
                self.rows[key] = row
            if len(group.items) == 1:
                game.setToolTip(0, game.child(0).toolTip(0))
            else:
                newest = max(self.generations.get(item.path, 0) for item in group.items)
                game.setToolTip(0, why_refused(newest, self.main.connection.system))
            games.append(game)
        self.tree.addTopLevelItems(games)
        for game in games:
            game.setExpanded(game.childCount() > 1 and game.text(0) in opened)
            self._update_game(game)
            game.setSelected(game.text(0) in selected)
        for key in selected & self.rows.keys():
            self.rows[key].setSelected(True)
        self.tree.verticalScrollBar().setValue(scroll)
        self.tree.blockSignals(False)
        self.tree.setUpdatesEnabled(True)
        self.stack.setCurrentWidget(self.tree if self.files else self.empty)
        self._update_summary()
        self._update_buttons()

    def _games(self) -> list[QTreeWidgetItem]:
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _set_status(self, row: QTreeWidgetItem, text: str) -> None:
        row.setText(3, text)
        row.setToolTip(3, self.problems.get(row.data(0, PATH), ""))

    def _update_game(self, game: QTreeWidgetItem) -> None:
        """O cartucho do jogo enche conforme os arquivos dele vão."""
        statuses = [game.child(i).text(3) for i in range(game.childCount())]
        paths = [Path(game.child(i).data(0, PATH)) for i in range(game.childCount())]
        sizes = [max(self.sizes.get(path) or 0, 1) for path in paths]
        sent = sum(size for size, status in zip(sizes, statuses) if status in ENDED)
        if self.current_path in map(str, paths):
            sent += self.current_sent
        done = sum(status in ENDED for status in statuses)
        share = 1.0 if done == len(statuses) else min(sent / sum(sizes), 0.99)
        game.setData(0, SHARE, share)
        game.setText(3, f"{done} de {len(statuses)}" if 0 < done < len(statuses) else "")

    def describe(self, item: QTreeWidgetItem) -> Row:
        """O que a lista desenha em cada linha."""
        if item.data(0, PATH):
            status = item.text(3)
            shown = "" if status == PENDING else status[:1].upper() + status[1:]
            return Row(
                item.text(0), item.text(1)[:1].upper() + item.text(1)[1:], shown, color_of(status), item.text(2), child=True
            )
        files = [item.child(i) for i in range(item.childCount())]
        # O jogo mostra o que mais importa: o erro, o que está indo, ou quantos já foram.
        trouble = next((f for f in files if f.text(3) in TROUBLE), None)
        moving = next((f for f in files if f.text(3).startswith((SENDING, FINISHING, RETRYING))), None)
        common = {f.text(3) for f in files}
        if speaker := trouble or moving:
            status = speaker.text(3)
        else:
            status = item.text(3) or (common.pop() if len(common) == 1 else "")
        problem = self.problems.get(trouble.data(0, PATH), "") if trouble else ""
        color, detail = color_of(status), problem or item.text(1)
        if status in ("", PENDING):
            # Ainda dá tempo de saber: num sistema mais antigo o DBI recusa depois de receber tudo.
            waiting = (self.generations.get(Path(f.data(0, PATH)), 0) for f in files if f.text(3) == PENDING)
            mine = self.main.connection.system
            needed = system_needed(max(waiting, default=0), mine)
            status = ""
            if needed and mine:
                status, color = f"Precisa do sistema {needed}", ATTENTION
                detail = f"{detail}. O seu Switch está no {mine}"
            elif needed:
                status, color = f"Sistema {needed}", MUTED
        return Row(
            title=item.text(0),
            detail=detail,
            status=status[:1].upper() + status[1:],
            status_color=color,
            size=item.text(2),
            share=item.data(0, SHARE) or 0.0,
            problem=trouble is not None,
            open=item.isExpanded() if len(files) > 1 else None,
        )

    def _counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for row in self.rows.values():
            counts[row.text(3)] = counts.get(row.text(3), 0) + 1
        return counts

    def _update_summary(self) -> None:
        if not self.files:
            self.pending_size = 0
            self.summary.setText("")
            if not self.running:
                self._show_now("", "")
                self.progress.set_segments([])
                self.progress.setValue(0)
            return
        pending = [f for f in self.files if self.rows[str(f)].text(3) == PENDING]
        self.pending_size = size = sum(self.sizes.get(f) or 0 for f in pending)
        counts = self._counts()
        parts = [plural(self.tree.topLevelItemCount(), "jogo")]
        if pending:
            parts.append(f"{len(pending)} {'na fila' if self.running else 'para instalar'}, {human_size(size)}")
        if trouble := sum(counts.get(status, 0) for status in TROUBLE):
            parts.append(f"{trouble} com erro")
        if stopped := counts.get(STOPPED):
            parts.append(plural(stopped, "parado"))
        if len(parts) == 1:
            parts.append("nada na fila" if self.running else "nada para instalar")
        self.summary.setText(", ".join(parts))
        if self.running:
            return
        if pending:
            self._show_now("", "")  # o resumo lá em cima já diz quanto falta
            self.progress.set_segments([self.sizes.get(f) or 0 for f in pending])
            self.progress.setValue(0)
        elif (counts.get(SKIPPED) or counts.get(NOTED)) and sum(counts.get(s, 0) for s in ENDED) == len(self.files):
            title = "Tudo já foi enviado antes" if counts.get(NOTED) else "Tudo já está no Switch"
            self._show_now(title, "Para mandar outra vez, clique com o botão direito e use Instalar de novo.")

    def _show_now(self, title: str, detail: str, kind: str = "off") -> None:
        self.now_title.tell(title, kind)
        self.progress_label.setText(detail)
        self.quiet = not title and not detail
        self.show_tip()

    def show_tip(self) -> None:
        """Sem nada acontecendo, o pé da tela diz o que falta fazer, ou que não vai caber."""
        if not self.quiet:
            return
        advice, short = self.main.connection.situation()[2], self._short_of_space()
        self.now_title.tell("" if advice or not short else "Pode não caber tudo", "bad" if short and not advice else "off")
        self.progress_label.setText(advice or short)

    def _short_of_space(self) -> str:
        """Um NSZ ocupa ainda mais depois de instalado, então isto é o mínimo que falta."""
        free = self.main.connection.free_space
        if not free or self.pending_size <= free:
            return ""
        return f"A fila tem {human_size(self.pending_size)} e só há {human_size(free)} livres no Switch."

    def _update_buttons(self) -> None:
        counts = self._counts()
        pending = counts.get(PENDING, 0)
        repeat = sum(counts.get(status, 0) for status in TO_REPEAT)
        self.act_remove.setEnabled(bool(self.tree.selectedItems()))
        self.act_clear.setEnabled(bool(self.files))
        self.act_stop.setVisible(self.running)
        self.act_retry.setText("Tentar de novo" if counts.get(FAILED) or counts.get(COPIED) else "Continuar")
        self.act_retry.setVisible(not self.running and repeat > 0)
        self.act_install.setVisible(not self.running and not repeat)
        self.act_install.setEnabled(pending > 0)

    # ------------------------------------------------------------------
    # Rodar a fila
    # ------------------------------------------------------------------
    def start(self, files: Optional[list[Path]] = None) -> None:
        if self.running:
            return
        cable = self.main.connection.uses_cable
        who = self.main.using_switch(self)
        if who:
            self.banner.show_text(f"{who} ainda está usando o Switch. Espere ela terminar.", "bad")
            return
        if not cable and not self.main.host():
            self.main.open_connection()
            self.main.host_edit.setFocus()
            self.banner.show_text("Falta o IP do Switch. Coloque ali em cima, use Procurar ou mande pelo cabo USB.", "bad")
            return
        state = self.state()
        if files is None:
            files = [f for f in self.files if self.rows[str(f)].text(3) == PENDING]
        files = self._without_refused([f for f in files if not state.is_done(f, self.sizes.get(f))])
        if not files:
            return
        self.main.save_config()
        self.running = True
        self.stop_flag.clear()
        for file in files:
            self.run_status[str(file)] = PENDING
            self.problems.pop(str(file), None)
        self.done_bytes = self.current_sent = 0
        self.current_path = ""
        self.started_at = time.monotonic()
        self.rate.reset()
        self.minute.reset()
        self.told_slow = False
        self.followed = ""
        self.banner.hide()
        self.resume_bar.hide()
        self.queue = files
        self.saved_queue.save(files)
        self.live, self.live_state = LiveQueue(files), state
        self.set_running_ui(True)
        self.last_move = None
        self.still_timer.start()
        self.refresh_tree()
        self._set_total([self.sizes.get(f) or 0 for f in files])
        self._show_now("Falando com o Switch", "")
        self.main.sounds.play("start")
        # A thread não toca nos campos da janela: leva os valores prontos.
        wait = self.wait.value() * 60
        find = self._connector(cable, wait)
        threading.Thread(
            target=self._work, args=(self.live, find, state, self.retries.value(), wait),
            daemon=True, name="cartucho-install",
        ).start()

    def _connector(self, cable: bool, wait: float) -> Callable[[], Optional[Transport]]:
        events = connect.Events(
            log=self.signals.log.emit,
            waiting=self.signals.waiting.emit,
            host_found=self.signals.host_found.emit,
        )
        stop = self.stop_flag.is_set
        if cable:
            return partial(connect.by_cable, transport=self.make_cable(), wait=wait, should_stop=stop, events=events)
        return partial(
            connect.by_network, self.main.host(), self.port.value(), wait, self.main.discover, stop, events
        )

    def make_cable(self) -> MtpTransport:
        return MtpTransport(self.main.connection.destination.value())

    def _work(self, live: LiveQueue, find: Callable, state: InstallState, retries: int, wait: float) -> None:
        signals = self.signals
        try:
            # O PC não pode dormir no meio da madrugada. O pedido vale para a
            # thread que chama, por isso fica aqui dentro.
            with keep_awake():
                transport = find()
                if transport is None:
                    signals.done.emit("Parado antes de começar.")
                    return
                report = run_queue(
                    live,
                    transport,
                    state=state,
                    retries=retries,
                    progress_factory=self._progress_for,
                    on_status=lambda _index, file, text: signals.status.emit(str(file), text),
                    should_stop=self.stop_flag.is_set,
                    log=signals.log.emit,
                    history=self.history,
                    reconnect_wait=wait,
                    on_warning=signals.warning.emit,
                    on_problem=lambda file, reason: signals.problem.emit(str(file), reason),
                )
            signals.done.emit(report)
        except CartuchoError as exc:
            signals.done.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - mostrar qualquer falha na janela
            signals.done.emit(f"Erro inesperado: {exc}")

    def _progress_for(self, _index: int, _total: int, file: Path) -> Callable[[int, int], None]:
        path, last = str(file), [0.0]

        def callback(sent: int, total: int) -> None:
            now = time.monotonic()
            if sent >= total or now - last[0] > PROGRESS_INTERVAL:
                last[0] = now
                self.signals.progress.emit(path, sent, total)

        return callback

    def stop(self) -> None:
        self.stop_flag.set()
        self.act_stop.setEnabled(False)
        self.last_move = None
        self._show_now("Parando", "")

    def retry_failed(self) -> None:
        """Manda de novo o que falhou ou parou, e o que entrou na fila depois."""
        self.start([f for f in self.files if self.rows[str(f)].text(3) in (PENDING, *TO_REPEAT)])

    def sync_live(self) -> None:
        """Passa para a fila que está rodando o que você mudou na lista."""
        if not self.running or self.live is None:
            return
        state, current = self.state(), self.live.current
        pending = [f for f in self.files if f != current and self._status_of(f, state) == PENDING]
        self.live.set_pending(pending)
        self._save_rest()
        # A barra de progresso passa a contar o que entrou ou saiu.
        waiting = set(pending)
        counted = (SENT, FAILED, SENDING, RETRYING, FINISHING)
        in_run = [
            f for f in self.files if f == current or f in waiting or self.run_status.get(str(f)) in counted
        ]
        self._set_total([self.sizes.get(f) or 0 for f in in_run])

    def _save_rest(self) -> None:
        """Guarda o que ainda falta, para continuar se o app fechar."""
        state = self.state()
        self.queue = [
            f for f in self.files
            if self.run_status.get(str(f)) not in ENDED and not state.is_done(f, self.sizes.get(f))
        ]
        self.saved_queue.save(self.queue)

    def _without_refused(self, files: list[Path]) -> list[Path]:
        """Pergunta antes de mandar o que o Switch não tem como abrir, e devolve o que é para mandar."""
        mine = self.main.connection.system
        refused = [f for f in files if mine and system_needed(self.generations.get(f, 0), mine)]
        if not refused:
            return files
        needed = system_needed(max(self.generations[f] for f in refused), mine)
        names = list(dict.fromkeys(game_title(f) for f in refused))
        others = [f for f in files if f not in refused]
        options = ["Instalar só os outros"] if others else []
        rest = f" e mais {len(names) - 3}" if len(names) > 3 else ""
        which = "P" if len(names) == 1 else f"{', '.join(names[:3])}{rest}. O mais exigente p"
        answer = choose(
            self, f"{names[0]} precisa de um sistema mais novo" if len(names) == 1
            else f"{len(names)} jogos precisam de um sistema mais novo",
            f"{which}ede o sistema {needed}, e o seu Switch está no {mine}. O DBI deve recusar depois de receber tudo.",
            [*options, "Enviar mesmo assim"], "Cancelar",
        )
        return [] if answer < 0 else others if answer < len(options) else files

    def set_running_ui(self, running: bool) -> None:
        # Adicionar e remover jogos continua liberado durante o envio.
        for widget in (self.skip_installed, self.port, self.wait, self.retries):
            widget.setEnabled(not running)
        self.act_stop.setEnabled(running)
        self.main.connection.set_locked(running)
        self.main.update_locks()
        self._update_buttons()

    # ------------------------------------------------------------------
    # Avisos da thread da fila
    # ------------------------------------------------------------------
    def on_waiting(self, text: str) -> None:
        self._show_now("Esperando o Switch", text)
        self.main.connection.set_waiting(True)

    def on_problem(self, path: str, reason: str) -> None:
        self.problems[path] = reason
        if self.running:
            self.last_move = None
            self._show_now("A conexão caiu, esperando o Switch voltar", reason, "bad")
            self.main.sounds.play("attention")
            self.main.connection.set_waiting(True, dropped=True)

    def on_status(self, path: str, text: str) -> None:
        self.run_status[path] = text
        size = self.sizes.get(Path(path)) or 0
        if text in (SENDING, RETRYING):
            self.current_path, self.current_sent = path, 0
            self._moved()
            self.main.connection.set_waiting(False)
        elif path == self.current_path or text == FAILED:
            self.current_path, self.current_sent = "", 0
            self.last_move = None
            if text in (SENT, FAILED):
                self.done_bytes += size
            if text == SENT:
                self._save_rest()
        row = self.rows.get(path)
        if row is None:
            return
        self._set_status(row, text)
        self._update_game(row.parent())
        self._update_summary()
        self._show_total()
        if text == SENDING:
            self._follow(row.parent())
            self.now_title.tell(f"Enviando {row.text(0)}")

    def _follow(self, game: QTreeWidgetItem) -> None:
        """Leva a lista ao jogo atual, menos se você rolou para ver outra parte."""
        before, self.followed = self.followed, game.text(0)
        if before == self.followed:
            return
        last = next((g for g in self._games() if g.text(0) == before), None)
        if last is None or self.tree.viewport().rect().intersects(self.tree.visualItemRect(last)):
            self.tree.scrollToItem(game)

    def on_progress(self, path: str, sent: int, total: int) -> None:
        row = self.rows.get(path)
        if row is None or not total:
            return
        self.rate.add(time.monotonic(), sent)
        self.current_path, self.current_sent = path, sent
        self._moved()
        if sent and not self.main.connection.uses_cable:
            self.main.mark_connected()
        self._show_total()
        if sent >= total:
            # Tudo saiu do PC, mas o Switch ainda está gravando.
            self.last_move = None
            self._set_status(row, FINISHING)
            self._update_game(row.parent())
            self._show_now(
                f"Finalizando no Switch: {row.text(0)}",
                "O DBI está terminando. Se ele não responder, confiro no Switch se o jogo entrou.",
            )
            return
        row.setText(3, f"{SENDING} {sent * 100 // total}%")
        self._update_game(row.parent())
        self.now_title.tell(f"Enviando {row.text(0)}")
        parts = [f"{human_size(sent)} de {human_size(total)}"]
        speed = self.rate.speed
        if speed and self.main.connection.uses_cable and speed < 2 * FINAL_SPEED and (
            total - sent <= LONGEST_FINAL * FINAL_SPEED
        ):
            # O final vai devagar de propósito: não é a velocidade do cabo.
            self.progress_label.setText(f"{parts[0]}   o DBI está gravando o que já recebeu")
            return
        if speed:
            parts.append(f"{human_size(speed)}/s")
            left = self.rate.eta(self.total_bytes - self.done_bytes - sent)
            if left is not None:
                end = time.strftime("%H:%M", time.localtime(time.time() + left))
                parts.append(f"faltam {human_duration(left)}, termina às {end}")
        self.progress_label.setText("   ".join(parts))
        self._tell_if_slow(sent)

    def _moved(self) -> None:
        self.last_move, self.told_stopped = time.monotonic(), False

    def _tell_if_stopped(self) -> None:
        """Um DBI travado não dá erro na hora: o Windows leva mais de um minuto para desistir."""
        still = 0.0 if self.last_move is None else time.monotonic() - self.last_move
        if not self.running or still < STOPPED_AFTER:
            return
        if not self.told_stopped:
            self.told_stopped = True
            name = Path(self.current_path).name
            self.main.log(f"{name}: o Switch parou de receber em {human_size(self.current_sent)}.")
            self.main.sounds.play("attention")
        self._show_now(
            "O Switch parou de receber",
            f"Nada andou há {human_duration(still)}. Se a tela do DBI também parou, "
            "use Parar, abra o DBI de novo e continue.",
            "bad",
        )

    def _tell_if_slow(self, sent: int) -> None:
        """Avisa uma vez por fila, sem tomar o lugar de um aviso mais sério."""
        self.minute.add(time.monotonic(), sent)
        speed, cable = self.minute.speed, self.main.connection.uses_cable
        if self.told_slow or not speed or speed >= (SLOW_CABLE if cable else SLOW_NETWORK):
            return
        if not self.banner.isHidden():
            return
        self.told_slow = True
        now = f"{human_size(speed)}/s"
        self.main.log(f"Envio lento {'pelo cabo' if cable else 'pela rede'}: {now} no último minuto.")
        if not cable:
            tip = "Deixe o Switch perto do roteador, use o Wi-Fi de 5 GHz ou mande pelo cabo USB."
        else:
            tip = "Na próxima fila, tente outra porta USB ou outro cabo e abra o DBI por dentro de um jogo, segurando R."
        self.banner.show_text(f"O envio está lento ({now}), mas segue normal. {tip}", "info")

    def _set_total(self, sizes: list[int]) -> None:
        self.total_bytes = sum(sizes)
        self.progress.set_segments(sizes)
        self._show_total()

    def _show_total(self) -> None:
        if not self.running or not self.total_bytes:
            return
        value = min((self.done_bytes + self.current_sent) * 1000 // self.total_bytes, 1000)
        if value != self.progress.value():
            self.progress.setValue(value)
            self._taskbar().show(value, 1000)

    def _taskbar(self) -> taskbar.Taskbar:
        if self.taskbar is None:
            real_window = QApplication.platformName() == "windows"
            self.taskbar = taskbar.Taskbar(int(self.main.winId()) if real_window else None)
        return self.taskbar

    def on_done(self, result: "InstallReport | str") -> None:
        self.running = False
        self.still_timer.stop()
        self.last_move = None
        self.live = None
        self.current_path, self.current_sent = "", 0
        if isinstance(result, str):
            for file in self.queue:
                if self.run_status.get(str(file)) == PENDING:
                    self.run_status.pop(str(file))
        self._save_rest_after(result)
        self.set_running_ui(False)
        self.refresh_tree()
        self.main.history_page.reload_if_open()
        self._report(result)
        QApplication.alert(self.main)

    def _save_rest_after(self, result: "InstallReport | str") -> None:
        if isinstance(result, str):
            self.saved_queue.save(self.queue)
        elif result.stopped or result.failed or result.copied:
            self._save_rest()
        else:
            self.saved_queue.clear()

    def _report(self, result: "InstallReport | str") -> None:
        """Conta como a fila terminou."""
        attention = True
        if isinstance(result, str):
            self._show_now("A fila parou", result, "bad")
        elif result.copied:
            self.banner.show_text(
                f"{result.copied[0].name} foi só copiado para o cartão SD, não instalado, e a fila parou. "
                f"Em Opções, use a porta {DBI_INSTALL_PORT}. O arquivo continua no SD e pode ser apagado.",
                "bad",
            )
            self._show_now("Essa porta só copia arquivos", "")
        elif result.stopped:
            attention = False
            sent = plural(len(result.installed), "arquivo enviado", "arquivos enviados")
            self._show_now("Fila parada", f"{sent}. O jogo cortado vai inteiro de novo.")
        elif result.failed:
            file, reason = result.failed[0]
            self._show_now(
                f"{len(result.failed)} com erro, {plural(len(result.installed), 'enviado')}", f"{file.name}: {reason}", "bad"
            )
        else:
            attention = False
            self.progress.setValue(1000)
            took = human_duration(time.monotonic() - self.started_at)
            size = human_size(sum(self.sizes.get(f) or 0 for f in result.installed))
            sent = plural(len(result.installed), "arquivo enviado", "arquivos enviados")
            self._show_now(f"Pronto! {sent}", f"{size} em {took}. Confira a instalação na tela do DBI.")
        self._taskbar().state(taskbar.ERROR if attention else taskbar.NONE)
        if attention:
            self.main.sounds.play("attention")
        elif not isinstance(result, str) and not result.stopped:
            self.main.sounds.play("done")
