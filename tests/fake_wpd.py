"""Um Switch com o DBI no MTP, feito de objetos COM de verdade.

As interfaces vêm da biblioteca de tipos do próprio Windows, então quem está
errado sobre a posição ou os parâmetros de uma função quebra aqui do mesmo
jeito que quebraria com um aparelho no cabo. Só roda no Windows.
"""

import ctypes
import threading
import time
from ctypes import POINTER, c_ulong, c_void_p, c_wchar_p, cast

import comtypes
import comtypes.client
from comtypes import COMMETHOD, GUID, HRESULT, COMObject

from cartucho import com, wpd

api = comtypes.client.GetModule("portabledeviceapi.dll")

S_OK, S_FALSE = 0, 1
GEN_FAILURE = -2147024865  # 0x8007001F
ABORTED = -2147023901  # 0x800703E3
STG_E_INVALID = -2147287039
TIMED_OUT = -2147024775  # 0x80070079: o Windows cansou de esperar

ole32 = ctypes.windll.ole32
ole32.CoTaskMemAlloc.restype = c_void_p
ole32.CoTaskMemAlloc.argtypes = [ctypes.c_size_t]


class IPortableDeviceDataStream(api.IStream):
    _iid_ = GUID("{88E04DB3-1012-4D64-9996-F703A950D3F4}")
    _idlflags_ = []
    _methods_ = [
        COMMETHOD([], HRESULT, "GetObjectID", (["out"], POINTER(c_wchar_p), "id")),
        COMMETHOD([], HRESULT, "Cancel"),
    ]


def com_string(text):
    data = ctypes.create_unicode_buffer(text)
    address = ole32.CoTaskMemAlloc(ctypes.sizeof(data))
    ctypes.memmove(address, data, ctypes.sizeof(data))
    return address


def put_address(out, address):
    cast(out, POINTER(c_void_p))[0] = address


def give(out, obj, interface):
    """Entrega um ponteiro com a contagem de referência já somada."""
    pointer = obj.QueryInterface(interface)
    pointer.AddRef()
    put_address(out, cast(pointer, c_void_p).value)


def read_values(address):
    """As propriedades que o Cartucho mandou, lidas pela interface oficial."""
    values = cast(address, POINTER(api.IPortableDeviceValues))
    values.AddRef()  # o comtypes solta uma referência quando ``values`` acaba
    key = lambda k: ctypes.cast(ctypes.byref(k), POINTER(api._tagpropertykey))  # noqa: E731
    return {
        "parent": values.GetStringValue(key(wpd.OBJECT_PARENT_ID)),
        "name": values.GetStringValue(key(wpd.OBJECT_NAME)),
        "file": values.GetStringValue(key(wpd.OBJECT_FILE_NAME)),
        "size": values.GetUnsignedLargeIntegerValue(key(wpd.OBJECT_SIZE)),
        "type": str(values.GetGuidValue(key(wpd.OBJECT_CONTENT_TYPE))),
    }


class FakeStream(COMObject):
    _com_interfaces_ = [IPortableDeviceDataStream, api.IStream, api.ISequentialStream]

    def __init__(self, switch, info):
        super().__init__()
        self.switch, self.info, self.data = switch, info, bytearray()
        self.cancelled = threading.Event()

    def ISequentialStream_RemoteWrite(self, this, data, size, written):
        self.switch.write_sizes.append(size)
        if self.switch.freeze:  # o Switch travou: só o Cancel solta
            return ABORTED if self.cancelled.wait(20) else GEN_FAILURE
        if self.switch.delay:
            time.sleep(self.switch.delay)
        if self.cancelled.is_set():
            return ABORTED
        if self.switch.unplug_after is not None and len(self.data) >= self.switch.unplug_after:
            return GEN_FAILURE
        # Aceita no máximo 100 mil bytes por vez, para testar a escrita parcial.
        size = min(size, 100_000)
        self.data += ctypes.string_at(data, size)
        cast(written, POINTER(c_ulong))[0] = size
        return S_OK

    def IStream_Commit(self, this, flags):
        if len(self.data) != self.info["size"]:
            return STG_E_INVALID
        self.switch.installed.append((self.info, bytes(self.data)))
        if self.info["parent"].split("/")[0] == "s1":  # guardado no cartão
            self.switch.files.append(f"{self.info['parent']}/{self.info['name']}")
        return self.switch.finish()

    def IPortableDeviceDataStream_Cancel(self, this):
        self.switch.cancels += 1
        self.cancelled.set()
        return S_OK


