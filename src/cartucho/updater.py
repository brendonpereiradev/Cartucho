"""Atualização automática pelo GitHub Releases do próprio repositório.

Toda vez que o Cartucho abre, ele pergunta para a API do GitHub qual é o
último release. Se a API recusar (ela só deixa 60 consultas anônimas por
hora para cada IP, e todo mundo da mesma rede divide esse limite), o
Cartucho tenta de novo pela página de releases: o endereço
github.com/<repo>/releases/latest redireciona para a tag mais nova, e os
arquivos ficam em releases/download/<tag>/. Se a versão for mais nova:

- no Cartucho.exe (PyInstaller), baixa o .exe novo para a mesma pasta,
  confere o SHA-256 publicado junto no release, troca o arquivo e reabre;
- rodando pelo código (pip install), só avisa na janela que tem versão nova.

Se estiver sem internet ou der qualquer erro, o Cartucho abre normal e só
anota o motivo em ~/.cartucho/atualizacao.log. Nenhum token vai no app: a
consulta é anônima, então só funciona com o repositório público.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

from . import __version__, single

REPO = "brendonpereiradev/cartucho"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
# Reserva sem a API: /latest redireciona para /tag/<versão mais nova>.
WEB_URL = RELEASES_PAGE
ASSET_NAME = "Cartucho.exe"
SUM_NAME = "Cartucho.exe.sha256"
# Hosts de onde o GitHub serve a API e os arquivos dos releases.
ALLOWED_HOSTS = frozenset(
    {
        "api.github.com",
        "github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
TIMEOUT = 15
LOG_FILE = Path.home() / ".cartucho" / "atualizacao.log"

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
_SHA_RE = re.compile(r"\b([0-9a-fA-F]{64})\b")
_TAG_PATH_RE = re.compile(r"/releases/tag/([^/?#]+)/?$")


class UpdateError(Exception):
    """Erro ao procurar, baixar ou aplicar uma atualização."""


@dataclass(frozen=True)
class Release:
    version: tuple[int, int, int]
    tag: str
    exe_url: Optional[str]
    sum_url: Optional[str]

    @property
    def version_text(self) -> str:
        return ".".join(str(n) for n in self.version)


def parse_version(text: str) -> Optional[tuple[int, int, int]]:
    match = _VERSION_RE.match((text or "").strip())
    if not match:
        return None
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def is_newer(remote: tuple[int, int, int], local: str = __version__) -> bool:
    current = parse_version(local)
    return current is None or remote > current


def log(text: str, log_file: Optional[Path] = None) -> None:
    """Anota uma linha no log de atualização. Nunca deixa o erro subir."""
    path = log_file or LOG_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
    except OSError:
        pass


def _check_host(url: str, allowed_hosts: frozenset[str]) -> None:
    parsed = urlparse(url)
    if parsed.hostname not in allowed_hosts:
        raise UpdateError(f"Endereço inesperado: {parsed.hostname}")
    if parsed.scheme != "https" and parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise UpdateError("O download precisa ser por https.")


def _open(url: str, allowed_hosts: frozenset[str], accept: str, timeout: float):
    _check_host(url, allowed_hosts)
    request = urllib.request.Request(
        url, headers={"User-Agent": f"Cartucho/{__version__}", "Accept": accept}
    )
    try:
        response = urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("Nenhum release encontrado (repositório privado ou sem releases).") from exc
        if exc.code in (403, 429) and exc.headers.get("X-RateLimit-Remaining") == "0":
            raise UpdateError(
                f"O GitHub respondeu {exc.code}: acabou o limite de consultas anônimas desta rede."
            ) from exc
        raise UpdateError(f"O GitHub respondeu {exc.code}.") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f"Sem conexão com o GitHub: {exc}") from exc
    # Um redirecionamento também tem que terminar num host conhecido.
    _check_host(response.geturl(), allowed_hosts)
    return response


def fetch_latest(
    api_url: str = API_URL,
    allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
    timeout: float = TIMEOUT,
) -> Release:
    with _open(api_url, allowed_hosts, "application/vnd.github+json", timeout) as response:
        try:
            data = json.loads(response.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise UpdateError("Resposta do GitHub em formato estranho.") from exc
    if data.get("draft") or data.get("prerelease"):
        raise UpdateError("O último release não é uma versão final.")
    tag = str(data.get("tag_name", ""))
    version = parse_version(tag)
    if version is None:
        raise UpdateError(f"Tag sem versão válida: {tag!r}")
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets", []) if isinstance(a, dict)}
    return Release(version=version, tag=tag, exe_url=assets.get(ASSET_NAME), sum_url=assets.get(SUM_NAME))


def fetch_latest_web(
    web_url: str = WEB_URL,
    allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
    timeout: float = TIMEOUT,
) -> Release:
    """Descobre o último release sem a API, pelo redirecionamento de /latest."""
    base = web_url.rstrip("/")
    with _open(f"{base}/latest", allowed_hosts, "text/html", timeout) as response:
        final = response.geturl()
    match = _TAG_PATH_RE.search(urlparse(final).path)
    if not match:
        raise UpdateError("A página de releases não apontou para nenhuma versão.")
    tag = match.group(1)
    version = parse_version(tag)
    if version is None:
        raise UpdateError(f"Tag sem versão válida: {tag!r}")
    download = f"{base}/download/{tag}"
    return Release(
        version=version,
        tag=tag,
        exe_url=f"{download}/{ASSET_NAME}",
        sum_url=f"{download}/{SUM_NAME}",
    )


def check(
    current: str = __version__,
    api_url: str = API_URL,
    allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
    timeout: float = TIMEOUT,
    web_url: Optional[str] = WEB_URL,
) -> Optional[Release]:
    """Devolve o release se ele for mais novo que a versão atual, ou None.

    Tenta a API primeiro e, se ela falhar, a página de releases.
    """
    try:
        release = fetch_latest(api_url, allowed_hosts, timeout)
    except UpdateError as api_error:
        if not web_url:
            raise
        log(f"API do GitHub falhou ({api_error}); tentando pela página de releases.")
        try:
            release = fetch_latest_web(web_url, allowed_hosts, timeout)
        except UpdateError as web_error:
            raise UpdateError(f"{api_error} Pela página de releases: {web_error}") from web_error
    return release if is_newer(release.version, current) else None


def download(
    release: Release,
    dest_dir: Path,
    allowed_hosts: frozenset[str] = ALLOWED_HOSTS,
    timeout: float = 60,
    progress: Optional[Callable[[int, int], None]] = None,
) -> Path:
    """Baixa o .exe do release para dest_dir e confere o SHA-256."""
    if not release.exe_url or not release.sum_url:
        raise UpdateError(f"O release {release.tag} não tem {ASSET_NAME} e {SUM_NAME}.")
    with _open(release.sum_url, allowed_hosts, "application/octet-stream", timeout) as response:
        match = _SHA_RE.search(response.read(4096).decode("utf-8", "replace"))
    if not match:
        raise UpdateError("O arquivo de SHA-256 do release está vazio ou estranho.")
    expected = match.group(1).lower()

    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UpdateError(f"Não consegui gravar na pasta do Cartucho ({dest_dir}): {exc}") from exc
    final = dest_dir / f"Cartucho-{release.version_text}.novo"
    part = final.with_suffix(".part")
    digest = hashlib.sha256()
    done = 0
    try:
        with _open(release.exe_url, allowed_hosts, "application/octet-stream", timeout) as response:
            total = int(response.headers.get("Content-Length") or 0)
            with part.open("wb") as handle:
                while True:
                    block = response.read(1024 * 256)
                    if not block:
                        break
                    handle.write(block)
                    digest.update(block)
                    done += len(block)
                    if progress:
                        progress(done, total)
        if digest.hexdigest() != expected:
            raise UpdateError("O SHA-256 do arquivo baixado não bate com o do release.")
        os.replace(part, final)
    except OSError as exc:
        raise UpdateError(f"Não consegui salvar a atualização: {exc}") from exc
    finally:
        if part.exists():
            part.unlink(missing_ok=True)
    return final


def running_executable() -> Optional[Path]:
    """Caminho do Cartucho.exe quando é a versão empacotada, senão None."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return None


