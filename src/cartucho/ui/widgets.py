"""Peças que mais de uma tela usa."""

from __future__ import annotations

import threading
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QKeySequence, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStyle,
    QStyleOptionButton,
    QWidget,
)

from ..icons import icon, pixmap
from .theme import ATTENTION, INK, MUTED, TEXT, TEXT_STYLES, font


# ----------------------------------------------------------------------
# Trabalho fora da thread da janela
# ----------------------------------------------------------------------
class _Relay(QObject):
    finished = Signal(object, object)


def background(owner: QObject, work: Callable[[], Any], then: Callable[[Any, Optional[Exception]], None]) -> None:
    """Roda ``work`` numa thread e entrega ``then(resultado, erro)`` na janela."""
    relay = _Relay(owner)

    def deliver(result: Any, error: Optional[Exception]) -> None:
        relay.deleteLater()
        then(result, error)

    relay.finished.connect(deliver, Qt.QueuedConnection)

    def target() -> None:
        try:
            outcome = (work(), None)
        except Exception as exc:  # noqa: BLE001 - quem chamou decide o que mostrar
            outcome = (None, exc)
        try:
            relay.finished.emit(*outcome)
        except RuntimeError:
            pass  # a janela fechou antes de terminar

    threading.Thread(target=target, daemon=True).start()


# ----------------------------------------------------------------------
# Textos, botões e ações
# ----------------------------------------------------------------------
def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if name:
        widget.setObjectName(name)
        if name in TEXT_STYLES:
            widget.setFont(font(*TEXT_STYLES[name]))
    widget.setWordWrap(wrap)
    return widget


def selectable(text: QLabel) -> None:
    """Deixa copiar o texto com o mouse, sem um cursor piscando no meio dele."""
    text.setTextInteractionFlags(Qt.TextSelectableByMouse)
    text.setFocusPolicy(Qt.NoFocus)


class Status(QLabel):
    """Um texto que diz como algo está: ``ok``, ``off`` ou ``bad``."""

    changed = Signal()

    def __init__(self, name: str, text: str = "", kind: str = "off", wrap: bool = False):
        super().__init__(text)
        self.setObjectName(name)
        self.setFont(font(*TEXT_STYLES[name]))
        self.setWordWrap(wrap)
        self.kind = kind

    def tell(self, text: str, kind: str = "off") -> None:
        self.setText(text)
        if kind != self.kind:
            self.kind = kind
            self.setProperty("bad", kind == "bad")
            self.style().unpolish(self)
            self.style().polish(self)
        self.changed.emit()


class Line(Status):
    """Um texto de uma linha só: o que não cabe corta no meio, onde os nomes de arquivo menos dizem."""

    def __init__(self, name: str):
        super().__init__(name)
        self.setMinimumWidth(1)

    def paintEvent(self, _event):  # noqa: N802 (nome do Qt)
        text = self.fontMetrics().elidedText(self.text(), Qt.ElideMiddle, self.width())
        self.setToolTip(self.text() if text != self.text() else "")
        painter = QPainter(self)
        painter.setPen(QColor(ATTENTION if self.kind == "bad" else TEXT))
        painter.drawText(self.rect(), Qt.AlignLeft | Qt.AlignVCenter, text)
        painter.end()


def button(text: str, icon_name: Optional[str] = None, *, kind: str = "", tip: str = "") -> QPushButton:
    btn = QPushButton(text)
    if kind:
        btn.setObjectName(kind)
    elif icon_name and not text:
        btn.setObjectName("iconButton")
    if icon_name:
        btn.setIcon(icon(icon_name, MUTED))
        btn.setIconSize(QSize(16, 16))
    if tip:
        btn.setToolTip(tip)
        if not text:
            btn.setAccessibleName(tip)  # o leitor de tela não lê um ícone
    btn.setFont(font(13, 600 if kind == "primary" else 500))
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFocusPolicy(Qt.TabFocus)  # o anel de foco é para quem usa o teclado
    return btn


def action(owner: QWidget, text: str, slot: Callable[[], None], *, keys: str = "", stops: bool = False) -> QAction:
    """Algo que a tela sabe fazer. Quem mostra é o botão principal, o + e o - ou um menu.

    ``stops`` marca as ações que interrompem (Parar): elas não chamam atenção.
    """
    result = QAction(text, owner)
    result.triggered.connect(lambda: slot())
    result.setData("stop" if stops else "go")
    if keys:
        result.setShortcut(QKeySequence(keys))
        owner.addAction(result)
    return result


def number(value: int, low: int, high: int, width: int, tip: str, suffix: str = "") -> QSpinBox:
    box = QSpinBox()
    box.setRange(low, high)
    box.setSuffix(suffix)
    box.setValue(value)
    box.setFixedSize(width, 30)
    box.setFont(font(13, 500))
    box.setToolTip(tip)
    return box


