"""Cliente FTP do Cartucho.

Fala com o servidor FTP que roda no Nintendo Switch (sys-ftpd, ftpd ou o
modo FTP do DBI) usando só a biblioteca padrão do Python (ftplib).
"""

from __future__ import annotations

import ftplib
import os
import posixpath
import socket
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

# Porta padrão dos servidores FTP homebrew do Switch (sys-ftpd, ftpd, DBI).
DEFAULT_PORT = 5000
DEFAULT_TIMEOUT = 30
CONNECT_TIMEOUT = 20
# Blocos de 1 MiB deixam a transferência rápida sem gastar muita memória.
BLOCK_SIZE = 1024 * 1024

# Pastas que aparecem na raiz do cartão SD de um Switch desbloqueado. Duas
# delas juntas bastam para saber que o servidor mostra o SD.
SD_FOLDERS = {"atmosphere", "bootloader", "nintendo", "emutendo", "emummc", "switch"}

# Callback de progresso: (bytes_enviados_no_arquivo, tamanho_total_do_arquivo)
ProgressCallback = Callable[[int, int], None]


class CartuchoError(Exception):
    """Erro amigável mostrado para o usuário."""


class StoppedError(CartuchoError):
    """O envio foi interrompido pelo botão Parar."""


def _shut(sock: Optional[socket.socket]) -> None:
    """Derruba um socket na hora, mesmo que outra thread esteja presa nele."""
    if sock is None:
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


@dataclass
class RemoteEntry:
    """Um item listado numa pasta do Switch."""

    name: str
    is_dir: bool
    size: Optional[int] = None

    def __str__(self) -> str:
        if self.is_dir:
            return f"{self.name}/"
        return self.name


