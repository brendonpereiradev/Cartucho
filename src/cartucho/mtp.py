"""Envio pelo cabo USB: o "Run MTP responder" do DBI.

Nesse modo o Switch aparece no PC como um aparelho portátil com vários
armazenamentos. Dois deles não guardam nada: o que chega em "SD Card install"
o DBI instala no cartão SD, e o que chega em "NAND install" ele instala na
memória interna. O número na frente do nome muda entre versões do DBI, então
o destino é achado pelas palavras do nome.
"""

from __future__ import annotations

import re
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import com, wpd
from .client import CartuchoError, ProgressCallback, RefusedError, StoppedError, UnconfirmedError
from .contents import content_ids, key_generation, registered_folder, system_needed
from .install import OnSwitch
from .rhythm import Rhythm
from .transport import ShouldStop, Sleep, Transport, never_stop, safe_name, stoppable_sleep
from .wpd import PortableDevice, Storage

AVAILABLE = wpd.AVAILABLE

SD, NAND = "sd", "nand"
DESTINATIONS = {SD: "Cartão SD", NAND: "Memória interna"}

# O que foi achado no cabo.
READY = "pronto"  # o DBI está no MTP e aceita instalar
NOTHING = "nada"  # nenhum aparelho portátil no cabo
OTHER = "outro"  # tem um aparelho, mas não é o DBI (um celular, por exemplo)
HIDDEN = "escondido"  # é o DBI, mas os destinos de instalar estão desligados
BROKEN = "erro"  # tem um aparelho, mas não deu para falar com ele
UNSUPPORTED = "sem_suporte"  # este sistema não tem como usar o cabo

HOW_TO_OPEN = "Ligue o cabo USB no Switch e, no DBI, escolha Run MTP responder."
HOW_TO_REOPEN = "Se a tela do DBI estiver parada, feche o DBI, abra de novo e escolha Run MTP responder."
WHERE_IS_THE_VERSION = "Veja o do seu Switch em Configurações do console > Console."
NO_ANSWER = 0x80070079  # o Windows cansou de esperar: o DBI não disse nem sim nem não
POLL_INTERVAL = 2.0
# Depois que tudo foi e o DBI não confirmou: quanto esperar ele voltar a responder.
ANSWER_WAIT = 600.0

# Pastas do Switch já lidas. O DBI e o Windows guardam o que viram na primeira
# vez e repetem a lista velha, então uma pasta só serve de prova uma vez.
_read_before: set[str] = set()

# A velocidade do DBI em cada destino, que vale de uma fila para a outra.
_rhythms = {SD: Rhythm(), NAND: Rhythm()}

_CONTENT = re.compile(r"\[([0-9A-F]{16})\]\s*\[v(\d+)\]", re.IGNORECASE)

# Palavras que só aparecem juntas nos armazenamentos do DBI.
_DBI_WORDS = ({"installed", "games"}, {"nand", "user"}, {"nand", "system"})


def _words(name: str) -> set[str]:
    return set(re.findall(r"[a-z]+", name.lower()))


def install_storage(storages: Iterable[Storage], destination: str) -> Optional[Storage]:
    """O armazenamento que instala em ``destination`` (``SD`` ou ``NAND``)."""
    for storage in storages:
        words = _words(storage.name)
        if "install" in words and destination in words:
            return storage
    return None


def card_storage(storages: Iterable[Storage], destination: str = SD) -> Optional[Storage]:
    """Onde o que está guardado aparece: "1: SD Card" ou "2: Nand USER"."""
    marks = {"sd", "card"} if destination == SD else {"nand", "user"}
    return next((s for s in storages if marks <= _words(s.name) and "install" not in _words(s.name)), None)


def looks_like_dbi(storages: Iterable[Storage]) -> bool:
    return any(marks <= _words(storage.name) for storage in storages for marks in _DBI_WORDS)


