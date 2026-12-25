"""Envio pela rede: o servidor FTP do DBI.

Uma conexão nova por arquivo: se o Switch cair no meio de um jogo, os
seguintes não são afetados.
"""

from __future__ import annotations

import ftplib
import posixpath
import time
from pathlib import Path
from typing import Callable, Optional

from .client import CartuchoError, ProgressCallback, SwitchFTP, normalize_remote
from .transport import ShouldStop, Sleep, Transport, never_stop, safe_name, stoppable_sleep

DBI_INSTALL_PORT = 6000
# A resposta final do servidor só chega quando o DBI termina de gravar,
# então o tempo limite precisa ser bem maior que no envio comum.
INSTALL_TIMEOUT = 900
# Tempo das conferências rápidas antes e depois do envio.
CHECK_TIMEOUT = 15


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


def installs_here(host: str, port: int, user: str = "anonymous", password: str = "") -> bool:
    """A porta mostra o aviso do DBI de que instala o que chega nela?

    A documentação fala na 6000, mas há DBI (o 921, por exemplo) que instala
    pela 5000 e nem abre a 6000.
    """
    try:
        with SwitchFTP(host, port=port, user=user, password=password, timeout=CHECK_TIMEOUT) as sw:
            return sw.shows_install_drop()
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
    sleep: Optional[Sleep] = None,
    should_stop: ShouldStop = never_stop,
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


class FtpTransport(Transport):
    """Manda para a porta de instalação do DBI."""

    def __init__(
        self,
        host: str,
        port: int = DBI_INSTALL_PORT,
        remote_dir: str = "/",
        user: str = "anonymous",
        password: str = "",
        timeout: float = INSTALL_TIMEOUT,
    ):
        self.host = host
        self.port = port
        self.remote_dir = normalize_remote(remote_dir)
        self.user = user
        self.password = password
        self.timeout = timeout
        self.shows_sd = False

    def wait_ready(
        self,
        max_wait: float,
        should_stop: ShouldStop = never_stop,
        sleep: Optional[Sleep] = None,
        on_wait: Optional[Callable[[], None]] = None,
    ) -> bool:
        return wait_for_switch(
            self.host, self.port, max_wait=max_wait, on_wait=on_wait, sleep=sleep, should_stop=should_stop
        )

    def check(self) -> Optional[str]:
        self.shows_sd = only_copies(self.host, self.port, self.user, self.password)
        return copy_warning(self.port) if self.shows_sd else None

    def send(self, file: Path, progress: Optional[ProgressCallback], should_stop: ShouldStop) -> Optional[str]:
        name = safe_name(file)
        with SwitchFTP(
            self.host, port=self.port, user=self.user, password=self.password, timeout=self.timeout
        ) as sw:
            sw.upload(file, self.remote_dir, progress, name, should_stop)
        remote = posixpath.join(self.remote_dir, name)
        if self.shows_sd and stayed_on_sd(self.host, self.port, remote, self.user, self.password):
            return f"Foi só copiado para o cartão SD pela porta {self.port}, sem instalar."
        return None
