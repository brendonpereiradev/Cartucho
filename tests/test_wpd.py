"""O cabo USB de ponta a ponta contra um Switch falso em COM (só no Windows)."""

import sys
import threading
import time

import pytest

if sys.platform != "win32":
    pytest.skip("o cabo USB só existe no Windows", allow_module_level=True)
pytest.importorskip("comtypes")

from cartucho import com, mtp, wpd  # noqa: E402
from cartucho.client import CartuchoError, StoppedError, UnconfirmedError  # noqa: E402
from cartucho.contents import registered_folder  # noqa: E402
from cartucho.install import InstallState, run_queue  # noqa: E402
from cartucho.rhythm import FINAL_BLOCK, Rhythm  # noqa: E402
from fake_wpd import FakeCableSwitch  # noqa: E402
from packages import nsp  # noqa: E402


@pytest.fixture
def switch(monkeypatch):
    return FakeCableSwitch().install(monkeypatch)


def game(folder, name="Jogo [0100AAAA00000000][v0].nsp", size=1_300_000):
    file = folder / name
    file.write_bytes(bytes(range(256)) * (size // 256) + b"x" * (size % 256))
    return file


def stop_after(seconds):
    flag = threading.Event()
    threading.Timer(seconds, flag.set).start()
    return flag


def test_acha_o_dbi_e_o_espaco_livre(switch):
    with com.apartment():
        status = mtp.look()
    assert status.kind == mtp.READY and status.device.name == "Switch"
    assert status.target(mtp.SD).id == "s5" and status.target(mtp.NAND).id == "s6"
    assert status.free(mtp.SD) == 120 << 30 and status.free(mtp.NAND) == 9 << 30
    assert switch.opened == switch.closed == 1


@pytest.mark.parametrize("destination, storage", [(mtp.SD, "s5"), (mtp.NAND, "s6")])
def test_manda_o_arquivo_inteiro_para_o_destino(switch, tmp_path, destination, storage):
    file = game(tmp_path, "Pokémon™ Ação [0100AAAA00000000][v0].NSP")
    seen = []
    assert mtp.MtpTransport(destination).send(file, lambda sent, total: seen.append((sent, total)), lambda: False) is None
    (info, data), = switch.installed
    assert data == file.read_bytes()
    assert info["parent"] == storage and info["size"] == file.stat().st_size
    assert info["name"] == info["file"] == "Pokemon Acao [0100AAAA00000000][v0].nsp"
    assert info["type"].strip("{}").lower() == "0085e0a6-8d34-45d7-bc5c-447e59c73d48"
    assert seen[0] == (0, len(data)) and seen[-1] == (len(data), len(data))
    assert max(switch.write_sizes) == switch.block  # o bloco que o aparelho pediu
    assert switch.opened == switch.closed


def test_arquivo_vazio_nao_trava(switch, tmp_path):
    mtp.MtpTransport().send(game(tmp_path, size=0), None, lambda: False)
    assert switch.installed[0][1] == b""


def test_parar_solta_um_envio_preso(switch, tmp_path):
    switch.freeze = True
    started = time.monotonic()
    with pytest.raises(StoppedError):
        mtp.MtpTransport().send(game(tmp_path), None, stop_after(0.3).is_set)
    assert time.monotonic() - started < 5
    assert switch.cancels == 1 and not switch.installed and switch.opened == switch.closed


def test_travado_desiste_para_a_fila_tentar_de_novo(switch, tmp_path):
    switch.freeze = True
    with com.apartment(), wpd.Session(wpd.PortableDevice(switch.id, "Switch")) as session:
        with pytest.raises(CartuchoError, match="nada andou"):
            session.send(wpd.Storage("s5", ""), game(tmp_path), "a.nsp", stall_timeout=0.3)
    assert switch.cancels == 1


def test_cabo_que_sai_no_meio_explica_e_nao_instala(switch, tmp_path):
    switch.unplug_after = 300_000
    with pytest.raises(CartuchoError, match="parou de responder no cabo"):
        mtp.MtpTransport().send(game(tmp_path), None, lambda: False)
    assert not switch.installed and switch.opened == switch.closed


def test_sem_switch_no_cabo(switch, tmp_path):
    switch.plugged = False
    with pytest.raises(CartuchoError, match="Run MTP responder"):
        mtp.MtpTransport().send(game(tmp_path), None, lambda: False)
    with pytest.raises(CartuchoError, match="Run MTP responder"):
        mtp.MtpTransport().wait_ready(0)


def test_fila_inteira_pelo_cabo_com_queda_no_meio(switch, tmp_path):
    files = [game(tmp_path, f"Jogo {n} [0100AAA{n}00000000][v0].nsp") for n in range(3)]
    switch.unplug_after = 300_000
    waits = []

    class Cable(mtp.MtpTransport):
        def wait_ready(self, *args, **kwargs):
            waits.append(True)
            switch.unplug_after = None  # ligaram o cabo de novo
            return super().wait_ready(*args, **kwargs)

    state = InstallState(tmp_path / "estado.json")
    report = run_queue(files, Cable(), state=state, retry_delay=0, reconnect_wait=5, log=lambda _: None)
    assert report.installed == files and len(waits) == 1
    assert [info["name"] for info, _ in switch.installed] == [f.name for f in files]
    assert all(state.is_done(f) for f in files)


def test_tamanho_de_bloco_escolhido(switch, tmp_path):
    file = game(tmp_path)
    with com.apartment():
        status = mtp.look()
        with wpd.Session(status.device) as session:
            session.send(status.target(mtp.SD), file, file.name, block_size=1 << 20)
    assert max(switch.write_sizes) == 1 << 20 and sum(switch.write_sizes) >= file.stat().st_size


def test_final_vai_em_blocos_pequenos_e_o_parar_nao_espera(switch, tmp_path):
    file = game(tmp_path)
    with com.apartment():
        status = mtp.look()
        with wpd.Session(status.device) as session:
            half = file.stat().st_size // 2
            slow = lambda sent, total: 0.01 if sent > half else 0.0  # noqa: E731
            answer = session.send(status.target(mtp.SD), file, file.name, pause=slow)
            assert 0 <= answer < 1 and switch.installed[0][1] == file.read_bytes()
            assert switch.write_sizes[0] == switch.block and max(switch.write_sizes[-5:]) <= FINAL_BLOCK
            started = time.monotonic()
            with pytest.raises(StoppedError):
                session.send(status.target(mtp.SD), file, file.name, None, stop_after(0.2).is_set, pause=lambda *_: 30)
    assert time.monotonic() - started < 5 and len(switch.installed) == 1


@pytest.mark.parametrize("silent", [False, True])
def test_a_resposta_de_cada_envio_ensina_o_ritmo(switch, tmp_path, quick, monkeypatch, silent):
    learned = []

    class Spy(Rhythm):
        def learn(self, sending, answer):
            learned.append((sending.total, answer))

    monkeypatch.setattr(mtp, "_rhythms", {mtp.SD: Spy(), mtp.NAND: Rhythm()})
    file = silent_game(switch, tmp_path)
    switch.silent = silent
    mtp.MtpTransport().send(file, None, lambda: False)
    (total, answer), = learned
    assert total == file.stat().st_size and (answer is None) is silent


META, PROGRAM = "502a8bd9921d8a1322888518c49711e4", "5bd21398077f88fb1c8bafc3bbafc09e"
SYSTEM, VIRTUAL, VIRTUAL_RAW, INTERNAL = "s1/Nintendo", "s1/Emutendo", "s1/emuMMC/RAW1/Nintendo", "s2"


def silent_game(switch, folder, place=SYSTEM):
    """Um jogo que instala em ``place`` sem o DBI confirmar, como num Switch lento de verdade."""
    file = folder / "Jogo [0100AAAA00000000][v0].nsp"
    file.write_bytes(nsp({f"{'1' * 32}.nca": b"delta", f"{PROGRAM}.nca": b"x" * 300_000, f"{META}.cnmt.nca": b"indice"}))
    switch.silent = True
    switch.files += ["s1/switch/DBI.nro", "s1/emuMMC/emummc.ini", f"{SYSTEM}/Contents/registered/000000FF/a.nca"]
    if place:
        switch.registers = [
            f"{place}/Contents/registered/{registered_folder(content).upper()}/{name}"
            for content, name in ((META, f"{META}.cnmt.nca"), (PROGRAM, f"{PROGRAM}.nca"))
        ]
    return file


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(mtp, "POLL_INTERVAL", 0.01)
    monkeypatch.setattr(mtp, "_read_before", set())


@pytest.mark.parametrize("place, destination", [
    (SYSTEM, mtp.SD), (VIRTUAL, mtp.SD), (VIRTUAL_RAW, mtp.SD), (INTERNAL, mtp.NAND),
])
def test_dbi_que_instala_sem_confirmar_nao_e_falha(switch, tmp_path, quick, place, destination):
    file, logs = silent_game(switch, tmp_path, place), []
    switch.busy_after = 3  # demora para voltar a responder
    state = InstallState(tmp_path / "estado.json")
    report = run_queue([file], mtp.MtpTransport(destination), state=state, reconnect_wait=5, log=logs.append)
    assert report.installed == [file] and not report.failed and state.is_done(file)
    assert len(switch.installed) == 1  # não mandou o jogo de novo
    assert switch.opened == switch.closed and not any("tentativa" in line for line in logs)


def test_dbi_que_nao_instalou_tenta_de_novo(switch, tmp_path, quick):
    file, logs = silent_game(switch, tmp_path, place=None), []
    report = run_queue([file], mtp.MtpTransport(), retries=2, retry_delay=0, reconnect_wait=5, log=logs.append)
    assert [f for f, _ in report.failed] == [file] and len(switch.installed) == 2
    assert any("tentativa 1 de 2" in line and "o DBI não instalou" in line for line in logs)


@pytest.mark.parametrize("read, installed", [([META], True), ([META, PROGRAM], False)])
def test_lista_velha_do_dbi_nao_vale_como_prova(switch, tmp_path, quick, read, installed):
    # Num Switch de verdade, o DBI repetiu a lista de antes de instalar.
    file = silent_game(switch, tmp_path)
    folders = [f"{SYSTEM}/Contents/registered/{registered_folder(content).upper()}" for content in read]
    switch.files += [f"{folder}/{'e' * 32}.nca" for folder in folders]
    switch.stale = {folder: switch.inside(folder) for folder in folders}
    mtp._read_before.update(folders)
    report = run_queue([file], mtp.MtpTransport(), retry_delay=0, reconnect_wait=5, log=lambda _: None)
    assert len(switch.installed) == 1 and bool(report.installed) is installed
    assert installed or "não confirmou" in report.failed[0][1]


def test_dbi_reaberto_volta_a_valer_como_prova(switch, quick):
    mtp._read_before.add("s1/x")
    switch.plugged = False
    with com.apartment():
        mtp.look()
    assert not mtp._read_before


@pytest.mark.parametrize("hide", ["cartao", "indice"])
def test_sem_como_conferir_avisa_e_nao_repete(switch, tmp_path, quick, hide):
    file, logs = silent_game(switch, tmp_path), []
    if hide == "cartao":
        del switch.storages["s1"]  # "1: SD Card" desligado no dbi.config
    else:
        file.write_bytes(b"x" * 1000)
    report = run_queue([file], mtp.MtpTransport(), retry_delay=0, reconnect_wait=5, log=logs.append)
    assert len(switch.installed) == 1 and "Veja na tela dele" in report.failed[0][1]
    assert not any("desisti" in line for line in logs)


def test_dbi_que_nunca_mais_responde(switch, tmp_path, quick, monkeypatch):
    monkeypatch.setattr(mtp, "ANSWER_WAIT", 0.1)
    file = silent_game(switch, tmp_path)
    switch.busy_after = 10_000
    with pytest.raises(UnconfirmedError):
        mtp.MtpTransport().send(file, None, lambda: False)


def test_parar_enquanto_confere(switch, tmp_path, quick):
    file, stop = silent_game(switch, tmp_path), stop_after(0.3)
    switch.busy_after = 10_000
    started = time.monotonic()
    with pytest.raises(StoppedError):
        mtp.MtpTransport().send(file, None, stop.is_set)
    assert time.monotonic() - started < 5


def test_os_testes_nunca_abrem_um_switch_de_verdade():
    with com.apartment():
        assert mtp.look().kind == mtp.BROKEN
        with pytest.raises(com.ComError):
            wpd.list_devices()


def test_versao_do_sistema(switch):
    status = mtp.look()
    assert status.system == "22.5.0"
    with wpd.Session(status.device) as session:
        assert session.system() == "22.5.0"
