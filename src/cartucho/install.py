"""Fila de instalação pelo FTP do DBI.

O DBI tem um servidor FTP com duas portas: na 5000 ele mostra o cartão SD e
na 6000 ele instala o que recebe. Segundo a documentação do DBI, jogos em
formato NSP, NSZ, XCI ou XCZ enviados para a porta 6000 são instalados
automaticamente.

Este módulo envia uma fila de arquivos para essa porta, um por vez, tenta de
novo quando a conexão cai e guarda o que já foi instalado, para que dê para
deixar rodando de madrugada e retomar se algo parar no meio.
"""

from __future__ import annotations

import ftplib
import json
import os
import posixpath
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Iterable, Optional

from .client import CartuchoError, ProgressCallback, StoppedError, SwitchFTP, normalize_remote

if TYPE_CHECKING:
    from .history import History

DBI_INSTALL_PORT = 6000
INSTALLABLE_EXTENSIONS = {".nsp", ".nsz", ".xci", ".xcz"}
# A resposta final do servidor só chega quando o DBI termina de gravar,
# então o tempo limite precisa ser bem maior que no envio comum.
INSTALL_TIMEOUT = 900
# Tempo das conferências rápidas antes e depois do envio.
CHECK_TIMEOUT = 15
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
    unique: dict[Path, None] = {}
    for path in found:
        unique.setdefault(path.resolve(), None)
    return order_queue(list(unique))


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


class InstallState:
    """Lembra quais arquivos já foram instalados (nome + tamanho)."""

    def __init__(self, path: Optional[Path]):
        self.path = path
        self.done: dict[str, dict] = {}
        if path and path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                loaded = {}
            self.done = loaded if isinstance(loaded, dict) else {}

    @staticmethod
    def key(file: Path) -> str:
        return f"{file.name}|{file.stat().st_size}"

    def is_done(self, file: Path) -> bool:
        try:
            return self.key(file) in self.done
        except OSError:  # o arquivo sumiu do PC
            return False

    def mark_done(self, file: Path) -> None:
        try:
            key = self.key(file)
        except OSError:
            key = f"{file.name}|?"
        self.done[key] = {
            "arquivo": str(file),
            "instalado_em": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if self.path:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.done, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp.replace(self.path)
            except OSError:
                pass  # sem permissão para gravar não pode parar a fila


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
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = {"salvo_em": time.strftime("%Y-%m-%d %H:%M:%S"), "arquivos": [str(f) for f in files]}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def load(self) -> list[Path]:
        if not self.path or not self.path.exists():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            files = [Path(f) for f in data.get("arquivos", [])]
        except (OSError, ValueError, AttributeError, TypeError):
            return []
        return [f for f in files if f.is_file()]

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


def stoppable_sleep(should_stop: Callable[[], bool]) -> Callable[[float], None]:
    """Um sleep que acorda logo quando pedem para parar."""

    def nap(seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while not should_stop():
            left = deadline - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.2, left))

    return nap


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


def only_copies(host: str, port: int, user: str = "anonymous", password: str = "") -> bool:
    """A porta parece ser a dos arquivos do SD, e não a de instalação?

    Pela documentação do DBI a 6000 instala, então nela nem pergunta. Nas
    outras, olha se a raiz tem as pastas do cartão SD.
    """
    if port == DBI_INSTALL_PORT:
        return False
    try:
        with SwitchFTP(host, port=port, user=user, password=password, timeout=CHECK_TIMEOUT) as sw:
            return sw.shows_sd_card()
    except (CartuchoError, OSError, EOFError, ftplib.Error):
        return False


def stayed_on_sd(host: str, port: int, remote_path: str, user: str = "anonymous", password: str = "") -> bool:
    """Depois do envio: o arquivo ficou guardado no SD em vez de ser instalado?

    Quem instala consome o arquivo. Se não der para conferir, responde que
    ficou: é melhor não anotar como instalado algo que ninguém confirmou.
    """
    try:
        with SwitchFTP(host, port=port, user=user, password=password, timeout=CHECK_TIMEOUT) as sw:
            return sw.has_file(remote_path)
    except (CartuchoError, OSError, EOFError, ftplib.Error):
        return True


