"""Os saves do Switch pelo cabo USB: listar, copiar para o PC e trocar.

O DBI mostra os saves no MTP como "7: Saves", com uma pasta por jogo e, dentro
dela, uma por dono: ``Installed games/Jogo/Usuário/arquivos``. O save que é do
console, e não de um usuário, fica em ``Device``.

Trocar um save mexe no progresso de alguém. Por isso o atual é sempre copiado
para o PC antes, o novo é lido de volta e comparado, e se algo falhar no meio o
anterior volta sozinho.
"""

from __future__ import annotations

import filecmp
import re
import shutil
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import mtp
from .cable_card import CableStorage
from .client import CartuchoError, StoppedError
from .files import file_size
from .wpd import Item, Storage

GROUPS = {"installed games": True, "uninstalled games": False}
CONSOLE = "Device"  # o save que não é de nenhum usuário
# Ao lado dos usuários, o DBI mostra o que o console baixa sozinho: não é progresso de ninguém.
DOWNLOADED = re.compile(r"(system)?bcat|(\w+_)?cache\.\d+", re.IGNORECASE)
# Do sistema do PC ou de quem fez a cópia (o JKSV anota a dele): não são do jogo.
JUNK = {".nx_save_meta.bin", ".ds_store", "thumbs.db", "desktop.ini", "__macosx"}
PACKED = {".rar", ".7z", ".tar", ".gz", ".xz", ".bz2"}
MOST_FILES, MOST_BYTES, DEEPEST = 5000, 4 << 30, 8
PROBE = ".cartucho"

# (o que está fazendo, bytes já feitos, total)
Progress = Callable[[str, int, int], None]
ShouldStop = Callable[[], bool]

_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


class BrokenSave(CartuchoError):
    """A troca falhou e o anterior não voltou: ele só está inteiro em ``backup``."""

    def __init__(self, text: str, backup: Path):
        super().__init__(text)
        self.backup = backup


def _quiet(_text: str, _done: int, _total: int) -> None:
    pass


def _never() -> bool:
    return False


@dataclass(frozen=True)
class Save:
    game: str
    owner: str
    installed: bool
    id: str
    size: int = 0
    files: int = 0

    @property
    def owner_name(self) -> str:
        return "Do console" if self.owner == CONSOLE else self.owner


@dataclass
class Tree:
    """O que há num save. As chaves são caminhos, como ``0/data.bin``."""

    files: dict[str, Item] = field(default_factory=dict)
    folders: dict[str, Item] = field(default_factory=dict)
    again: list[str] = field(default_factory=list)  # ids repetidos: o DBI às vezes lista o mesmo duas vezes

    @property
    def size(self) -> int:
        return sum(item.size or 0 for item in self.files.values())


