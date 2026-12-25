"""O que toda tela tem: um resumo em cima, o conteúdo no meio, e no pé a situação e a ação."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .rows import ROW_EDGE
from .shell import MainButton, Trail
from .widgets import Line, Progress, label, selectable

SIDE = 18  # margem dos lados da tela


class Page(QWidget):
    """Uma tela.

    ``body`` recebe o conteúdo, já com as margens; com uma lista na tela,
    ``below`` fica embaixo dela. ``main_button`` mostra a ação principal.
    """

    def __init__(self, title: str, subtitle: str = ""):
        super().__init__()
        self.setAccessibleName(title)
        self.progress = Progress(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(SIDE, 0, SIDE - 6, 0)
        head.setSpacing(2)
        self.summary = label(subtitle, "pageSub", wrap=True)
        self.summary.setMinimumHeight(32)
        head.addWidget(self.summary, 1)
        self.corner = QHBoxLayout()
        self.corner.setSpacing(2)
        head.addLayout(self.corner)
        root.addLayout(head)
        root.addSpacing(6)

        self.root = root
        self.body = self._part(SIDE)
        self.wide = self._part(SIDE - ROW_EDGE)
        self.below = self._part(SIDE)
        root.setStretchFactor(self.body, 1)
        root.addWidget(self._build_foot())

    def _part(self, side: int) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setContentsMargins(side, 0, side, 0)
        layout.setSpacing(0)
        self.root.addLayout(layout)
        return layout

    def add_list(self, widget: QWidget) -> None:
        """Uma lista: o desenho dela alinha com o resumo, e o destaque da linha passa um pouco."""
        self.wide.addWidget(widget)
        self.root.setStretchFactor(self.body, 0)
        self.root.setStretchFactor(self.wide, 1)

    def _build_foot(self) -> QWidget:
        foot = QWidget()
        foot.setMinimumHeight(74)
        layout = QVBoxLayout(foot)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(0)
        self.trail = Trail(self.progress)
        layout.addWidget(self.trail)
        self.foot_row = row = QHBoxLayout()
        row.setContentsMargins(SIDE, 12, SIDE, 14)
        row.setSpacing(14)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        self.now = Line("nowTitle")
        self.note = label("", "note", wrap=True)
        selectable(self.note)
        texts.addStretch()
        texts.addWidget(self.now)
        texts.addWidget(self.note)
        texts.addStretch()
        self.now.changed.connect(lambda: self.now.setVisible(bool(self.now.text())))
        self.now.hide()
        row.addLayout(texts, 1)
        self.percent = label("", "percent")
        self.main_button = MainButton()
        self.main_button.synced.connect(self._show_percent)
        self.progress.changed.connect(self._show_percent)
        row.addWidget(self.percent, alignment=Qt.AlignVCenter)
        row.addWidget(self.main_button, alignment=Qt.AlignVCenter)
        layout.addLayout(row, 1)
        self._show_percent()
        return foot

    @property
    def working(self) -> bool:
        """Há um envio andando, para mostrar quanto já foi."""
        return self.main_button.stops

    def _show_percent(self) -> None:
        going = self.working
        self.trail.set_active(going)
        self.percent.setVisible(going)
        self.percent.setText(f"{self.progress.value() // 10}%")
