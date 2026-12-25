"""O cartucho, desenhado do mesmo jeito na lista e na tela vazia."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .theme import ATTENTION, BLUE, DIM, INK, MUTED, TEXT


def cartridge_path(rect: QRectF) -> QPainterPath:
    """O contorno da marca: canto de cima cortado."""
    cut = rect.width() * 0.26
    path = QPainterPath()
    path.addPolygon(QPolygonF([
        rect.topLeft(), QPointF(rect.right() - cut, rect.top()), QPointF(rect.right(), rect.top() + cut),
        rect.bottomRight(), rect.bottomLeft(),
    ]))
    path.closeSubpath()
    return path


def draw_cartridge(painter: QPainter, rect: QRectF, share: float, *, problem: bool = False) -> None:
    """Vazio na fila, enche de azul enquanto vai, fica branco com um certo quando chega."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    path = cartridge_path(rect)
    done = share >= 1 and not problem
    color = QColor(ATTENTION if problem else TEXT if done else BLUE if share > 0 else DIM)
    if problem or done:
        painter.fillPath(path, color)
    elif share > 0:
        painter.save()
        painter.setClipPath(path)
        filled = rect.height() * share
        painter.fillRect(QRectF(rect.left(), rect.bottom() - filled, rect.width(), filled), color)
        painter.restore()
    pen = QPen(color, max(rect.width() * 0.07, 1.6))
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    if problem or done:
        mark = QPen(QColor(INK), rect.width() * 0.11)
        mark.setCapStyle(Qt.RoundCap)
        mark.setJoinStyle(Qt.RoundJoin)
        painter.setPen(mark)
        draw_mark(painter, rect, "!" if problem else "ok")
    painter.restore()


def draw_mark(painter: QPainter, rect: QRectF, kind: str) -> None:
    def at(x: float, y: float) -> QPointF:
        return QPointF(rect.left() + rect.width() * x, rect.top() + rect.height() * y)

    if kind == "ok":
        painter.drawPolyline(QPolygonF([at(0.28, 0.57), at(0.44, 0.70), at(0.73, 0.40)]))
    else:
        painter.drawLine(at(0.5, 0.32), at(0.5, 0.58))
        painter.drawPoint(at(0.5, 0.75))


class BigCartridge(QWidget):
    """O cartucho da tela vazia. Com um arquivo em cima, ele enche."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(54, 63)
        self.active = False

    def set_active(self, active: bool) -> None:
        self.active = active
        self.update()

    def paintEvent(self, _event):  # noqa: N802 (nome do Qt)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        path = cartridge_path(rect)
        if self.active:
            painter.fillPath(path, QColor(BLUE))
        pen = QPen(QColor(BLUE if self.active else MUTED), 2.2)
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.setPen(QPen(QColor(INK if self.active else MUTED), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

        def at(x: float, y: float) -> QPointF:
            return QPointF(rect.x() + rect.width() * x, rect.y() + rect.height() * y)

        painter.drawLine(at(0.5, 0.26), at(0.5, 0.58))
        painter.drawPolyline(QPolygonF([at(0.35, 0.46), at(0.5, 0.58), at(0.65, 0.46)]))
        for x in (0.3, 0.5, 0.7):
            painter.drawLine(at(x, 0.80), at(x, 0.89))
        painter.end()
