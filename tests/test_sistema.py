"""O jogo pede um sistema mais novo do que o do Switch: avisar antes e explicar depois."""

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from cartucho import mtp  # noqa: E402
from cartucho.client import CartuchoError, RefusedError, UnconfirmedError  # noqa: E402
from cartucho.com import ComError  # noqa: E402
from cartucho.contents import key_generation, system_needed  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.install import run_queue  # noqa: E402
from cartucho.ui.theme import ATTENTION, MUTED  # noqa: E402
from fake_cable import DBI, SWITCH, FakeCable  # noqa: E402
from packages import nsp, xci  # noqa: E402

CNMT = f"{'a' * 32}.cnmt.nca"


def game(folder, name, generation=None, build=nsp):
    folder.mkdir(exist_ok=True)
    files = {CNMT: b"1"}
    if generation is not None:
        files[f"0100aaaa00000000{'0' * 14}{generation:02x}.tik"] = b"2"
    (folder / name).write_bytes(build(files))
    return folder / name


@pytest.mark.parametrize("build", [nsp, xci])
def test_le_a_chave_do_nome_do_ticket(tmp_path, build):
    assert key_generation(game(tmp_path, "a.nsp", 23, build)) == 23
    assert key_generation(game(tmp_path, "b.nsp", None, build)) == 0
    (tmp_path / "c.nsp").write_bytes(b"lixo")
    assert key_generation(tmp_path / "c.nsp") == key_generation(tmp_path / "sumiu.nsp") == 0


@pytest.mark.parametrize("generation, current, needed", [
    (23, "", "23.0.0 ou mais novo"), (23, "22.5.0", "23.0.0 ou mais novo"), (23, "23.0.0", ""), (23, "24.1.0", ""),
    (24, "", "mais novo que o 23.0.0"), (24, "23.6.0", "mais novo que o 23.0.0"), (24, "24.0.0", ""),
    (11, "", ""), (0, "", ""), (11, "8.1.0", ""), (23, "921", "23.0.0 ou mais novo"),
])
def test_compara_com_o_sistema_do_switch(generation, current, needed):
    assert system_needed(generation, current) == needed


@pytest.fixture
def page(qtbot, tmp_path):
    create_app([])
    win = MainWindow(config_path=tmp_path / "config.json")
    win.install_page.state_path = tmp_path / "instalados.json"
    win.discover = lambda *args, **kwargs: []
    win.connection._watch = lambda: None
    qtbot.addWidget(win)
    win.show()
    new = game(tmp_path / "jogos", "Novo [0100AAAA00000000][v0].nsp", 23)
    old = game(tmp_path / "jogos", "Velho [0100BBBB00000000][v0].nsp", 11)
    win.install_page.add_paths([str(new.parent)])
    qtbot.waitUntil(lambda: not win.install_page.scanning, timeout=5000)
    win.install_page.expected = [new, old]
    return win.install_page


def plug(page, system):
    page.main.connection.method.choose("cabo")
    page.main.connection._on_cable(mtp.CableStatus(mtp.READY, SWITCH, DBI, system=system))


def shown(page):
    return [page.describe(page.tree.topLevelItem(index)) for index in range(2)]


def test_a_lista_avisa_antes_de_enviar(page):
    new, old = shown(page)  # pela rede não dá para saber o sistema: só diz o que o jogo pede
    assert (new.status, new.status_color) == ("Sistema 23.0.0 ou mais novo", MUTED) and old.status == ""
    plug(page, "22.5.0")
    new, old = shown(page)
    assert (new.status, new.status_color) == ("Precisa do sistema 23.0.0 ou mais novo", ATTENTION)
    assert "O seu Switch está no 22.5.0" in new.detail and old.status == ""
    assert "Precisa" not in old.detail and "22.5.0" in page.tree.topLevelItem(0).toolTip(0)
    plug(page, "23.6.0")
    assert [row.status for row in shown(page)] == ["", ""]


@pytest.mark.parametrize("answer, expected", [(-1, []), (0, ["old"]), (1, ["new", "old"])])
def test_pergunta_antes_de_mandar_o_que_vai_ser_recusado(page, monkeypatch, answer, expected):
    asked = []
    monkeypatch.setattr("cartucho.ui.install_page.choose", lambda *args: asked.append(args[1:]) or answer)
    new, old = page.expected
    plug(page, "22.5.0")
    assert page._without_refused([new, old]) == [{"new": new, "old": old}[name] for name in expected]
    title, detail, options, _no = asked[0]
    assert title == "Novo precisa de um sistema mais novo" and "22.5.0" in detail and len(options) == 2
    assert page._without_refused([old]) == [old] and len(asked) == 1
    page._without_refused([new])
    assert asked[1][2] == ["Enviar mesmo assim"]
    plug(page, "23.0.0")
    assert page._without_refused([new, old]) == [new, old] and len(asked) == 2


class Refuses(FakeCable):
    """Recebe tudo e, no fim, responde um erro."""

    code = 0x80042003

    def Session(self, device):  # noqa: N802
        session = super().Session(device)

        def send(storage, file, *args, **kwargs):
            self.installed.append(file.name)
            raise UnconfirmedError(f"O DBI recusou ({ComError(self.code)}).") from ComError(self.code)

        session.send = send
        return session


@pytest.mark.parametrize("system, code, tries, text", [
    ("22.5.0", 0x80042003, 1, "e o seu Switch está no 22.5.0"),  # explicou, e repetir não resolve
    ("", 0x80042003, 1, "Configurações do console"),
    ("23.6.0", 0x80042003, 2, "o DBI não instalou"),  # o sistema basta: pode ter sido outra coisa
    ("22.5.0", mtp.NO_ANSWER, 2, "e o seu Switch está no 22.5.0"),  # ele nem respondeu
])
def test_recusa_explica_e_nao_manda_tudo_de_novo(tmp_path, monkeypatch, system, code, tries, text):
    monkeypatch.setattr(mtp, "POLL_INTERVAL", 0)
    monkeypatch.setattr(mtp, "is_installed", lambda *args: False)
    file, cable, logs = game(tmp_path, "Novo [0100AAAA00000000][v0].nsp", 23), Refuses(), []
    cable.system, cable.code = system, code
    report = run_queue([file], mtp.MtpTransport(backend=cable), retries=2, retry_delay=0, log=logs.append)
    assert len(cable.installed) == tries and text in report.failed[0][1]
    assert ("mais novo" in report.failed[0][1]) is (system != "23.6.0")
    assert issubclass(RefusedError, CartuchoError)
    assert f"0x{code:08X}" in logs[-1]  # a resposta do Windows fica no registro, e não na tela
    assert "0x8" not in report.failed[0][1]


def test_o_cabo_conta_o_sistema():
    cable = FakeCable()
    cable.system = "22.5.0"
    assert mtp.look(cable).system == "22.5.0"