def old_path(target: Path) -> Path:
    return target.with_name(f"{target.stem}.antigo{target.suffix}")


def cleanup_old(target: Optional[Path]) -> None:
    """Apaga o .exe antigo que ficou da última atualização."""
    if target is None:
        return
    try:
        old_path(target).unlink(missing_ok=True)
    except OSError:
        pass  # ainda em uso, tenta na próxima vez


def apply(new_file: Path, target: Path) -> None:
    """Troca o executável. No Windows dá para renomear um .exe aberto."""
    old = old_path(target)
    try:
        old.unlink(missing_ok=True)
        os.replace(target, old)
    except OSError as exc:
        raise UpdateError(f"Não consegui trocar o {target.name}: {exc}") from exc
    try:
        os.replace(new_file, target)
    except OSError as exc:
        os.replace(old, target)  # volta como estava
        raise UpdateError(f"Não consegui colocar a versão nova: {exc}") from exc


def relaunch(target: Path) -> None:
    """Abre a versão nova como um processo separado."""
    env = dict(os.environ)
    # Faz o PyInstaller abrir um Cartucho novo, sem reaproveitar a pasta
    # temporária deste processo (que some quando ele fecha).
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env[single.UPDATED] = "1"  # espera esta janela fechar em vez de voltar para ela
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    subprocess.Popen([str(target)], env=env, close_fds=True, creationflags=flags, cwd=str(target.parent))
