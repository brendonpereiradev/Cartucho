"""Servidor HTTP para o modo "Home server" do DBI.

Serve uma pasta do PC com listagem de diretório (o formato que o DBI lê),
para o DBI navegar e instalar pela rede. Nesse modo os arquivos são
escolhidos na tela do Switch.
"""

from __future__ import annotations

import functools
import socket
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .client import CartuchoError

DEFAULT_HTTP_PORT = 8000


def local_ip() -> str:
    """Descobre o IP deste PC na rede local (sem mandar nada pela internet)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # connect() em UDP não envia pacote; só escolhe a interface de saída.
        sock.connect(("192.168.0.1", 9))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


def dbi_config_line(ip: str, port: int, name: str = "Cartucho") -> str:
    return f"{name}=ApacheHTTP|http://{ip}:{port}/"


class _SilentHandler(SimpleHTTPRequestHandler):
    # Na janela não existe terminal para mostrar o log de cada pedido.
    def log_message(self, fmt, *args):  # pragma: no cover
        pass


def make_server(folder: Path, port: int = DEFAULT_HTTP_PORT, bind: str = "0.0.0.0") -> ThreadingHTTPServer:
    """Cria o servidor (ainda parado). Use ``serve_forever()`` numa thread."""
    folder = Path(folder)
    if not folder.is_dir():
        raise CartuchoError(f"Pasta não encontrada: {folder}")
    handler = functools.partial(_SilentHandler, directory=str(folder.resolve()))
    try:
        return ThreadingHTTPServer((bind, port), handler)
    except OSError as exc:
        raise CartuchoError(f"Não consegui abrir a porta {port}: {exc}") from exc
