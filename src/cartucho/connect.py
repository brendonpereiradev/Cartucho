"""Acha o Switch antes de a fila começar, pela rede ou pelo cabo.

As duas funções rodam na thread da fila e devolvem o ``Transport`` pronto, ou
None se apertaram Parar durante a espera. Sobem ``CartuchoError`` quando o
tempo de espera acaba.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from .client import DEFAULT_PORT
from .discover import different_networks, port_open
from .ftp_transport import FtpTransport, installs_here
from .mtp import SD, MtpTransport
from .transport import ShouldStop, Transport, never_stop, stoppable_sleep

SEARCH_INTERVAL = 20


@dataclass
class Events:
    """Avisos para quem está esperando."""

    log: Callable[[str], None] = lambda text: None
    waiting: Callable[[str], None] = lambda text: None  # o que fazer no Switch enquanto espera
    host_found: Callable[[str], None] = lambda host: None  # o IP do Switch mudou


def by_network(
    host: str,
    port: int,
    wait: float,
    discover: Callable[..., list[tuple[str, int]]],
    should_stop: ShouldStop = never_stop,
    events: Optional[Events] = None,
) -> Optional[Transport]:
    """O DBI em "Run FTP server". ``wait`` é o tempo máximo de espera, em segundos."""
    events = events or Events()
    found = _find_switch(host, port, wait, discover, should_stop, events)
    if found is None:
        return None
    transport = FtpTransport(*found)
    if found[1] != port:
        events.log(f"A porta {port} não respondeu, mas neste Switch o DBI instala pela {found[1]}. Usando ela.")
    if wait > 0:
        events.log(f"Esperando o DBI em {found[0]}:{found[1]}.")
        if not transport.wait_ready(wait, should_stop):
            return None
    return transport


def _find_switch(host, port, wait, discover, should_stop, events) -> Optional[tuple[str, int]]:
    """Confere se o DBI responde no IP salvo; se não, procura o Switch na rede.

    Devolve o IP e a porta para usar, ou None se pararam. Se o tempo acabar,
    devolve os salvos mesmo: a fila tenta e mostra o erro de conexão.
    """
    if host.startswith("127.") or host == "localhost":
        return host, port
    ports = (port,) if port == DEFAULT_PORT else (port, DEFAULT_PORT)

    def installs(where: str, which: int) -> bool:
        # Na porta escolhida confia; na outra, só com o aviso do DBI na raiz.
        return port_open(where, which, timeout=2) and (which == port or installs_here(where, which))

    def answering() -> Optional[tuple[str, int]]:
        return next(((host, which) for which in ports if installs(host, which)), None)

    found = answering()
    if found:
        return found
    deadline = time.monotonic() + wait
    sleep = stoppable_sleep(should_stop)
    networks = different_networks(host)
    if networks:
        events.log(networks)
    while True:
        events.log(f"O DBI não respondeu em {host}. Procurando o Switch na rede.")
        events.waiting("Procurando o Switch na rede. No DBI, escolha Run FTP server.")
        for new_host, new_port in discover(ports, should_stop=should_stop):
            if new_port != port and not installs_here(new_host, new_port):
                continue
            if new_host != host:
                events.host_found(new_host)
                events.log(f"Achei o DBI em {new_host}.")
            return new_host, new_port
        if should_stop():
            return None
        if time.monotonic() >= deadline:
            return host, port
        events.waiting(networks or f"Esperando o DBI em {host}. No Switch, escolha Run FTP server.")
        sleep(SEARCH_INTERVAL)
        found = answering()
        if found:
            return found


def by_cable(
    destination: str = SD,
    wait: float = 0,
    should_stop: ShouldStop = never_stop,
    events: Optional[Events] = None,
    transport: Optional[MtpTransport] = None,
) -> Optional[Transport]:
    """O DBI em "Run MTP responder". ``wait`` é o tempo máximo de espera, em segundos."""
    events = events or Events()
    transport = transport or MtpTransport(destination)
    warned = []

    def on_wait() -> None:
        if not warned:
            warned.append(True)
            events.log("Esperando o Switch no cabo USB.")
            events.waiting("Esperando o Switch no cabo. No DBI, escolha Run MTP responder.")

    return transport if transport.wait_ready(wait, should_stop, on_wait=on_wait) else None
