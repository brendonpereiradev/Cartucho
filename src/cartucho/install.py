"""Fila de instalação pelo DBI.

A fila (``run_queue``) não sabe como o arquivo chega no Switch: isso é com um
``Transport``: a rede (``ftp_transport.py``) ou o cabo USB (``mtp.py``).
``install_queue`` é um atalho para a fila pelo FTP.

Este módulo manda uma fila de arquivos NSP, NSZ, XCI ou XCZ, um por vez,
tenta de novo quando a conexão cai e guarda o que já foi instalado, para que
dê para deixar rodando de madrugada e retomar se algo parar no meio.
"""

from __future__ import annotations

import functools
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Iterable, Optional

from .client import CartuchoError, ProgressCallback, StoppedError, UnconfirmedError
from .contents import key_generation
from .files import file_size, read_json, write_json
from .ftp_transport import (  # noqa: F401 - quem usa a fila também importa daqui
    DBI_INSTALL_PORT,
    INSTALL_TIMEOUT,
    FtpTransport,
    copy_warning,
    only_copies,
    wait_for_switch,
)
from .text import human_duration, human_size, plural
from .transport import Transport, stoppable_sleep

if TYPE_CHECKING:
    from .history import History

INSTALLABLE_EXTENSIONS = {".nsp", ".nsz", ".xci", ".xcz"}
DEFAULT_STATE_FILE = Path.home() / ".cartucho" / "instalados.json"
DEFAULT_QUEUE_FILE = Path.home() / ".cartucho" / "fila.json"


def find_installables(paths: Iterable[str | os.PathLike]) -> list[Path]:
    """Junta os arquivos instaláveis de uma lista de arquivos e pastas."""
    found: list[Path] = []
    for item in paths:
        path = Path(item)
        if path.is_dir():
            errors: list[OSError] = []
            in_folder: list[Path] = []
            # os.walk pula as subpastas que não dá para ler em vez de travar.
            for folder, _dirs, names in os.walk(path, onerror=errors.append):
                for name in names:
                    if Path(name).suffix.lower() in INSTALLABLE_EXTENSIONS:
                        candidate = Path(folder) / name
                        if candidate.is_file():
                            in_folder.append(candidate)
            if not in_folder and errors:
                raise CartuchoError(f"Não consegui ler a pasta {path.name}: {errors[0].strerror or errors[0]}")
            found.extend(sorted(in_folder))
        elif path.is_file():
            if path.suffix.lower() not in INSTALLABLE_EXTENSIONS:
                raise CartuchoError(
                    f"{path.name} não é NSP, NSZ, XCI ou XCZ, então o DBI não instala."
                )
            found.append(path)
        else:
            raise CartuchoError(f"Arquivo ou pasta não encontrado: {path}")
    # Remove repetidos mantendo a ordem.
    return order_queue(list(dict.fromkeys(path.resolve() for path in found)))


@dataclass
class Scan:
    """O que saiu da leitura do disco, com o tamanho de cada arquivo da fila."""

    files: list[Path]
    sizes: dict[Path, Optional[int]]  # None: o arquivo sumiu do PC
    generations: dict[Path, int]  # a chave que cada um pede (veja contents.py)
    ignored: int = 0  # arquivos soltos que não são jogo
    added: int = 0


def scan(paths: Iterable[str | os.PathLike], current: Iterable[Path] = ()) -> Scan:
    """Lê do disco os jogos de ``paths`` e junta com a fila ``current``.

    Uma pasta num HD externo ou na rede pode demorar para responder, então a
    janela chama isto numa thread. Soltar jogos junto com outros arquivos (um
    .txt, uma imagem) não barra tudo: os que não são jogo só são contados.
    """
    paths, current = [Path(p) for p in paths], list(current)
    games = [p for p in paths if p.suffix.lower() in INSTALLABLE_EXTENSIONS or not p.is_file()]
    if paths and not games:
        raise CartuchoError("Não achei NSP, NSZ, XCI ou XCZ aí.")
    new = find_installables(games)
    if paths and not new:
        raise CartuchoError("Não achei NSP, NSZ, XCI ou XCZ aí.")
    files = order_queue(list(dict.fromkeys(current + new)))
    sizes = {file: file_size(file) for file in files}
    return Scan(
        files=files,
        sizes=sizes,
        generations={file: _generation(file, size) for file, size in sizes.items() if size},
        ignored=len(paths) - len(games),
        added=len(files) - len(set(current)),
    )


