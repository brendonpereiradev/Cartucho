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

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Optional

from .client import CartuchoError, ProgressCallback, SwitchFTP

DBI_INSTALL_PORT = 6000
INSTALLABLE_EXTENSIONS = {".nsp", ".nsz", ".xci", ".xcz"}
# A resposta final do servidor só chega quando o DBI termina de gravar,
# então o tempo limite precisa ser bem maior que no envio comum.
INSTALL_TIMEOUT = 900
DEFAULT_STATE_FILE = Path.home() / ".cartucho" / "instalados.json"


def find_installables(paths: Iterable[str | os.PathLike]) -> list[Path]:
    """Junta os arquivos instaláveis de uma lista de arquivos e pastas."""
    found: list[Path] = []
    for item in paths:
        path = Path(item)
        if path.is_dir():
            found.extend(
                sorted(
                    p
                    for p in path.rglob("*")
                    if p.is_file() and p.suffix.lower() in INSTALLABLE_EXTENSIONS
                )
            )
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
    return list(unique)


class InstallState:
    """Lembra quais arquivos já foram instalados (nome + tamanho)."""

    def __init__(self, path: Optional[Path]):
        self.path = path
        self.done: dict[str, dict] = {}
        if path and path.exists():
            try:
                self.done = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.done = {}

    @staticmethod
    def key(file: Path) -> str:
        return f"{file.name}|{file.stat().st_size}"

    def is_done(self, file: Path) -> bool:
        return self.key(file) in self.done

    def mark_done(self, file: Path) -> None:
        self.done[self.key(file)] = {
            "arquivo": str(file),
            "instalado_em": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.done, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)


@dataclass
class InstallReport:
    installed: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failed


def wait_for_switch(
    host: str,
    port: int,
    max_wait: float,
    interval: float = 15,
    on_wait: Optional[Callable[[], None]] = None,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Espera o servidor do DBI aparecer na rede, por até ``max_wait`` segundos."""
    deadline = time.monotonic() + max_wait
    while True:
        try:
            with SwitchFTP(host, port=port, timeout=10):
                return
        except CartuchoError:
            if time.monotonic() >= deadline:
                raise CartuchoError(
                    f"O DBI não respondeu em {host}:{port}. Abra o DBI e escolha "
                    "\"Run FTP server\"."
                )
            if on_wait:
                on_wait()
            sleep(interval)


def install_queue(
    files: list[Path],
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
    log: Callable[[str], None] = print,
    sleep: Callable[[float], None] = time.sleep,
) -> InstallReport:
    """Envia cada arquivo para a porta de instalação do DBI.

    Abre uma conexão nova por arquivo: se o Switch cair no meio de um jogo,
    os seguintes não são afetados e o jogo que falhou é tentado de novo.
    """
    state = state or InstallState(None)
    report = InstallReport()
    total = len(files)

    for index, file in enumerate(files, start=1):
        if state.is_done(file):
            log(f"[{index}/{total}] {file.name}: já instalado antes, pulando.")
            report.skipped.append(file)
            continue

        last_error = ""
        for attempt in range(1, retries + 1):
            progress = progress_factory(index, total, file) if progress_factory else None
            try:
                with SwitchFTP(
                    host, port=port, user=user, password=password, timeout=timeout
                ) as sw:
                    sw.upload(file, remote_dir, progress=progress)
            except CartuchoError as exc:
                last_error = str(exc)
                if attempt < retries:
                    log(
                        f"[{index}/{total}] {file.name}: falhou na tentativa {attempt} "
                        f"de {retries}. Tentando de novo em {retry_delay:.0f}s."
                    )
                    sleep(retry_delay)
                continue
            state.mark_done(file)
            report.installed.append(file)
            log(f"[{index}/{total}] {file.name}: enviado para instalação.")
            break
        else:
            report.failed.append((file, last_error))
            log(f"[{index}/{total}] {file.name}: desisti depois de {retries} tentativas.")

    return report
