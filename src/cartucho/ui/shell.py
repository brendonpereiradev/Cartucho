"""O que envolve as telas: as bordas, a barra do alto, a conexão e o botão principal.

As cores dos Joy-Con ficam só nas bordas. A azul é o seu PC. A vermelha é o
Switch, e só acende quando dá para mandar. A linha do andamento vai de uma à
outra.
"""

from __future__ import annotations

import time
from typing import Optional

from PySide6.QtCore import QEasingCurve, QEvent, QMargins, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QAction, QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .theme import ATTENTION, BLUE, DIM, LINE, MUTED, RAISED, RED, SCREEN, TEXT, font, motion
from .widgets import Progress, button

EDGE = 4  # largura das bordas de cor
RADIUS = 14
BAR = 46  # altura da barra do alto, que também arrasta a janela


def _painter(widget: QWidget) -> QPainter:
    painter = QPainter(widget)
    painter.setRenderHint(QPainter.Antialiasing)
    return painter


def blend(one: str, other: str, share: float) -> QColor:
    a, b = QColor(one), QColor(other)
    mix = [round(x + (y - x) * share) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])]
    return QColor(*mix)


# ----------------------------------------------------------------------
# A janela
# ----------------------------------------------------------------------
class Body(QWidget):
    """O fundo, com uma borda de cor de cada lado."""

    def __init__(self, shaped: bool):
        super().__init__()
        self.shaped = shaped  # sem a moldura do sistema: os cantos são nossos
        self.flat = not shaped  # maximizada: sem cantos redondos
        self.over = QMargins()
        self.attached = False
        self.light = 0.0  # 0 apagada, 1 acesa
        self.column = QVBoxLayout(self)
        self.column.setSpacing(0)
        self.glow = QVariantAnimation(self)
        self.glow.setEasingCurve(QEasingCurve.OutCubic)
        self.glow.valueChanged.connect(self._set_light)
        self._place()

    def set_flat(self, flat: bool, over: QMargins = QMargins()) -> None:
        """``over`` é o que passou da tela, e fica sem nada."""
        self.flat, self.over = flat or not self.shaped, over
        self._place()
        self.update()

    def _place(self) -> None:
        self.column.setContentsMargins(self.over + QMargins(EDGE, 0, EDGE, 0))

    def set_attached(self, attached: bool) -> None:
        if attached == self.attached:
            return
        self.attached = attached
        self.glow.stop()
        if not motion() or not self.isVisible():
            self._set_light(float(attached))
            return
        self.glow.setStartValue(self.light)
        self.glow.setEndValue(float(attached))
        self.glow.setDuration(180 if attached else 420)
        self.glow.start()

    def _set_light(self, value: float) -> None:
        self.light = value
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (nome do Qt)
        painter = _painter(self)
        area = QRectF(self.rect().marginsRemoved(self.over))
        path = QPainterPath()
        radius = 0 if self.flat else RADIUS
        path.addRoundedRect(area, radius, radius)
        painter.fillPath(path, QColor(SCREEN))
        if not self.flat:  # um filete, para a janela não sumir num fundo escuro
            painter.setPen(QPen(QColor(LINE), 1))
            painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        for x, color in ((area.left(), QColor(BLUE)), (area.right() - EDGE, blend(LINE, RED, self.light))):
            side = QPainterPath()
            side.addRect(QRectF(x, area.top(), EDGE, area.height()))
            painter.fillPath(path.intersected(side), color)
        painter.end()


class Control(QAbstractButton):
    """Um botão desenhado à mão. O anel de foco só aparece para quem usa o teclado."""

    def __init__(self, tip: str = ""):
        super().__init__()
        self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.by_keyboard = False

    def focusInEvent(self, event):  # noqa: N802
        self.by_keyboard = event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)
        super().focusInEvent(event)

    def draw_ring(self, painter: QPainter) -> None:
        if self.hasFocus() and self.by_keyboard:
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(BLUE), 2))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)


class WindowButton(Control):
    """Minimizar, maximizar e fechar."""

    def __init__(self, kind: str, tip: str):
        super().__init__(tip)
        self.kind = kind
        self.setAccessibleName(tip)
        self.setFixedSize(28, 28)
        self.setCursor(Qt.ArrowCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, _event):  # noqa: N802
        painter = _painter(self)
        if self.underMouse():
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(RAISED))
            painter.drawRoundedRect(self.rect(), 8, 8)
        pen = QPen(QColor(TEXT if self.underMouse() else MUTED), 1.4)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.translate(QRectF(self.rect()).center())
        if self.kind == "min":
            painter.drawLine(QPointF(-4.5, 0), QPointF(4.5, 0))
        elif self.kind == "max":
            painter.drawRoundedRect(QRectF(-4.5, -4.5, 9, 9), 1.5, 1.5)
        else:
            painter.drawLine(QPointF(-4, -4), QPointF(4, 4))
            painter.drawLine(QPointF(4, -4), QPointF(-4, 4))
        painter.end()


