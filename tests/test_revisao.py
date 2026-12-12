"""Erros achados na revisão de 12/12 e o que cada correção garante."""

import json
import os
import socket
import threading
import time

import pytest

from cartucho import client, settings, updater
from cartucho.client import CartuchoError, SwitchFTP
from cartucho.history import History
from cartucho.install import FAILED, SENT, InstallState, find_installables, install_queue


def test_arquivo_apagado_no_meio_nao_derruba_a_fila(fake_switch, tmp_path):
    a = tmp_path / "A [0100AAAA00000000].nsp"
    b = tmp_path / "B [0100BBBB00000000].nsp"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    statuses = []

    def on_status(_i, file, text):
        statuses.append((file.name, text))

    a.unlink()  # sumiu depois de entrar na fila
    report = install_queue([a, b], host=fake_switch.host, port=fake_switch.port,
                           on_status=on_status, log=lambda _t: None)
    assert report.installed == [b]
    assert report.failed and "sumiu" in report.failed[0][1]
    assert (a.name, FAILED) in statuses and (b.name, SENT) in statuses


def test_estado_estranho_ou_sem_permissao_nao_quebra(tmp_path):
    estado = tmp_path / "instalados.json"
    estado.write_text("[1, 2]")
    state = InstallState(estado)
    jogo = tmp_path / "A.nsp"
    jogo.write_bytes(b"x")
    assert not state.is_done(jogo)
    # Uma pasta no lugar do arquivo faz a gravação falhar; a fila segue.
    pasta = tmp_path / "sem-permissao"
    pasta.mkdir()
    InstallState(pasta).mark_done(jogo)
    assert not InstallState(None).is_done(tmp_path / "nao-existe.nsp")


def test_subpasta_sem_permissao_e_pulada(tmp_path, monkeypatch):
    pasta = tmp_path / "jogos"
    pasta.mkdir()
    (pasta / "A.nsp").write_bytes(b"x")
    real_walk = os.walk

    def walk(top, onerror=None):
        onerror(PermissionError(13, "Permission denied", str(pasta / "trancada")))
        yield from real_walk(top)

    monkeypatch.setattr(os, "walk", walk)
    assert [f.name for f in find_installables([pasta])] == ["A.nsp"]


def test_pasta_toda_sem_permissao_explica(tmp_path, monkeypatch):
    pasta = tmp_path / "trancada"
    pasta.mkdir()

    def walk(top, onerror=None):
        onerror(PermissionError(13, "Permission denied", str(top)))
        return iter(())

    monkeypatch.setattr(os, "walk", walk)
    with pytest.raises(CartuchoError, match="Não consegui ler a pasta"):
        find_installables([pasta])


def test_config_com_tipos_errados(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"config_version": "2", "install_port": True, "host": "1.2.3.4"}))
    data = settings.load(path)
    assert data["install_port"] == settings.DEFAULTS["install_port"]
    assert data["host"] == "1.2.3.4"
    assert data["skip_installed"] is True


def test_historico_com_linhas_estranhas(tmp_path):
    path = tmp_path / "historico.jsonl"
    History(path).record(tmp_path / "A.nsp", 10, 1.0, True, 1, "h", 6000)
    with path.open("a", encoding="utf-8") as fh:
        fh.write("[1, 2]\n")
        fh.write(json.dumps({"quando": "x", "arquivo": "B", "caminho": "B", "tamanho": "dez",
                             "segundos": 1, "resultado": "enviado"}) + "\n")
    assert [e.arquivo for e in History(path).load()] == ["A.nsp"]


def test_switch_mudo_da_erro_rapido(monkeypatch):
    # Aceita a conexão mas nunca manda a saudação do FTP.
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    held = []
    threading.Thread(target=lambda: held.append(server.accept()), daemon=True).start()
    monkeypatch.setattr(client, "CONNECT_TIMEOUT", 1)
    started = time.monotonic()
    with pytest.raises(CartuchoError):
        SwitchFTP("127.0.0.1", port=port, timeout=900).connect()
    assert time.monotonic() - started < 5
    server.close()


def test_conexao_volta_ao_tempo_longo_depois_de_entrar(fake_switch):
    with SwitchFTP(fake_switch.host, port=fake_switch.port, timeout=900) as sw:
        assert sw.ftp.sock.gettimeout() == 900
        assert sw.ftp.timeout == 900


def test_atualizacao_sem_permissao_na_pasta(tmp_path):
    arquivo = tmp_path / "um-arquivo"
    arquivo.write_text("x")
    release = updater.Release((9, 0, 0), "v9.0.0", "http://127.0.0.1:1/x", "http://127.0.0.1:1/y")
    with pytest.raises(updater.UpdateError):
        updater.download(release, arquivo / "dentro", allowed_hosts=frozenset({"127.0.0.1"}))