# ----------------------------------------------------------------------
# No Switch
# ----------------------------------------------------------------------
class SaveStore(CableStorage):
    """Uma conversa com os saves. Use com ``with``, inteira na mesma thread."""

    missing = "O DBI não está mostrando os saves. No dbi.config, em [MTP Storages], ligue 7: Saves."

    def _choose(self, storages: Iterable[Storage]) -> Optional[Storage]:
        return next((s for s in storages if "saves" in mtp._words(s.name)), None)

    def list(self) -> list[Save]:
        """Todos os saves, os de jogos instalados primeiro."""
        found = []
        for group in self._session.items(self._storage.id):
            installed = GROUPS.get(group.name.lower())
            if installed is None or not group.is_dir:
                continue
            for game in self._session.items(group.id):
                for owner in self._session.items(game.id) if game.is_dir else ():
                    if owner.is_dir and not DOWNLOADED.fullmatch(owner.name):
                        tree = self._tree(owner.id)
                        found.append(Save(game.name, owner.name, installed, owner.id, tree.size, len(tree.files)))
        return sorted(found, key=lambda s: (not s.installed, s.game.lower(), s.owner == CONSOLE, s.owner.lower()))

    def _tree(self, folder_id: str) -> Tree:
        tree = Tree()

        def walk(parent: str, inside: str) -> None:
            for item in self._session.items(parent):
                path = f"{inside}{item.name}"
                if path in tree.files or path in tree.folders:
                    tree.again.append(item.id)
                    continue
                (tree.folders if item.is_dir else tree.files)[path] = item
                if item.is_dir:
                    walk(item.id, f"{path}/")

        walk(folder_id, "")
        return tree

    def _place(self, save: Save) -> str:
        """O id da pasta do save agora: ele muda quando o MTP é reaberto."""
        places = [(self._storage.id, "")]
        for wanted in (None, save.game, save.owner):
            places = [
                (item.id, item.name)
                for parent, _ in places
                for item in self._session.items(parent)
                if item.is_dir
                and (GROUPS.get(item.name.lower()) is save.installed if wanted is None else item.name == wanted)
            ]
        ids = [place for place, _ in places]
        if save.id in ids:
            return save.id
        if len(ids) == 1:
            return ids[0]
        why = "não está mais no Switch" if not ids else "aparece mais de uma vez"
        raise CartuchoError(f"O save de {save.game} ({save.owner_name}) {why}. Atualize a lista.")

    def read(self, save: Save) -> Tree:
        return self._tree(self._place(save))

    def copy(
        self, save: Save, target: Path, done: Callable[[int], None] = lambda _bytes: None, should_stop: ShouldStop = _never
    ) -> Tree:
        """Copia o save para a pasta ``target``, que só aparece quando está inteira."""
        tree = self.read(save)
        _check_names(save, [*tree.files, *tree.folders])
        part = target.with_name(f"{target.name}.parcial")
        try:
            shutil.rmtree(part, ignore_errors=True)
            part.mkdir(parents=True)
            for folder in tree.folders:
                (part / folder).mkdir(parents=True, exist_ok=True)
            for path, item in tree.files.items():
                if should_stop():
                    raise StoppedError("Extração parada.")
                self._session.read(item, part / path, should_stop)
                done(item.size or 0)
            part.replace(target)
        except OSError as exc:
            raise CartuchoError(f"Não consegui gravar em {target.parent}: {exc.strerror or exc}.") from exc
        finally:
            shutil.rmtree(part, ignore_errors=True)
        return tree

    def write(self, save: Save, new: "Content", keep: bool, done: Callable[[int], None] = lambda _bytes: None) -> None:
        """Põe os arquivos de ``new`` no save. Sem ``keep``, o que só existe no atual sai."""
        place = self._place(save)
        tree = self._tree(place)
        self._probe(place)
        doomed = [path for path in tree.files if not keep or path in new.files]
        for path in doomed:
            self._session.delete(tree.files[path].id)
        if not keep:
            for object_id in tree.again:
                self._try_delete(object_id)
        # Uma pasta só pode sair vazia: as de dentro primeiro. A que já estava vazia
        # fica: um save baixado perde essas pastas, e o jogo pode contar com elas.
        used = {folder for folder in tree.folders if any(_within(path, folder) for path in tree.files)}
        for path in sorted(used, key=lambda p: -p.count("/")):
            if not keep and path not in new.folders and not any(_within(f, path) for f in tree.folders):
                self._session.delete(tree.folders.pop(path).id)
        ids = {"": place, **{path: item.id for path, item in tree.folders.items()}}
        for path in sorted(new.folders):  # a de fora vem antes da de dentro
            if path not in ids:
                parent, _, name = path.rpartition("/")
                ids[path] = self._session.make_folder(ids[parent], name)
        for path, file in new.files.items():
            parent, _, name = path.rpartition("/")
            self._session.send(Storage(ids[parent], self._storage.name), file, name)
            done(file_size(file) or 0)

    def _probe(self, place: str) -> None:
        """Antes de apagar qualquer coisa: o DBI deixa mesmo gravar neste save?"""
        self._drop_probe(place)
        with tempfile.TemporaryDirectory(prefix="cartucho-") as folder:
            file = Path(folder) / PROBE
            file.write_bytes(b"0")
            try:
                self._session.send(Storage(place, self._storage.name), file, PROBE)
            except CartuchoError as exc:
                raise CartuchoError(f"O DBI não deixou gravar neste save. {exc}") from exc
        self._drop_probe(place)

    def _drop_probe(self, place: str) -> None:
        ids = [item.id for item in self._session.items(place) if item.name == PROBE]
        for object_id in ids[:1]:
            self._session.delete(object_id)
        for object_id in ids[1:]:
            self._try_delete(object_id)

    def _try_delete(self, object_id: str) -> None:
        """Um id repetido some junto com o primeiro. A conferência do fim pega se não sumir."""
        try:
            self._session.delete(object_id)
        except CartuchoError:
            pass

    def differs(self, save: Save, wanted: "Content", keep: bool = False) -> str:
        """Lê o save de volta e compara. Devolve o que está diferente, ou vazio se está tudo igual."""
        tree = self.read(save)
        lost = [path for path in wanted.files if path not in tree.files]
        extra = [] if keep else [path for path in tree.files if path not in wanted.files]
        if lost or extra:
            return f"{'faltou' if lost else 'sobrou'} {(lost or extra)[0]}"
        with tempfile.TemporaryDirectory(prefix="cartucho-") as folder:
            back = Path(folder) / "volta"
            for path, file in wanted.files.items():
                if tree.files[path].size != file_size(file):
                    return f"{path} ficou com outro tamanho"
                self._session.read(tree.files[path], back)
                if not filecmp.cmp(back, file, shallow=False):
                    return f"{path} ficou diferente"
        return ""


