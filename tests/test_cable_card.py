"""O cartão SD pelo cabo: ler, criar pastas, enviar e trocar (só no Windows)."""

import sys
from dataclasses import replace

import pytest

if sys.platform != "win32":
    pytest.skip("o cabo USB só existe no Windows", allow_module_level=True)
pytest.importorskip("comtypes")

from cartucho.cable_card import CableCard  # noqa: E402
from cartucho.client import CartuchoError, StoppedError  # noqa: E402
from cartucho.wpd import Session  # noqa: E402
from fake_wpd import FakeCableSwitch  # noqa: E402


@pytest.fixture
def switch(monkeypatch):
    switch = FakeCableSwitch().install(monkeypatch)
    switch.files = ["s1/switch/DBI/DBI.nro", "s1/boot.dat", "s1/atmosphere/config/system_settings.ini", "s1/Zelda.txt"]
    switch.sizes = {"s1/boot.dat": 1234}
    return switch


def test_mostra_o_cartao_com_as_pastas_primeiro(switch):
    with CableCard() as card:
        entries = card.listdir("/")
        assert [(e.name, e.is_dir) for e in entries] == [
            ("atmosphere", True), ("switch", True), ("boot.dat", False), ("Zelda.txt", False),
        ]
        assert entries[2].size == 1234 and entries[0].size is None
        assert [e.name for e in card.listdir("/SWITCH/dbi")] == ["DBI.nro"]  # tanto faz maiúscula
        assert card.exists_dir("/atmosphere/config") and not card.exists_dir("/boot.dat")
        with pytest.raises(CartuchoError, match="não existe no cartão"):
            card.listdir("/nada/aqui")
    assert switch.opened == switch.closed


def test_envia_criando_as_pastas_que_faltam(switch, tmp_path):
    file = tmp_path / "jogo.nro"
    file.write_bytes(b"x" * 150_000)
    with CableCard() as card:
        assert card.upload(file, "/switch/Novo/Sub") == "/switch/Novo/Sub/jogo.nro"
        assert [e.name for e in card.listdir("/switch/Novo/Sub")] == ["jogo.nro"]
    assert switch.folders == ["s1/switch/Novo", "s1/switch/Novo/Sub"]
    (info, data), = switch.installed
    assert info["parent"] == "s1/switch/Novo/Sub" and data == file.read_bytes() and not switch.deleted


def test_trocar_apaga_o_antigo_e_so_ele(switch, tmp_path):
    file = tmp_path / "BOOT.dat"
    file.write_bytes(b"novo")
    with CableCard() as card:
        card.upload(file, "/")
    assert switch.deleted == ["s1/boot.dat"] and switch.files.count("s1/BOOT.dat") == 1
    assert "s1/Zelda.txt" in switch.files


def test_nunca_troca_uma_pasta_por_um_arquivo(switch, tmp_path):
    file = tmp_path / "switch"
    file.write_bytes(b"x")
    with CableCard() as card:
        with pytest.raises(CartuchoError, match="é uma pasta"):
            card.upload(file, "/")
        with pytest.raises(CartuchoError, match="já existe um arquivo"):
            card.mkdir("/boot.dat/x")
    assert not switch.deleted and not switch.installed


def test_parar_no_meio(switch, tmp_path):
    switch.freeze = True
    file = tmp_path / "a.bin"
    file.write_bytes(b"x" * 300_000)
    with CableCard() as card, pytest.raises(StoppedError):
        card.upload(file, "/", should_stop=lambda: True)
    assert switch.opened == switch.closed


@pytest.mark.parametrize("case, says", [("cabo", "Run MTP responder"), ("cartao", "1: SD Card")])
def test_explica_por_que_nao_abriu(switch, case, says):
    if case == "cabo":
        switch.plugged = False
    else:
        del switch.storages["s1"]
    with pytest.raises(CartuchoError, match=says), CableCard():
        pass


def test_o_mesmo_arquivo_listado_duas_vezes_conta_como_um(switch, tmp_path, monkeypatch):
    """Visto no DBI 921: numa pasta recém-criada, cada arquivo vem repetido, com outro id."""
    real = Session.items

    def twice(session, parent):
        return [i for item in real(session, parent) for i in (item, replace(item, id=item.id + "#2"))]

    deleted = []
    monkeypatch.setattr(Session, "items", twice)
    monkeypatch.setattr(Session, "delete", lambda _session, object_id: deleted.append(object_id))
    file = tmp_path / "boot.dat"
    file.write_bytes(b"novo")
    with CableCard() as card:
        assert [e.name for e in card.listdir("/")] == ["atmosphere", "switch", "boot.dat", "Zelda.txt"]
        card.upload(file, "/")
    assert deleted == ["s1/boot.dat", "s1/boot.dat#2"]  # sobrando um, o DBI trava meio minuto