class SwitchFTP:
    """Conexão FTP com o Switch.

    Exemplo::

        with SwitchFTP("192.168.0.50") as sw:
            sw.mkdir("/jogos")
            sw.upload("meu_jogo.nsp", "/jogos")
    """

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_PORT,
        user: str = "anonymous",
        password: str = "",
        timeout: float = DEFAULT_TIMEOUT,
        passive: bool = True,
    ) -> None:
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.timeout = timeout
        self.passive = passive
        self._ftp: Optional[ftplib.FTP] = None

    # ------------------------------------------------------------------
    # Conexão
    # ------------------------------------------------------------------
    def connect(self) -> "SwitchFTP":
        # Para conectar e entrar, um tempo curto: se o Switch sumiu da rede,
        # o erro aparece logo (e o Parar não fica esperando). Depois volta
        # para o tempo longo, que a instalação precisa.
        ftp = ftplib.FTP(timeout=min(self.timeout, CONNECT_TIMEOUT))
        ftp.encoding = "utf-8"
        try:
            ftp.connect(self.host, self.port)
            ftp.login(self.user, self.password)
            ftp.timeout = self.timeout
            if ftp.sock is not None:
                ftp.sock.settimeout(self.timeout)
        except (OSError, ftplib.Error) as exc:
            try:
                ftp.close()
            except Exception:
                pass
            raise CartuchoError(
                f"Não consegui conectar em {self.host}:{self.port}. "
                "Confira se o Switch está na mesma rede e se o servidor FTP "
                f"está ligado. Detalhe: {exc}"
            ) from exc
        ftp.set_pasv(self.passive)
        self._ftp = ftp
        return self

    def close(self) -> None:
        if self._ftp is None:
            return
        try:
            self._ftp.quit()
        except Exception:
            self._ftp.close()
        self._ftp = None

    def __enter__(self) -> "SwitchFTP":
        return self.connect()

    def __exit__(self, *exc_info) -> None:
        self.close()

    @property
    def ftp(self) -> ftplib.FTP:
        if self._ftp is None:
            raise CartuchoError("Sem conexão. Chame connect() primeiro.")
        return self._ftp

    def welcome(self) -> str:
        return self.ftp.getwelcome() or ""

    # ------------------------------------------------------------------
    # Pastas
    # ------------------------------------------------------------------
    def listdir(self, path: str = "/") -> list[RemoteEntry]:
        """Lista uma pasta do Switch, pastas primeiro."""
        try:
            entries = self._list_mlsd(path)
        except ftplib.error_perm:
            # Nem todo servidor do Switch tem MLSD; LIST funciona em todos.
            entries = self._list_list(path)
        entries = [e for e in entries if e.name not in (".", "..")]
        entries.sort(key=lambda e: (not e.is_dir, e.name.lower()))
        return entries

    def _list_mlsd(self, path: str) -> list[RemoteEntry]:
        result = []
        for name, facts in self.ftp.mlsd(path, facts=["type", "size"]):
            kind = facts.get("type", "")
            if kind in ("cdir", "pdir"):
                continue
            size = facts.get("size")
            result.append(
                RemoteEntry(
                    name=name,
                    is_dir=kind == "dir",
                    size=int(size) if size and size.isdigit() else None,
                )
            )
        return result

    def _list_list(self, path: str) -> list[RemoteEntry]:
        lines: list[str] = []
        self.ftp.retrlines(f"LIST {path}", lines.append)
        return [entry for entry in map(parse_list_line, lines) if entry]

    def shows_sd_card(self) -> bool:
        """A raiz deste servidor é o cartão SD? (tem as pastas de sempre)"""
        names = {e.name.lower() for e in self.listdir("/") if e.is_dir}
        return len(names & SD_FOLDERS) >= 2

    def has_file(self, path: str) -> bool:
        """O arquivo está guardado nessa pasta do servidor?"""
        folder, name = posixpath.split(normalize_remote(path))
        return any(e.name == name and not e.is_dir for e in self.listdir(folder))

    def exists_dir(self, path: str) -> bool:
        current = self.ftp.pwd()
        try:
            self.ftp.cwd(path)
            return True
        except ftplib.error_perm:
            return False
        finally:
            self.ftp.cwd(current)

    def mkdir(self, path: str) -> None:
        """Cria a pasta e as pastas-mãe que faltarem (igual ``mkdir -p``)."""
        path = normalize_remote(path)
        if path == "/":
            return
        current = ""
        for part in path.strip("/").split("/"):
            current = f"{current}/{part}"
            if self.exists_dir(current):
                continue
            try:
                self.ftp.mkd(current)
            except ftplib.error_perm as exc:
                raise CartuchoError(f"Não consegui criar {current}: {exc}") from exc

    def remove(self, path: str) -> None:
        """Apaga um arquivo no Switch."""
        try:
            self.ftp.delete(normalize_remote(path))
        except ftplib.error_perm as exc:
            raise CartuchoError(f"Não consegui apagar {path}: {exc}") from exc

    # ------------------------------------------------------------------
    # Envio
    # ------------------------------------------------------------------
    def upload(
        self,
        local_path: str | os.PathLike,
        remote_dir: str = "/",
        progress: Optional[ProgressCallback] = None,
        remote_name: Optional[str] = None,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> str:
        """Envia um arquivo para ``remote_dir`` e devolve o caminho remoto.

        Com ``should_stop``, o envio é cortado na hora em que ele pedir para
        parar: as conexões são derrubadas e sobe um ``StoppedError``. Uma
        thread vigia o pedido, então funciona mesmo com o envio travado
        esperando o Switch.
        """
        local = Path(local_path)
        if not local.is_file():
            raise CartuchoError(f"Arquivo não encontrado: {local}")

        remote_dir = normalize_remote(remote_dir)
        self.mkdir(remote_dir)
        remote_path = posixpath.join(remote_dir, remote_name or local.name)
        total = local.stat().st_size
        sent = 0
        ftp = self.ftp
        stopped = threading.Event()
        finished = threading.Event()
        data: list[Optional[socket.socket]] = [None]

        def watch() -> None:
            while not finished.wait(0.2):
                if should_stop and should_stop():
                    stopped.set()
                    _shut(data[0])
                    _shut(ftp.sock)
                    return

        watcher = None
        if should_stop:
            watcher = threading.Thread(target=watch, daemon=True, name="cartucho-parar")
            watcher.start()

        if progress:
            progress(0, total)
        try:
            with local.open("rb") as fh:
                ftp.voidcmd("TYPE I")
                with ftp.transfercmd(f"STOR {remote_path}") as conn:
                    data[0] = conn
                    while True:
                        if stopped.is_set():
                            break
                        block = fh.read(BLOCK_SIZE)
                        if not block:
                            break
                        conn.sendall(block)
                        sent += len(block)
                        if progress:
                            progress(sent, total)
                if not stopped.is_set():
                    ftp.voidresp()
        except (OSError, EOFError, ftplib.Error) as exc:
            if not stopped.is_set():
                raise CartuchoError(f"Falha ao enviar {local.name}: {exc}") from exc
        finally:
            finished.set()
            if watcher:
                watcher.join(1)
        if stopped.is_set():
            self.abort()
            raise StoppedError(f"Envio de {local.name} parado.")
        return remote_path

    def abort(self) -> None:
        """Fecha a conexão sem esperar resposta do servidor."""
        if self._ftp is None:
            return
        _shut(self._ftp.sock)
        try:
            self._ftp.close()
        except Exception:
            pass
        self._ftp = None

    def upload_many(
        self,
        local_paths: Iterable[str | os.PathLike],
        remote_dir: str = "/",
        on_file: Optional[Callable[[Path, str], None]] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> list[str]:
        """Envia vários arquivos e pastas.

        Pastas são enviadas com tudo o que tem dentro, mantendo a estrutura.
        ``on_file(local, remote_dir)`` é chamado antes de cada arquivo.
        """
        sent: list[str] = []
        for local, target_dir in plan_uploads(local_paths, remote_dir):
            if on_file:
                on_file(local, target_dir)
            sent.append(self.upload(local, target_dir, progress=progress))
        return sent


# ----------------------------------------------------------------------
# Funções auxiliares
# ----------------------------------------------------------------------
def normalize_remote(path: str) -> str:
    """Deixa o caminho remoto no formato ``/pasta/sub`` (barra normal)."""
    path = (path or "/").replace("\\", "/")
    if not path.startswith("/"):
        path = "/" + path
    normalized = posixpath.normpath(path)
    return "/" if normalized in (".", "//") else normalized


def plan_uploads(
    local_paths: Iterable[str | os.PathLike], remote_dir: str
) -> list[tuple[Path, str]]:
    """Transforma arquivos e pastas locais em pares (arquivo, pasta remota)."""
    remote_dir = normalize_remote(remote_dir)
    plan: list[tuple[Path, str]] = []
    for item in local_paths:
        local = Path(item)
        if local.is_file():
            plan.append((local, remote_dir))
        elif local.is_dir():
            for file in sorted(p for p in local.rglob("*") if p.is_file()):
                relative_parent = file.relative_to(local.parent).parent.as_posix()
                plan.append((file, normalize_remote(posixpath.join(remote_dir, relative_parent))))
        else:
            raise CartuchoError(f"Arquivo ou pasta não encontrado: {local}")
    return plan


def parse_list_line(line: str) -> Optional[RemoteEntry]:
    """Lê uma linha no estilo ``ls -l`` devolvida pelo comando LIST."""
    parts = line.split(None, 8)
    if len(parts) < 9 or not parts[0]:
        return None
    perms, size, name = parts[0], parts[4], parts[8]
    if " -> " in name:  # link simbólico
        name = name.split(" -> ", 1)[0]
    return RemoteEntry(
        name=name,
        is_dir=perms.startswith("d"),
        size=int(size) if size.isdigit() else None,
    )


def human_size(num: Optional[float]) -> str:
    """1536 -> '1.5 KB'."""
    if num is None:
        return "-"
    for unit in ("B", "KB", "MB", "GB"):
        if abs(num) < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} GB"


def clean_host(text: str) -> str:
    """Deixa só o IP ou nome do Switch.

    O DBI e o ftpd mostram o endereço como "ftp://192.168.0.50:5000" ou
    "192.168.0.50:5000". Se isso for colado inteiro no campo, a conexão falha,
    então tira o "ftp://", a porta, a barra do final e espaços.
    """
    host = (text or "").strip()
    if "://" in host:
        host = host.split("://", 1)[1]
    if "@" in host:
        host = host.rsplit("@", 1)[1]
    host = host.split("/", 1)[0].strip()
    if host.startswith("[") and "]" in host:  # IPv6 entre colchetes
        return host[1 : host.index("]")]
    if host.count(":") == 1:
        host = host.split(":", 1)[0]
    return host.strip()


# Resultado de probe(): o que aconteceu ao tentar falar com uma porta.
PROBE_OK = "ok"  # FTP respondeu e aceitou o login
PROBE_NOT_FTP = "nao_ftp"  # a porta abriu, mas o FTP não aceitou o login
PROBE_CLOSED = "fechada"  # o Switch respondeu, mas a porta está fechada
PROBE_NO_ROUTE = "sem_rede"  # nada respondeu nesse IP (rede, IP errado, Switch dormindo)
PROBE_BAD_HOST = "ip_invalido"  # o texto do campo não é um IP ou nome válido


def probe(host: str, port: int, timeout: float = 8, user: str = "anonymous", password: str = "") -> tuple[str, str]:
    """Testa uma porta em duas etapas e diz onde parou: (resultado, detalhe)."""
    import socket

    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.close()
    except socket.gaierror as exc:
        return PROBE_BAD_HOST, str(exc)
    except ConnectionRefusedError as exc:
        return PROBE_CLOSED, str(exc)
    except (TimeoutError, socket.timeout) as exc:
        return PROBE_NO_ROUTE, f"tempo esgotado ({exc})"
    except OSError as exc:
        return PROBE_NO_ROUTE, str(exc)
    try:
        with SwitchFTP(host, port=port, user=user, password=password, timeout=timeout):
            return PROBE_OK, "ok"
    except CartuchoError as exc:
        return PROBE_NOT_FTP, str(exc.__cause__ or exc)