@dataclass(frozen=True)
class CableStatus:
    """O que tem no cabo agora."""

    kind: str
    device: Optional[PortableDevice] = None
    storages: tuple[Storage, ...] = field(default=())
    detail: str = ""
    games: Optional[OnSwitch] = None  # os jogos instalados, quando já deu tempo de ler
    system: str = ""  # a versão do sistema do Switch, como "22.5.0"

    @property
    def unsettled(self) -> bool:
        """Vale olhar de novo, mesmo sem nada ter entrado ou saído do cabo.

        Logo que o cabo entra, o Windows pode ainda não ter lido o aparelho. E
        quem está sem o destino pode ligar no dbi.config e reabrir o MTP
        depressa demais para a troca aparecer na lista.
        """
        return self.kind in (BROKEN, HIDDEN) or (self.kind == OTHER and not self.storages)

    def target(self, destination: str) -> Optional[Storage]:
        return install_storage(self.storages, destination)

    def free(self, destination: str) -> Optional[int]:
        """Espaço livre informado pelo Switch, ou None se ele não informou."""
        target = self.target(destination)
        if target is not None and target.free:
            return target.free
        # Alguns destinos de instalar não informam espaço; o do cartão informa.
        if destination == SD:
            for storage in self.storages:
                words = _words(storage.name)
                if {"sd", "card"} <= words and "install" not in words and storage.free:
                    return storage.free
        return None


def look(backend: Any = wpd) -> CableStatus:
    """Olha o cabo uma vez. Precisa rodar dentro de ``com.apartment()``."""
    try:
        devices = backend.list_devices()
    except com.ComError as exc:
        return CableStatus(BROKEN, detail=f"Não consegui ver os aparelhos USB: {wpd.explain(exc)}.")
    # Os da Nintendo primeiro, para não abrir o celular de alguém à toa.
    devices.sort(key=lambda device: "vid_057e" not in device.id.lower())
    result = CableStatus(NOTHING)
    for device in devices:
        try:
            with backend.Session(device) as session:
                storages = tuple(session.storages())
                system = session.system() if looks_like_dbi(storages) else ""
        except CartuchoError as exc:
            if result.kind == NOTHING:
                result = CableStatus(BROKEN, device, detail=str(exc))
            continue
        if any(install_storage(storages, destination) for destination in DESTINATIONS):
            return CableStatus(READY, device, storages, system=system)
        if looks_like_dbi(storages):
            return CableStatus(HIDDEN, device, storages, system=system)
        if result.kind == NOTHING:
            result = CableStatus(OTHER, device, storages)
    if result.kind == NOTHING:
        _read_before.clear()  # o DBI saiu do cabo: na volta ele lê tudo de novo
    return result


def installed_games(
    session: Any, storages: Iterable[Storage], should_stop: ShouldStop = never_stop
) -> Optional[dict[int, int]]:
    """A versão de cada jogo, atualização e DLC do Switch, por title ID.

    O DBI mostra uma pasta por jogo, e dentro dela um item por conteúdo, como
    ``Jogo [0100ABCD12340800][v65536][Update].nsp``. None quando não dá para
    saber: sem "Installed games", com outro jeito de escrever ou se mandaram parar.
    """
    place = next((s for s in storages if {"installed", "games"} <= _words(s.name)), None)
    if place is None:
        return None
    found: dict[int, int] = {}
    for game in session.items(place.id):
        if should_stop():
            return None
        for content in session.items(game.id) if game.is_dir else ():
            match = _CONTENT.search(content.name)
            if match:
                title_id, version = int(match.group(1), 16), int(match.group(2))
                found[title_id] = max(version, found.get(title_id, 0))
    return found or None


def explain(status: CableStatus, destination: str = SD) -> str:
    """O que fazer agora, numa frase. Vazio quando está tudo pronto."""
    if status.kind == UNSUPPORTED:
        return "O cabo USB só funciona no Windows. Neste sistema, use a rede."
    if status.kind == BROKEN:
        return f"{status.detail} Tire e ligue o cabo de novo, ou reabra o Run MTP responder."
    if status.kind == OTHER and status.device:
        return f"Achei {status.device.name}, mas ele não é o DBI. {HOW_TO_OPEN}"
    if status.kind == NOTHING:
        return HOW_TO_OPEN
    if status.target(destination) is None:
        option = "5: SD Card install" if destination == SD else "6: NAND install"
        return f"O DBI está sem o destino {DESTINATIONS[destination]}. No dbi.config, em [MTP Storages], ligue {option}."
    return ""


def is_installed(session: Any, storages: Iterable[Storage], destination: str, file: Path) -> Optional[bool]:
    """Procura no Switch os conteúdos de um jogo. None quando não dá para saber."""
    metas, others = content_ids(file)
    base = card_storage(storages, destination)
    if base is None or not metas:
        return None
    folders = list(_registered_folders(session, base.id))
    answers = [_look_for(session, folders, meta) for meta in metas]
    if None in answers and len(metas) == 1:
        # A pasta do índice já tinha sido lida: serve qualquer outro conteúdo.
        if any(_look_for(session, folders, other) for other in others):
            return True
    if False in answers:
        return False
    return None if None in answers else True


