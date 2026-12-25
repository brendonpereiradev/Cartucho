"""Janela sem moldura no Windows, sem perder o que a moldura dava de graça.

O Windows pergunta o que tem embaixo do mouse (``WM_NCHITTEST``). Respondendo
"barra de título" no alto da janela e "borda" nas beiradas, arrastar,
encaixar nos lados da tela, dois cliques para maximizar, redimensionar e o
menu do sistema continuam sendo os do próprio Windows.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtWidgets import QApplication

NCCALCSIZE, NCHITTEST = 0x0083, 0x0084
STYLE = -16
CAPTION, THICKFRAME, MINIMIZE, MAXIMIZE = 0x00C00000, 0x00040000, 0x00020000, 0x00010000
KEEP_PLACE = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # sem mudar tamanho, lugar, ordem ou foco
HIT_CAPTION = 2
# (vertical, horizontal) -> código da borda
HIT_EDGES = {(-1, -1): 13, (-1, 0): 12, (-1, 1): 14, (0, -1): 10, (0, 1): 11, (1, -1): 16, (1, 0): 15, (1, 1): 17}
EDGE, CORNER = 6, 18


def usable() -> bool:
    """Só no Windows de verdade: nos outros a janela fica com a moldura do sistema."""
    return QApplication.platformName() == "windows"


def edge_at(point: QPointF, body: QRectF) -> tuple[int, int]:
    """Qual borda está embaixo do ponto: (-1, 0 ou 1) na vertical e na horizontal."""
    top, bottom = point.y() - body.top(), body.bottom() - point.y()
    left, right = point.x() - body.left(), body.right() - point.x()
    near_y = -1 if top < EDGE else 1 if bottom < EDGE else 0
    near_x = -1 if left < EDGE else 1 if right < EDGE else 0
    if near_x and not near_y:  # perto do canto, puxa na diagonal
        near_y = -1 if top < CORNER else 1 if bottom < CORNER else 0
    elif near_y and not near_x:
        near_x = -1 if left < CORNER else 1 if right < CORNER else 0
    return near_y, near_x


class NativeFrame:
    """``handle`` responde as mensagens do Windows; ``None`` deixa com o Qt."""

    def __init__(self, body: Callable[[], QRectF], grabbable: Callable[[QPointF], bool], scale: Callable[[], float]):
        self.body, self.grabbable, self.scale = body, grabbable, scale
        self.user32 = user32 = ctypes.WinDLL("user32")
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]

    def attach(self, handle: int) -> None:
        """Diz ao Windows que é uma janela comum. ``handle()`` já tem que estar respondendo."""
        style = self.user32.GetWindowLongPtrW(handle, STYLE)
        self.user32.SetWindowLongPtrW(handle, STYLE, style | CAPTION | THICKFRAME | MINIMIZE | MAXIMIZE)
        self.user32.SetWindowPos(handle, None, 0, 0, 0, 0, KEEP_PLACE)

    def handle(self, message: int) -> Optional[int]:
        msg = wintypes.MSG.from_address(message)
        if msg.message == NCCALCSIZE and msg.wParam:
            return 0  # a janela inteira é nossa, sem borda
        if msg.message == NCHITTEST:
            return self._hit(msg)
        return None

    def _hit(self, msg: wintypes.MSG) -> Optional[int]:
        x, y = msg.lParam & 0xFFFF, (msg.lParam >> 16) & 0xFFFF
        spot = wintypes.POINT(ctypes.c_short(x).value, ctypes.c_short(y).value)  # telas à esquerda são negativas
        self.user32.ScreenToClient(msg.hWnd, ctypes.byref(spot))
        point = QPointF(spot.x, spot.y) / self.scale()
        if not self.user32.IsZoomed(msg.hWnd):
            edge = edge_at(point, self.body())
            if edge != (0, 0):
                return HIT_EDGES[edge]
        return HIT_CAPTION if self.grabbable(point) else None