def ask(parent: QWidget, text: str, detail: str, yes: str, no: str) -> bool:
    """Pergunta com botões que dizem o que fazem. O padrão é não fazer."""
    return choose(parent, text, detail, [yes], no) == 0


def choose(parent: QWidget, text: str, detail: str, options: list[str], no: str) -> int:
    """Como ``ask``, com mais de um jeito de seguir. Devolve o número da opção, ou -1."""
    box = QMessageBox(QMessageBox.NoIcon, "Cartucho", text, parent=parent)
    box.setInformativeText(detail)
    buttons = [box.addButton(option, QMessageBox.AcceptRole) for option in options]
    refuse = box.addButton(no, QMessageBox.RejectRole)
    box.setDefaultButton(refuse)
    box.setEscapeButton(refuse)
    box.exec()
    return next((index for index, btn in enumerate(buttons) if box.clickedButton() is btn), -1)


class Choice(QFrame):
    """Uma chave de duas ou mais posições."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str):
        super().__init__()
        self.setObjectName("choice")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.group = QButtonGroup(self)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            btn = QPushButton(text)
            btn.setCheckable(True)
            btn.setChecked(key == current)
            btn.setFont(font(13, 600))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.TabFocus)
            btn.clicked.connect(lambda _checked=False, key=key: self.changed.emit(key))
            self.group.addButton(btn)
            self.buttons[key] = btn
            layout.addWidget(btn, 1)

    def value(self) -> str:
        return next(key for key, btn in self.buttons.items() if btn.isChecked())

    def choose(self, key: str) -> None:
        """Como se tivessem clicado na opção."""
        self.buttons[key].setChecked(True)
        self.changed.emit(key)


class Check(QCheckBox):
    """Caixa de marcar com o certo desenhado, e não só a cor."""

    def __init__(self, text: str):
        super().__init__(text)
        self.setFont(font(13))
        self.setFocusPolicy(Qt.TabFocus)

    def paintEvent(self, event):  # noqa: N802 (nome do Qt)
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            box = QRectF(self.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, self))
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QPen(QColor(INK), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline(QPolygonF([
                box.topLeft() + QPointF(box.width() * x, box.height() * y) for x, y in ((0.27, 0.52), (0.43, 0.68), (0.74, 0.34))
            ]))
            painter.end()


class Banner(QWidget):
    """Aviso dentro da tela, com um botão para fechar."""

    MARKS = {"ok": ("check", TEXT), "bad": ("alert", ATTENTION), "info": ("info", MUTED)}

    def __init__(self):
        super().__init__()
        self.setObjectName("banner")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.kind = ""
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 7, 6, 7)
        row.setSpacing(10)
        self.mark = QLabel()
        self.message = label("", "bannerText", wrap=True)
        selectable(self.message)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(6)
        self.btn_close = button("", "x", tip="Fechar aviso")
        self.btn_close.setObjectName("quiet")
        self.btn_close.clicked.connect(self.hide)
        row.addWidget(self.mark, alignment=Qt.AlignTop)
        row.addWidget(self.message, 1)
        row.addLayout(self.actions)
        row.addWidget(self.btn_close, alignment=Qt.AlignVCenter)
        self.hide()

    def text(self) -> str:
        return self.message.text()

    def show_text(self, text: str, kind: str) -> None:
        self.kind = kind
        self.message.setText(text)
        self.mark.setPixmap(pixmap(*self.MARKS[kind], 16))
        self.show()


class Progress(QObject):
    """Quanto já foi, de 0 a 1000, com um pedaço por arquivo."""

    changed = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._value = 0
        self.weights: list[int] = []

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:  # noqa: N802 (igual ao QProgressBar)
        if value != self._value:
            self._value = value
            self.changed.emit()

    def set_segments(self, weights: list[int]) -> None:
        self.weights = [max(int(weight), 1) for weight in weights]
        self.changed.emit()


class DropFrame(QFrame):
    """Área que aceita arquivos e pastas arrastados do Explorer/Finder.

    Com algo em cima, um contorno mostra onde dá para soltar.
    """

    dropped = Signal(list)
    hovering = Signal(bool)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.outline = QFrame(self)
        self.outline.setObjectName("dropOutline")
        self.outline.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.outline.hide()
        self.hovering.connect(self._show_outline)

    def _show_outline(self, over: bool) -> None:
        self.outline.setGeometry(self.rect())
        self.outline.raise_()
        self.outline.setVisible(over)

    def dragEnterEvent(self, event):  # noqa: N802 (nome do Qt)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self.hovering.emit(True)

    def dragLeaveEvent(self, event):  # noqa: N802
        self.hovering.emit(False)

    def dropEvent(self, event):  # noqa: N802
        self.hovering.emit(False)
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.dropped.emit(paths)
            event.acceptProposedAction()