def _look_for(session: Any, folders: Iterable[tuple[bool, dict[str, str]]], content_id: str) -> Optional[bool]:
    """Procura um conteúdo nas pastas ``registered``. None se a resposta pode ser velha."""
    fresh = False
    for first_time, folder in folders:
        place = folder.get(registered_folder(content_id))
        if place is None:
            fresh = fresh or first_time
            continue
        first_time = place not in _read_before
        _read_before.add(place)
        # Um arquivo ou, no cartão, uma pasta com o arquivo em partes.
        if any(name.startswith(content_id) for name in session.folder(place)):
            return True
        fresh = fresh or first_time
    return False if fresh else None


def _registered_folders(session: Any, base: str) -> Iterable[tuple[bool, dict[str, str]]]:
    """O que há em cada ``registered`` (a do sistema e as das memórias virtuais) e se é a primeira leitura."""
    root = session.folder(base)
    places = [root]
    if "nintendo" in root:
        places.append(session.folder(root["nintendo"]))
    for virtual in ("emutendo", "emummc"):
        if virtual not in root:
            continue
        inside = session.folder(root[virtual])
        places.append(inside)
        if "contents" in inside:
            continue
        for name, folder_id in inside.items():
            if "." not in name:  # emuMMC/RAW1/Nintendo, por exemplo
                deeper = session.folder(folder_id)
                places += [deeper, session.folder(deeper["nintendo"])] if "nintendo" in deeper else [deeper]
    for place in places:
        if "contents" in place:
            contents = session.folder(place["contents"])
            if "registered" in contents:
                place = contents["registered"]
                first_time = place not in _read_before
                _read_before.add(place)
                yield first_time, session.folder(place)


def _apartment(backend: Any):
    return com.apartment() if backend is wpd else nullcontext()


class MtpTransport(Transport):
    """Manda para o destino de instalação do DBI, pelo cabo."""

    host = "cabo USB"
    port = 0

    def __init__(self, destination: str = SD, backend: Any = wpd):
        self.destination = destination
        self.backend = backend

    def wait_ready(
        self,
        max_wait: float,
        should_stop: ShouldStop = never_stop,
        sleep: Optional[Sleep] = None,
        on_wait: Optional[Callable[[], None]] = None,
    ) -> bool:
        sleep = sleep or stoppable_sleep(should_stop)
        deadline = time.monotonic() + max_wait
        with _apartment(self.backend):
            while not should_stop():
                status = look(self.backend)
                problem = explain(status, self.destination)
                if not problem:
                    return True
                if time.monotonic() >= deadline:
                    raise CartuchoError(problem)
                if on_wait:
                    on_wait()
                sleep(POLL_INTERVAL)
        return False

    def send(self, file: Path, progress: Optional[ProgressCallback], should_stop: ShouldStop) -> Optional[str]:
        # Abre o aparelho de novo a cada arquivo: se o cabo sair no meio de um
        # jogo, os seguintes não são afetados.
        with _apartment(self.backend):
            status = look(self.backend)
            target = status.target(self.destination)
            if status.device is None or target is None:
                raise CartuchoError(explain(status, self.destination))
            rhythm = _rhythms[self.destination]
            sending = rhythm.start(file)
            try:
                with self.backend.Session(status.device) as session:
                    answer = session.send(target, file, safe_name(file), progress, should_stop, pause=sending)
                rhythm.learn(sending, answer)
            except UnconfirmedError as lost:
                rhythm.learn(sending, None)
                self._confirm(file, lost, should_stop)
        return None

    def _confirm(self, file: Path, lost: UnconfirmedError, should_stop: ShouldStop) -> None:
        """Tudo foi, mas o DBI não respondeu: vê no próprio Switch se o jogo entrou.

        O DBI só volta a responder quando termina de instalar, então basta uma
        olhada. Sobe ``CartuchoError`` se o jogo não está lá, e aí vale mandar
        de novo, e ``UnconfirmedError`` se não deu para saber.
        """
        sleep = stoppable_sleep(should_stop)
        generation, system = key_generation(file), ""
        give_up = time.monotonic() + ANSWER_WAIT
        while time.monotonic() < give_up:
            sleep(POLL_INTERVAL)
            if should_stop():
                raise StoppedError(f"Envio de {file.name} parado.")
            status = look(self.backend)
            if status.device is None or status.target(self.destination) is None:
                continue
            system = status.system
            try:
                with self.backend.Session(status.device) as session:
                    found = is_installed(session, status.storages, self.destination, file)
            except CartuchoError:
                continue  # ainda ocupado: olha de novo daqui a pouco
            if found:
                return
            if found is None:
                break
            text, needs = f"{file.name} foi inteiro, mas o DBI não instalou.", why_refused(generation, system)
            if needs and getattr(lost.__cause__, "code", NO_ANSWER) != NO_ANSWER:
                raise RefusedError(f"{text} {needs}") from lost  # ele respondeu que não
            raise CartuchoError(f"{text} {needs}".strip()) from lost
        raise UnconfirmedError(
            f"{file.name} foi inteiro, mas o DBI não confirmou. Veja na tela dele se instalou antes de mandar de novo. "
            f"{why_refused(generation, system)}".strip()
        ) from lost


