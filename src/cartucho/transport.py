"""O que a fila precisa de um meio de envio (rede ou cabo).

A fila de ``install.py`` cuida da ordem, das tentativas, do Parar e do que já
foi instalado. Como o arquivo chega no Switch fica com um ``Transport``.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, Optional

from .client import ProgressCallback

Sleep = Callable[[float], None]
ShouldStop = Callable[[], bool]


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
        ``StoppedError`` quando param no meio e ``CartuchoError`` em qualquer
        outra falha, e aí a fila tenta de novo.
        """
