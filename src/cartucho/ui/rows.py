"""As linhas das listas: título, detalhe e situação, sem cabeçalho nem grade."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractItemView, QStyle, QStyledItemDelegate, QTreeWidget, QTreeWidgetItem

from .draw import draw_cartridge
from .theme import BLUE, FAINT, MUTED, RAISED, TEXT, TEXT_SOFT, font


ROW_EDGE = 10  # do lado da linha até o desenho


@dataclass
class Row:
    title: str
    detail: str = ""
    status: str = ""
    status_color: str = TEXT
    size: str = ""
    share: Optional[float] = None  # desenha o cartucho, com este tanto cheio
    problem: bool = False
    child: bool = False  # um arquivo dentro do jogo
    open: Optional[bool] = None  # tem filhos: aberto ou fechado


class RowDelegate(QStyledItemDelegate):
    TALL, SHORT = 48, 26
    ARROW = 26  # largura da seta que abre o jogo

    def __init__(self, tree: QTreeWidget, describe: Callable[[QTreeWidgetItem], Row]):
        super().__init__(tree)
        self.tree = tree
        self.describe = describe
        self.arrows = False  # guarda o lugar da seta em toda linha, para os tamanhos alinharem

    def sizeHint(self, _option, index):  # noqa: N802 (nome do Qt)
        return QSize(200, self.SHORT if index.parent().isValid() else self.TALL)

    def paint(self, painter: QPainter, option, index) -> None:
        item = self.tree.itemFromIndex(index)
        row = self.describe(item)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(0, option.rect.y(), self.tree.viewport().width(), option.rect.height()).adjusted(1, 1, -1, -1)
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            chosen = bool(option.state & QStyle.State_Selected)
            painter.setBrush(QColor(RAISED))
            painter.setPen(QPen(QColor(BLUE), 1.5) if chosen else Qt.NoPen)
            painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), 8, 8)
        (self._child if row.child else self._tall)(painter, area, row)
        painter.restore()

    def _tall(self, painter: QPainter, area: QRectF, row: Row) -> None:
        left, right = area.left() + 9, area.right() - (self.ARROW if self.arrows else 9)
        if row.share is not None:
            draw_cartridge(painter, QRectF(left + 1, area.center().y() - 11.5, 19, 23), row.share, problem=row.problem)
            left += 32
        top = QRectF(left, area.top() + 5, right - left, 19)
        bottom = QRectF(left, area.top() + 24, right - left, 17)
        if row.open is not None:
            self._arrow(painter, QPointF(area.right() - 14, area.center().y()), row.open)
        if row.status:
            used = _text(painter, top, row.status, 12, 600, row.status_color, Qt.AlignRight)
            used_below = _text(painter, bottom, row.size, 12, 400, MUTED, Qt.AlignRight)
        else:
            used = _text(painter, area.adjusted(0, 0, right - area.right(), 0), row.size, 12, 400, MUTED, Qt.AlignRight)
            used_below = used
        _text(painter, top.adjusted(0, 0, -used - 16, 0), row.title, 14, 500, TEXT)
        _text(painter, bottom.adjusted(0, 0, -used_below - 16, 0), row.detail, 12, 400, MUTED)

    def _child(self, painter: QPainter, area: QRectF, row: Row) -> None:
        line = area.adjusted(41, 0, -self.ARROW, 0)
        status = row.status or row.size
        color = row.status_color if row.status else MUTED
        used = _text(painter, line, status, 12, 500, color, Qt.AlignRight)
        _text(painter, QRectF(line.left(), line.top(), 80, line.height()), row.detail, 12, 500, TEXT_SOFT)
        _text(painter, line.adjusted(84, 0, -used - 16, 0), row.title, 12, 400, MUTED, elide=Qt.ElideMiddle)

    @staticmethod
    def _arrow(painter: QPainter, at: QPointF, is_open: bool) -> None:
        pen = QPen(QColor(FAINT), 1.8)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        side = 1 if is_open else 0
        shape = [(-4, -2), (0, 2), (4, -2)] if side else [(-2, -4), (2, 0), (-2, 4)]
        painter.drawPolyline(QPolygonF([at + QPointF(x, y) for x, y in shape]))


def _text(painter: QPainter, area: QRectF, text: str, size: int, weight: int, color: str,
          align=Qt.AlignLeft, elide=Qt.ElideRight) -> float:
    """Escreve numa linha, cortando o que não cabe. Devolve a largura usada."""
    if not text:
        return 0.0
    face = font(size, weight)
    metrics = QFontMetricsF(face)
    text = metrics.elidedText(text, elide, max(area.width(), 0))
    painter.setFont(face)
    painter.setPen(QColor(color))
    painter.drawText(area, align | Qt.AlignVCenter, text)
    return metrics.horizontalAdvance(text)


class RowTree(QTreeWidget):
    """Lista em que cada linha é desenhada inteira.

    As colunas guardam os dados (e é delas que o leitor de tela e os testes
    leem), mas só a primeira aparece, ocupando a largura toda.
    """

    def __init__(self, columns: int, describe: Callable[[QTreeWidgetItem], Row], name: str):
        super().__init__()
        self.setColumnCount(columns)
        for column in range(1, columns):
            self.setColumnHidden(column, True)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(False)
        self.setIndentation(0)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setAccessibleName(name)
        self.rows = RowDelegate(self, describe)
        self.setItemDelegate(self.rows)
        self.itemCollapsed.connect(self._forget_hidden)

    def dataChanged(self, first, last, roles=()):  # noqa: N802
        """Uma coluna escondida que muda redesenha a linha, que é onde ela aparece."""
        super().dataChanged(first, last, roles)
        area = self.visualRect(first.siblingAtColumn(0)) | self.visualRect(last.siblingAtColumn(0))
        self.viewport().update(0, area.y(), self.viewport().width(), area.height())

    @staticmethod
    def _forget_hidden(item: QTreeWidgetItem) -> None:
        """O que sumiu ao fechar o jogo não continua selecionado sem você ver."""
        for index in range(item.childCount()):
            item.child(index).setSelected(False)

    def mouseReleaseEvent(self, event):  # noqa: N802
        super().mouseReleaseEvent(event)
        item = self.itemAt(event.position().toPoint())
        on_arrow = event.position().x() > self.viewport().width() - RowDelegate.ARROW - 4
        if event.button() == Qt.LeftButton and item and on_arrow and item.childCount() > 1:
            item.setExpanded(not item.isExpanded())
