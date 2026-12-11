import json

import pytest

from cartucho.client import CartuchoError
from cartucho.install import InstallState, find_installables, install_queue, wait_for_switch


def make_games(tmp_path):
    pasta = tmp_path / "Jogos"
    (pasta / "sub").mkdir(parents=True)
    (pasta / "A.nsp").write_bytes(b"a" * 100)
    (pasta / "sub" / "B.NSZ").write_bytes(b"b" * 50)
    (pasta / "leia.txt").write_text("ignorado")
    return pasta


def test_find_installables_filtra_extensoes(tmp_path):
    pasta = make_games(tmp_path)
    found = find_installables([pasta, pasta / "A.nsp"])
    assert [f.name for f in found] == ["A.nsp", "B.NSZ"]


def test_find_installables_recusa_outro_formato(tmp_path):
    arquivo = tmp_path / "foto.jpg"
    arquivo.write_bytes(b"x")
    with pytest.raises(CartuchoError, match="não é NSP"):
        find_installables([arquivo])


def test_install_queue_envia_e_lembra(fake_switch, tmp_path):
    pasta = make_games(tmp_path)
    files = find_installables([pasta])
    state_file = tmp_path / "estado" / "instalados.json"
    logs = []

    report = install_queue(
        files,
        host=fake_switch.host,
        port=fake_switch.port,
        state=InstallState(state_file),
        timeout=5,
        log=logs.append,
    )

    assert report.ok and len(report.installed) == 2
    assert (fake_switch.root / "A.nsp").read_bytes() == b"a" * 100
    assert (fake_switch.root / "B.NSZ").exists()
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    assert set(saved) == {"A.nsp|100", "B.NSZ|50"}

    # Segunda rodada: tudo já instalado, nada é reenviado.
    (fake_switch.root / "A.nsp").unlink()
    report = install_queue(
        files,
        host=fake_switch.host,
        port=fake_switch.port,
        state=InstallState(state_file),
        timeout=5,
        log=logs.append,
    )
    assert len(report.skipped) == 2 and not report.installed
    assert not (fake_switch.root / "A.nsp").exists()


def test_install_queue_tenta_de_novo_e_registra_falha(tmp_path):
    pasta = make_games(tmp_path)
    files = find_installables([pasta])
    sleeps = []
    report = install_queue(
        files,
        host="127.0.0.1",
        port=1,
        retries=2,
        retry_delay=7,
        timeout=2,
        log=lambda _: None,
        sleep=sleeps.append,
    )
    assert len(report.failed) == 2 and not report.ok
    assert sleeps == [7, 7]


def test_wait_for_switch_desiste(tmp_path):
    with pytest.raises(CartuchoError, match="Run FTP server"):
        wait_for_switch("127.0.0.1", 1, max_wait=0, sleep=lambda _: None)


def test_wait_for_switch_conecta(fake_switch):
    wait_for_switch(fake_switch.host, fake_switch.port, max_wait=0)