@functools.lru_cache(maxsize=4096)
def _generation(file: Path, _size: int) -> int:
    """Lida uma vez por arquivo: a fila é conferida toda vez que a janela volta para a frente."""
    return key_generation(file)


# ----------------------------------------------------------------------
# Ordem da fila: jogo base, depois atualização, depois DLC
# ----------------------------------------------------------------------
BASE, UPDATE, DLC = "base", "atualização", "DLC"
_KIND_RANK = {BASE: 0, UPDATE: 1, DLC: 2}
_TITLE_ID = re.compile(r"(?<![0-9A-Fa-f])(01[0-9A-Fa-f]{14})(?![0-9A-Fa-f])")
_UPDATE_WORDS = re.compile(r"\b(upd|update|patch|atualiza[cç][aã]o)\b", re.IGNORECASE)
_DLC_WORDS = re.compile(r"\b(dlc|addon|add-on|aoc)\b", re.IGNORECASE)


@dataclass
class QueueItem:
    """Como o Cartucho entendeu um arquivo da fila."""

    path: Path
    kind: str
    title_id: Optional[int]
    base_id: Optional[int]

    @property
    def title_id_hex(self) -> str:
        return f"{self.title_id:016X}" if self.title_id is not None else "?"


def classify(path: Path) -> QueueItem:
    """Descobre se o arquivo é jogo base, atualização ou DLC.

    Usa o title ID no nome do arquivo quando ele existe (o padrão
    ``Nome [0100ABCD12340000][v0].nsp``). Pelas regras de title ID do Switch:
    o jogo base termina em ``000``, a atualização é o ID base com ``800`` no
    fim, e a DLC é o ID base somado de ``0x1000`` mais o número da DLC.
    Sem title ID, olha palavras no nome (UPD, Update, DLC). Se nada bater,
    trata como jogo base.
    """
    name = path.stem.replace("_", " ")
    match = _TITLE_ID.search(name)
    if match:
        title_id = int(match.group(1), 16)
        low = title_id & 0xFFF
        if low == 0x000:
            return QueueItem(path, BASE, title_id, title_id)
        if low == 0x800:
            return QueueItem(path, UPDATE, title_id, title_id & ~0xFFF)
        return QueueItem(path, DLC, title_id, (title_id - 0x1000) & ~0xFFF)
    if _DLC_WORDS.search(name):
        return QueueItem(path, DLC, None, None)
    if _UPDATE_WORDS.search(name):
        return QueueItem(path, UPDATE, None, None)
    return QueueItem(path, BASE, None, None)


def order_queue(files: list[Path]) -> list[Path]:
    """Põe cada jogo na ordem base, atualização, DLC.

    Arquivos do mesmo jogo (mesmo title ID base) ficam juntos, na ordem em
    que o jogo apareceu pela primeira vez. Arquivos sem title ID ficam
    agrupados pela pasta onde estão.
    """
    items = [classify(f) for f in files]
    first_seen: dict[object, int] = {}

    def group(item: QueueItem) -> object:
        if item.base_id is not None:
            return ("id", item.base_id)
        return ("pasta", str(item.path.parent))

    for position, item in enumerate(items):
        first_seen.setdefault(group(item), position)

    def sort_key(pair):
        position, item = pair
        dlc_number = (item.title_id or 0) & 0xFFF if item.kind == DLC else 0
        return (first_seen[group(item)], _KIND_RANK[item.kind], dlc_number, position)

    return [item.path for _, item in sorted(enumerate(items), key=sort_key)]


_VERSION = re.compile(r"[\[(]v(\d+)[\])]", re.IGNORECASE)
_WHEN = "%Y-%m-%d %H:%M:%S"


