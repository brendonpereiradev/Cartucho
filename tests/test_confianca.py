"""Casos em que o Cartucho confiava em algo velho ou perdia trabalho em silêncio."""

import sys
import time
from functools import partial
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from cartucho import mtp, single  # noqa: E402
from cartucho.cable_card import PROVISIONAL, CableCard  # noqa: E402
from cartucho.client import CartuchoError, RemoteEntry  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.install import FAILED, NOTED, PENDING, SENT, SKIPPED, InstallState, OnSwitch, run_queue  # noqa: E402
from cartucho.transport import Transport  # noqa: E402
from cartucho.ui.files_page import already_there  # noqa: E402
from fake_cable import DBI, GB, SWITCH, FakeCable  # noqa: E402

BASE, UPDATE, DLC = 0x0100AAAA00000000, 0x0100AAAA00000800, 0x0100AAAA00001001
NAMES = ("A [0100AAAA00000000][v0].nsp", "A [0100AAAA00000800][v65536].nsp", "A [0100AAAA00001001][v0][DLC 1].nsp")


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("cartucho.ui.window.ask", lambda *args: True)
    create_app([])
    win = MainWindow(config_path=tmp_path / "config.json")
    win.install_page.state_path = tmp_path / "instalados.json"
    win.discover = lambda *args, **kwargs: []
    qtbot.addWidget(win)
    win.show()
    return win


def add_games(qtbot, page, folder, names=NAMES):
    folder.mkdir(exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"x" * 100)
    page.add_paths([str(folder)])
    qtbot.waitUntil(lambda: not page.scanning, timeout=5000)
    return page.files


def statuses(page):
    return [page.rows[str(file)].text(3) for file in page.files]


def plug(window, games=None, since=None, storages=DBI):
    """O cabo, sem a thread que olha ele."""
    window.connection._watch = lambda: None
    window.connection.method.choose("cabo")
    found = OnSwitch(games, time.time() if since is None else since) if games else None
    window.connection._on_cable(mtp.CableStatus(mtp.READY, SWITCH, storages, games=found))


# --- O que está instalado de verdade -----------------------------------------
def test_o_switch_vale_mais_que_a_anotacao(window, qtbot, tmp_path):
    """Enviado há semanas e apagado do Switch: o Cartucho dizia que ainda estava instalado."""
    page = window.install_page
    files = add_games(qtbot, page, tmp_path / "jogos")
    state = InstallState(page.state_path)
    for file in files:
        state.mark_done(file)
    page.refresh_tree()
    assert statuses(page) == [NOTED] * 3  # pela rede só dá para dizer que já foi enviado
    later = time.time() + 5  # o Switch entrou no cabo depois desses envios
    plug(window, {0x0100BBBB00000000: 0}, later)
    assert statuses(page) == [PENDING] * 3 and page.act_install.isEnabled()
    plug(window, {BASE: 0, UPDATE: 65536}, later)
    assert statuses(page) == [SKIPPED, SKIPPED, PENDING]  # falta só a DLC
    window.connection.method.choose("rede")
    assert statuses(page) == [NOTED] * 3


def test_pula_o_que_foi_instalado_sem_o_cartucho_mas_nao_uma_versao_nova(window, qtbot, tmp_path):
    page = window.install_page
    add_games(qtbot, page, tmp_path / "jogos")
    plug(window, {BASE: 0, UPDATE: 0, DLC: 131072})
    assert statuses(page) == [SKIPPED, PENDING, SKIPPED]  # a atualização do PC é mais nova; a DLC do Switch também serve


def test_o_que_acabou_de_ir_nao_volta_para_a_fila(window, qtbot, tmp_path):
    """O DBI lê os jogos uma vez, então a lista dele não tem o que chegou depois."""
    page = window.install_page
    files = add_games(qtbot, page, tmp_path / "jogos")
    plug(window, {0x0100BBBB00000000: 0}, time.time() - 60)
    page.state().mark_done(files[0])
    page.refresh_tree()
    assert statuses(page) == [NOTED, PENDING, PENDING]


def test_instalar_de_novo_vale_mesmo_estando_no_switch(window, qtbot, tmp_path):
    page = window.install_page
    files = add_games(qtbot, page, tmp_path / "jogos")
    plug(window, {BASE: 0, UPDATE: 65536, DLC: 0})
    assert "já está no Switch" in page.now_title.text()
    page.install_again(files[:1])
    assert statuses(page) == [PENDING, SKIPPED, SKIPPED]
    page.state().mark_done(files[0])
    assert page.state().is_done(files[0])


def test_ao_religar_o_cabo_a_fila_se_corrige(window, qtbot, tmp_path):
    page = window.install_page
    files = add_games(qtbot, page, tmp_path / "jogos")
    page.run_status = {str(files[0]): SENT, str(files[1]): FAILED, str(files[2]): FAILED}
    page.problems = {str(files[1]): "O DBI não respondeu.", str(files[2]): "O cabo saiu."}
    page.state().mark_done(files[0])
    plug(window, {UPDATE: 65536}, time.time() + 5)
    # Apagado do Switch; entrou mesmo sem o DBI confirmar; falhou mesmo.
    assert statuses(page) == [PENDING, SKIPPED, FAILED] and list(page.problems) == [str(files[2])]