class FakeEnum(COMObject):
    _com_interfaces_ = [api.IEnumPortableDeviceObjectIDs]

    def __init__(self, ids):
        super().__init__()
        self.ids = list(ids)

    def IEnumPortableDeviceObjectIDs_Next(self, this, count, out, fetched):
        batch, self.ids = self.ids[:count], self.ids[count:]
        for index, text in enumerate(batch):
            cast(out, POINTER(c_void_p))[index] = com_string(text)
        cast(fetched, POINTER(c_ulong))[0] = len(batch)
        return S_OK if len(batch) == count else S_FALSE


class FakeProperties(COMObject):
    _com_interfaces_ = [api.IPortableDeviceProperties]

    def __init__(self, switch):
        super().__init__()
        self.switch = switch

    def IPortableDeviceProperties_GetValues(self, this, object_id, keys, out):
        values = wpd._new_values()
        if object_id == wpd.ROOT_OBJECT:
            wpd._set_string(values, wpd.DEVICE_VERSION, self.switch.system)
            put_address(out, values.ptr.value)
            return S_OK
        if object_id not in self.switch.storages:  # um item de uma pasta: "s1/Nintendo/Contents"
            wpd._set_string(values, wpd.OBJECT_FILE_NAME, object_id.rsplit("/", 1)[1])
            is_file = object_id in self.switch.files
            wpd._set_guid(values, wpd.OBJECT_CONTENT_TYPE, wpd.GENERIC_FILE if is_file else wpd.FOLDER)
            wpd._set_uint64(values, wpd.OBJECT_SIZE, self.switch.sizes.get(object_id, 0))
            put_address(out, values.ptr.value)
            return S_FALSE
        name, free = self.switch.storages[object_id]
        wpd._set_string(values, wpd.OBJECT_NAME, name)
        wpd._set_guid(values, wpd.FUNCTIONAL_CATEGORY, wpd.STORAGE_CATEGORY)
        if free is not None:
            wpd._set_uint64(values, wpd.STORAGE_FREE, free)
        put_address(out, values.ptr.value)
        return S_FALSE  # o Windows responde assim quando falta alguma propriedade

    def IPortableDeviceProperties_SetValues(self, this, object_id, values, results):
        asked = cast(cast(values, c_void_p).value, POINTER(api.IPortableDeviceValues))
        asked.AddRef()
        old = ctypes.wstring_at(object_id) if not isinstance(object_id, str) else object_id
        name = asked.GetStringValue(ctypes.cast(ctypes.byref(wpd.OBJECT_FILE_NAME), POINTER(api._tagpropertykey)))
        if self.switch.refuses_rename:
            return 1  # S_FALSE
        self.switch.files[self.switch.files.index(old)] = f"{old.rsplit('/', 1)[0]}/{name}"
        return S_OK


class FakeContent(COMObject):
    _com_interfaces_ = [api.IPortableDeviceContent]

    def __init__(self, switch):
        super().__init__()
        self.switch = switch

    def IPortableDeviceContent_EnumObjects(self, this, flags, parent, filter_, out):
        items = self.switch.storages if parent == "DEVICE" else self.switch.inside(parent)
        give(out, FakeEnum(items), api.IEnumPortableDeviceObjectIDs)
        return S_OK

    def IPortableDeviceContent_Properties(self, this, out):
        give(out, FakeProperties(self.switch), api.IPortableDeviceProperties)
        return S_OK

    def IPortableDeviceContent_CreateObjectWithPropertiesAndData(self, this, values, stream, block, cookie):
        info = read_values(cast(values, c_void_p).value)
        give(stream, FakeStream(self.switch, info), api.IStream)
        cast(block, POINTER(c_ulong))[0] = self.switch.block
        return S_OK

    def IPortableDeviceContent_CreateObjectWithPropertiesOnly(self, this, values, created):
        asked = cast(cast(values, c_void_p).value, POINTER(api.IPortableDeviceValues))
        asked.AddRef()
        key = lambda k: ctypes.cast(ctypes.byref(k), POINTER(api._tagpropertykey))  # noqa: E731
        assert str(asked.GetGuidValue(key(wpd.OBJECT_CONTENT_TYPE))).strip("{}").lower().startswith("27e2e392")
        path = f"{asked.GetStringValue(key(wpd.OBJECT_PARENT_ID))}/{asked.GetStringValue(key(wpd.OBJECT_NAME))}"
        self.switch.folders.append(path)
        put_address(created, com_string(path))
        return S_OK

    def IPortableDeviceContent_Delete(self, this, options, ids, results):
        asked = cast(cast(ids, c_void_p).value, POINTER(api.IPortableDevicePropVariantCollection))
        asked.AddRef()
        count = c_ulong()
        asked.GetCount(ctypes.byref(count))
        for index in range(count.value):
            variant = wpd._PropVariant()
            asked.GetAt(index, ctypes.cast(ctypes.byref(variant), POINTER(api.tag_inner_PROPVARIANT)))
            assert options == 0 and variant.kind == wpd.VT_LPWSTR
            self.switch.deleted.append(ctypes.wstring_at(variant.text))
            self.switch.files.remove(self.switch.deleted[-1])
        return S_OK


