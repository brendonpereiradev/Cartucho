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
from typing import Optional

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


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # pragma: no cover - só saída de tela
        print(f"{self.client_address[0]} - {fmt % args}")


def make_server(folder: Path, port: int = DEFAULT_HTTP_PORT, bind: str = "0.0.0.0") -> ThreadingHTTPServer:
    folder = Path(folder)
    if not folder.is_dir():
        raise CartuchoError(f"Pasta não encontrada: {folder}")
    handler = functools.partial(_QuietHandler, directory=str(folder.resolve()))
    try:
        return ThreadingHTTPServer((bind, port), handler)
    except OSError as exc:
        raise CartuchoError(f"Não consegui abrir a porta {port}: {exc}") from exc


def serve_folder(folder: Path, port: int = DEFAULT_HTTP_PORT, ip: Optional[str] = None) -> None:
    server = make_server(folder, port)
    ip = ip or local_ip()
    print(f"Servindo {Path(folder).resolve()} em http://{ip}:{port}/")
    print("No Switch, coloque esta linha na seção [Network sources] do dbi.config:")
    print(f"    {dbi_config_line(ip, port)}")
    print("Depois abra o DBI, escolha \"Home server\" e selecione os arquivos.")
    print("Ctrl+C para parar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor parado.")
    finally:
        server.server_close()
