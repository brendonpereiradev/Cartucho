"""Servidor FTP falso (pyftpdlib) para testar o Cartucho sem um Switch."""

import os
import threading

# A janela roda sem tela nos testes (CI e servidores).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pyftpdlib = pytest.importorskip("pyftpdlib")
from pyftpdlib.authorizers import DummyAuthorizer  # noqa: E402
from pyftpdlib.handlers import FTPHandler  # noqa: E402
from pyftpdlib.servers import FTPServer  # noqa: E402


class FakeSwitch:
    def __init__(self, root, server, thread):
        self.root = root
        self.server = server
        self.thread = thread
        self.host, self.port = server.address


@pytest.fixture
def fake_switch(tmp_path):
    root = tmp_path / "sd"
    root.mkdir()

    authorizer = DummyAuthorizer()
    authorizer.add_anonymous(str(root), perm="elradfmw")

    class Handler(FTPHandler):
        pass

    Handler.authorizer = authorizer
    Handler.passive_ports = range(60000, 60200)
    server = FTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"timeout": 0.2}, daemon=True)
    thread.start()
    yield FakeSwitch(root, server, thread)
    server.close_all()
    thread.join(timeout=5)
