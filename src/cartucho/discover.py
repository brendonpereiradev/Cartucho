"""Acha o Switch na rede local.

O IP do Switch muda quando ele reinicia ou o roteador troca. Aqui o
Cartucho testa os endereços da mesma rede do PC (o /24, ex.
192.168.0.1 a 192.168.0.254) procurando quem tem a porta do DBI aberta,
e depois confirma que é mesmo um servidor FTP. Só olha redes privadas
(10.x, 172.16 a 172.31 e 192.168.x); nada sai da rede de casa.
"""

from __future__ import annotations

import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, Optional

from .client import PROBE_OK, probe


def candidate_hosts(local_ip: str) -> list[str]:
    """Endereços da mesma rede /24 do PC, sem o próprio PC."""
    try:
        ip = ipaddress.IPv4Address(local_ip)
    except ValueError:
        return []
    if not ip.is_private or ip.is_loopback or ip.is_link_local:
        return []
    net = ipaddress.IPv4Network(f"{local_ip}/24", strict=False)
    return [str(h) for h in net.hosts() if h != ip]


def port_open(host: str, port: int, timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def find_switches(
    ports: Iterable[int],
    local_ip: Optional[str] = None,
    hosts: Optional[list[str]] = None,
    timeout: float = 0.6,
    workers: int = 64,
    confirm: Callable[[str, int], bool] = lambda h, p: probe(h, p, timeout=6)[0] == PROBE_OK,
    should_stop: Callable[[], bool] = lambda: False,
) -> list[tuple[str, int]]:
    """Devolve (host, porta) de cada servidor FTP achado, na ordem das portas.

    ``ports`` vem em ordem de preferência: com (6000, 5000), quem está com a
    instalação do DBI aberta aparece primeiro.
    """
    if hosts is None:
        if local_ip is None:
            from .serve import local_ip as current_ip

            local_ip = current_ip()
        hosts = candidate_hosts(local_ip)
    ports = list(ports)
    found: list[tuple[str, int]] = []
    if not hosts:
        return found

    def check(target: tuple[str, int]) -> Optional[tuple[str, int]]:
        if should_stop():
            return None
        return target if port_open(*target, timeout=timeout) else None

    targets = [(h, p) for p in ports for h in hosts]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        open_ports = [t for t in pool.map(check, targets) if t]
    for host, port in open_ports:
        if should_stop():
            break
        if confirm(host, port):
            found.append((host, port))
    found.sort(key=lambda t: (ports.index(t[1]), tuple(int(x) for x in t[0].split("."))))
    return found
