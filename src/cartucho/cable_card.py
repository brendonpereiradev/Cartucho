"""O cartão SD do Switch pelo cabo USB, com as mesmas funções do ``SwitchFTP``.

O DBI mostra o cartão no MTP como "1: SD Card". Pela rede nem sempre dá: há
versões do DBI em que o servidor FTP só instala e não mostra o cartão.
"""

from __future__ import annotations

import posixpath
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from . import mtp, wpd
from .client import CartuchoError, ProgressCallback, RemoteEntry, normalize_remote
from .files import file_size
from .wpd import Item, Storage

PROVISIONAL = ".cartucho-novo"  # o nome de um arquivo que está chegando para trocar outro


class CableStorage:
    """Uma conversa com um armazenamento do Switch. Use com ``with``, inteira na mesma thread."""

    missing = ""  # o que dizer quando o DBI está no cabo, mas sem esse armazenamento

    def __init__(self, backend: Any = None):
        self.backend = backend or wpd

    def _choose(self, storages: Iterable[Storage]) -> Optional[Storage]:
        raise NotImplementedError

    def __enter__(self) -> Any:
        self._apartment = mtp._apartment(self.backend)
        self._apartment.__enter__()
        try:
            status = mtp.look(self.backend)
            storage = self._choose(status.storages)
            if status.device is None or (storage is None and status.kind not in (mtp.READY, mtp.HIDDEN)):
                raise CartuchoError(mtp.explain(status))
            if storage is None:
                raise CartuchoError(self.missing)
            self._storage = storage
            self._session = self.backend.Session(status.device)
            self._session.__enter__()
        except BaseException:
            self._apartment.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc_info: object) -> None:
        try:
            self._session.__exit__(*exc_info)
        finally:
            self._apartment.__exit__(None, None, None)


class CableCard(CableStorage):
    """O cartão SD."""

    missing = "O DBI não está mostrando o cartão. No dbi.config, em [MTP Storages], ligue 1: SD Card."

    def __init__(self, backend: Any = None):
        super().__init__(backend)
        self._folders: dict[str, list[Item]] = {}

    def _choose(self, storages: Iterable[Storage]) -> Optional[Storage]:
        return mtp.card_storage(storages)

    # --- Pastas ----------------------------------------------------------
    def _items(self, path: str) -> Optional[list[Item]]:
        """O que há numa pasta, ou None se ela não existe."""
        path = normalize_remote(path)
        if path not in self._folders:
            folder_id = self._folder_id(path)
            if folder_id is None:
                return None
            self._folders[path] = self._session.items(folder_id)
        return self._folders[path]

    def _named(self, path: str) -> list[Item]:
        """O item desse caminho. O DBI às vezes lista o mesmo duas vezes, com dois ids."""
        folder, name = posixpath.split(normalize_remote(path))
        # O cartão é FAT32 ou exFAT: "Switch" e "switch" são a mesma pasta.
        return [i for i in self._items(folder) or [] if i.name.lower() == name.lower()]

    def _find(self, path: str) -> Optional[Item]:
        return next(iter(self._named(path)), None)

    def _folder_id(self, path: str) -> Optional[str]:
        if path == "/":
            return self._storage.id
        found = self._find(path)
        return found.id if found and found.is_dir else None

    def listdir(self, path: str = "/") -> list[RemoteEntry]:
        items = self._items(path)
        if items is None:
            raise CartuchoError(f"A pasta {normalize_remote(path)} não existe no cartão.")
        once = {i.name.lower(): i for i in items}.values()  # numa pasta recém-criada vem repetido
        entries = [RemoteEntry(name=i.name, is_dir=i.is_dir, size=i.size) for i in once]
        return sorted(entries, key=lambda e: (not e.is_dir, e.name.lower()))

    def exists_dir(self, path: str) -> bool:
        return self._folder_id(normalize_remote(path)) is not None

    def mkdir(self, path: str) -> None:
        """Cria a pasta e as pastas-mãe que faltarem."""
        current = "/"
        for part in normalize_remote(path).strip("/").split("/"):
            parent, current = current, posixpath.join(current, part)
            if not part or self.exists_dir(current):
                continue
            if self._find(current):
                raise CartuchoError(f"Não consegui criar {current}: já existe um arquivo com esse nome.")
            self._session.make_folder(self._folder_id(parent), part)
            self._folders.pop(parent, None)

    # --- Envio -----------------------------------------------------------
    def upload(
        self,
        local_path: Path,
        remote_dir: str = "/",
        progress: Optional[ProgressCallback] = None,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> str:
        """Envia um arquivo. Se já existir um com o nome, ele é trocado."""
        local, folder = Path(local_path), normalize_remote(remote_dir)
        if not local.is_file():
            raise CartuchoError(f"Arquivo não encontrado: {local}")
        self.mkdir(folder)
        target = posixpath.join(folder, local.name)
        old = self._named(target)
        if any(item.is_dir for item in old):
            raise CartuchoError(f"{target} já existe no cartão e é uma pasta.")
        size = file_size(local) or 0
        if old and not (self._storage.free and self._storage.free < 2 * size):
            self._replace(local, target, old, progress, should_stop)
            return target
        for item in old:  # não cabem os dois: o antigo sai antes
            self._session.delete(item.id)
        self._send(local, folder, local.name, progress, should_stop)
        return target

    def _send(self, local: Path, folder: str, name: str, progress, should_stop) -> None:
        place = Storage(self._folder_id(folder), self._storage.name)
        self._folders.pop(folder, None)
        self._session.send(place, local, name, progress, should_stop)

    def _replace(self, local: Path, target: str, old: list[Item], progress, should_stop) -> None:
        """Troca sem risco: o antigo só sai depois que o novo chegou inteiro.

        O MTP não troca um arquivo, guardaria dois com o mesmo nome. Então o
        novo vai com um nome provisório e recebe o certo no fim.
        """
        folder, name = posixpath.split(target)
        waiting = target + PROVISIONAL
        self._discard(waiting)
        try:
            self._send(local, folder, name + PROVISIONAL, progress, should_stop)
        except CartuchoError:
            self._discard(waiting)
            raise
        for item in old:
            self._session.delete(item.id)
        arrived = self._find(waiting)
        if arrived is None:
            raise CartuchoError(f"O Switch não mostrou {name} depois do envio. Atualize a pasta e confira.")
        self._session.rename(arrived.id, name)
        self._folders.pop(folder, None)

    def _discard(self, path: str) -> None:
        """Tira a sobra de uma troca que não terminou. Sem conseguir, ela só ocupa espaço."""
        folder = posixpath.split(path)[0]
        self._folders.pop(folder, None)
        try:
            for item in self._named(path):
                self._session.delete(item.id)
                self._folders.pop(folder, None)
        except CartuchoError:
            pass