def why_refused(generation: int, system: str = "") -> str:
    """O jogo pede um sistema que o Switch não tem, ou talvez não tenha."""
    needed = system_needed(generation, system)
    if not needed:
        return ""
    return f"Ele precisa do sistema {needed}" + (f", e o seu Switch está no {system}." if system else f". {WHERE_IS_THE_VERSION}")


class CableWatcher(threading.Thread):
    """Avisa quando o Switch entra ou sai do cabo.

    Ver a lista de aparelhos é barato; abrir um deles não é. Então só abre de
    novo quando a lista muda, quando a última leitura falhou ou quando pedem.
    Fica parado enquanto ``pause()`` estiver valendo (com a fila rodando, por
    exemplo, para não disputar o cabo com o envio).
    """

    def __init__(
        self,
        on_change: Callable[[CableStatus], None],
        backend: Any = wpd,
        interval: float = POLL_INTERVAL,
    ):
        super().__init__(daemon=True, name="cartucho-cabo")
        self.on_change = on_change
        self.backend = backend
        self.interval = interval
        self._active = threading.Event()
        self._wake = threading.Event()
        self._fresh = threading.Event()
        self._closed = False
        self._games: Optional[OnSwitch] = None  # uma leitura por vez que o Switch entra no cabo
        self._since = 0.0

    def resume(self) -> None:
        """Volta a olhar, começando por uma leitura nova."""
        self._fresh.set()
        self._active.set()
        self._wake.set()

    def pause(self) -> None:
        self._active.clear()

    def close(self) -> None:
        self._closed = True
        self._active.set()
        self._wake.set()

    def run(self) -> None:
        with _apartment(self.backend):
            seen: Optional[frozenset[str]] = None
            last: Optional[CableStatus] = None
            while True:
                self._active.wait()
                if self._closed:
                    return
                if self._fresh.is_set():
                    self._fresh.clear()
                    seen = last = None
                try:
                    present = frozenset(device.id for device in self.backend.list_devices())
                except com.ComError:
                    present = frozenset()
                if last is None or present != seen or last.unsettled:
                    status = self._look()
                    seen = present
                    if status.kind not in (READY, HIDDEN):
                        self._games, self._since = None, 0.0
                    elif not self._since:
                        self._since = time.time()
                    status = replace(status, games=self._games)
                    if status != last and not self._stopped():
                        last = status
                        self.on_change(status)
                    if self._since and self._games is None and self._read_games(status):
                        last = replace(status, games=self._games)
                        self.on_change(last)
                self._wake.wait(self.interval)
                self._wake.clear()

    def _look(self) -> CableStatus:
        """Um erro que ninguém previu não pode acabar com a thread: o cabo nunca mais seria visto."""
        try:
            return look(self.backend)
        except Exception as exc:  # noqa: BLE001
            return CableStatus(BROKEN, detail=f"Erro inesperado ao ler o cabo: {exc}.")

    def _stopped(self) -> bool:
        return self._closed or not self._active.is_set()

    def _read_games(self, status: CableStatus) -> bool:
        """Depois de avisar que o Switch chegou, vê o que ele tem instalado. Com muitos jogos leva uns segundos."""
        try:
            with self.backend.Session(status.device) as session:
                games = installed_games(session, status.storages, self._stopped)
        except Exception:  # noqa: BLE001 - sem a lista, vale a anotação do Cartucho
            return False
        if games is None or self._stopped():
            return False
        self._games = OnSwitch(games, self._since)
        return True
