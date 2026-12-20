"""Não deixa o PC dormir enquanto a fila roda.

No Windows, usa ``SetThreadExecutionState``. O pedido vale para a thread que
chamou, então o ``with`` precisa ficar na própria thread da fila. A tela pode
apagar normalmente. Em outros sistemas não faz nada.
"""

from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import Callable, Iterator, Optional

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def _windows_call() -> Optional[Callable[[int], int]]:
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        call = ctypes.windll.kernel32.SetThreadExecutionState
        call.argtypes = [ctypes.c_uint]
        call.restype = ctypes.c_uint
        return call
    except (AttributeError, OSError):
        return None


@contextmanager
def keep_awake(call: Optional[Callable[[int], int]] = None) -> Iterator[bool]:
    """Mantém o PC acordado dentro do ``with``. Diz se o pedido foi aceito."""
    call = call or _windows_call()
    if call is None:
        yield False
        return
    accepted = bool(call(ES_CONTINUOUS | ES_SYSTEM_REQUIRED))
    try:
        yield accepted
    finally:
        call(ES_CONTINUOUS)
