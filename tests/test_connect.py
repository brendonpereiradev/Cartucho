"""Achar o Switch pela rede: a porta que instala e as redes diferentes."""

import pytest

from cartucho import connect
from cartucho.client import DEFAULT_PORT, PROBE_CLOSED, PROBE_NO_ROUTE, PROBE_OK
from cartucho.discover import different_networks
from cartucho.ftp_transport import installs_here
from cartucho.ui.connection import PROBE_OTHER, diagnose

HERE, THERE = "192.168.7.20", "192.168.7.99"


@pytest.fixture
def network(monkeypatch):
    """Diz quais portas abrem e em quais delas o DBI mostra que instala."""

    def setup(opened=(), drops=()):
        monkeypatch.setattr(connect, "port_open", lambda host, port, timeout=0: (host, port) in {*opened, *drops})
        monkeypatch.setattr(connect, "installs_here", lambda host, port: (host, port) in drops)
        monkeypatch.setattr(connect, "different_networks", lambda host: "")

    return setup


def find(port, found=()):
    logs, hosts = [], []
    events = connect.Events(log=logs.append, host_found=hosts.append)
    transport = connect.by_network(HERE, port, 0, lambda ports, **_: list(found), events=events)
    return transport.host, transport.port, " ".join(logs), hosts


def test_usa_a_5000_quando_o_dbi_instala_por_ela(network):
    network(drops=[(HERE, DEFAULT_PORT)])
    host, port, logs, _ = find(6000)
    assert (host, port) == (HERE, 5000) and "instala pela 5000" in logs


def test_a_porta_escolhida_vem_primeiro(network):
    network(opened=[(HERE, 6000)], drops=[(HERE, DEFAULT_PORT)])
    assert find(6000)[:2] == (HERE, 6000)


def test_acha_em_outro_ip_mas_nao_aceita_um_ftp_que_so_copia(network):
    network(drops=[(THERE, DEFAULT_PORT)])
    host, port, _, hosts = find(6000, found=[("192.168.7.50", 5000), (THERE, 5000)])
    assert (host, port, hosts) == (THERE, 5000, [THERE])
    network()
    assert find(6000, found=[("192.168.7.50", 5000)])[:2] == (HERE, 6000)


def test_ip_que_nao_responde_nao_gasta_tempo_perguntando(network, monkeypatch):
    network()
    monkeypatch.setattr(connect, "installs_here", lambda *_: pytest.fail("a porta nem abriu"))
    assert find(6000)[:2] == (HERE, 6000)


def test_reconhece_o_aviso_do_dbi_na_raiz(fake_switch):
    assert not installs_here(fake_switch.host, fake_switch.port)
    (fake_switch.root / "Place NSP, NSZ, XCI, XCZ or MSP files here").touch()
    assert installs_here(fake_switch.host, fake_switch.port)
    assert not installs_here("127.0.0.1", 1)


@pytest.mark.parametrize("pc, switch, says", [
    ("192.168.20.10", "192.168.1.50", "O PC está na rede 192.168.20.x e o Switch na 192.168.1.x."),
    ("192.168.1.10", "192.168.1.50", ""),
    ("127.0.0.1", "192.168.1.50", ""),
    ("192.168.1.10", "switch.local", ""),
    ("192.168.1.10", "8.8.8.8", ""),
])
def test_explica_redes_diferentes(pc, switch, says):
    assert different_networks(switch, pc).startswith(says) and bool(different_networks(switch, pc)) is bool(says)


def test_diagnostico_na_tela():
    nothing = {5000: (PROBE_NO_ROUTE, ""), 6000: (PROBE_NO_ROUTE, "")}
    assert diagnose(5000, 6000, nothing, "O PC está em outra.") == ("Redes diferentes", "bad", "O PC está em outra.")
    assert diagnose(5000, 6000, nothing)[0] == "Sem resposta"
    assert diagnose(5000, 6000, {5000: (PROBE_OK, ""), 6000: (PROBE_OTHER, "")})[:2] == ("DBI pronto", "ok")
    assert diagnose(5000, 6000, {5000: (PROBE_OK, ""), 6000: (PROBE_CLOSED, "")})[0] == "FTP ok, DBI off"
