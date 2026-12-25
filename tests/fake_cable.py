"""Um cabo USB falso, no lugar do módulo ``wpd``. Roda em qualquer sistema."""

import threading
import time

from cartucho.client import CartuchoError, StoppedError
from cartucho.wpd import Item, PortableDevice, Storage

GB = 1 << 30
SWITCH = PortableDevice(r"\\?\usb#vid_057e&pid_201d#1", "Switch")
PHONE = PortableDevice(r"\\?\usb#vid_18d1&pid_4ee1#2", "Celular")

DBI = (
    Storage("s1", "1: External SD Card", 100 * GB, 200 * GB),
    Storage("s2", "2: Nand USER", 9 * GB, 25 * GB),
    Storage("s3", "3: Nand SYSTEM", GB, 2 * GB),
    Storage("s4", "4: Installed games", 0, 0),
    Storage("s5", "5: SD Card install", 0, 0),
    Storage("s6", "6: NAND install", 9 * GB, 25 * GB),
    Storage("s7", "7: Saves", 0, 0),
)
WITHOUT_INSTALL = tuple(s for s in DBI if "install" not in s.name.split())
MEMORY = (Storage("m1", "Memória interna compartilhada", 50 * GB, 128 * GB),)


class FakeCable:
    """``devices`` diz o que está no cabo; ``installed`` guarda o que chegou."""

    def __init__(self, devices=None):
        self.devices = {SWITCH: DBI} if devices is None else devices
        self.installed = []  # (id do armazenamento, nome, bytes)
        self.fail = {}  # nome do arquivo -> quantas vezes o envio falha
        self.broken = set()  # aparelhos que não abrem
        self.opened = 0
        self.card = {"s1/switch/DBI.nro": b"dbi", "s1/save.bin": b"antigo"}  # o que há no cartão SD
        self.folders = set()  # pastas que podem estar vazias
        self.system = ""  # a versão do sistema que o DBI informa
        self.read_only = False  # ROSaveFS=true no dbi.config
        self.hold = None  # um Event: o envio fica parado até ele ligar

    def list_devices(self):
        return list(self.devices)

    def Session(self, device):  # noqa: N802 (mesmo nome do wpd)
        return _Session(self, device)

    def hold_sending(self):
        self.hold = threading.Event()
        return self.hold


class _Session:
    def __init__(self, cable, device):
        self.cable = cable
        self.device = device

    def __enter__(self):
        self.cable.opened += 1
        if self.device in self.cable.broken or self.device not in self.cable.devices:
            raise CartuchoError(f"Não consegui abrir {self.device.name}: ele está ocupado.")
        return self

    def __exit__(self, *_exc):
        return None

    def system(self):
        return self.cable.system

    def storages(self):
        return list(self.cable.devices[self.device])

    def items(self, parent):
        everything = (*self.cable.card, *self.cable.folders)
        names = sorted({path[len(parent) + 1:].split("/")[0] for path in everything if path.startswith(parent + "/")})
        ids = [f"{parent}/{name}" for name in names]
        return [Item(i, i.rsplit("/", 1)[1], i not in self.cable.card, len(self.cable.card.get(i, b""))) for i in ids]

    def _writing(self, object_id):
        if self.cable.read_only and object_id.startswith("s7/"):
            raise CartuchoError("O Windows não deixou acessar o aparelho.")

    def delete(self, object_id):
        self._writing(object_id)
        if object_id in self.cable.card:
            del self.cable.card[object_id]
        else:
            assert not self.items(object_id), "o MTP não apaga uma pasta com algo dentro"
            self.cable.folders.discard(object_id)

    def make_folder(self, parent, name):
        self._writing(parent)
        self.cable.folders.add(f"{parent}/{name}")
        return f"{parent}/{name}"

    def read(self, item, target, should_stop=lambda: False):
        if should_stop():
            raise StoppedError("Parado.")
        if self.cable.fail.get(f"ler {item.name}", 0) > 0:
            self.cable.fail[f"ler {item.name}"] -= 1
            raise CartuchoError(f"Não consegui ler {item.name} do Switch: o Switch saiu do cabo.")
        return target.write_bytes(self.cable.card[item.id])

    def rename(self, object_id, name):
        self.cable.card[f"{object_id.rsplit('/', 1)[0]}/{name}"] = self.cable.card.pop(object_id)

    def send(self, storage, file, name, progress=None, should_stop=lambda: False, pause=None):
        data = file.read_bytes()
        if progress:
            progress(0, len(data))
            progress(len(data) // 2, len(data))
        while self.cable.hold and not self.cable.hold.is_set():
            if should_stop():
                raise StoppedError("Parado.")
            time.sleep(0.01)
        if self.cable.fail.get(file.name, 0) > 0:
            self.cable.fail[file.name] -= 1
            raise CartuchoError(f"Falha ao enviar {file.name} pelo cabo: o Switch saiu do cabo.")
        self._writing(storage.id)
        if storage.id.split("/")[0] in ("s1", "s7"):
            assert f"{storage.id}/{name}" not in self.cable.card, "o MTP guardaria dois com o mesmo nome"
            self.cable.card[f"{storage.id}/{name}"] = data
        else:
            self.cable.installed.append((storage.id, name, data))
        if progress:
            progress(len(data), len(data))
        return 0.0


def put_saves(cable, saves):
    """``{("Jogo", "Ana"): {"save.bin": b"..."}}``. Um jogo que começa com "-" não está instalado."""
    for (game, owner), files in saves.items():
        place = f"s7/{'Uninstalled' if game.startswith('-') else 'Installed'} games/{game.lstrip('-')}/{owner}"
        cable.folders.add(place)
        for name, data in files.items():
            cable.card[f"{place}/{name}"] = data
    return cable