def _check_names(save: Save, paths: list[str]) -> None:
    """Um nome que o Windows não aceita mudaria no PC, e o save não voltaria igual."""
    for path in paths:
        if any(_FORBIDDEN.search(p) or _RESERVED.fullmatch(p) or p[-1:] in " ." for p in path.split("/")):
            raise CartuchoError(f"O save de {save.game} tem um arquivo com nome que o Windows não aceita: {path}.")
    if len({path.lower() for path in paths}) != len(paths):
        raise CartuchoError(
            f"O save de {save.game} tem dois arquivos que só mudam em maiúsculas, e o Windows não guarda os dois."
        )


# ----------------------------------------------------------------------
# No PC
# ----------------------------------------------------------------------
@dataclass
class Content:
    """Os arquivos de um save que estão no PC: caminho no Switch -> arquivo."""

    files: dict[str, Path]
    folders: set[str] = field(default_factory=set)

    @property
    def size(self) -> int:
        return sum(file_size(file) or 0 for file in self.files.values())


def folder_content(root: Path) -> Content:
    content = Content({})
    waiting = [root]
    while waiting:
        for path in sorted(waiting.pop().iterdir()):
            if path.name.lower() in JUNK or path.name.startswith("._"):
                continue
            name = path.relative_to(root).as_posix()
            if path.is_dir():
                if name.count("/") >= DEEPEST:
                    raise CartuchoError(f"{root.name} tem pastas demais para ser um save.")
                content.folders.add(name)
                waiting.append(path)
            else:
                content.files[name] = path
                if len(content.files) > MOST_FILES:
                    raise CartuchoError(f"{root.name} tem arquivos demais para ser um save.")
    return content


