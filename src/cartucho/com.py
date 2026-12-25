"""O mínimo de COM para usar partes do Windows só com ctypes.

Serve ao cabo USB (``wpd.py``) e à barra de tarefas (``taskbar.py``). Cada
interface COM é uma tabela de funções; aqui elas são chamadas pela posição
na tabela, que é fixa e documentada pela Microsoft. Fora do Windows o módulo
pode ser importado, mas ``AVAILABLE`` é False.
"""

from __future__ import annotations

import ctypes
import sys
import uuid
from contextlib import contextmanager
from ctypes import POINTER, byref, c_long, c_uint32, c_void_p, c_wchar_p
from typing import Any, Iterator, Optional

AVAILABLE = sys.platform == "win32"

CLSCTX_INPROC_SERVER = 1
COINIT_MULTITHREADED = 0
RPC_E_CHANGED_MODE = 0x80010106
REGDB_E_CLASSNOTREG = 0x80040154
E_NOINTERFACE = 0x80004002

_FUNCTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)


class GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text: str = "00000000-0000-0000-0000-000000000000"):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, GUID) and bytes(self) == bytes(other)

    def __hash__(self) -> int:
        return hash(bytes(self))


class ComError(OSError):
    """Uma chamada COM falhou. ``code`` é o HRESULT sem sinal."""

    def __init__(self, hresult: int):
        self.code = hresult & 0xFFFFFFFF
        super().__init__(f"0x{self.code:08X}")


def check(hresult: int) -> int:
    if hresult < 0:
        raise ComError(hresult)
    return hresult


class ComPtr:
    """Um ponteiro para uma interface COM, solto no fim do ``with``."""

    def __init__(self, address: Optional[int] = None):
        self.ptr = c_void_p(address)

    def __enter__(self) -> "ComPtr":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.release()

    def __bool__(self) -> bool:
        return bool(self.ptr.value)

    def method(self, index: int, *argtypes: Any):
        """A função da posição ``index`` da tabela, pronta para chamar."""
        table = ctypes.cast(self.ptr, POINTER(POINTER(c_void_p)))[0]
        function = _FUNCTYPE(c_long, c_void_p, *argtypes)(table[index])
        return lambda *args: check(function(self.ptr, *args))

    def query(self, iid: GUID) -> "ComPtr":
        other = ComPtr()
        self.method(0, POINTER(GUID), POINTER(c_void_p))(byref(iid), byref(other.ptr))
        return other

    def release(self) -> None:
        if self.ptr.value:
            table = ctypes.cast(self.ptr, POINTER(POINTER(c_void_p)))[0]
            _FUNCTYPE(c_uint32, c_void_p)(table[2])(self.ptr)
            self.ptr = c_void_p()


def create(clsid: GUID, iid: GUID) -> ComPtr:
    """``CoCreateInstance`` de um objeto que roda dentro deste processo."""
    result = ComPtr()
    check(
        ctypes.windll.ole32.CoCreateInstance(
            byref(clsid), None, c_uint32(CLSCTX_INPROC_SERVER), byref(iid), byref(result.ptr)
        )
    )
    return result


@contextmanager
def apartment() -> Iterator[None]:
    """Liga o COM nesta thread enquanto durar o ``with``."""
    ole32 = ctypes.windll.ole32
    started = ole32.CoInitializeEx(None, c_uint32(COINIT_MULTITHREADED))
    # A thread já tinha COM ligado de outro jeito: usa assim mesmo.
    if started < 0 and started & 0xFFFFFFFF != RPC_E_CHANGED_MODE:
        raise ComError(started)
    try:
        yield
    finally:
        if started >= 0:
            ole32.CoUninitialize()


def take_string(pointer: c_void_p) -> str:
    """Lê um texto que o COM alocou e devolve a memória para ele."""
    if not pointer.value:
        return ""
    text = ctypes.cast(pointer, c_wchar_p).value or ""
    ctypes.windll.ole32.CoTaskMemFree(pointer)
    return text
