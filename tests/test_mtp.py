"""O cabo USB sem o Windows no meio: achar o DBI, explicar e enviar."""

import threading
import time

import pytest

from cartucho import mtp
from cartucho.client import CartuchoError
from cartucho.connect import Events, by_cable
from cartucho.install import InstallState, run_queue
from cartucho.transport import MAX_NAME, safe_name
from cartucho.wpd import Storage
from fake_cable import DBI, GB, MEMORY, PHONE, SWITCH, WITHOUT_INSTALL, FakeCable


def storages(*names):
    return [Storage(str(i), name) for i, name in enumerate(names)]


# --- Achar o destino certo ------------------------------------------------
@pytest.mark.parametrize("names, sd, nand", [
    (("5: SD Card install", "6: NAND install"), "5: SD Card install", "6: NAND install"),
    (("4: SD card Install", "5: Nand Install"), "4: SD card Install", "5: Nand Install"),  # outra numeração
    (("SD Card install",), "SD Card install", None),
    (("1: External SD Card", "2: Nand USER", "4: Installed games"), None, None),  # "Installed" não instala
])
def test_acha_o_destino_pelas_palavras(names, sd, nand):
    found = storages(*names)
    for destination, expected in ((mtp.SD, sd), (mtp.NAND, nand)):
        target = mtp.install_storage(found, destination)
        assert (target.name if target else None) == expected


def test_espaco_livre_do_sd_vem_do_cartao_quando_o_destino_nao_informa():
    status = mtp.CableStatus(mtp.READY, SWITCH, DBI)
    assert status.free(mtp.SD) == 100 * GB
    assert status.free(mtp.NAND) == 9 * GB
    assert mtp.CableStatus(mtp.NOTHING).free(mtp.SD) is None


# --- O que tem no cabo ----------------------------------------------------
@pytest.mark.parametrize("devices, kind, says", [
    ({}, mtp.NOTHING, "Run MTP responder"),
    ({SWITCH: DBI}, mtp.READY, ""),
    ({PHONE: MEMORY}, mtp.OTHER, "Achei Celular"),
    ({PHONE: MEMORY, SWITCH: DBI}, mtp.READY, ""),  # o celular junto não atrapalha
    ({SWITCH: WITHOUT_INSTALL}, mtp.HIDDEN, "[MTP Storages]"),
])
def test_diz_o_que_achou_e_o_que_fazer(devices, kind, says):
    status = mtp.look(FakeCable(devices))
    assert status.kind == kind
    message = mtp.explain(status, mtp.SD)
    assert says in message and bool(message) == bool(says)


def test_nao_abre_o_celular_se_o_switch_esta_no_cabo():
    cable = FakeCable({PHONE: MEMORY, SWITCH: DBI})
    assert mtp.look(cable).device == SWITCH
    assert cable.opened == 1


def test_aparelho_que_nao_abre():
    cable = FakeCable()
    cable.broken.add(SWITCH)
    status = mtp.look(cable)
    assert status.kind == mtp.BROKEN and status.unsettled
    assert "ocupado" in mtp.explain(status) and "ligue o cabo de novo" in mtp.explain(status)


def test_so_um_dos_destinos_ligado():
    status = mtp.look(FakeCable({SWITCH: storages("5: SD Card install")}))
    assert mtp.explain(status, mtp.SD) == ""
    assert "NAND install" in mtp.explain(status, mtp.NAND)


def test_fora_do_windows_manda_usar_a_rede():
    assert "use a rede" in mtp.explain(mtp.CableStatus(mtp.UNSUPPORTED))


# --- Enviar ---------------------------------------------------------------
def test_o_nome_vai_so_com_o_que_o_dbi_aceita(tmp_path):
    names = {
        "Pokémon™ Edição ★ [0100AAAA00000000][v0].NSP": "Pokemon Edicao [0100AAAA00000000][v0].nsp",
        "Jogo & Cia (BR) [0100AAAA00000000].nsz": "Jogo & Cia (BR) [0100AAAA00000000].nsz",
        "ゼルダ [0100AAAA00000000][v0].xci": "[0100AAAA00000000][v0].xci",
        "ゼルダ.nsp": "jogo.nsp",
    }
    for name, expected in names.items():
        assert safe_name(tmp_path / name) == expected
    long = safe_name(tmp_path / f"{'Nome ' * 60}[0100AAAA00000000][v0].nsp")
    assert len(long) <= MAX_NAME + 5 and long.endswith("[0100AAAA00000000][v0].nsp")


