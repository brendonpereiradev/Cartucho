"""Servidor HTTP para o modo "Home server" do DBI.

Serve uma pasta do PC com listagem de diretório (o formato que o DBI lê),
para o DBI navegar e instalar pela rede. Nesse modo os arquivos são
escolhidos na tela do Switch.
"""

from __future__ import annotations

import email.utils
import functools
import os
import re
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


_RANGE = re.compile(r"bytes=(\d*)-(\d*)")


def parse_range(header: str, size: int) -> Optional[tuple[int, int]]:
    """Lê ``Range: bytes=início-fim`` e devolve (início, fim), com o fim incluso.

    Devolve None quando o pedido não é uma faixa simples (aí vai o arquivo
    inteiro) e sobe ``ValueError`` quando a faixa fica fora do arquivo.
    """
    match = _RANGE.fullmatch(header.strip())
    if not match or match.groups() == ("", ""):
        return None
    first, last = match.groups()
    if not first:  # bytes=-N: os últimos N bytes
        length = int(last)
        if length == 0 or size == 0:
            raise ValueError(header)
        return max(size - length, 0), size - 1
    start = int(first)
    if last and int(last) < start:
        return None
    if start >= size:
        raise ValueError(header)
    return start, min(int(last), size - 1) if last else size - 1


class _Handler(SimpleHTTPRequestHandler):
    """Servidor de arquivos que também aceita leitura por partes.

    O ``SimpleHTTPRequestHandler`` ignora o ``Range`` e manda o arquivo
    inteiro. Quem instala pela rede pode pedir só o índice do NSP ou
    continuar de um ponto, então aqui a faixa pedida é respeitada.
    """

    _left: Optional[int] = None  # quantos bytes ainda mandar (None = até o fim)
    _serving_file = False

    # Na janela não existe terminal para mostrar o log de cada pedido.
    def log_message(self, fmt, *args):  # pragma: no cover
        pass

    def end_headers(self):
        if self._serving_file:
            self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def send_head(self):
        self._left = None
        path = self.translate_path(self.path)
        self._serving_file = os.path.isfile(path)
        header = self.headers.get("Range")
        if not header or not self._serving_file:
            return super().send_head()
        try:
            handle = open(path, "rb")
        except OSError:
            return super().send_head()  # responde o 404 de sempre
        try:
            info = os.fstat(handle.fileno())
            modified = email.utils.formatdate(info.st_mtime, usegmt=True)
            if self.headers.get("If-Range", modified) != modified:
                handle.close()  # o arquivo mudou desde a última parte
                return super().send_head()
            try:
                found = parse_range(header, info.st_size)
            except ValueError:
                handle.close()
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{info.st_size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None
            if found is None:
                handle.close()
                return super().send_head()
            start, end = found
            handle.seek(start)
            self._left = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(path))
            self.send_header("Content-Range", f"bytes {start}-{end}/{info.st_size}")
            self.send_header("Content-Length", str(self._left))
            self.send_header("Last-Modified", modified)
            self.end_headers()
            return handle
        except BaseException:
            handle.close()
            raise

    def copyfile(self, source, outputfile):
        try:
            if self._left is None:
                super().copyfile(source, outputfile)
                return
            while self._left > 0:
                block = source.read(min(self._left, 1024 * 1024))
                if not block:
                    break
                outputfile.write(block)
                self._left -= len(block)
        except ConnectionError:
            # O Switch fechou a conexão depois de ler o que queria.
            self.close_connection = True


def make_server(folder: Path, port: int = DEFAULT_HTTP_PORT, bind: str = "0.0.0.0") -> ThreadingHTTPServer:
    """Cria o servidor (ainda parado). Use ``serve_forever()`` numa thread."""
    folder = Path(folder)
    if not folder.is_dir():
        raise CartuchoError(f"Pasta não encontrada: {folder}")
    handler = functools.partial(_Handler, directory=str(folder.resolve()))
    try:
        return ThreadingHTTPServer((bind, port), handler)
    except OSError as exc:
        raise CartuchoError(f"Não consegui abrir a porta {port}: {exc}") from exc
