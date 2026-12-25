"""Aparelhos ligados por MTP, pelo Windows Portable Devices (WPD).

É a mesma parte do Windows que o Explorador de Arquivos usa quando você liga
um celular no cabo, então não precisa instalar driver nem biblioteca. Aqui
fica só o que o Cartucho usa: ver os aparelhos, ver os armazenamentos de cada
um e mandar um arquivo. O que é do DBI fica em ``mtp.py``.

Toda função aqui precisa rodar dentro de ``com.apartment()``.
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import POINTER, byref, c_uint32, c_uint64, c_void_p, c_wchar_p
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import com
from .client import CartuchoError, ProgressCallback, StoppedError, UnconfirmedError
from .com import GUID, ComError, ComPtr
from .rhythm import FINAL_BLOCK

AVAILABLE = com.AVAILABLE

# Sem nenhum byte andando por esse tempo, desiste e deixa a fila tentar de
# novo. É alto porque no final o DBI pode demorar para gravar o que recebeu.
STALL_TIMEOUT = 900
DEFAULT_BLOCK = 256 * 1024
MAX_BLOCK = 4 * 1024 * 1024

CLSID_MANAGER = GUID("0af10cec-2ecd-4b92-9581-34f6ae0637f3")
IID_MANAGER = GUID("a1567595-4c2f-4574-a6fa-ecef917b9a40")
CLSID_DEVICE = GUID("f7c0039a-4762-488a-b4b3-760ef9a1ba9b")  # PortableDeviceFTM, aceita várias threads
IID_DEVICE = GUID("625e2df8-6392-4cf0-9ad1-3cfa5f17775c")
CLSID_VALUES = GUID("0c15d503-d017-47ce-9016-7b3f978721cc")
IID_VALUES = GUID("6848f6f2-3155-4f86-b6f5-263eeeab3143")
CLSID_KEYS = GUID("de2d022d-2480-43be-97f0-d1fa2cf98f4f")
IID_KEYS = GUID("dada2357-e0ad-492e-98db-dd61c53ba353")
CLSID_VARIANTS = GUID("08a99e2f-6d6d-4b80-af5a-baf2bcbe4cb9")
IID_VARIANTS = GUID("89b2e422-4f1b-4316-bcef-a44afea83eb3")
IID_DATA_STREAM = GUID("88e04db3-1012-4d64-9996-f703a950d3f4")

STORAGE_CATEGORY = GUID("23f05bbc-15de-4c2a-a55b-a9af5ce412ef")
GENERIC_FILE = GUID("0085e0a6-8d34-45d7-bc5c-447e59c73d48")
FOLDER = GUID("27e2e392-a111-48e0-ab0c-e17705a05f85")
FORMAT_UNSPECIFIED = GUID("30000000-ae6c-4804-98ba-c57b46965fe7")

ROOT_OBJECT = "DEVICE"
SECURITY_IMPERSONATION = 2 << 16


class PropertyKey(ctypes.Structure):
    _fields_ = [("group", GUID), ("pid", c_uint32)]


VT_LPWSTR = 31


class _PropVariant(ctypes.Structure):
    _fields_ = [
        ("kind", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
        ("text", c_void_p), ("rest", c_void_p),
    ]


def _key(group: str, pid: int) -> PropertyKey:
    return PropertyKey(GUID(group), pid)


_OBJECT = "ef6b490d-5cd8-437a-affc-da8b60ee4a3c"
OBJECT_PARENT_ID = _key(_OBJECT, 3)
OBJECT_NAME = _key(_OBJECT, 4)
OBJECT_FORMAT = _key(_OBJECT, 6)
OBJECT_CONTENT_TYPE = _key(_OBJECT, 7)
OBJECT_SIZE = _key(_OBJECT, 11)
OBJECT_FILE_NAME = _key(_OBJECT, 12)
_STORAGE = "01a3057a-74d6-4e80-bea7-dc4c212ce50a"
STORAGE_CAPACITY = _key(_STORAGE, 4)
STORAGE_FREE = _key(_STORAGE, 5)
STORAGE_DESCRIPTION = _key(_STORAGE, 7)
FUNCTIONAL_CATEGORY = _key("8f052d93-abca-4fc5-a5ac-b01df4dbe598", 2)
_CLIENT = "204d9f0c-2292-4080-9f42-40664e70f859"
DEVICE_VERSION = _key("26d4979a-e643-4626-9e2b-736dc0c92fdc", 3)  # o DBI põe aqui o sistema do Switch
CLIENT_NAME = _key(_CLIENT, 2)
CLIENT_MAJOR = _key(_CLIENT, 3)
CLIENT_MINOR = _key(_CLIENT, 4)
CLIENT_REVISION = _key(_CLIENT, 5)
CLIENT_SECURITY = _key(_CLIENT, 8)

# O conteúdo de um arquivo: WPD_RESOURCE_DEFAULT
CONTENTS = _key("e81e79be-34f0-41bf-b53f-f1a06ae87842", 0)

_KEY = POINTER(PropertyKey)
_OUT = POINTER(c_void_p)

# O que o Windows responde nas falhas mais comuns, em português claro.
_REASONS = {
    0x80070005: "o Windows não deixou acessar o aparelho",
    0x80070015: "o Switch não está pronto",
    0x8007001F: "o Switch parou de responder no cabo",
    0x80070020: "outro programa está usando o Switch",
    0x80070027: "não há espaço no destino",
    0x80070037: "o Switch saiu do cabo",
    0x80070070: "não há espaço no destino",
    0x80070079: "o Switch demorou demais para responder, e o DBI pode ter travado",
    0x800700AA: "outro programa está usando o Switch",
    0x800703E3: "a transferência foi cancelada",
    0x8007045D: "o cabo ou a porta USB falhou",
    0x8007048F: "o Switch saiu do cabo",
    0x80070490: "o Switch saiu do cabo ou o DBI saiu do MTP",
    0x80042003: "o DBI recusou o arquivo",
    com.REGDB_E_CLASSNOTREG: "este Windows não tem suporte a MTP (nas edições N, instale o Media Feature Pack)",
}


def explain(error: ComError) -> str:
    reason = _REASONS.get(error.code)
    return f"{reason} ({error})" if reason else f"erro {error} do Windows"


@dataclass(frozen=True)
class PortableDevice:
    id: str
    name: str


@dataclass(frozen=True)
class Storage:
    """Um armazenamento do aparelho, como "5: SD Card install"."""

    id: str
    name: str
    free: Optional[int] = None
    capacity: Optional[int] = None


@dataclass(frozen=True)
class Item:
    """Um arquivo ou uma pasta dentro de um armazenamento."""

    id: str
    name: str
    is_dir: bool = False
    size: Optional[int] = None


# ----------------------------------------------------------------------
# Listas de propriedades (IPortableDeviceValues)
# ----------------------------------------------------------------------
def _new_values() -> ComPtr:
    return com.create(CLSID_VALUES, IID_VALUES)


def _set_string(values: ComPtr, key: PropertyKey, text: str) -> None:
    values.method(7, _KEY, c_wchar_p)(byref(key), text)


def _set_uint(values: ComPtr, key: PropertyKey, number: int) -> None:
    values.method(9, _KEY, c_uint32)(byref(key), number)


def _set_uint64(values: ComPtr, key: PropertyKey, number: int) -> None:
    values.method(13, _KEY, c_uint64)(byref(key), number)


def _set_guid(values: ComPtr, key: PropertyKey, guid: GUID) -> None:
    values.method(27, _KEY, POINTER(GUID))(byref(key), byref(guid))


def _get_string(values: ComPtr, key: PropertyKey) -> str:
    text = c_void_p()
    try:
        values.method(8, _KEY, _OUT)(byref(key), byref(text))
    except ComError:
        return ""
    return com.take_string(text)


def _get_uint64(values: ComPtr, key: PropertyKey) -> Optional[int]:
    number = c_uint64()
    try:
        values.method(14, _KEY, POINTER(c_uint64))(byref(key), byref(number))
    except ComError:
        return None
    return number.value


def _get_guid(values: ComPtr, key: PropertyKey) -> Optional[GUID]:
    guid = GUID()
    try:
        values.method(28, _KEY, POINTER(GUID))(byref(key), byref(guid))
    except ComError:
        return None
    return guid


# ----------------------------------------------------------------------
# Aparelhos
# ----------------------------------------------------------------------
def list_devices() -> list[PortableDevice]:
    """Aparelhos portáteis ligados agora. Não abre nenhum deles."""
    with com.create(CLSID_MANAGER, IID_MANAGER) as manager:
        manager.method(4)()  # RefreshDeviceList: sem isso a lista fica velha
        get_devices = manager.method(3, _OUT, POINTER(c_uint32))
        count = c_uint32(0)
        get_devices(None, byref(count))
        if not count.value:
            return []
        ids = (c_void_p * count.value)()
        get_devices(ctypes.cast(ids, _OUT), byref(count))
        found = [com.take_string(c_void_p(address)) for address in ids if address]
        return [PortableDevice(device_id, _friendly_name(manager, device_id)) for device_id in found]


def _friendly_name(manager: ComPtr, device_id: str) -> str:
    # O nome amigável pode não existir; a descrição quase sempre existe.
    for index in (5, 6):
        get_name = manager.method(index, c_wchar_p, c_wchar_p, POINTER(c_uint32))
        length = c_uint32(0)
        try:
            get_name(device_id, None, byref(length))
            text = ctypes.create_unicode_buffer(length.value + 1)
            get_name(device_id, text, byref(length))
        except ComError:
            continue
        if text.value:
            return text.value
    return "aparelho USB"


class Session:
    """Um aparelho aberto. Use com ``with``."""

    def __init__(self, device: PortableDevice):
        self.device = device
        self._device = ComPtr()
        self._content = ComPtr()

    def __enter__(self) -> "Session":
        try:
            self._device = com.create(CLSID_DEVICE, IID_DEVICE)
            with _new_values() as client:
                _set_string(client, CLIENT_NAME, "Cartucho")
                _set_uint(client, CLIENT_MAJOR, 1)
                _set_uint(client, CLIENT_MINOR, 0)
                _set_uint(client, CLIENT_REVISION, 0)
                _set_uint(client, CLIENT_SECURITY, SECURITY_IMPERSONATION)
                self._device.method(3, c_wchar_p, c_void_p)(self.device.id, client.ptr)
            self._device.method(5, _OUT)(byref(self._content.ptr))
        except ComError as exc:
            self.close()
            raise CartuchoError(f"Não consegui abrir {self.device.name}: {explain(exc)}.") from exc
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def close(self) -> None:
        self._content.release()
        if self._device:
            try:
                self._device.method(8)()
            except ComError:
                pass  # o aparelho já saiu do cabo
            self._device.release()

    # --- Armazenamentos --------------------------------------------------
    def storages(self) -> list[Storage]:
        try:
            return self._storages()
        except ComError as exc:
            raise CartuchoError(f"Não consegui ler {self.device.name}: {explain(exc)}.") from exc

    def _storages(self) -> list[Storage]:
        found: list[Storage] = []
        with ComPtr() as properties, com.create(CLSID_KEYS, IID_KEYS) as keys:
            self._content.method(4, _OUT)(byref(properties.ptr))
            add_key = keys.method(5, _KEY)
            for key in (OBJECT_NAME, FUNCTIONAL_CATEGORY, STORAGE_DESCRIPTION, STORAGE_FREE, STORAGE_CAPACITY):
                add_key(byref(key))
            get_values = properties.method(5, c_wchar_p, c_void_p, _OUT)
            for object_id in self._children(ROOT_OBJECT):
                with ComPtr() as values:
                    try:
                        get_values(object_id, keys.ptr, byref(values.ptr))
                    except ComError:
                        continue
                    category = _get_guid(values, FUNCTIONAL_CATEGORY)
                    if category is not None and category != STORAGE_CATEGORY:
                        continue
                    # O nome do destino pode vir em qualquer um dos dois campos.
                    names = dict.fromkeys(
                        filter(None, (_get_string(values, OBJECT_NAME), _get_string(values, STORAGE_DESCRIPTION)))
                    )
                    found.append(
                        Storage(
                            object_id,
                            " / ".join(names),
                            _get_uint64(values, STORAGE_FREE),
                            _get_uint64(values, STORAGE_CAPACITY),
                        )
                    )
        return found

    def system(self) -> str:
        """A versão que o aparelho informa. No DBI, a do sistema do Switch. Vazia se ele não diz."""
        try:
            with ComPtr() as properties, com.create(CLSID_KEYS, IID_KEYS) as keys, ComPtr() as values:
                self._content.method(4, _OUT)(byref(properties.ptr))
                keys.method(5, _KEY)(byref(DEVICE_VERSION))
                properties.method(5, c_wchar_p, c_void_p, _OUT)(ROOT_OBJECT, keys.ptr, byref(values.ptr))
                return _get_string(values, DEVICE_VERSION)
        except ComError:
            return ""

    # --- Pastas ----------------------------------------------------------
    def folder(self, parent: str) -> dict[str, str]:
        """O que há dentro de uma pasta: o nome, em minúsculas, e o id de cada item."""
        return {item.name.lower(): item.id for item in self.items(parent)}

    def items(self, parent: str) -> list[Item]:
        """Os arquivos e as pastas dentro de uma pasta ou de um armazenamento."""
        try:
            return self._items(parent)
        except ComError as exc:
            raise CartuchoError(f"Não consegui ler {self.device.name}: {explain(exc)}.") from exc

    def _items(self, parent: str) -> list[Item]:
        found: list[Item] = []
        with ComPtr() as properties, com.create(CLSID_KEYS, IID_KEYS) as keys:
            self._content.method(4, _OUT)(byref(properties.ptr))
            add_key = keys.method(5, _KEY)
            for key in (OBJECT_FILE_NAME, OBJECT_NAME, OBJECT_CONTENT_TYPE, OBJECT_SIZE):
                add_key(byref(key))
            get_values = properties.method(5, c_wchar_p, c_void_p, _OUT)
            for object_id in self._children(parent):
                with ComPtr() as values:
                    get_values(object_id, keys.ptr, byref(values.ptr))
                    name = _get_string(values, OBJECT_FILE_NAME) or _get_string(values, OBJECT_NAME)
                    is_dir = _get_guid(values, OBJECT_CONTENT_TYPE) == FOLDER
                    found.append(Item(object_id, name, is_dir, None if is_dir else _get_uint64(values, OBJECT_SIZE)))
        return found

    def make_folder(self, parent: str, name: str) -> str:
        """Cria uma pasta e devolve o id dela."""
        created = c_void_p()
        try:
            with _new_values() as values:
                _set_string(values, OBJECT_PARENT_ID, parent)
                _set_string(values, OBJECT_NAME, name)
                _set_string(values, OBJECT_FILE_NAME, name)
                _set_guid(values, OBJECT_CONTENT_TYPE, FOLDER)
                self._content.method(6, c_void_p, _OUT)(values.ptr, byref(created))
        except ComError as exc:
            raise CartuchoError(f"Não consegui criar a pasta {name}: {explain(exc)}.") from exc
        return com.take_string(created)

    def delete(self, object_id: str) -> None:
        """Apaga um arquivo. Uma pasta com algo dentro não é apagada."""
        text = ctypes.create_unicode_buffer(object_id)
        wanted = _PropVariant(VT_LPWSTR, 0, 0, 0, ctypes.addressof(text), None)
        try:
            with com.create(CLSID_VARIANTS, IID_VARIANTS) as ids:
                ids.method(5, POINTER(_PropVariant))(byref(wanted))  # copia o texto
                self._content.method(8, c_uint32, c_void_p, c_void_p)(0, ids.ptr, None)
        except ComError as exc:
            raise CartuchoError(f"Não consegui apagar o arquivo antigo no Switch: {explain(exc)}.") from exc

    def rename(self, object_id: str, name: str) -> None:
        try:
            with ComPtr() as properties, _new_values() as values, ComPtr() as results:
                self._content.method(4, _OUT)(byref(properties.ptr))
                _set_string(values, OBJECT_FILE_NAME, name)
                refused = properties.method(6, c_wchar_p, c_void_p, _OUT)(object_id, values.ptr, byref(results.ptr))
        except ComError as exc:
            raise CartuchoError(f"Não consegui renomear para {name} no Switch: {explain(exc)}.") from exc
        if refused:  # S_FALSE: o aparelho recusou, sem dar erro
            raise CartuchoError(f"O Switch não deixou renomear para {name}.")

    def _children(self, parent: str) -> list[str]:
        ids: list[str] = []
        with ComPtr() as listing:
            self._content.method(3, c_uint32, c_wchar_p, c_void_p, _OUT)(0, parent, None, byref(listing.ptr))
            get_next = listing.method(3, c_uint32, _OUT, POINTER(c_uint32))
            while True:
                batch, fetched = (c_void_p * 16)(), c_uint32(0)
                get_next(16, ctypes.cast(batch, _OUT), byref(fetched))
                if not fetched.value:
                    return ids
                ids += [com.take_string(c_void_p(address)) for address in batch[: fetched.value]]

    # --- Leitura ---------------------------------------------------------
    def read(self, item: Item, target: Path, should_stop: Callable[[], bool] = lambda: False) -> int:
        """Copia um arquivo do aparelho para o PC. Devolve quantos bytes vieram."""
        got = c_uint32(0)
        block = c_uint32(0)
        done = 0
        try:
            with ComPtr() as resources, ComPtr() as stream:
                self._content.method(5, _OUT)(byref(resources.ptr))
                resources.method(5, c_wchar_p, _KEY, c_uint32, POINTER(c_uint32), _OUT)(
                    item.id, byref(CONTENTS), 0, byref(block), byref(stream.ptr)
                )
                size = min(max(block.value, DEFAULT_BLOCK), MAX_BLOCK)
                buffer = ctypes.create_string_buffer(size)
                view = memoryview(buffer)
                read = stream.method(3, c_void_p, c_uint32, POINTER(c_uint32))
                with open(target, "wb") as handle:
                    while not should_stop():
                        read(ctypes.addressof(buffer), size, byref(got))
                        if not got.value:
                            break
                        handle.write(view[: got.value])
                        done += got.value
        except ComError as exc:
            raise CartuchoError(f"Não consegui ler {item.name} do Switch: {explain(exc)}.") from exc
        except OSError as exc:
            raise CartuchoError(f"Não consegui gravar {target.name} no PC: {exc.strerror or exc}.") from exc
        if should_stop():
            raise StoppedError(f"Cópia de {item.name} parada.")
        if item.size is not None and done != item.size:
            raise CartuchoError(f"{item.name} veio incompleto do Switch ({done} de {item.size} bytes).")
        return done

    # --- Envio -----------------------------------------------------------
    def send(
        self,
        storage: Storage,
        file: Path,
        name: str,
        progress: Optional[ProgressCallback] = None,
        should_stop: Callable[[], bool] = lambda: False,
        stall_timeout: float = STALL_TIMEOUT,
        block_size: Optional[int] = None,
        pause: Callable[[int, int], float] = lambda sent, total: 0.0,
    ) -> float:
        """Manda um arquivo e só volta quando o aparelho confirma o fim.

        Uma thread vigia o Parar e o envio travado, porque a escrita pode
        ficar presa esperando o Switch. Sobe ``StoppedError`` se pediram para
        parar, ``UnconfirmedError`` se tudo foi mas o aparelho não confirmou e
        ``CartuchoError`` nas outras falhas. Sem ``block_size``, vale o tamanho
        de bloco que o aparelho prefere.

        ``pause`` diz quantos segundos esperar depois de cada bloco (veja
        ``rhythm.py``). Devolve quanto o aparelho demorou para confirmar.
        """
        answer = 0.0
        total = file.stat().st_size
        moved = [time.monotonic()]
        finished = threading.Event()
        stopped = threading.Event()
        stalled = threading.Event()
        failure: type[CartuchoError] = CartuchoError

        with ComPtr() as stream, ComPtr() as control:
            try:
                preferred = self._create_object(storage, name, total, stream)
                try:
                    control.ptr = stream.query(IID_DATA_STREAM).ptr
                except ComError as exc:
                    if exc.code != com.E_NOINTERFACE:
                        raise

                def watch() -> None:
                    with com.apartment():
                        while not finished.wait(0.2):
                            if should_stop():
                                stopped.set()
                            elif time.monotonic() - moved[0] > stall_timeout:
                                stalled.set()
                            else:
                                continue
                            if control:
                                try:
                                    control.method(15)()  # IPortableDeviceDataStream::Cancel
                                except ComError:
                                    pass  # a escrita presa volta com erro sozinha
                            return

                watcher = threading.Thread(target=watch, daemon=True, name="cartucho-usb-parar")
                watcher.start()
                try:
                    if progress:
                        progress(0, total)
                    cancelled = stopped, stalled
                    self._copy(stream, file, total, block_size or preferred, progress, moved, cancelled, pause)
                    if not stopped.is_set() and not stalled.is_set():
                        # O Windows só espera um minuto pela resposta. Se o DBI
                        # demorar mais, dá erro mesmo com o jogo instalado.
                        failure = UnconfirmedError
                        asked = time.monotonic()
                        stream.method(8, c_uint32)(0)  # Commit: o DBI termina de gravar
                        answer = time.monotonic() - asked
                finally:
                    finished.set()
                    watcher.join(5)
            except OSError as exc:  # ComError também é um OSError
                if not stopped.is_set() and not stalled.is_set():
                    reason = explain(exc) if isinstance(exc, ComError) else str(exc)
                    raise failure(f"Falha ao enviar {file.name} pelo cabo: {reason}.") from exc
        if stopped.is_set():
            raise StoppedError(f"Envio de {file.name} parado.")
        if stalled.is_set():
            raise failure(
                f"Falha ao enviar {file.name} pelo cabo: nada andou por {stall_timeout / 60:.0f} minutos."
            )
        return answer

    def _create_object(self, storage: Storage, name: str, size: int, stream: ComPtr) -> int:
        """Abre o arquivo no aparelho e devolve o tamanho de bloco que ele prefere."""
        block = c_uint32(0)
        with _new_values() as values:
            _set_string(values, OBJECT_PARENT_ID, storage.id)
            _set_string(values, OBJECT_NAME, name)
            _set_string(values, OBJECT_FILE_NAME, name)
            _set_uint64(values, OBJECT_SIZE, size)
            _set_guid(values, OBJECT_CONTENT_TYPE, GENERIC_FILE)
            _set_guid(values, OBJECT_FORMAT, FORMAT_UNSPECIFIED)
            self._content.method(7, c_void_p, _OUT, POINTER(c_uint32), c_void_p)(
                values.ptr, byref(stream.ptr), byref(block), None
            )
        return min(max(block.value, DEFAULT_BLOCK), MAX_BLOCK)

    @staticmethod
    def _copy(
        stream: ComPtr,
        file: Path,
        total: int,
        block_size: int,
        progress: Optional[ProgressCallback],
        moved: list[float],
        cancelled: tuple[threading.Event, threading.Event],
        pause: Callable[[int, int], float],
    ) -> None:
        write = stream.method(4, c_void_p, c_uint32, POINTER(c_uint32))
        # Um bloco só, reaproveitado: sem criar memória nova a cada leitura.
        buffer = ctypes.create_string_buffer(block_size)
        view = memoryview(buffer)
        address = ctypes.addressof(buffer)
        written = c_uint32(0)
        sent = 0
        wait = pause(0, total)
        with open(file, "rb", buffering=0) as handle:
            while not any(event.is_set() for event in cancelled):
                size = handle.readinto(view[:FINAL_BLOCK] if wait else view)
                if not size:
                    break
                offset = 0
                while offset < size:
                    write(address + offset, size - offset, byref(written))
                    if not written.value:
                        raise OSError("o Switch parou de aceitar dados")
                    offset += written.value
                sent += size
                moved[0] = time.monotonic()
                if progress:
                    progress(sent, total)
                wait = pause(sent, total)
                if wait:
                    cancelled[0].wait(wait)  # o Parar não precisa esperar
        if sent != total and not any(event.is_set() for event in cancelled):
            raise OSError("o arquivo mudou de tamanho durante o envio")
