"""Tela Saves: copia os saves do Switch para o PC e troca um deles por outro."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Optional

from PySide6.QtCore import QObject, QPoint, QStandardPaths, Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QLineEdit, QMenu, QStackedWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from .. import mtp
from ..client import CartuchoError, StoppedError
from ..power import keep_awake
from ..saves import BrokenSave, Extracted, Save, SaveStore, Swap, extract, prepare, swap
from ..settings import CABLE
from ..text import human_size, plural
from .page import Page
from .pick import pick_items
from .rows import Row, RowTree
from .shell import MenuButton
from .theme import MUTED
from .widgets import DropFrame, action, background, button, choose, label

if TYPE_CHECKING:
    from .window import MainWindow

PROGRESS_INTERVAL = 0.05
READING, EXTRACTING, COMPARING, SWAPPING = "lendo", "extraindo", "comparando", "injetando"
IDLE = "Escolha um save para trocar, ou extraia todos para o PC."


def _short(path: Path) -> str:
    """O caminho a partir da pasta do usuário, que é o que muda de um para outro."""
    try:
        return str(path.relative_to(Path.home()))
    except ValueError:
        return str(path)


class SaveSignals(QObject):
    progress = Signal(str, object, object)  # texto, feitos e total


class SavesPage(Page):
    task = ""  # o que está fazendo com o Switch agora

    def __init__(self, window: "MainWindow"):
        super().__init__("Saves")
        self.main = window
        self.backend: Any = None
        self.saves: list[Save] = []
        self.loaded = False
        self.problem = ""  # por que a lista não abriu
        self.stop_flag = threading.Event()
        self.last_progress = 0.0
        self.signals = SaveSignals()
        self.signals.progress.connect(self.on_progress)

        self.act_extract = action(self, "Extrair todos", self.extract)
        self.act_stop = action(self, "Parar", self.stop, stops=True)
        self.act_inject = action(self, "Injetar save", self.inject)
        self.act_open = action(self, "Abrir a pasta dos saves", self.open_folder)
        self.act_folder = action(self, "Mudar a pasta dos saves", self.pick_folder)
        self.act_stop.setVisible(False)
        self.main_button.offer([self.act_stop, self.act_extract])
        self.btn_inject = button("Injetar save", tip="Troca o save escolhido por um que está no PC")
        self.btn_inject.clicked.connect(self.act_inject.trigger)
        self.act_inject.changed.connect(lambda: self.btn_inject.setEnabled(self.act_inject.isEnabled()))
        self.foot_row.insertWidget(self.foot_row.count() - 1, self.btn_inject, alignment=Qt.AlignVCenter)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtrar")
        self.search.setAccessibleName("Filtrar por jogo ou usuário")
        self.search.setToolTip("Por jogo ou usuário")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(170)
        self.search.textChanged.connect(self.apply_filter)
        self.btn_refresh = button("", "refresh", tip="Ler de novo (F5)")
        self.btn_refresh.setObjectName("quiet")
        self.btn_refresh.clicked.connect(self.read_list)
        QShortcut(QKeySequence(Qt.Key_F5), self, self.read_list)
        self.corner.addWidget(self.search)
        self.corner.addSpacing(6)
        self.corner.addWidget(self.btn_refresh)
        self.corner.addWidget(MenuButton("folder", "Pasta dos saves no PC", [self.act_open, self.act_folder]))

        self.table = RowTree(4, self.describe, "Saves do Switch")
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.open_menu)
        self.table.itemSelectionChanged.connect(self._show_choice)
        self.drop = DropFrame()
        self.drop.dropped.connect(self.on_drop)
        inside = QVBoxLayout(self.drop)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.addWidget(self.table)
        self.hint = label("", "hint", wrap=True)
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setMinimumWidth(340)
        self.btn_hint = button("")
        self.btn_hint.clicked.connect(self._on_hint)
        empty = QWidget()
        column = QVBoxLayout(empty)
        column.setAlignment(Qt.AlignCenter)
        column.setSpacing(14)
        column.addWidget(self.hint)
        column.addWidget(self.btn_hint, alignment=Qt.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(empty)
        self.stack.addWidget(self.drop)
        self.add_list(self.stack)
        self.on_connection()

    @staticmethod
    def describe(item: QTreeWidgetItem) -> Row:
        return Row(
            title=item.text(0), detail=item.text(1), status=item.text(2), status_color=MUTED, size=item.text(3)
        )

    def closing(self) -> tuple[str, str]:
        """O que avisar se fecharem a janela agora."""
        if self.task == SWAPPING:
            return (
                "O save ainda está sendo trocado",
                "Leva alguns segundos. Se fechar agora, ele pode ficar incompleto no Switch. "
                f"O anterior fica em {self.folder()}.",
            )
        return "Ainda há saves saindo do Switch", "Os que já saíram inteiros ficam no PC."

    # --- Situação --------------------------------------------------------
    @property
    def busy(self) -> bool:
        return bool(self.task)

    @property
    def working(self) -> bool:
        return self.task in (EXTRACTING, SWAPPING)

    def _tell(self, title: str, note: str, kind: str = "off", path: Optional[Path] = None) -> None:
        """``path`` vai no fim da frase, cortado no meio se não couber. Inteiro, aparece ao passar o mouse."""
        self.now.tell(title, kind)
        if path is not None:
            metrics = self.note.fontMetrics()
            room = max(self.note.width() - metrics.horizontalAdvance(f"{note} ") - 4, 160)
            note = f"{note} {metrics.elidedText(_short(path), Qt.ElideMiddle, room)}"
        self.note.setText(note)
        self.note.setToolTip(str(path) if path else "")

    def on_connection(self) -> None:
        """O Switch entrou ou saiu do cabo, ou trocaram o caminho."""
        if not self.main.connection.cable_open:
            if self.loaded or self.problem:
                self.loaded, self.problem = False, ""
                self._fill([])
            self._show_empty()
        elif self.isVisible():
            self.open_list()

    def open_list(self) -> None:
        """Ao abrir a tela, os saves já aparecem."""
        if not self.main.connection.cable_open:
            self._show_empty()
        elif not self.loaded and not self.problem and not self.main.using_switch():
            self.read_list()

    def _show_empty(self) -> None:
        """Sem a lista, a tela diz o que falta para ela aparecer."""
        panel, offer = self.main.connection, ""
        if not mtp.AVAILABLE:
            text = "Os saves só aparecem pelo cabo USB, que por enquanto só funciona no Windows."
        elif not panel.uses_cable:
            text, offer = "O DBI só mostra os saves pelo cabo USB.", "Usar o cabo USB"
        elif not panel.cable_open:
            text = f"Os saves aparecem aqui quando o Switch estiver no cabo.\n\n{panel.situation()[2]}"
        elif self.problem:
            text, offer = self.problem, "Tentar de novo"
        else:
            text = "Lendo os saves do Switch" if not self.loaded else "O Switch não tem nenhum save."
        self.hint.setText(text)
        self.btn_hint.setText(offer)
        self.btn_hint.setVisible(bool(offer))
        self.stack.setCurrentIndex(1 if self.saves else 0)
        self.update_lock()

    def _on_hint(self) -> None:
        if self.main.connection.uses_cable:
            self.read_list()
        else:
            self.main.connection.method.choose(CABLE)

    def update_lock(self) -> None:
        """Liga e desliga os botões. O DBI não atende duas coisas de uma vez."""
        who = self.main.using_switch(self)
        free = not self.busy and not who
        for widget in (self.search, self.btn_refresh):
            widget.setVisible(bool(self.saves))
        self.btn_refresh.setEnabled(free)
        self.btn_hint.setEnabled(free)
        self.btn_inject.setVisible(bool(self.saves))
        self.act_stop.setVisible(self.task == EXTRACTING)
        self.act_extract.setVisible(self.task != EXTRACTING)
        self.act_extract.setEnabled(free and bool(self.chosen()))
        self.act_inject.setEnabled(free and len(self.selected()) == 1)
        self.act_folder.setEnabled(not self.busy)
        self._show_percent()
        if who and not self.busy:
            self._tell("", f"{who} está usando a conexão com o DBI. Espere ela terminar.")
        elif "está usando a conexão" in self.note.text():
            self._show_choice()

    # --- Lista -----------------------------------------------------------
    def read_list(self, after: Optional[tuple] = None) -> None:
        """``after`` é o que dizer no pé quando a lista chegar."""
        if not self.main.connection.cable_open:
            return

        def work() -> list[Save]:
            with SaveStore(self.backend) as store:
                return store.list()

        def then(saves: list[Save]) -> None:
            self.loaded, self.problem = True, ""
            self._fill(saves)
            self._show_empty()
            if isinstance(after, tuple):
                self._tell(*after)

        def failed(reason: str) -> None:
            self.problem = reason
            self._fill([])
            self._show_empty()

        self._run(READING, "Lendo os saves do Switch", work, then, failed)

    def _fill(self, saves: list[Save]) -> None:
        kept = {(s.game, s.owner, s.installed) for s in self.selected()}
        self.saves = saves
        rows = []
        for save in saves:
            size = human_size(save.size) if save.files else "vazio"
            row = QTreeWidgetItem([save.game, save.owner_name, "" if save.installed else "Não instalado", size])
            row.setData(0, Qt.UserRole, save)
            rows.append(row)
        self.table.blockSignals(True)
        self.table.clear()
        self.table.addTopLevelItems(rows)
        for row, save in zip(rows, saves):
            row.setSelected((save.game, save.owner, save.installed) in kept)
        self.table.blockSignals(False)
        self.summary.setText(
            f"{plural(len(saves), 'save')}, {human_size(sum(s.size for s in saves))}" if saves
            else "Extraia os saves do Switch ou injete um que está no PC."
        )
        self.apply_filter()

    def apply_filter(self) -> None:
        wanted = self.search.text().strip().lower()
        for index in range(self.table.topLevelItemCount()):
            row = self.table.topLevelItem(index)
            hidden = bool(wanted) and wanted not in f"{row.text(0)} {row.text(1)} {row.text(2)}".lower()
            row.setHidden(hidden)
            if hidden:
                row.setSelected(False)  # o que não aparece não é trocado nem extraído
        self._show_choice()

    def selected(self) -> list[Save]:
        return [row.data(0, Qt.UserRole) for row in self.table.selectedItems()]

    def chosen(self) -> list[Save]:
        """Os escolhidos ou, sem escolher nenhum, os que aparecem na lista."""
        rows = map(self.table.topLevelItem, range(self.table.topLevelItemCount()))
        return self.selected() or [row.data(0, Qt.UserRole) for row in rows if not row.isHidden()]

    def _show_choice(self) -> None:
        selected, everyone = self.selected(), self.chosen()
        if selected or len(everyone) != len(self.saves):
            self.act_extract.setText("Extrair" if len(everyone) < 2 else f"Extrair {len(everyone)}")
        else:
            self.act_extract.setText("Extrair todos")
        if not self.busy:
            size = human_size(sum(save.size for save in selected))
            if len(selected) == 1:
                save = selected[0]
                self._tell(save.game, f"{save.owner_name}, {plural(save.files, 'arquivo')}, {size}")
            elif selected:
                self._tell(f"{len(selected)} saves", size)
            else:
                self._tell("", IDLE if self.saves else "")
        self.update_lock()

    def open_menu(self, position: QPoint) -> None:
        if self.table.itemAt(position):
            menu = QMenu(self)
            menu.addActions([self.act_extract, self.act_inject])
            menu.exec(self.table.viewport().mapToGlobal(position))
            menu.deleteLater()

    # --- Trabalho com o Switch -------------------------------------------
    def _run(
        self, task: str, text: str, work: Callable[[], Any], then: Callable[[Any], None],
        failed: Optional[Callable[[str], None]] = None,
    ) -> None:
        if self.busy or self.main.using_switch(self):
            return
        self.task = task
        self.last_progress = 0.0
        self.progress.setValue(0)
        self._tell("", text)
        self.main.update_locks()

        def awake() -> Any:
            with keep_awake():
                return work()

        def done(result: Any, error: Optional[Exception]) -> None:
            self.task = ""
            self.main.update_locks()
            if error is None:
                then(result)
            elif isinstance(error, StoppedError):
                self._tell("", "Extração parada. Os saves que já tinham saído inteiros ficaram no PC.")
            else:
                reason = str(error) if isinstance(error, CartuchoError) else f"Erro inesperado: {error}"
                self.main.log(f"Saves, {task}: {reason}")
                (failed or (lambda why: self._tell("Não deu certo", why, "bad")))(reason)

        background(self, awake, done)

    def on_progress(self, text: str, done: int, total: int) -> None:
        if self.working:
            self.note.setText(text)
            self.progress.setValue(int(1000 * min(done / total, 1)) if total else 0)

    def _report(self, text: str, done: int, total: int) -> None:
        """Vem da thread do trabalho, um aviso por arquivo: nem todos precisam chegar na tela."""
        now = time.monotonic()
        if now - self.last_progress > PROGRESS_INTERVAL or done in (0, total):
            self.last_progress = now
            self.signals.progress.emit(text, done, total)

    # --- Extrair ---------------------------------------------------------
    def folder(self) -> Path:
        chosen = self.main.config["saves_folder"]
        documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        return Path(chosen) if chosen else Path(documents) / "Cartucho" / "Saves"

    def open_folder(self) -> None:
        folder = self.folder()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._tell("Não consegui abrir a pasta", str(exc.strerror or exc), "bad")
            return
        self._show_folder(folder)

    @staticmethod
    def _show_folder(folder: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def pick_folder(self) -> None:
        name = QFileDialog.getExistingDirectory(self, "Escolha onde guardar os saves", str(self.folder()))
        if name:
            self.main.config["saves_folder"] = name
            self.main.save_config()
            self._tell("", "Os próximos saves vão para", path=Path(name))

    def extract(self) -> None:
        saves, base = self.chosen(), self.folder()
        if not saves:
            return
        self.stop_flag.clear()
        self.progress.set_segments([save.size for save in saves])

        def work() -> Extracted:
            return extract(saves, base, self._report, self.stop_flag.is_set, self.backend)

        def then(result: Extracted) -> None:
            self.progress.setValue(1000)
            folders = result.folders
            where = folders[0] if len(folders) == 1 else base
            if result.failed:
                save, reason = result.failed[0]
                more = f" E mais {len(result.failed) - 1}." if len(result.failed) > 1 else ""
                self.main.sounds.play("attention")
                self._tell(
                    f"{plural(len(result.failed), 'save não saiu', 'saves não saíram')}, {len(folders)} extraídos",
                    f"{save.game}, {save.owner_name}: {reason}{more}", "bad",
                )
                return
            self.main.sounds.play("done")
            self._tell(plural(len(folders), "save extraído", "saves extraídos"), "Em", path=where)

        self._run(EXTRACTING, "Extraindo", work, then)

    def stop(self) -> None:
        self.stop_flag.set()
        self.note.setText("Parando")

    # --- Injetar ---------------------------------------------------------
    def inject(self) -> None:
        if len(self.selected()) == 1:
            paths = pick_items(self, "Escolha a pasta do save, o .zip ou os arquivos dele")
            if paths:
                self.compare([Path(path) for path in paths])

    def on_drop(self, paths: list[str], at: Optional[QPoint] = None) -> None:
        """Soltar em cima de um save é escolher ele."""
        under = self.table.itemAt(at or self.table.viewport().mapFromGlobal(QCursor.pos()))
        if self.busy:
            return
        if under is not None:
            self.table.clearSelection()
            under.setSelected(True)
        if under is None or not self.act_inject.isEnabled():
            self._tell("", "Solte em cima do save que vai ser trocado.")
            return
        self.compare([Path(path) for path in paths])

    def compare(self, paths: list[Path]) -> None:
        save = self.selected()[0]

        def failed(reason: str) -> None:
            self._tell("Nada foi trocado", reason, "bad")

        self._run(COMPARING, "Comparando com o save do Switch", lambda: prepare(save, paths, self.backend), self.confirm, failed)

    def confirm(self, plan: Swap) -> None:
        save, new = plan.save, plan.new
        lines = [] if plan.familiar or not save.files else [
            "Atenção: nenhum arquivo tem o mesmo nome dos que estão no Switch. Este save pode ser de outro jogo."
        ]
        verb = "Entra" if len(new.files) == 1 else "Entram"
        lines.append(f"{verb} {plural(len(new.files), 'arquivo')} ({human_size(new.size)}) no save de {save.owner_name}.")
        options = ["Injetar"]
        if plan.leftover:
            names = ", ".join(plan.leftover[:3]) + (f" e mais {len(plan.leftover) - 3}" if len(plan.leftover) > 3 else "")
            lines.append(f"O save atual também tem {names}, que o novo não tem.")
            options = ["Trocar o save inteiro", "Manter esses arquivos"]
        lines.append("Antes, o save atual é guardado no PC. Se o jogo estiver aberto no Switch, feche ele agora.")
        answer = choose(self, f"Trocar o save de {save.game}?", "\n\n".join(lines), options, "Cancelar")
        if answer < 0:
            plan.close()
            self._tell("", "Nada foi trocado.")
            return
        self._swap(plan, keep=answer == 1)

    def _swap(self, plan: Swap, keep: bool) -> None:
        base = self.folder()
        broken: list[BrokenSave] = []
        self.progress.set_segments([1])

        def work() -> Path:
            try:
                return swap(plan, base, keep, self._report, self.backend)
            except BrokenSave as exc:
                broken.append(exc)
                raise
            finally:
                plan.close()

        def then(backup: Path) -> None:
            self.progress.setValue(1000)
            self.main.sounds.play("done")
            self.main.log(f"Save injetado em {plan.save.game} ({plan.save.owner_name}). O anterior está em {backup}")
            self.read_list(after=("Save injetado e conferido", "O anterior ficou em", "off", backup))

        def failed(reason: str) -> None:
            self.main.sounds.play("attention")
            if broken:
                self._tell("O save pode ter ficado incompleto", "O anterior está em", "bad", broken[0].backup)
                if choose(self, "O save pode ter ficado incompleto", reason, ["Abrir a pasta do anterior"], "Fechar") == 0:
                    self._show_folder(broken[0].backup)
                return
            self._tell("O save não foi trocado", reason, "bad")

        self._run(SWAPPING, "Guardando o save atual no PC", work, then, failed)