@dataclass(frozen=True)
class OnSwitch:
    """O que o próprio Switch diz que tem instalado, lido pelo cabo."""

    versions: dict[int, int]  # title ID -> versão
    since: float  # quando este Switch entrou no cabo (``time.time()``)

    def has(self, file: Path) -> Optional[bool]:
        """O Switch tem este arquivo, na mesma versão ou mais novo? None: o nome não diz o que ele é."""
        title_id = classify(file).title_id
        if title_id is None:
            return None
        installed, version = self.versions.get(title_id), _VERSION.search(file.stem)
        return installed is not None and (version is None or installed >= int(version.group(1)))


class InstallState:
    """Lembra quais arquivos já foram enviados (nome + tamanho).

    A anotação não sabe o que você apagou do Switch depois. Por isso, com
    ``on_switch``, vale o que está lá de verdade. ``again`` são os arquivos que
    você mandou instalar de novo, mesmo já estando no Switch. Com ``skip``
    desligado nada é pulado, mas o que for enviado continua sendo anotado.
    """

    def __init__(
        self,
        path: Optional[Path],
        on_switch: Optional[OnSwitch] = None,
        again: Optional[set[Path]] = None,
        skip: bool = True,
    ):
        self.path = path
        self.skip = skip
        self.on_switch = on_switch
        self.again = set() if again is None else again
        self._lock = threading.Lock()  # a janela pode esquecer um jogo com a fila rodando
        self.done: dict[str, dict] = {}
        if path and path.exists():
            try:
                loaded = read_json(path)
            except (OSError, ValueError):
                loaded = {}
            self.done = loaded if isinstance(loaded, dict) else {}

    @staticmethod
    def key(file: Path, size: Optional[int] = None) -> str:
        if size is None:
            size = file_size(file)
        return f"{file.name}|{'?' if size is None else size}"

    def is_done(self, file: Path, size: Optional[int] = None) -> bool:
        """Já foi instalado? Com ``size``, responde sem olhar o disco."""
        if not self.skip or self.path is None or file in self.again:
            return False
        note = self.done.get(self.key(file, size)) if self.done else None
        there = self.confirmed(file)
        if there is None:
            return note is not None
        # O DBI lê os jogos uma vez só: o que foi enviado depois ainda não está na lista dele.
        return there or (note is not None and self._after(note, self.on_switch.since))

    def confirmed(self, file: Path) -> Optional[bool]:
        """O que o Switch responde. None quando não dá para perguntar a ele."""
        return self.on_switch.has(file) if self.on_switch else None

    @staticmethod
    def _after(note: Any, moment: float) -> bool:
        when = note.get("instalado_em") if isinstance(note, dict) else None
        return isinstance(when, str) and when >= time.strftime(_WHEN, time.localtime(moment))

    def mark_done(self, file: Path) -> None:
        with self._lock:
            self.again.discard(file)
            self.done[self.key(file)] = {"arquivo": str(file), "instalado_em": time.strftime(_WHEN)}
            self._save()

    def forget(self, files: Iterable[Path]) -> None:
        """Esquece que estes arquivos foram instalados, para mandar de novo."""
        with self._lock:
            for file in files:
                self.again.add(file)
                self.done.pop(self.key(file), None)
            self._save()

    def _save(self) -> None:
        if self.path:
            write_json(self.path, self.done)


class SavedQueue:
    """Guarda a fila que ainda falta, para continuar depois de fechar o app.

    Se o PC desligar ou o Cartucho fechar no meio da madrugada, a próxima
    abertura oferece continuar de onde parou. Arquivos que sumiram do disco
    ficam de fora.
    """

    def __init__(self, path: Optional[Path] = DEFAULT_QUEUE_FILE):
        self.path = path

    def save(self, files: list[Path]) -> None:
        if not self.path:
            return
        if not files:
            self.clear()
            return
        write_json(self.path, {"salvo_em": time.strftime("%Y-%m-%d %H:%M:%S"), "arquivos": [str(f) for f in files]})

    def load(self) -> list[Path]:
        return [f for f in self._read() if f.is_file()]

    def away(self) -> list[Path]:
        """Os que estão num disco que não está ligado agora: não sumiram, podem voltar."""
        return [f for f in self._read() if f.anchor and not Path(f.anchor).exists()]

    def _read(self) -> list[Path]:
        if not self.path or not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [Path(f) for f in data.get("arquivos", [])]
        except (OSError, ValueError, AttributeError, TypeError):
            return []

    def clear(self) -> None:
        if self.path:
            try:
                self.path.unlink()
            except OSError:
                pass


