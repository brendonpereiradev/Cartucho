"""Progresso da fila no botão do Cartucho na barra de tarefas do Windows."""

from __future__ import annotations

from ctypes import c_int, c_uint64, c_void_p
from typing import Optional

from . import com
from .com import GUID, ComError, ComPtr

CLSID_TASKBAR = GUID("56fdf344-fd6d-11d0-958a-006097c9a090")
IID_TASKBAR = GUID("ea1afb91-9e28-4b86-90e9-9e9f8a5eefaf")

NONE, NORMAL, ERROR = 0, 2, 4


class Taskbar:
    """Só enfeita: se o Windows recusar, a fila segue sem o progresso lá."""

    def __init__(self, window_id: Optional[int]):
        self._window = c_void_p(window_id)
        self._taskbar = ComPtr()
        if not com.AVAILABLE or not window_id:
            return
        try:
            self._taskbar = com.create(CLSID_TASKBAR, IID_TASKBAR)
            self._taskbar.method(3)()  # HrInit
        except ComError:
            self._taskbar.release()

    def show(self, done: int, total: int) -> None:
        if self._taskbar and total > 0:
            self._call(9, c_uint64(done), c_uint64(total))

    def state(self, state: int) -> None:
        if self._taskbar:
            self._call(10, c_int(state))

    def _call(self, index: int, *args) -> None:
        try:
            self._taskbar.method(index, c_void_p, *(type(arg) for arg in args))(self._window, *args)
        except ComError:
            pass