class FakeDevice(COMObject):
    _com_interfaces_ = [api.IPortableDevice]

    def __init__(self, switch):
        super().__init__()
        self.switch = switch

    def IPortableDevice_Open(self, this, device_id, client):
        if self.switch.busy:  # ainda gravando o que recebeu
            self.switch.busy -= 1
            self.switch.opened += 1  # o Cartucho fecha mesmo o que não abriu
            return TIMED_OUT
        if device_id != self.switch.id:
            return GEN_FAILURE
        self.switch.opened += 1
        return S_OK

    def IPortableDevice_Content(self, this, out):
        give(out, FakeContent(self.switch), api.IPortableDeviceContent)
        return S_OK

    def IPortableDevice_Close(self, this):
        self.switch.closed += 1
        return S_OK


class FakeManager(COMObject):
    _com_interfaces_ = [api.IPortableDeviceManager]

    def __init__(self, switch):
        super().__init__()
        self.switch = switch

    def IPortableDeviceManager_RefreshDeviceList(self, this):
        return S_OK

    def IPortableDeviceManager_GetDevices(self, this, ids, count):
        found = [self.switch.id] if self.switch.plugged else []
        for index, text in enumerate(found if ids else []):
            cast(ids, POINTER(c_void_p))[index] = com_string(text)
        cast(count, POINTER(c_ulong))[0] = len(found)
        return S_OK

    def IPortableDeviceManager_GetDeviceFriendlyName(self, this, device_id, text, length):
        size = cast(length, POINTER(c_ulong))
        if text:
            ctypes.memmove(text, ctypes.create_unicode_buffer("Switch"), 14)
        size[0] = 7
        return S_OK


class FakeCableSwitch:
    """O que o teste controla e confere."""

    def __init__(self):
        self.id = r"\\?\usb#vid_057e&pid_0000#teste"
        self.plugged = True
        self.storages = {
            "s1": ("1: SD Card", 200 << 30),
            "s2": ("2: Nand USER", None),
            "s4": ("4: Installed games", None),
            "s5": ("5: SD Card install", 120 << 30),
            "s6": ("6: NAND install", 9 << 30),
        }
        self.block = 512 * 1024
        self.delay = 0.0
        self.freeze = False
        self.unplug_after = None
        self.silent = False  # recebe tudo, mas o Windows desiste de esperar a resposta
        self.busy = 0  # quantas vezes ainda não responde
        self.busy_after = 0  # ... depois de receber um jogo
        self.registers = []  # o que passa a existir no cartão quando instala
        self.stale = {}  # pastas que ele responde de memória, sem olhar de novo
        self.files = []  # caminhos como "s1/Nintendo/Contents/registered/00000000/x.nca"
        self.sizes = {}
        self.refuses_rename = False
        self.system = "22.5.0"
        self.folders = []  # as criadas pelo Cartucho
        self.deleted = []
        self.installed = []
        self.write_sizes = []
        self.opened = self.closed = self.cancels = 0

    def finish(self):
        self.files += self.registers
        self.busy = self.busy_after
        return TIMED_OUT if self.silent else S_OK

    def inside(self, parent):
        if parent in self.stale:
            return self.stale[parent]
        depth = parent.count("/") + 1
        paths = (f.split("/") for f in self.files + self.folders if f.startswith(parent + "/"))
        return list(dict.fromkeys("/".join(path[: depth + 1]) for path in paths))

    def create(self, clsid, iid):
        """Entra no lugar de ``com.create``: objetos falsos só para o aparelho."""
        fakes = {
            bytes(wpd.CLSID_DEVICE): (FakeDevice, api.IPortableDevice),
            bytes(wpd.CLSID_MANAGER): (FakeManager, api.IPortableDeviceManager),
        }
        if bytes(clsid) not in fakes:
            return self.real_create(clsid, iid)
        kind, interface = fakes[bytes(clsid)]
        result = com.ComPtr()
        give(ctypes.byref(result.ptr), kind(self), interface)
        return result

    def install(self, monkeypatch):
        self.real_create = com.create
        monkeypatch.setattr(com, "create", self.create)
        return self