class LiveQueue:
    """Fila que pode mudar enquanto a instalação roda.

    A janela troca a lista do que falta com ``set_pending`` quando você
    adiciona ou remove jogos no meio do envio, e a thread da fila pega o
    próximo arquivo com ``pop``. O arquivo que está sendo enviado fica em
    ``current`` e não sai da fila por aqui.
    """

    def __init__(self, files: Iterable[Path] = ()):
        self._lock = threading.Lock()
        self._pending = list(files)
        self.current: Optional[Path] = None

    def pop(self) -> Optional[Path]:
        with self._lock:
            self.current = self._pending.pop(0) if self._pending else None
            return self.current

    def set_pending(self, files: Iterable[Path]) -> None:
        with self._lock:
            self._pending = [f for f in files if f != self.current]

    def pending(self) -> list[Path]:
        with self._lock:
            return list(self._pending)

    def finish(self) -> None:
        with self._lock:
            self.current = None


@dataclass
class InstallReport:
    installed: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)
    stopped: bool = False
    # Foi para o cartão SD como um arquivo comum, sem instalar.
    copied: list[Path] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failed and not self.copied


def game_title(path: Path) -> str:
    """Nome do jogo a partir do nome do arquivo, sem as tags entre colchetes."""
    name = path.stem.replace("_", " ")
    for mark in ("[", "("):
        if mark in name:
            name = name.split(mark, 1)[0]
    name = _UPDATE_WORDS.sub("", name)
    name = _DLC_WORDS.sub("", name)
    name = re.sub(r"\s+", " ", name).strip(" -.")
    return name or path.stem


@dataclass
class GameGroup:
    """Arquivos de um mesmo jogo, já na ordem base, atualização, DLC."""

    title: str
    items: list[QueueItem]


def group_queue(files: list[Path]) -> list[GameGroup]:
    """Agrupa a fila (já ordenada por ``order_queue``) por jogo."""
    groups: list[GameGroup] = []
    index: dict[object, GameGroup] = {}
    for file in files:
        item = classify(file)
        key = ("id", item.base_id) if item.base_id is not None else ("pasta", str(file.parent))
        group = index.get(key)
        if group is None:
            group = GameGroup(title=game_title(file), items=[])
            index[key] = group
            groups.append(group)
        if item.kind == BASE and all(i.kind != BASE for i in group.items):
            group.title = game_title(file)
        group.items.append(item)
    return groups


# Situações de cada arquivo na fila (mostradas na janela).
PENDING, SENDING, RETRYING, FINISHING, SENT, COPIED, SKIPPED, NOTED, FAILED, STOPPED = (
    "na fila",
    "enviando",
    "repetindo",
    "finalizando",
    "enviado",
    "só copiado",
    "já instalado",  # o Switch confirma
    "já enviado",  # só a anotação do Cartucho diz
    "falhou",
    "parado",
)


def install_queue(
    files: "list[Path] | LiveQueue",
    host: str,
    port: int = DBI_INSTALL_PORT,
    remote_dir: str = "/",
    timeout: float = INSTALL_TIMEOUT,
    user: str = "anonymous",
    password: str = "",
    **options,
) -> InstallReport:
    """A fila pelo FTP do DBI. As outras opções são as de ``run_queue``."""
    return run_queue(files, FtpTransport(host, port, remote_dir, user, password, timeout), **options)