# ----------------------------------------------------------------------
# As telas
# ----------------------------------------------------------------------
class Tab(Control):
    def __init__(self, text: str, tip: str):
        super().__init__(tip)
        self.setText(text)
        self.setCheckable(True)
        self.setFont(font(13, 600))
        self.setFixedSize(self.fontMetrics().horizontalAdvance(text) + 20, 30)
        self.share: Optional[float] = None  # o que está andando nessa tela, visto das outras

    def set_share(self, share: Optional[float]) -> None:
        if share != self.share:
            self.share = share
            self.update()

    def paintEvent(self, _event):  # noqa: N802
        painter = _painter(self)
        bright = self.isChecked() or self.underMouse()
        painter.setPen(QColor(TEXT if bright else MUTED))
        painter.setFont(font(13, 600 if self.isChecked() else 500))
        painter.drawText(self.rect(), Qt.AlignCenter, self.text())
        if self.share is not None:
            line = QRectF(10, self.height() - 4, self.width() - 20, 2)
            painter.fillRect(line, QColor(LINE))
            painter.fillRect(QRectF(line.x(), line.y(), line.width() * self.share, 2), QColor(BLUE))
        self.draw_ring(painter)
        painter.end()

    def keyPressEvent(self, event):  # noqa: N802
        if not self.parentWidget().go(event.key()):
            super().keyPressEvent(event)


class Tabs(QWidget):
    """Os nomes das telas. As setas do teclado também andam por eles."""

    chosen = Signal(int)
    STEPS = {Qt.Key_Left: -1, Qt.Key_Right: 1}

    def __init__(self, names: list[str]):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.group = QButtonGroup(self)
        self.buttons = [Tab(name, f"Ctrl+{index + 1}") for index, name in enumerate(names)]
        for index, tab in enumerate(self.buttons):
            self.group.addButton(tab, index)
            row.addWidget(tab)
        self.group.idClicked.connect(self.chosen)

    def go(self, key: int) -> bool:
        if key not in self.STEPS:
            return False
        tab = self.buttons[(self.group.checkedId() + self.STEPS[key]) % len(self.buttons)]
        tab.setFocus(Qt.TabFocusReason)
        tab.click()
        return True


