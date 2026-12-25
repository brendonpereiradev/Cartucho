"""v0.5.5: porta que só copia, PC acordado, velocidade e Range."""


import pytest

from cartucho.history import History
from cartucho.install import COPIED, STOPPED, InstallState, install_queue, only_copies
from cartucho.power import ES_CONTINUOUS, ES_SYSTEM_REQUIRED, keep_awake
from cartucho.rate import RateMeter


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