def run_queue(
    files: "list[Path] | LiveQueue",
    transport: Transport,
    state: Optional[InstallState] = None,
    retries: int = 3,
    retry_delay: float = 10,
    progress_factory: Optional[Callable[[int, int, Path], Optional[ProgressCallback]]] = None,
    on_status: Optional[Callable[[int, Path, str], None]] = None,
    should_stop: Callable[[], bool] = lambda: False,
    log: Callable[[str], None] = print,
    sleep: Optional[Callable[[float], None]] = None,
    history: Optional["History"] = None,
    reconnect_wait: float = 0,
    on_warning: Optional[Callable[[str], None]] = None,
    on_problem: Optional[Callable[[Path, str], None]] = None,
) -> InstallReport:
    """Manda cada arquivo pelo ``transport``, um por vez.

    ``files`` pode ser uma ``LiveQueue``, que a janela muda enquanto a fila
    roda (adicionar ou remover jogos no meio do envio).

    ``should_stop`` é o botão Parar: ele corta o arquivo que está indo na
    hora, acorda as esperas e marca o resto como parado. O DBI não guarda um
    arquivo pela metade, então o jogo cortado volta inteiro na próxima vez.

    Com ``reconnect_wait`` (segundos), quando um envio cai o Cartucho espera
    o DBI voltar a responder antes da próxima tentativa, em vez de gastar as
    tentativas em poucos segundos. O DBI instala enquanto recebe e não
    retoma um arquivo do meio, então a nova tentativa manda o arquivo
    inteiro de novo.

    Cada arquivo enviado ou que falhou vai para ``history``, e o motivo de
    cada falha ou nova tentativa vai para ``on_problem``.

    Se o destino parecer errado, avisa em ``on_warning``. Se um arquivo foi
    só copiado, ele não é anotado como instalado e a fila para, para não
    encher o SD à toa.
    """
    state = state or InstallState(None)
    queue = files if isinstance(files, LiveQueue) else LiveQueue(files)
    sleep = sleep or stoppable_sleep(should_stop)
    report = InstallReport()
    index = 0
    checked = False

    def status(position: int, file: Path, text: str) -> None:
        if on_status:
            on_status(position, file, text)

    def problem(file: Path, reason: str) -> None:
        if on_problem:
            on_problem(file, reason)

    def record(file: Path, size: int, started: float, attempts: int, error: str = "") -> None:
        if history:
            seconds = time.monotonic() - started
            history.record(file, size, seconds, not error, attempts, transport.host, transport.port, error)

    def fail(file: Path, size: int, started: float, attempts: int, reason: str) -> None:
        record(file, size, started, attempts, reason)
        report.failed.append((file, reason))
        problem(file, reason)
        status(index, file, FAILED)

    def stop_rest() -> None:
        rest = queue.pending()
        queue.set_pending([])
        for offset, rest_file in enumerate(rest, start=1):
            status(index + offset, rest_file, STOPPED)
        report.stopped = True
        log("Fila parada.")

    def send(file: Path, tag: str, total: int) -> _Sent:
        """Manda um arquivo, repetindo enquanto houver tentativas."""
        error = why = ""
        for attempt in range(1, retries + 1):
            status(index, file, SENDING if attempt == 1 else RETRYING)
            pace = Pace(tag, log, progress_factory(index, total, file) if progress_factory else None)
            try:
                return _Sent(attempt, copied=transport.send(file, pace, should_stop), pace=pace.summary())
            except StoppedError:
                return _Sent(attempt, stopped=True)
            except UnconfirmedError as exc:  # pode ter instalado: não manda tudo de novo
                return _Sent(attempt, error=str(exc), unconfirmed=True, why=f" ({exc.__cause__})" if exc.__cause__ else "")
            except CartuchoError as exc:
                error, why = str(exc), f" ({exc.__cause__})" if exc.__cause__ else ""
            except OSError as exc:  # o HD externo saiu no meio, por exemplo: os outros jogos seguem
                error, why = f"Não consegui ler {file.name} no PC: {exc.strerror or exc}.", ""
            if should_stop():
                return _Sent(attempt, stopped=True)
            if attempt == retries:
                break
            problem(file, error)
            if reconnect_wait > 0:
                log(f"{tag}: caiu na tentativa {attempt} de {retries}. {error}{why} Esperando o DBI voltar.")
            else:
                log(f"{tag}: falhou na tentativa {attempt} de {retries}. {error}{why} Tentando de novo em {retry_delay:.0f}s.")
            sleep(retry_delay)
            if reconnect_wait > 0:
                try:
                    if not transport.wait_ready(reconnect_wait, should_stop, sleep):
                        return _Sent(attempt, stopped=True)
                except CartuchoError as wait_error:
                    return _Sent(attempt, error=str(wait_error))
            if should_stop():
                return _Sent(attempt, stopped=True)
        return _Sent(retries, error=error, why=why)

    while True:
        if should_stop():
            stop_rest()
            break
        file = queue.pop()
        if file is None:
            break
        index += 1
        total = index + len(queue.pending())
        tag = f"[{index}/{total}] {file.name}"
        size, started = file_size(file), time.monotonic()

        if state.is_done(file, size):
            log(f"{tag}: já foi antes, pulando.")
            report.skipped.append(file)
            status(index, file, SKIPPED)
            continue
        if size is None:
            fail(file, 0, started, 0, "O arquivo sumiu do PC antes de ser enviado.")
            log(f"{tag}: o arquivo sumiu do PC antes de ser enviado.")
            continue
        if not checked:
            checked = True
            warning = transport.check()
            if warning:
                log(warning)
                if on_warning:
                    on_warning(warning)

        log(f"{tag}: enviando {human_size(size)} ({transport.host}).")
        sent = send(file, tag, total)
        queue.finish()
        if sent.stopped:
            status(index, file, STOPPED)
            log(f"{tag}: parado no meio. Ele vai inteiro de novo da próxima vez.")
            stop_rest()
            break
        if sent.error:
            fail(file, size, started, sent.attempts, sent.error)
            tries = "" if sent.unconfirmed else f"desisti depois de {plural(sent.attempts, 'tentativa')}. "
            log(f"{tag}: {tries}{sent.error}{sent.why}")
            continue
        if sent.copied:
            record(file, size, started, sent.attempts, sent.copied)
            report.copied.append(file)
            problem(file, sent.copied)
            status(index, file, COPIED)
            log(f"{tag}: {sent.copied}")
            stop_rest()
            break
        record(file, size, started, sent.attempts)
        state.mark_done(file)
        report.installed.append(file)
        status(index, file, SENT)
        log(f"{tag}: enviado para instalação{sent.pace}.")

    return report