def unpack(file: Path, folder: Path) -> None:
    """Abre um .zip baixado. Ele pode ter sido feito por qualquer um, então nada sai de ``folder``."""
    try:
        with zipfile.ZipFile(file) as packed:
            infos = packed.infolist()
            if len(infos) > MOST_FILES or sum(info.file_size for info in infos) > MOST_BYTES:
                raise CartuchoError(f"{file.name} é grande demais para ser um save.")
            for info in infos:
                parts = [part for part in info.filename.replace("\\", "/").split("/") if part]
                if info.filename.startswith("/") or any(
                    part in (".", "..") or _FORBIDDEN.search(part) or _RESERVED.fullmatch(part) or part[-1] in " ."
                    for part in parts
                ):
                    raise CartuchoError(f"{file.name} tem um nome de arquivo que não dá para usar: {info.filename}")
                target = folder.joinpath(*parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with packed.open(info) as source, target.open("wb") as out:
                    shutil.copyfileobj(source, out, 1 << 20)
    except RuntimeError as exc:  # é assim que o zipfile avisa que tem senha
        raise CartuchoError(f"{file.name} tem senha. Extraia o arquivo antes e escolha a pasta.") from exc
    except (zipfile.BadZipFile, NotImplementedError, EOFError) as exc:
        raise CartuchoError(f"Não consegui abrir {file.name}: {exc}.") from exc
    except OSError as exc:
        raise CartuchoError(f"Não consegui abrir {file.name}: {exc.strerror or exc}.") from exc


def find_save(content: Content, current: Tree) -> tuple[Content, bool]:
    """Acha onde o save começa e se ele parece ser deste jogo.

    Um save baixado costuma vir dentro de outras pastas (o nome do jogo, a
    data). O começo é onde os nomes batem com os que já estão no Switch.
    """
    known = {path.split("/")[0].lower() for path in (*current.files, *current.folders)}
    inside: dict[str, set[str]] = {"": set(), **{folder: set() for folder in content.folders}}
    for path in (*content.files, *content.folders):
        parent, _, name = path.rpartition("/")
        inside[parent].add(name.lower())
    scores = {folder: len(names & known) for folder, names in inside.items() if names & known}
    if scores:
        root = min(scores, key=lambda folder: (-scores[folder], folder.count("/"), folder))
        others = [f for f in scores if f != root and not _within(f, root) and not _within(root, f)]
        if others:
            names = " e ".join(sorted((root, others[0])))
            raise CartuchoError(f"Há mais de um save aí dentro ({names}). Escolha a pasta de um deles.")
    else:
        root = ""
        while not any(_within(f, root) and "/" not in _rest(f, root) for f in content.files) and len(inside[root]) == 1:
            root = next(f for f in content.folders if _within(f, root) and "/" not in _rest(f, root))
    # O Switch diferencia maiúsculas: vale o jeito que o jogo já usa.
    spelled = {path.lower(): path for path in (*current.files, *current.folders)}

    def name(path: str) -> str:
        result = ""
        for part in _rest(path, root).split("/"):
            result = f"{result}/{part}" if result else part
            result = spelled.get(result.lower(), result)
        return result

    chosen = Content(
        {name(path): file for path, file in content.files.items() if _within(path, root)},
        {name(path) for path in content.folders if _within(path, root)},
    )
    return chosen, bool(scores)


def _within(path: str, folder: str) -> bool:
    """``path`` está dentro de ``folder``? Uma pasta não está dentro dela mesma."""
    return bool(path) if not folder else path.startswith(f"{folder}/")


def _rest(path: str, folder: str) -> str:
    return path[len(folder) + 1:] if folder else path


@dataclass
class Swap:
    """Uma troca pronta para ser confirmada."""

    save: Save
    new: Content
    leftover: list[str]  # o atual tem e o novo não
    familiar: bool  # os nomes batem com os do save atual
    unpacked: Optional[tempfile.TemporaryDirectory] = None

    def close(self) -> None:
        if self.unpacked:
            self.unpacked.cleanup()


def prepare(save: Save, paths: list[Path], backend: Any = None) -> Swap:
    """Compara o que foi escolhido no PC (uma pasta, um .zip ou os arquivos soltos) com o save do Switch."""
    packed = next((path for path in paths if path.suffix.lower() in PACKED), None)
    if packed:
        raise CartuchoError(f"Não sei abrir {packed.suffix.lower()}. Extraia {packed.name} antes e escolha a pasta.")
    alone = paths[0] if len(paths) == 1 else None
    unpacked = None
    try:
        if alone and alone.is_dir():
            content = folder_content(alone)
        elif alone and alone.suffix.lower() == ".zip":
            unpacked = tempfile.TemporaryDirectory(prefix="cartucho-")
            unpack(alone, Path(unpacked.name))
            content = folder_content(Path(unpacked.name))
        elif paths and all(path.is_file() and path.suffix.lower() != ".zip" for path in paths):
            content = Content({path.name: path for path in paths})
        else:
            raise CartuchoError("Escolha um save só: a pasta dele, o .zip ou os arquivos.")
        with SaveStore(backend) as store:
            current = store.read(save)
        new, familiar = find_save(content, current)
        if not new.files:
            raise CartuchoError("Não achei nenhum arquivo de save aí.")
        return Swap(save, new, [path for path in current.files if path not in new.files], familiar, unpacked)
    except OSError as exc:
        if unpacked:
            unpacked.cleanup()
        raise CartuchoError(f"Não consegui ler o save no PC: {exc.strerror or exc}.") from exc
    except BaseException:
        if unpacked:
            unpacked.cleanup()
        raise


# ----------------------------------------------------------------------
# Extrair e trocar
# ----------------------------------------------------------------------
def new_folder(base: Path, save: Save, note: str = "") -> Path:
    """Onde guardar uma cópia: ``base/Jogo/Usuário 2026-12-25 15h30m12``."""
    name = f"{_folder_name(save.owner)} {time.strftime('%Y-%m-%d %Hh%Mm%S')}{note}"
    folder = base / _folder_name(save.game)
    options = [folder / name, *(folder / f"{name} ({n})" for n in range(2, 100))]
    return next(option for option in options if not option.exists())


def _folder_name(text: str) -> str:
    name = re.sub(r"\s+", " ", _FORBIDDEN.sub(" ", text)).strip(" .")[:80].strip(" .")
    return f"{name}_" if _RESERVED.fullmatch(name) else name or "sem nome"


@dataclass
class Extracted:
    folders: list[Path] = field(default_factory=list)
    failed: list[tuple[Save, str]] = field(default_factory=list)


def extract(
    saves: list[Save], base: Path, progress: Progress = _quiet, should_stop: ShouldStop = _never, backend: Any = None
) -> Extracted:
    """Copia os saves para o PC. Um que falha não impede os outros."""
    total, before = sum(save.size for save in saves), 0
    result = Extracted()
    with SaveStore(backend) as store:
        for save in saves:
            text = f"{save.game}, {save.owner_name}"
            progress(text, before, total)
            copied = [before]

            def done(size: int, copied: list[int] = copied, text: str = text) -> None:
                copied[0] += size
                progress(text, copied[0], total)

            target = new_folder(base, save)
            try:
                store.copy(save, target, done, should_stop)
                result.folders.append(target)
            except StoppedError:
                raise
            except CartuchoError as exc:
                result.failed.append((save, str(exc)))
            before += save.size
    if result.failed and not result.folders:
        raise CartuchoError(result.failed[0][1])
    return result


def swap(plan: Swap, base: Path, keep: bool = False, progress: Progress = _quiet, backend: Any = None) -> Path:
    """Troca o save e devolve onde o anterior ficou guardado."""
    save, new = plan.save, plan.new
    backup = new_folder(base, save, " antes de injetar")
    total, count = save.size + 2 * new.size, [0]

    def step(text: str) -> Callable[[int], None]:
        progress(text, count[0], total)

        def done(size: int) -> None:
            count[0] += size
            progress(text, count[0], total)

        return done

    with SaveStore(backend) as store:
        store.copy(save, backup, step("Guardando o save atual no PC"))
    before = folder_content(backup)
    try:
        with SaveStore(backend) as store:
            store.write(save, new, keep, step("Injetando o save novo"))
        progress("Conferindo no Switch", count[0], total)
        with SaveStore(backend) as store:  # outra conversa: lê o que ficou gravado
            wrong = store.differs(save, new, keep)
        if wrong:
            raise CartuchoError(f"Na conferência, {wrong}.")
    except (CartuchoError, OSError) as exc:
        progress("Voltando o save anterior", count[0], total)
        happened = _put_back(save, before, backend)
        if happened:
            raise CartuchoError(f"{exc} {happened}") from exc
        raise BrokenSave(
            f"{exc} O save no Switch pode ter ficado incompleto. O anterior está inteiro em:\n\n{backup}\n\n"
            "Ligue o cabo de novo e injete essa pasta para voltar.", backup
        ) from exc
    progress("Pronto", total, total)
    return backup


def _put_back(save: Save, before: Content, backend: Any) -> str:
    """Desfaz a troca e diz como ficou. Vazio se não deu para voltar."""
    try:
        with SaveStore(backend) as store:
            if not store.differs(save, before):
                return "O save do Switch continua como estava."
        with SaveStore(backend) as store:
            store.write(save, before, keep=False)
        with SaveStore(backend) as store:
            wrong = store.differs(save, before)
        if not wrong:
            return "O save anterior já voltou para o Switch."
    except (CartuchoError, OSError):
        pass
    return ""
