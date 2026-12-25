"""Servidor FTP falso (pyftpdlib) para testar o Cartucho sem um Switch."""

import os
import threading

# A janela roda sem tela nos testes (CI e servidores).
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pyftpdlib = pytest.importorskip("pyftpdlib")
from pyftpdlib.authorizers import DummyAuthorizer  # noqa: E402
from pyftpdlib.handlers import FTPHandler, ThrottledDTPHandler  # noqa: E402
from pyftpdlib.servers import FTPServer  # noqa: E402


@pytest.fixture(autouse=True)
def no_real_cable(monkeypatch):
    """Nenhum teste abre um Switch de verdade que esteja no cabo deste PC."""
    from cartucho import com, wpd

    real = com.create

    def create(clsid, iid):
        if clsid in (wpd.CLSID_MANAGER, wpd.CLSID_DEVICE):
            raise com.ComError(0x80040154)  # classe não registrada
        return real(clsid, iid)

    monkeypatch.setattr(com, "create", create)


class FakeSwitch:
    def __init__(self, root, server, thread):
        self.root = root
        self.server = server
        self.thread = thread
        self.host, self.port = server.address


def _start_switch(tmp_path, read_limit=0):
    root = tmp_path / "sd"
    root.mkdir()

    authorizer = DummyAuthorizer()
    authorizer.add_anonymous(str(root), perm="elradfmw")

    class Handler(FTPHandler):
        pass

    Handler.authorizer = authorizer
    Handler.passive_ports = range(60000, 60200)
    if read_limit:
        class Slow(ThrottledDTPHandler):
            pass

        Slow.read_limit = read_limit
        Handler.dtp_handler = Slow
    server = FTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"timeout": 0.2}, daemon=True)
    thread.start()
    return FakeSwitch(root, server, thread)


def _stop_switch(switch):
    switch.server.close_all()
    switch.thread.join(timeout=5)


@pytest.fixture
def fake_switch(tmp_path):
    switch = _start_switch(tmp_path)
    yield switch
    _stop_switch(switch)


@pytest.fixture
def slow_switch(tmp_path):
    """Um Switch que recebe bem devagar (32 KB/s), como um envio longo."""
    switch = _start_switch(tmp_path, read_limit=32 * 1024)
    yield switch
    _stop_switch(switch)