def test_espera_o_switch_entrar_no_cabo():
    cable = FakeCable({})
    warned, logs = [], []

    def nap(_seconds):
        cable.devices = {SWITCH: DBI}

    transport = mtp.MtpTransport(mtp.SD, cable)
    assert transport.wait_ready(60, sleep=nap, on_wait=lambda: warned.append(True)) is True
    assert warned == [True]
    # O mesmo pelo caminho que a janela usa, já com o Switch lá.
    events = Events(log=logs.append, waiting=logs.append)
    assert by_cable(transport=transport, wait=0, events=events) is transport and logs == []


def test_espera_tem_fim_e_da_para_parar():
    transport = mtp.MtpTransport(mtp.SD, FakeCable({}))
    with pytest.raises(CartuchoError, match="Run MTP responder"):
        by_cable(transport=transport, wait=0)
    assert by_cable(transport=transport, wait=60, should_stop=lambda: True) is None


def test_fila_pelo_cabo_repete_so_o_que_falhou(tmp_path):
    files = []
    for name in ("A [0100AAAA00000000].nsp", "B [0100BBBB00000000].nsp"):
        files.append(tmp_path / name)
        files[-1].write_bytes(name.encode())
    cable = FakeCable()
    cable.fail[files[0].name] = 1
    problems = []
    state = InstallState(tmp_path / "estado.json")
    report = run_queue(
        files, mtp.MtpTransport(mtp.NAND, cable), state=state, retry_delay=0, log=lambda _: None,
        on_problem=lambda file, reason: problems.append((file.name, reason)),
    )
    assert report.installed == files and not report.failed
    assert [(storage, name) for storage, name, _ in cable.installed] == [("s6", f.name) for f in files]
    assert len(problems) == 1 and "saiu do cabo" in problems[0][1]
    assert all(state.is_done(file) for file in files)


# --- Vigiar o cabo --------------------------------------------------------
class Seen:
    def __init__(self):
        self.kinds = []
        self.changed = threading.Condition()

    def __call__(self, status):
        with self.changed:
            self.kinds.append(status.kind)
            self.changed.notify_all()

    def wait(self, *kinds):
        with self.changed:
            assert self.changed.wait_for(lambda: self.kinds == list(kinds), timeout=5), self.kinds


@pytest.fixture
def watch():
    watchers = []

    def start(cable):
        seen = Seen()
        watcher = mtp.CableWatcher(seen, cable, interval=0.01)
        watchers.append(watcher)
        watcher.start()
        return watcher, seen

    yield start
    for watcher in watchers:
        watcher.close()
        watcher.join(5)
        assert not watcher.is_alive()


def test_avisa_so_quando_o_cabo_muda(watch):
    cable = FakeCable({})
    watcher, seen = watch(cable)
    watcher.resume()
    seen.wait(mtp.NOTHING)
    cable.devices = {SWITCH: DBI}
    seen.wait(mtp.NOTHING, mtp.READY)
    time.sleep(0.05)
    opened = cable.opened
    time.sleep(0.1)
    assert cable.opened == opened == 2  # olha e lê os jogos; parado no cabo, não fica abrindo o Switch
    cable.devices = {}
    seen.wait(mtp.NOTHING, mtp.READY, mtp.NOTHING)


def test_em_pausa_nao_toca_no_cabo(watch):
    cable = FakeCable()
    watcher, seen = watch(cable)
    time.sleep(0.05)
    assert cable.opened == 0 and seen.kinds == []  # só começa quando pedem
    watcher.resume()
    seen.wait(mtp.READY)
    watcher.pause()
    time.sleep(0.05)
    opened = cable.opened
    cable.devices = {}
    time.sleep(0.05)
    assert cable.opened == opened and seen.kinds == [mtp.READY]
    watcher.resume()
    seen.wait(mtp.READY, mtp.NOTHING)


def test_insiste_enquanto_o_windows_ainda_le_o_aparelho(watch):
    cable = FakeCable()
    cable.broken.add(SWITCH)
    watcher, seen = watch(cable)
    watcher.resume()
    seen.wait(mtp.BROKEN)
    cable.broken.clear()  # mesmo aparelho, agora responde
    seen.wait(mtp.BROKEN, mtp.READY)