@dataclass
class _Sent:
    """Como terminou o envio de um arquivo."""

    attempts: int
    error: str = ""
    unconfirmed: bool = False
    stopped: bool = False
    copied: Optional[str] = None
    pace: str = ""
    why: str = ""  # a resposta do Windows, só para o registro


class Pace:
    """Anota no registro o ritmo do envio de um arquivo.

    Sem isso, uma fila lenta que dá certo não deixa pista nenhuma. O tempo
    depois do último byte fica separado: é o DBI terminando de gravar.
    """

    INTERVAL = 300  # segundos entre duas anotações

    def __init__(
        self,
        tag: str,
        log: Callable[[str], None],
        progress: Optional[ProgressCallback] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.tag, self.log, self.progress, self.clock = tag, log, progress, clock
        self.began = self.noted = clock()
        self.noted_bytes = self.total = 0
        self.all_out: Optional[float] = None

    def __call__(self, sent: int, total: int) -> None:
        now = self.clock()
        self.total = total
        if sent >= total:
            if self.all_out is None:
                self.all_out = now
        elif now - self.noted >= self.INTERVAL:
            speed = human_size((sent - self.noted_bytes) / (now - self.noted))
            self.log(f"{self.tag}: {human_size(sent)} de {human_size(total)}, {speed}/s.")
            self.noted, self.noted_bytes = now, sent
        if self.progress:
            self.progress(sent, total)

    def summary(self) -> str:
        """' em 4min 10s (3,9 MB/s), mais 12s gravando no Switch'."""
        if self.all_out is None:
            return ""
        sending, ending = self.all_out - self.began, self.clock() - self.all_out
        text = f" em {human_duration(sending)}"
        if sending >= 1:
            text += f" ({human_size(self.total / sending)}/s)"
        return f"{text}, mais {human_duration(ending)} gravando no Switch" if ending >= 1 else text