# ----------------------------------------------------------------------
# A conexão
# ----------------------------------------------------------------------
class ConnectionButton(Control):
    """Diz como está a conexão e abre o painel dela."""

    COLORS = {"ok": TEXT, "bad": ATTENTION}

    def __init__(self):
        super().__init__("Conexão com o Switch")
        self.setCheckable(True)
        self.setFixedHeight(30)
        self.setFont(font(13, 500))
        self.color = MUTED

    def tell(self, text: str, kind: str) -> None:
        self.setText(text)
        self.setAccessibleName(f"Conexão com o Switch: {text}")
        self.color = self.COLORS.get(kind, MUTED)
        self.setFixedWidth(self.fontMetrics().horizontalAdvance(text) + 36)
        self.update()

    def paintEvent(self, _event):  # noqa: N802
        painter = _painter(self)
        if self.underMouse() or self.isChecked():
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(RAISED))
            painter.drawRoundedRect(self.rect(), 8, 8)
        painter.setPen(QColor(self.color))
        painter.drawText(self.rect().adjusted(10, 0, -24, 0), Qt.AlignVCenter | Qt.AlignLeft, self.text())
        pen = QPen(QColor(MUTED), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        middle, side = QPointF(self.width() - 15, self.height() / 2), -1 if self.isChecked() else 1
        painter.drawPolyline([middle + QPointF(x, y * side) for x, y in ((-3.5, -1.5), (0, 2), (3.5, -1.5))])
        self.draw_ring(painter)
        painter.end()


class Sheet(QFrame):
    """Um painel por cima da tela, que abre embaixo do botão. Clicar fora ou apertar Esc fecha."""

    WIDTH = 288

    def __init__(self, parent: QWidget, inside: QWidget, opener: QAbstractButton):
        super().__init__(parent)
        self.setObjectName("sheet")
        self.opener = opener
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(inside)
        self.hide()
        opener.toggled.connect(lambda on: self._open() if on else self.close_sheet())

    def _open(self) -> None:
        self.place()
        self.show()
        self.raise_()
        QApplication.instance().installEventFilter(self)

    def close_sheet(self) -> None:
        if self.isHidden():
            return
        QApplication.instance().removeEventFilter(self)
        self.hide()
        self.opener.setChecked(False)

    def place(self) -> None:
        """Embaixo do botão que abre, sem passar da borda."""
        spot = self.opener.mapTo(self.parentWidget(), self.opener.rect().bottomRight())
        width = min(self.WIDTH, self.parentWidget().width() - 24)
        inside = self.layout()  # sem texto que quebra linha, a altura não depende da largura
        height = inside.totalHeightForWidth(width) if inside.hasHeightForWidth() else inside.totalSizeHint().height()
        self.setGeometry(max(spot.x() - width, 12), spot.y() + 6, width, height)

    def event(self, event):
        if event.type() == QEvent.LayoutRequest:  # o texto lá dentro mudou de tamanho
            self.place()
        return super().event(event)

    def eventFilter(self, _watched, event):  # noqa: N802
        if event.type() == QEvent.MouseButtonPress:
            spot = event.globalPosition().toPoint()
            for part in (self, self.opener):
                if part.rect().contains(part.mapFromGlobal(spot)):
                    return False
            self.close_sheet()
        elif event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
            self.close_sheet()
            return True
        return False


# ----------------------------------------------------------------------
# O que cada tela faz
# ----------------------------------------------------------------------
class MainButton(QPushButton):
    """A ação principal da tela: mostra a primeira que estiver visível."""

    SETTLE = 0.6  # segundos
    synced = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("primary")  # uma tela sem ação principal de verdade troca por ""
        self.setFont(font(13, 600))
        self.setMinimumWidth(112)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setToolTip("Ctrl+Enter")
        self.choices: list[QAction] = []
        self.shown: Optional[QAction] = None
        self.changed_at = 0.0
        self.clicked.connect(self._press)

    def offer(self, choices: list[QAction]) -> None:
        self.choices = choices
        for choice in choices:
            choice.changed.connect(self._sync)
        self._sync()

    def current(self) -> Optional[QAction]:
        return next((choice for choice in self.choices if choice.isVisible()), None)

    @property
    def stops(self) -> bool:
        choice = self.current()
        return choice is not None and choice.data() == "stop"

    def _sync(self) -> None:
        choice = self.current()
        if choice is not self.shown:
            self.shown, self.changed_at = choice, time.monotonic()
            self.setProperty("stops", self.stops)
            self.style().unpolish(self)
            self.style().polish(self)
        self.setEnabled(choice is not None and choice.isEnabled())
        self.setText(choice.text() if choice else "")
        self.synced.emit()

    def _press(self) -> None:
        # Instalar vira Parar no mesmo lugar: o segundo clique de um clique
        # duplo não pode parar a fila que acabou de começar.
        choice = self.current()
        if choice and time.monotonic() - self.changed_at > self.SETTLE:
            choice.trigger()


class MenuButton(QPushButton):
    """O + e o -: abrem o que a tela deixa pôr ou tirar. Sem nada a fazer, somem."""

    def __init__(self, icon_name: str, tip: str, choices: list[QAction]):
        super().__init__()
        look = button("", icon_name, tip=tip)
        self.setObjectName("quiet")
        self.setIcon(look.icon())
        self.setIconSize(look.iconSize())
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.choices = choices
        for choice in choices:
            choice.changed.connect(self._sync)
        self.clicked.connect(self.open)
        self._sync()

    def _sync(self) -> None:
        useful = any(choice.isEnabled() for choice in self.choices)
        if not useful or self.parent():  # solto, ele apareceria como uma janelinha
            self.setVisible(useful)

    def menu_of_choices(self) -> QMenu:
        menu = QMenu(self)
        menu.addActions(self.choices)
        return menu

    def open(self) -> None:
        menu = self.menu_of_choices()
        spot = self.mapToGlobal(self.rect().bottomRight())
        spot.setX(spot.x() - menu.sizeHint().width())
        menu.exec(spot)
        menu.deleteLater()


class Trail(QWidget):
    """A linha entre o PC e o Switch: um trecho por arquivo, do tamanho dele."""

    MOST = 24  # com mais arquivos que isso, os trechos virariam pontinhos

    def __init__(self, progress: Progress):
        super().__init__()
        self.setFixedHeight(3)
        self.progress = progress
        self.active = False
        progress.changed.connect(self.update)

    def set_active(self, active: bool) -> None:
        if active != self.active:
            self.active = active
            self.update()

    def spans(self) -> list[tuple[float, float, float]]:
        """(começo, largura, quanto já foi) de cada trecho, de 0 a 1."""
        weights = self.progress.weights
        if not 1 < len(weights) <= self.MOST:
            weights = [1]
        total, share, before, result = sum(weights), self.progress.value() / 1000, 0.0, []
        for weight in weights:
            size = weight / total
            result.append((before, size, min(max((share - before) / size, 0.0), 1.0)))
            before += size
        return result

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        done = self.progress.value() >= 1000
        if not self.active and not done:
            painter.fillRect(0, 1, self.width(), 1, QColor(RAISED))
        else:
            spans = self.spans()
            for start, size, share in spans:
                left = start * self.width()
                width = max(size * self.width() - (2 if len(spans) > 1 else 0), 1)
                painter.fillRect(QRectF(left, 0, width, 3), QColor(LINE if self.active else DIM))
                painter.fillRect(QRectF(left, 0, width * share, 3), QColor(TEXT if done else BLUE))
        painter.end()