def test_sem_codigo_no_nome_vale_a_anotacao(tmp_path):
    file = tmp_path / "jogo sem codigo.nsp"
    file.write_bytes(b"x")
    state = InstallState(tmp_path / "s.json", OnSwitch({BASE: 0}, time.time() + 5))
    assert not state.is_done(file)
    state.mark_done(file)
    assert state.is_done(file) and state.confirmed(file) is None


def test_le_os_jogos_do_switch_uma_vez_por_ligada():
    cable = FakeCable()
    for name in NAMES:
        cable.card[f"s4/Jogo A/{name}"] = b""
    cable.card["s4/Jogo A [B+U65536].nsp"] = b""  # o atalho com tudo junto não conta
    seen = []
    watcher = mtp.CableWatcher(seen.append, cable, 0.01)
    watcher.start()
    watcher.resume()
    deadline = time.monotonic() + 5
    while (not seen or seen[-1].games is None) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert seen[0].kind == mtp.READY and seen[0].games is None  # avisa que chegou antes de ler
    first = seen[-1].games
    assert first.versions == {BASE: 0, UPDATE: 65536, DLC: 0}
    del cable.card[f"s4/Jogo A/{NAMES[2]}"]
    watcher.resume()
    time.sleep(0.1)
    assert seen[-1].games is first
    cable.devices = {}
    time.sleep(0.1)
    cable.devices = {SWITCH: DBI}
    time.sleep(0.2)
    watcher.close()
    assert DLC not in seen[-1].games.versions and seen[-1].games.since > first.since


def test_erro_estranho_no_cabo_nao_mata_o_vigia():
    class Odd(FakeCable):
        odd = True

        def Session(self, device):  # noqa: N802
            if self.odd:
                raise ValueError("resposta estranha do Windows")
            return super().Session(device)

    cable, seen = Odd(), []
    watcher = mtp.CableWatcher(seen.append, cable, 0.01)
    watcher.start()
    watcher.resume()
    time.sleep(0.1)
    assert seen[-1].kind == mtp.BROKEN and "resposta estranha" in seen[-1].detail
    cable.odd = False
    time.sleep(0.2)
    alive = watcher.is_alive()
    watcher.close()
    assert alive and seen[-1].kind == mtp.READY


# --- Nada some em silêncio ----------------------------------------------------
def test_disco_desligado_nao_apaga_a_fila_guardada(window, qtbot, monkeypatch):
    page = window.install_page
    game = Path("Z:/hd externo/Jogo [0100AAAA00000000].nsp")
    page.saved_queue.save([game])
    monkeypatch.setattr(page.saved_queue, "away", lambda: [game])
    page.check_saved_queue()
    qtbot.waitUntil(lambda: page.banner.isVisible(), timeout=5000)
    assert "não está ligado" in page.banner.text() and page.saved_queue.path.exists()
    monkeypatch.setattr(page.saved_queue, "away", lambda: [])  # apagados de verdade
    page.check_saved_queue()
    qtbot.waitUntil(lambda: not page.saved_queue.path.exists(), timeout=5000)


@pytest.mark.skipif(sys.platform != "win32", reason="letras de unidade são do Windows")
def test_sabe_qual_disco_falta(tmp_path):
    from cartucho.install import SavedQueue

    letter = next(c for c in "QRSTUVWXYZ" if not Path(f"{c}:/").exists())
    queue = SavedQueue(tmp_path / "fila.json")
    queue.save([Path(f"{letter}:/a.nsp"), tmp_path / "apagado.nsp"])
    assert queue.away() == [Path(f"{letter}:/a.nsp")] and queue.load() == []


def test_arquivo_que_some_no_meio_nao_derruba_a_fila(tmp_path):
    first, second = tmp_path / "a.nsp", tmp_path / "b.nsp"
    first.write_bytes(b"1")
    second.write_bytes(b"2")
    sent = []

    class Unplugged(Transport):
        def wait_ready(self, *args, **kwargs):
            return True

        def send(self, file, progress, should_stop):
            if file == first and file.exists():
                file.unlink()
                raise CartuchoError("O disco saiu.")
            file.stat()
            sent.append(file)

    report = run_queue([first, second], Unplugged(), log=lambda _: None, sleep=lambda _: None)
    assert sent == [second] and [file for file, _ in report.failed] == [first]
    assert "Não consegui ler a.nsp no PC" in report.failed[0][1]


def test_anota_mesmo_com_o_pular_desligado(window, qtbot, tmp_path):
    page = window.install_page
    files = add_games(qtbot, page, tmp_path / "jogos")
    page.skip_installed.setChecked(False)
    page.state().mark_done(files[0])
    assert not page.state().is_done(files[0])
    page.skip_installed.setChecked(True)
    assert statuses(page)[0] == NOTED


