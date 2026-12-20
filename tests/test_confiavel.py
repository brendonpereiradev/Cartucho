"""v0.5.5: porta que só copia, PC acordado, velocidade e Range."""

import http.client
import threading

import pytest

from cartucho.history import History
from cartucho.install import COPIED, STOPPED, InstallState, install_queue, only_copies
from cartucho.power import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, keep_awake
from cartucho.rate import RateMeter
from cartucho.serve import make_server, parse_range


def games(folder, count=2):
    files = []
    for n in range(count):
        file = folder / f"Jogo {n} [0100AAA{n}00000000][v0].nsp"
        file.write_bytes(b"x" * 100)
        files.append(file)
    return files


def as_sd(switch):
    for name in ("atmosphere", "switch", "Nintendo"):
        (switch.root / name).mkdir()


def test_porta_do_sd_para_a_fila_e_nao_anota(fake_switch, tmp_path):
    as_sd(fake_switch)
    files = games(tmp_path)
    state = InstallState(tmp_path / "estado.json")
    history = History(tmp_path / "historico.jsonl")
    seen, warnings = {}, []
    report = install_queue(
        files, host=fake_switch.host, port=fake_switch.port, state=state, history=history, log=lambda _: None,
        on_status=lambda _i, f, text: seen.__setitem__(f, text), on_warning=warnings.append,
    )
    assert report.copied == files[:1] and not report.installed and not report.ok
    assert seen == {files[0]: COPIED, files[1]: STOPPED}
    assert not state.is_done(files[0]) and len(warnings) == 1
    assert not history.load()[0].ok
    assert not (fake_switch.root / files[1].name).exists()


def test_servidor_que_consome_o_arquivo_conta_como_instalado(fake_switch, tmp_path, monkeypatch):
    # Mostra o SD, mas instala: o arquivo não fica guardado lá.
    from cartucho.client import SwitchFTP

    as_sd(fake_switch)
    original = SwitchFTP.upload

    def consume(self, local, *args, **kwargs):
        remote = original(self, local, *args, **kwargs)
        self.remove(remote)
        return remote

    monkeypatch.setattr(SwitchFTP, "upload", consume)
    files = games(tmp_path)
    report = install_queue(files, host=fake_switch.host, port=fake_switch.port, log=lambda _: None)
    assert report.installed == files and report.ok


def test_only_copies(fake_switch):
    assert not only_copies(fake_switch.host, fake_switch.port)  # raiz vazia: não dá para dizer
    as_sd(fake_switch)
    assert only_copies(fake_switch.host, fake_switch.port)
    assert not only_copies("127.0.0.1", 6000)  # a porta de instalação do DBI nem é consultada


def test_keep_awake_libera_mesmo_com_erro():
    calls = []

    def call(flags):
        calls.append(flags)
        return 1

    with pytest.raises(RuntimeError):
        with keep_awake(call) as accepted:
            assert accepted
            raise RuntimeError
    assert calls == [ES_CONTINUOUS | ES_SYSTEM_REQUIRED, ES_CONTINUOUS]


def test_velocidade_e_tempo_restante():
    meter = RateMeter(window=10)
    meter.add(0, 0)
    assert meter.speed is None and meter.eta(100) is None
    for second in range(1, 31):
        meter.add(second, second * 100 if second <= 10 else 1000 + (second - 10) * 10)
    assert meter.speed == pytest.approx(10, rel=0.01)  # vale a velocidade de agora
    assert meter.eta(50) == pytest.approx(5, rel=0.01)
    meter.add(31, 0)  # outro arquivo
    assert meter.speed is None


@pytest.mark.parametrize("header, expected", [
    ("bytes=0-9", (0, 9)), ("bytes=90-", (90, 99)), ("bytes=-10", (90, 99)), ("bytes=90-500", (90, 99)),
    ("bytes=-500", (0, 99)), ("bytes=5-2", None), ("bytes=0-1,5-6", None), ("bytes=-", None), ("itens=0-1", None),
])
def test_parse_range(header, expected):
    assert parse_range(header, 100) == expected


def test_home_server_respeita_range(tmp_path):
    data = bytes(range(256)) * 40
    (tmp_path / "Jogo [v0].nsp").write_bytes(data)
    server = make_server(tmp_path, 0, "127.0.0.1")
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def get(method="GET", path="/Jogo%20%5Bv0%5D.nsp", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        conn.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response, body

    try:
        full, body = get()
        assert full.status == 200 and body == data and full.getheader("Accept-Ranges") == "bytes"
        part, body = get(Range="bytes=1000-1099")
        assert part.status == 206 and body == data[1000:1100]
        assert part.getheader("Content-Range") == f"bytes 1000-1099/{len(data)}"
        assert get(Range="bytes=-16")[1] == data[-16:]
        bad, body = get(Range=f"bytes={len(data)}-")
        assert bad.status == 416 and body == b""
        old, body = get(Range="bytes=0-9", If_Range="Thu, 01 Jan 1970 00:00:00 GMT")
        assert old.status == 200 and body == data
        head, body = get("HEAD", Range="bytes=0-9")
        assert head.status == 206 and body == b""
        assert b"Jogo" in get(path="/")[1]
        assert get(path="/nada.nsp")[0].status == 404
    finally:
        server.shutdown()
        server.server_close()
