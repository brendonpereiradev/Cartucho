"""A janela do Windows para escolher arquivos e pastas de uma vez.

A do Qt devolve só os arquivos: quem marca o jogo, a atualização e a pasta das
DLCs juntos perde a pasta sem aviso. O Windows sabe o que está marcado, então
aqui a gente pergunta isso a ele na hora em que a pessoa confirma.
"""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_long, c_uint32, c_void_p, c_wchar_p
from pathlib import Path
from typing import Any, Callable, Optional

from PySide6.QtWidgets import QFileDialog, QWidget

from .. import com
from ..com import GUID, ComError, ComPtr

CLSID_OPEN = GUID("dc1c5a9c-e88a-4dde-a5a1-60f82a20aef7")
IID_OPEN = GUID("d57c7288-d4ad-4768-be02-9d969532d960")
IID_EVENTS = GUID("973510db-7d7f-452b-8975-74a85828d354")
IID_BUTTON_EVENTS = GUID("36116642-d713-4b97-9b83-7484a9d00433")
IID_CUSTOMIZE = GUID("e6fdd21a-163f-4975-9c8c-a69f1ba37034")
IID_UNKNOWN = GUID("00000000-0000-0000-c000-000000000046")
IID_ITEM = GUID("43826d1e-e718-42ee-bc55-a1e261c37bfe")

MANY, ONLY_FILES_ON_DISK, MUST_EXIST = 0x200, 0x40, 0x1000
FILE_PATH = 0x80058000
CANCELLED = 0x800704C7
ADD_BUTTON, ADD_TEXT = 1, "Adicionar o que está marcado"

_OUT = POINTER(c_void_p)
_CALL = com._FUNCTYPE


class _Filter(ctypes.Structure):
    _fields_ = [("name", c_wchar_p), ("pattern", c_wchar_p)]


def _answer(kind: Any, work: Callable[[], None]) -> Any:
    """Uma função que o Windows chama e que nunca atrapalha a janela."""

    def call(*_args: Any) -> int:
        try:
            work()
        except OSError:
            pass  # fica só com os arquivos, como era antes
        return 0

    return kind(call)


class _Listener:
    """O objeto COM que o Windows avisa ao clicar em Abrir ou no botão nosso.

    São duas interfaces, então são duas tabelas. Vive enquanto a janela estiver
    aberta, por isso não conta referências.
    """

    def __init__(self, confirm: Callable[[], None], add: Callable[[], None]):
        one, two, three = (_CALL(c_long, *[c_void_p] * n) for n in (2, 3, 4))
        count = _CALL(c_uint32, c_void_p)
        number = _CALL(c_long, c_void_p, c_void_p, c_uint32)
        choice = _CALL(c_long, c_void_p, c_void_p, c_uint32, c_uint32)

        def nothing() -> None:
            return None

        def query(_this: int, iid: Any, out: Any) -> int:
            if iid[0] == IID_BUTTON_EVENTS:
                out[0] = self.button_address
            elif iid[0] in (IID_EVENTS, IID_UNKNOWN):
                out[0] = self.address
            else:
                out[0] = None
                return c_long(com.E_NOINTERFACE).value
            return 0

        base = [_CALL(c_long, c_void_p, POINTER(GUID), _OUT)(query), count(lambda _: 1), count(lambda _: 1)]
        window = base + [
            _answer(one, confirm), _answer(two, nothing), _answer(one, nothing), _answer(one, nothing),
            _answer(three, nothing), _answer(one, nothing), _answer(three, nothing),
        ]
        button = base + [_answer(choice, nothing), _answer(number, add), _answer(choice, nothing), _answer(number, nothing)]
        self._alive = [window, button]
        self.address, self.button_address = self._interface(window), self._interface(button)

    def _interface(self, functions: list[Any]) -> int:
        table = (c_void_p * len(functions))(*(ctypes.cast(f, c_void_p).value for f in functions))
        pointer = c_void_p(ctypes.addressof(table))
        self._alive += [table, pointer]
        return ctypes.addressof(pointer)


def _paths(dialog: ComPtr, method: int) -> list[str]:
    """Os caminhos que a janela devolve em ``GetResults`` (27) ou ``GetSelectedItems`` (28)."""
    found = []
    with ComPtr() as items:
        dialog.method(method, _OUT)(byref(items.ptr))
        count = c_uint32(0)
        items.method(7, POINTER(c_uint32))(byref(count))
        for index in range(count.value):
            with ComPtr() as item:
                items.method(8, c_uint32, _OUT)(index, byref(item.ptr))
                text = c_void_p()
                try:
                    item.method(5, c_uint32, _OUT)(FILE_PATH, byref(text))
                except ComError:
                    continue  # algo que não está no disco
                found.append(com.take_string(text))
    return found


def _ask_windows(owner: int, title: str, folder: str, kinds: tuple[str, str]) -> list[str]:
    marked: list[str] = []
    with com.create(CLSID_OPEN, IID_OPEN) as dialog:
        dialog.method(9, c_uint32)(MANY | ONLY_FILES_ON_DISK | MUST_EXIST)
        dialog.method(4, c_uint32, c_void_p)(1, byref(_Filter(*kinds)))
        dialog.method(17, c_wchar_p)(title)
        if folder:
            with ComPtr() as place:
                if ctypes.windll.shell32.SHCreateItemFromParsingName(
                    c_wchar_p(str(Path(folder))), None, byref(IID_ITEM), byref(place.ptr)
                ) >= 0:
                    dialog.method(12, c_void_p)(place.ptr)
        added = []

        def add() -> None:
            # Com só uma pasta marcada, o Abrir do Windows entra nela. Este não.
            added.extend(_paths(dialog, 28))
            if added:
                dialog.method(23, c_long)(0)  # Close

        with dialog.query(IID_CUSTOMIZE) as extra:
            extra.method(5, c_uint32, c_wchar_p)(ADD_BUTTON, ADD_TEXT)
        events, cookie = _Listener(lambda: marked.extend(_paths(dialog, 28)), add), c_uint32(0)
        dialog.method(7, c_void_p, POINTER(c_uint32))(events.address, byref(cookie))
        try:
            dialog.method(3, c_void_p)(owner)
            files = added or _paths(dialog, 27)
        except ComError as exc:
            if exc.code == CANCELLED:
                return []
            raise
        finally:
            dialog.method(8, c_uint32)(cookie)
    return list(dict.fromkeys(files + [path for path in marked if Path(path).is_dir()]))


def pick_items(parent: QWidget, title: str, folder: str = "", kinds: Optional[tuple[str, str]] = None) -> list[str]:
    """Os arquivos e as pastas escolhidos. ``kinds`` é (nome, "*.nsp;*.nsz")."""
    kinds = kinds or ("Todos os arquivos", "*.*")
    if com.AVAILABLE:
        try:
            return _ask_windows(int(parent.window().winId()), title, folder, kinds)
        except OSError:
            pass  # sem a janela do Windows, usa a do Qt
    return QFileDialog.getOpenFileNames(parent, title, folder, f"{kinds[0]} ({kinds[1].replace(';', ' ')})")[0]
