"""Histórico, fila salva, achar o Switch na rede e configuração antiga."""

import json

from cartucho import settings
from cartucho.discover import candidate_hosts, find_switches
from cartucho.history import History
from cartucho.install import SENT, InstallState, SavedQueue, install_queue
from cartucho.text import human_duration, plural


def test_historico_guarda_envio_ok_e_falha(tmp_path, fake_switch):
    jogo = tmp_path / "Jogo [0100AAAA00000000].nsp"
    jogo.write_bytes(b"x" * 2048)
    history = History(tmp_path / "historico.jsonl")
    report = install_queue([jogo], host=fake_switch.host, port=fake_switch.port, history=history, log=lambda _: None)
    assert report.ok
    outro = tmp_path / "Outro [0100BBBB00000000].nsp"
    outro.write_bytes(b"y")
    install_queue([outro], host="127.0.0.1", port=1, retries=1, history=history, log=lambda _: None)

    entries = history.load()
    assert [e.arquivo for e in entries] == [outro.name, jogo.name]  # mais novo primeiro
    assert entries[1].ok and entries[1].tamanho == 2048 and entries[1].porta == fake_switch.port
    assert not entries[0].ok and entries[0].erro
    # Linha quebrada no arquivo não derruba a leitura.
    with history.path.open("a", encoding="utf-8") as fh:
        fh.write("{quebrado\n")
    assert len(history.load()) == 2


def test_espera_o_dbi_voltar_antes_de_tentar_de_novo(tmp_path):
    jogo = tmp_path / "Jogo [0100AAAA00000000].nsp"
    jogo.write_bytes(b"x")
    logs = []
    report = install_queue(
        [jogo], host="127.0.0.1", port=1, retries=3, retry_delay=0, reconnect_wait=0.01,
        sleep=lambda _s: None, log=logs.append,
    )
    assert report.failed and "não respondeu" in report.failed[0][1]
    assert any("Esperando o DBI voltar" in line for line in logs)


def test_fila_salva(tmp_path):
    a = tmp_path / "a.nsp"
    b = tmp_path / "b.nsp"
    a.write_bytes(b"1")
    b.write_bytes(b"2")
    queue = SavedQueue(tmp_path / "fila.json")
    queue.save([a, b])
    b.unlink()  # arquivo que sumiu fica de fora
    assert queue.load() == [a]
    queue.save([])
    assert not queue.path.exists()


def test_config_antiga_liga_pular_instalados(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"host": "1.2.3.4", "skip_installed": False}))
    data = settings.load(path)
    assert data["skip_installed"] is True and data["host"] == "1.2.3.4"
    settings.save(dict(data, skip_installed=False), path)
    assert settings.load(path)["skip_installed"] is False  # escolha nova é respeitada


def test_candidatos_so_rede_privada():
    hosts = candidate_hosts("192.168.0.10")
    assert len(hosts) == 253 and "192.168.0.10" not in hosts and "192.168.0.1" in hosts
    assert candidate_hosts("8.8.8.8") == []
    assert candidate_hosts("127.0.0.1") == []
    assert candidate_hosts("lixo") == []


def test_acha_o_switch(fake_switch):
    found = find_switches([fake_switch.port, 1], hosts=[fake_switch.host])
    assert found == [(fake_switch.host, fake_switch.port)]


def test_duracao():
    assert human_duration(42) == "42s"
    assert human_duration(125) == "2min 05s"
    assert human_duration(3725) == "1h 02min"
    assert plural(1, "arquivo") == "1 arquivo" and plural(0, "arquivo") == "0 arquivos"


def test_instalados_continuam_pulados(tmp_path, fake_switch):
    jogo = tmp_path / "Jogo [0100AAAA00000000].nsp"
    jogo.write_bytes(b"x")
    state = InstallState(tmp_path / "instalados.json")
    statuses = []
    install_queue([jogo], host=fake_switch.host, port=fake_switch.port, state=state, log=lambda _: None,
                  on_status=lambda _i, _f, text: statuses.append(text))
    assert statuses[-1] == SENT
    again = install_queue([jogo], host=fake_switch.host, port=fake_switch.port, state=InstallState(state.path),
                          log=lambda _: None)
    assert again.skipped == [jogo]
