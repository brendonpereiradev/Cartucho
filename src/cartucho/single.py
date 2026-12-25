"""Uma janela do Cartucho por vez.

Duas abertas disputariam o cabo: uma abre o Switch para olhar enquanto a outra
está no meio de um envio. Abrir de novo só traz a janela que já existe.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from typing import Callable, Optional

NAME = "Local\\Cartucho.App"
UPDATED = "CARTUCHO_ATUALIZADO"  # quem abriu foi a versão antiga, que já está fechando
ALREADY_EXISTS, RESTORE = 183, 9

_held = []  # o Windows solta sozinho quando o Cartucho fecha


def _claim(name: str) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateMutexW(None, 0, name)
    if handle and ctypes.get_last_error() == ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return False
    _held.append(handle)
    return True


def _show_other() -> bool:
    """Traz para a frente a janela do Cartucho que já está aberta."""
    user32 = ctypes.WinDLL("user32")
    found: list[int] = []
    callback = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

    def each(window: int, _extra: object) -> int:
        title, kind = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(ctypes.c_void_p(window), title, 64)
        user32.GetClassNameW(ctypes.c_void_p(window), kind, 64)
        if title.value == "Cartucho" and kind.value.startswith("Qt") and user32.IsWindowVisible(ctypes.c_void_p(window)):
            found.append(window)
        return 1

    user32.EnumWindows(callback(each), None)
    if not found:
        return False
    window = ctypes.c_void_p(found[0])
    if user32.IsIconic(window):
        user32.ShowWindow(window, RESTORE)
    user32.SetForegroundWindow(window)
    return True


def already_open(name: str = NAME, show_other: Callable[[], bool] = _show_other, patience: Optional[float] = None) -> bool:
    """Já tem um Cartucho aberto? Se tiver, mostra ele, e este aqui pode fechar.

    Sem janela para mostrar, o outro está fechando: espera ele sair. Depois de
    ``patience`` segundos abre assim mesmo, para nunca deixar ninguém sem o app.
    """
    if sys.platform != "win32":
        return False
    updated = bool(os.environ.pop(UPDATED, ""))
    deadline = time.monotonic() + (patience if patience is not None else 15 if updated else 5)
    while not _claim(name):
        if not updated and show_other():
            return True
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return False