def test_atualizacao_espera_se_ja_ha_jogos_na_lista(window, monkeypatch, tmp_path):
    updated = []
    monkeypatch.setattr(window, "install_update", lambda relaunch: updated.append(relaunch))
    window.install_page.files = [tmp_path / "a.nsp"]
    window.on_update_ready(str(tmp_path / "novo.exe"), "9.9.9")
    window.install_page.files = []
    assert not updated and "quando você fechar" in window.update_line.text()


def test_avisa_antes_quando_nao_vai_caber(window, qtbot, tmp_path):
    page = window.install_page
    files = add_games(qtbot, page, tmp_path / "jogos")
    plug(window)
    assert page.now_title.text() == ""
    page.sizes[files[0]] = 150 * GB  # o cartão do Switch falso tem 100 GB livres
    page.refresh_tree()
    assert page.now_title.text() == "Pode não caber tudo" and "100,0 GB livres" in page.note.text()
    assert page.act_install.isEnabled()  # só avisa


# --- Trocar arquivos no cartão --------------------------------------------------
class Listing:
    def __init__(self, folders):
        self.folders, self.asked = folders, []

    def exists_dir(self, path):
        self.asked.append(path)
        return path in self.folders

    def listdir(self, path):
        return [RemoteEntry(name, False, 1) for name in self.folders.get(path, [])]


def test_pergunta_antes_de_trocar_mesmo_com_outra_letra(tmp_path):
    assert already_there(Listing({"/": ["boot.dat"]}), [(tmp_path / "BOOT.dat", "/")]) == ["/BOOT.dat"]


def test_confere_todas_as_pastas_sem_perguntar_a_toa(tmp_path):
    folders = {f"/p{n:03d}": ["save.bin"] for n in range(100)}
    card = Listing(folders)
    plan = [(tmp_path / "save.bin", folder) for folder in folders]
    plan += [(tmp_path / "x", f"/nova/{n}/dentro") for n in range(50)] + [(tmp_path / "x", "/nova")]
    assert len(already_there(card, plan)) == 100
    assert len(card.asked) == 101  # a pasta que não existe responde pelas de dentro


def test_o_antigo_so_sai_depois_que_o_novo_chegou(tmp_path):
    cable = FakeCable()
    file = tmp_path / "save.bin"
    file.write_bytes(b"novo")
    cable.fail["save.bin"] = 1
    with CableCard(cable) as card:
        with pytest.raises(CartuchoError, match="saiu do cabo"):
            card.upload(file, "/")
        assert cable.card["s1/save.bin"] == b"antigo"  # o cabo caiu e nada se perdeu
        cable.card[f"s1/save.bin{PROVISIONAL}"] = b"sobra"  # de uma troca que não terminou
        card.upload(file, "/")
        assert [e.name for e in card.listdir("/")] == ["switch", "save.bin"]
    assert cable.card["s1/save.bin"] == b"novo"


def test_sem_espaco_para_os_dois_o_antigo_sai_antes(tmp_path):
    from cartucho.wpd import Storage

    cable = FakeCable({SWITCH: (Storage("s1", "1: SD Card", 5, 100), *DBI[1:])})
    file = tmp_path / "save.bin"
    file.write_bytes(b"1234")
    with CableCard(cable) as card:
        card.upload(file, "/")
    assert cable.card["s1/save.bin"] == b"1234"


# --- Uma janela por vez ---------------------------------------------------------
@pytest.mark.skipif(sys.platform != "win32", reason="só no Windows")
def test_abrir_de_novo_mostra_a_que_ja_existe(monkeypatch):
    name, shown = f"Local\\Cartucho.Teste.{time.time()}", []
    monkeypatch.setattr(single, "_held", [])
    opened = partial(single.already_open, name, lambda: shown.append(True) or True)
    assert not opened() and not shown
    assert opened() and shown == [True]
    monkeypatch.setenv(single.UPDATED, "1")  # aberto pela atualização: espera, não volta para a antiga
    assert not opened(patience=0.2) and shown == [True]
    assert not single.already_open(name, lambda: False, patience=0.2)  # o outro travou sem janela: abre assim mesmo


@pytest.mark.parametrize("method", ["rede", "cabo"])
def test_nada_pisca_na_tela_ao_abrir(qtbot, tmp_path, monkeypatch, method):
    """Uma peça mostrada antes de entrar na janela vira uma janelinha solta por um instante."""
    from PySide6.QtCore import QEvent, QObject

    from cartucho import settings

    app = create_app([])
    settings.save({**settings.DEFAULTS, "method": method}, tmp_path / "config.json")
    monkeypatch.setattr("cartucho.ui.connection.ConnectionPanel._watch", lambda self: None)
    loose = []

    class Spy(QObject):
        def eventFilter(self, thing, event):  # noqa: N802
            if event.type() == QEvent.Show and thing.isWidgetType() and thing.isWindow():
                loose.append(f"{type(thing).__name__} {thing.accessibleName()}")
            return False

    spy = Spy()
    app.installEventFilter(spy)
    try:
        win = MainWindow(config_path=tmp_path / "config.json")
        qtbot.addWidget(win)
        win.show()
    finally:
        app.removeEventFilter(spy)
    assert loose == ["MainWindow "]