def copy_warning(port: int) -> str:
    return (
        f"A porta {port} mostra os arquivos do cartão SD, então talvez só copie os jogos sem instalar. "
        f"No DBI, a porta que instala é a {DBI_INSTALL_PORT}."
    )


def wait_for_switch(
    host: str,
    port: int,
    max_wait: float,
    interval: float = 15,
    on_wait: Optional[Callable[[], None]] = None,
    sleep: Optional[Callable[[float], None]] = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> bool:
    """Espera o servidor do DBI aparecer na rede, por até ``max_wait`` segundos.

    Devolve False se ``should_stop`` pedir para parar antes.
    """
    sleep = sleep or stoppable_sleep(should_stop)
    deadline = time.monotonic() + max_wait
    while True:
        if should_stop():
            return False
        try:
            with SwitchFTP(host, port=port, timeout=10):
                return True
        except CartuchoError:
            if time.monotonic() >= deadline:
                raise CartuchoError(
                    f"O DBI não respondeu em {host}:{port}. Abra o DBI e escolha "
                    "\"Run FTP server\"."
                )
            if on_wait:
                on_wait()
            sleep(interval)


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
PENDING, SENDING, RETRYING, FINISHING, SENT, COPIED, SKIPPED, FAILED, STOPPED = (
    "na fila",
    "enviando",
    "repetindo",
    "finalizando",
    "enviado",
    "só copiado",
    "pulado",
    "falhou",
    "parado",
)


@dataclass
class PreviewRow:
    """Uma linha da prévia da fila."""

    position: int
    item: QueueItem
    size: int
    already_installed: bool


def preview_queue(files: list[Path], state: Optional[InstallState] = None) -> list[PreviewRow]:
    """Mostra como a fila vai ficar, sem enviar nada."""
    state = state or InstallState(None)
    return [
        PreviewRow(
            position=index,
            item=classify(file),
            size=file.stat().st_size,
            already_installed=state.is_done(file),
        )
        for index, file in enumerate(files, start=1)
    ]


def install_queue(
    files: "list[Path] | LiveQueue",
    host: str,
    port: int = DBI_INSTALL_PORT,
    remote_dir: str = "/",
    state: Optional[InstallState] = None,
    retries: int = 3,
    retry_delay: float = 10,
    timeout: float = INSTALL_TIMEOUT,
    user: str = "anonymous",
    password: str = "",
    progress_factory: Optional[Callable[[int, int, Path], Optional[ProgressCallback]]] = None,
    on_status: Optional[Callable[[int, Path, str], None]] = None,
    should_stop: Callable[[], bool] = lambda: False,
    log: Callable[[str], None] = print,
    sleep: Optional[Callable[[float], None]] = None,
    history: Optional["History"] = None,
    reconnect_wait: float = 0,
    on_warning: Optional[Callable[[str], None]] = None,
) -> InstallReport:
    """Envia cada arquivo para a porta de instalação do DBI.

    Abre uma conexão nova por arquivo: se o Switch cair no meio de um jogo,
    os seguintes não são afetados e o jogo que falhou é tentado de novo.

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

    Cada arquivo enviado ou que falhou vai para ``history``.

    Se a porta mostrar o cartão SD, avisa em ``on_warning`` e confere depois
    do envio se o arquivo ficou parado lá. Se ficou, ele foi só copiado: não
    é anotado como instalado e a fila para, para não encher o SD à toa.
    """
    state = state or InstallState(None)
    queue = files if isinstance(files, LiveQueue) else LiveQueue(files)
    sleep = sleep or stoppable_sleep(should_stop)
    report = InstallReport()
    index = 0
    sd_port: Optional[bool] = None

    def status(position: int, file: Path, text: str) -> None:
        if on_status:
            on_status(position, file, text)

    def stop_rest() -> None:
        rest = queue.pending()
        queue.set_pending([])
        for offset, rest_file in enumerate(rest, start=1):
            status(index + offset, rest_file, STOPPED)
        report.stopped = True
        log("Fila parada.")

    while True:
        if should_stop():
            stop_rest()
            break
        file = queue.pop()
        if file is None:
            break
        index += 1
        total = index + len(queue.pending())

        if state.is_done(file):
            log(f"[{index}/{total}] {file.name}: já instalado antes, pulando.")
            report.skipped.append(file)
            status(index, file, SKIPPED)
            continue

        if sd_port is None:
            sd_port = only_copies(host, port, user, password)
            if sd_port:
                log(copy_warning(port))
                if on_warning:
                    on_warning(copy_warning(port))

        last_error = ""
        started = time.monotonic()
        try:
            size = file.stat().st_size
        except OSError:
            message = "O arquivo sumiu do PC antes de ser enviado."
            if history:
                history.record(file, 0, 0, False, 0, host, port, message)
            report.failed.append((file, message))
            status(index, file, FAILED)
            log(f"[{index}/{total}] {file.name}: {message}")
            continue
        attempt = 0
        stopped_now = False
        copied = False
        for attempt in range(1, retries + 1):
            status(index, file, SENDING if attempt == 1 else RETRYING)
            progress = progress_factory(index, total, file) if progress_factory else None
            try:
                with SwitchFTP(
                    host, port=port, user=user, password=password, timeout=timeout
                ) as sw:
                    sw.upload(file, remote_dir, progress=progress, should_stop=should_stop)
            except StoppedError:
                stopped_now = True
                break
            except CartuchoError as exc:
                last_error = str(exc)
                if should_stop():
                    stopped_now = True
                    break
                if attempt < retries:
                    if reconnect_wait > 0:
                        log(
                            f"[{index}/{total}] {file.name}: a conexão caiu na tentativa {attempt} "
                            f"de {retries}. Esperando o DBI voltar."
                        )
                        sleep(retry_delay)
                        try:
                            if not wait_for_switch(host, port, max_wait=reconnect_wait, sleep=sleep,
                                                   should_stop=should_stop):
                                stopped_now = True
                                break
                        except CartuchoError as wait_error:
                            last_error = str(wait_error)
                            break
                    else:
                        log(
                            f"[{index}/{total}] {file.name}: falhou na tentativa {attempt} "
                            f"de {retries}. Tentando de novo em {retry_delay:.0f}s."
                        )
                        sleep(retry_delay)
                        if should_stop():
                            stopped_now = True
                            break
                continue
            if sd_port and stayed_on_sd(
                host, port, posixpath.join(normalize_remote(remote_dir), file.name), user, password
            ):
                copied = True
                break
            if history:
                history.record(file, size, time.monotonic() - started, True, attempt, host, port)
            state.mark_done(file)
            report.installed.append(file)
            status(index, file, SENT)
            log(f"[{index}/{total}] {file.name}: enviado para instalação.")
            break
        else:
            attempt = retries
        queue.finish()
        if copied:
            message = f"Foi só copiado para o cartão SD pela porta {port}, sem instalar."
            if history:
                history.record(file, size, time.monotonic() - started, False, attempt, host, port, message)
            report.copied.append(file)
            status(index, file, COPIED)
            log(f"[{index}/{total}] {file.name}: {message}")
            stop_rest()
            break
        if not state.is_done(file) and (stopped_now or should_stop()):
            status(index, file, STOPPED)
            log(f"[{index}/{total}] {file.name}: parado no meio. Ele vai inteiro de novo da próxima vez.")
            continue  # o começo do laço marca o resto como parado
        if not state.is_done(file):
            if history:
                history.record(file, size, time.monotonic() - started, False, attempt, host, port, last_error)
            report.failed.append((file, last_error))
            status(index, file, FAILED)
            log(f"[{index}/{total}] {file.name}: desisti depois de {retries} tentativas. {last_error}")

    return report
