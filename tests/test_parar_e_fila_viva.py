"""Botão Parar corta o envio na hora e a fila pode mudar durante o envio."""

import threading
import time

import pytest

from cartucho.client import StoppedError, SwitchFTP
from cartucho.install import STOPPED, SENT, LiveQueue, install_queue

BIG = 8 * 1024 * 1024  # leva minutos a 32 KB/s


def big_file(folder, name, size=BIG):
    folder.mkdir(exist_ok=True)
    path = folder / name
    with path.open("wb") as handle:
        handle.truncate(size)
    return path


def stop_after(seconds):
    flag = threading.Event()
    threading.Timer(seconds, flag.set).start()
    return flag


def test_parar_corta_o_upload_na_hora(slow_switch, tmp_path):
    jogo = big_file(tmp_path / "jogos", "Grande [0100AAAA00000000].nsp")
    flag = stop_after(0.5)
    started = time.monotonic()
    with SwitchFTP(slow_switch.host, port=slow_switch.port, timeout=900) as sw:
        with pytest.raises(StoppedError):
            sw.upload(jogo, "/", should_stop=flag.is_set)
    assert time.monotonic() - started < 5


def test_parar_no_meio_da_fila(slow_switch, tmp_path):
    pasta = tmp_path / "jogos"
    a = big_file(pasta, "A [0100AAAA00000000].nsp")
    b = big_file(pasta, "B [0100BBBB00000000].nsp", 10)
    statuses = []
    flag = stop_after(0.5)
    started = time.monotonic()
    report = install_queue(
        [a, b], host=slow_switch.host, port=slow_switch.port, retries=3,
        should_stop=flag.is_set, log=lambda _t: None,
        on_status=lambda _i, f, text: statuses.append((f.name, text)),
    )
    assert time.monotonic() - started < 5
    assert report.stopped and not report.installed and not report.failed
    assert (a.name, STOPPED) in statuses and (b.name, STOPPED) in statuses


def test_esperas_acordam_ao_parar(tmp_path):
    jogo = big_file(tmp_path / "jogos", "A [0100AAAA00000000].nsp", 10)
    flag = stop_after(0.5)
    started = time.monotonic()
    report = install_queue(
        [jogo], host="127.0.0.1", port=1, retries=3, retry_delay=60,
        should_stop=flag.is_set, log=lambda _t: None,
    )
    assert time.monotonic() - started < 5
    assert report.stopped and not report.failed


def test_fila_viva_aceita_e_tira_jogos(fake_switch, tmp_path):
    pasta = tmp_path / "jogos"
    a = big_file(pasta, "A [0100AAAA00000000].nsp", 10)
    b = big_file(pasta, "B [0100BBBB00000000].nsp", 10)
    c = big_file(pasta, "C [0100CCCC00000000].nsp", 10)
    live = LiveQueue([a, b])

    def on_status(_i, file, text):
        if file == a and text == SENT:
            live.set_pending([c])  # tirou o B e pôs o C no meio do envio

    report = install_queue(live, host=fake_switch.host, port=fake_switch.port,
                           on_status=on_status, log=lambda _t: None)
    assert report.installed == [a, c]
    assert sorted(p.name for p in fake_switch.root.iterdir()) == [a.name, c.name]


def test_fila_viva_nao_tira_o_que_esta_indo(tmp_path):
    a, b = tmp_path / "a.nsp", tmp_path / "b.nsp"
    live = LiveQueue([a, b])
    assert live.pop() == a
    live.set_pending([a, b])
    assert live.pending() == [b]
