"""O que a fila precisa de um meio de envio (rede ou cabo).

A fila de ``install.py`` cuida da ordem, das tentativas, do Parar e do que já
foi instalado. Como o arquivo chega no Switch fica com um ``Transport``:
``ftp_transport.py`` é a rede e ``mtp.py`` é o cabo USB.
"""

from __future__ import annotations

import re
import time
import unicodedata
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

from .client import ProgressCallback

Sleep = Callable[[float], None]
ShouldStop = Callable[[], bool]

MAX_NAME = 180


def never_stop() -> bool:
    return False


def stoppable_sleep(should_stop: ShouldStop) -> Sleep:
    """Um sleep que acorda logo quando pedem para parar."""

    def nap(seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while not should_stop():
            left = deadline - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(0.2, left))

    return nap


def safe_name(file: Path) -> str:
    """O nome do arquivo só com letras que o DBI aceita.

    A documentação do DBI diz que o erro "Nothing to install" vem de
    caracteres especiais no nome e manda renomear. O arquivo do PC fica como
    está; só o nome que vai para o Switch perde acentos e símbolos. O title
    ID e a versão, entre colchetes, continuam lá.
    """
    plain = unicodedata.normalize("NFD", file.stem).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^A-Za-z0-9 ._+,&()\[\]-]", "", plain)
    plain = re.sub(r"\s+", " ", plain).strip(" .")
    if len(plain) > MAX_NAME:
        # Corta o meio: as tags com o title ID ficam no fim do nome.
        plain = f"{plain[: MAX_NAME // 2].rstrip()} {plain[-MAX_NAME // 2 :].lstrip()}"
    return f"{plain or 'jogo'}{file.suffix.lower()}"


class Transport(ABC):
    """Um jeito de mandar um arquivo para o DBI instalar."""

    #: Aparecem no histórico.
    host: str = ""
    port: int = 0

    @abstractmethod
    def wait_ready(
        self,
        max_wait: float,
        should_stop: ShouldStop = never_stop,
        sleep: Optional[Sleep] = None,
        on_wait: Optional[Callable[[], None]] = None,
    ) -> bool:
        """Espera o DBI responder por até ``max_wait`` segundos.

        Devolve False se pediram para parar e sobe ``CartuchoError`` se o
        tempo acabar.
        """

    def check(self) -> Optional[str]:
        """Confere o destino uma vez, antes do primeiro envio.

        Devolve um aviso para mostrar, ou None se está tudo certo.
        """
        return None

    @abstractmethod
    def send(self, file: Path, progress: Optional[ProgressCallback], should_stop: ShouldStop) -> Optional[str]:
        """Manda um arquivo inteiro e espera o DBI terminar.

        Devolve None quando foi para instalação, ou uma frase dizendo por que
        o arquivo chegou mas não foi instalado (só copiado). Sobe
        ``StoppedError`` quando param no meio, ``UnconfirmedError`` quando tudo
        foi mas não deu para saber se instalou e ``CartuchoError`` em qualquer
        outra falha, e aí a fila tenta de novo.
        """
