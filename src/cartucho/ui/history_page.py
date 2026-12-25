"""Tela Histórico: cada arquivo que já foi para o DBI."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QAbstractItemView, QLineEdit, QStackedWidget, QTreeWidgetItem

from ..history import Entry
from ..text import human_duration, human_size, plural
from .page import Page
from .rows import Row, RowTree
from .theme import ATTENTION, MUTED
from .widgets import action, label

if TYPE_CHECKING:
    from .window import MainWindow


def short_date(when: str) -> str:
    """'2026-12-24 18:53:10' -> '24/12/26 18:53'. Texto estranho volta igual."""
    date, _, clock = when.partition(" ")
    parts = date.split("-")
    if len(parts) != 3 or not clock:
        return when[:16]
    return f"{parts[2]}/{parts[1]}/{parts[0][2:]} {clock[:5]}"


def route(entry: Entry) -> str:
    return f"para {entry.host}:{entry.porta}" if entry.porta else f"pelo {entry.host}"  # "cabo USB" não tem porta


class HistoryPage(Page):
    def __init__(self, window: "MainWindow"):
        super().__init__("Histórico")
        self.main = window
        self.detail = self.note
        self.act_open = action(self, "Abrir pasta", self.open_folder)
        self.main_button.setObjectName("")  # aqui não há nada para mandar: sem destaque
        self.main_button.offer([self.act_open])

        self.search = QLineEdit()
        self.search.setPlaceholderText("Filtrar")
        self.search.setAccessibleName("Filtrar por nome ou resultado")
        self.search.setToolTip("Por nome ou resultado")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(170)
        self.search.textChanged.connect(self.apply_filter)
        self.corner.addWidget(self.search)

        self.table = RowTree(5, self.describe, "Histórico de envios")
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.itemSelectionChanged.connect(self.show_detail)
        self.empty = label("Cada jogo que for para o DBI aparece aqui.", "hint")
        self.empty.setAlignment(Qt.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        self.add_list(self.stack)

    @staticmethod
    def describe(item: QTreeWidgetItem) -> Row:
        entry: Entry = item.data(0, Qt.UserRole)
        result = item.text(4)[:1].upper() + item.text(4)[1:]
        return Row(
            title=item.text(1),
            detail=item.text(0),
            status=result,
            status_color=MUTED if entry.ok else ATTENTION,
            size=f"{item.text(2)} em {item.text(3)}",
            share=1.0 if entry.ok else 0.0,
            problem=not entry.ok,
        )

    def reload_if_open(self) -> None:
        """Ao abrir a tela ela lê de novo, então fora dela não precisa."""
        if self.isVisible():
            self.reload()

    def reload(self) -> None:
        entries = self.main.install_page.history.load()
        rows = []
        for entry in entries:
            took = human_duration(entry.segundos)
            if entry.speed:
                took += f", {human_size(entry.speed)}/s"
            row = QTreeWidgetItem(
                [short_date(entry.quando), entry.arquivo, human_size(entry.tamanho), took, entry.resultado]
            )
            row.setData(0, Qt.UserRole, entry)
            rows.append(row)
        self.table.clear()
        self.table.addTopLevelItems(rows)
        self.stack.setCurrentWidget(self.table if entries else self.empty)
        self.search.setVisible(bool(entries))
        failed = sum(not entry.ok for entry in entries)
        text = plural(len(entries), "envio") if entries else ""
        self.summary.setText(f"{text}, {failed} com erro" if failed else text)
        self.apply_filter()
        self.show_detail()

    def apply_filter(self) -> None:
        wanted = self.search.text().strip().lower()
        for index in range(self.table.topLevelItemCount()):
            row = self.table.topLevelItem(index)
            row.setHidden(bool(wanted) and wanted not in f"{row.text(1)} {row.text(4)}".lower())

    def show_detail(self) -> None:
        chosen = self.table.selectedItems()
        if not chosen:
            self.now.tell("")
            self.detail.setText("Clique num envio para ver os detalhes." if self.table.topLevelItemCount() else "")
            return
        entry: Entry = chosen[0].data(0, Qt.UserRole)
        # O caminho fica numa linha só; inteiro, ele aparece ao passar o mouse.
        path = self.detail.fontMetrics().elidedText(entry.caminho, Qt.ElideMiddle, self.detail.width())
        self.detail.setToolTip(entry.caminho)
        sent = f"Envio {route(entry)}, em {plural(entry.tentativas, 'tentativa')}."
        self.now.tell(sent if entry.ok else entry.resultado[:1].upper() + entry.resultado[1:], "off" if entry.ok else "bad")
        self.detail.setText(path if entry.ok else f"{entry.erro}\n{sent}")

    def open_folder(self) -> None:
        path = self.main.install_page.history.path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))
