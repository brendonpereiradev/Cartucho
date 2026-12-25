"""O que mudou nas telas: cabo USB, avisos, opções guardadas e a tela Arquivos."""

import json
import threading
from functools import partial

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from PySide6.QtCore import Qt  # noqa: E402

from cartucho import mtp, settings  # noqa: E402
from cartucho.cable_card import CableCard  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.install import FAILED, PENDING, SENDING, SENT, STOPPED, scan  # noqa: E402
from cartucho.ui.files_page import CABLE_ONLY, already_there  # noqa: E402
from fake_cable import DBI, MEMORY, PHONE, SWITCH, WITHOUT_INSTALL, FakeCable  # noqa: E402


@pytest.fixture
def cable(monkeypatch):
    """O cabo USB ligado na janela, também fora do Windows."""
    fake = FakeCable()
    monkeypatch.setattr(mtp, "AVAILABLE", True)
    monkeypatch.setattr(mtp, "CableWatcher", partial(mtp.CableWatcher, backend=fake, interval=0.02))
    monkeypatch.setattr(mtp, "POLL_INTERVAL", 0.05)
    return fake


@pytest.fixture
def open_window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("cartucho.ui.window.ask", lambda *args: True)
    create_app([])

    def open_(backend=None):
        win = MainWindow(config_path=tmp_path / "config.json")
        page = win.install_page
        page.state_path = tmp_path / "instalados.json"
        page.make_cable = lambda: mtp.MtpTransport(win.connection.destination.value(), backend)
        win.discover = lambda *args, **kwargs: []
        qtbot.addWidget(win)
        win.show()
        return win

    return open_


def games(folder, *names):
    folder.mkdir(exist_ok=True)
    files = [folder / name for name in names or ("A [0100AAAA00000000].nsp", "B [0100BBBB00000000].nsp")]
    for file in files:
        file.write_bytes(file.name.encode() * 10)
    return files


def add(qtbot, page, *paths):
    page.add_paths([str(path) for path in paths])
    qtbot.waitUntil(lambda: not page.scanning, timeout=5000)


def statuses(page):
    return [page.rows[str(file)].text(3) for file in page.files]


def install(qtbot, page):
    page.act_install.trigger()
    qtbot.waitUntil(lambda: not page.running, timeout=10000)


# --- Cabo USB na janela ---------------------------------------------------
def test_instala_pelo_cabo_sem_ip(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    page = window.install_page
    window.connection.method.choose("cabo")
    qtbot.waitUntil(lambda: window.connection.cable_pill.text() == "DBI pronto", timeout=5000)
    assert window.connection.free_label.text() == "100,0 GB livres"
    assert not page.port_field.isVisibleTo(page.options)  # porta só vale na rede

    files = games(tmp_path / "jogos")
    add(qtbot, page, *files)
    install(qtbot, page)
    assert statuses(page) == [SENT, SENT]
    assert [(storage, name) for storage, name, _ in cable.installed] == [("s5", f.name) for f in files]
    window.go_to(3)
    table = window.history_page.table
    assert table.topLevelItemCount() == 2
    table.topLevelItem(0).setSelected(True)
    assert "Envio pelo cabo USB" in window.history_page.now.text()


def test_escolhe_a_memoria_e_lembra_depois_de_fechar(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    window.connection.method.choose("cabo")
    window.connection.destination.choose(mtp.NAND)
    add(qtbot, window.install_page, *games(tmp_path / "jogos", "A [0100AAAA00000000].nsp"))
    install(qtbot, window.install_page)
    assert [storage for storage, _, _ in cable.installed] == ["s6"]
    window.close()

    again = open_window(cable)
    assert again.connection.uses_cable and again.connection.destination.value() == mtp.NAND


@pytest.mark.parametrize("devices, title, says", [
    ({}, "Nada no cabo", "Run MTP responder"),
    ({PHONE: MEMORY}, "DBI não achado", "Celular"),
    ({SWITCH: WITHOUT_INSTALL}, "Destino desligado", "[MTP Storages]"),
])
def test_barra_lateral_diz_o_que_falta(open_window, cable, qtbot, devices, title, says):
    cable.devices = devices
    window = open_window(cable)
    window.connection.method.choose("cabo")
    panel = window.connection
    qtbot.waitUntil(lambda: panel.cable_pill.text() == title and says in panel.cable_hint.text(), timeout=5000)
    cable.devices = {SWITCH: DBI}  # arrumou: a janela percebe sozinha
    qtbot.waitUntil(lambda: panel.cable_pill.text() == "DBI pronto", timeout=5000)
    assert panel.cable_hint.isHidden()


def test_comeca_antes_de_ligar_o_cabo(open_window, cable, qtbot, tmp_path):
    cable.devices = {}
    window = open_window(cable)
    page, panel = window.install_page, window.connection
    panel.method.choose("cabo")
    add(qtbot, page, *games(tmp_path / "jogos"))
    page.act_install.trigger()
    qtbot.waitUntil(lambda: panel.cable_pill.text() == "Esperando o Switch", timeout=5000)
    assert page.now_title.text() == "Esperando o Switch"
    assert not panel.method.isEnabled()  # não dá para trocar no meio
    hold = cable.hold_sending()
    cable.devices = {SWITCH: DBI}
    qtbot.waitUntil(lambda: panel.cable_pill.text() == "Enviando pelo cabo", timeout=5000)
    hold.set()
    qtbot.waitUntil(lambda: not page.running, timeout=10000)
    assert statuses(page) == [SENT, SENT] and panel.method.isEnabled()


def test_falha_no_cabo_mostra_o_motivo_e_repete(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    page = window.install_page
    window.connection.method.choose("cabo")
    page.retries.setValue(1)
    files = games(tmp_path / "jogos")
    cable.fail[files[0].name] = 1
    add(qtbot, page, *files)
    install(qtbot, page)
    assert statuses(page) == [FAILED, SENT]
    assert "saiu do cabo" in page.progress_label.text() and files[0].name in page.progress_label.text()
    assert page.act_retry.text() == "Tentar de novo" and not page.act_install.isVisible()
    page.act_retry.trigger()
    qtbot.waitUntil(lambda: not page.running, timeout=10000)
    assert statuses(page) == [SENT, SENT]
    assert [name for _, name, _ in cable.installed] == [files[1].name, files[0].name]  # o que foi não repetiu


def test_parar_no_cabo_e_continuar(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    page = window.install_page
    window.connection.method.choose("cabo")
    hold = cable.hold_sending()
    add(qtbot, page, *games(tmp_path / "jogos"))
    page.act_install.trigger()
    qtbot.waitUntil(lambda: statuses(page)[0].startswith(SENDING), timeout=5000)
    page.act_stop.trigger()
    qtbot.waitUntil(lambda: not page.running, timeout=5000)
    assert statuses(page) == [STOPPED, STOPPED] and cable.installed == []
    assert page.act_retry.text() == "Continuar"
    hold.set()
    page.act_retry.trigger()
    qtbot.waitUntil(lambda: not page.running, timeout=10000)
    assert statuses(page) == [SENT, SENT]


def test_sem_suporte_ao_cabo_fica_na_rede(open_window, tmp_path, monkeypatch):
    monkeypatch.setattr(mtp, "AVAILABLE", False)
    settings.save(dict(settings.DEFAULTS, method="cabo"), tmp_path / "config.json")
    window = open_window()
    assert not window.connection.uses_cable
    assert not window.connection.method.buttons["cabo"].isEnabled()


# --- Fila -----------------------------------------------------------------
def test_ler_pastas_nao_perde_a_ordem_nem_repete(open_window, qtbot, tmp_path):
    page = open_window().install_page
    first, second = games(tmp_path / "um", "Z [0100AAAA00000000].nsp"), games(tmp_path / "dois", "A [0100BBBB00000000].nsp")
    page.add_paths([str(tmp_path / "um")])
    page.add_paths([str(tmp_path / "dois")])  # chega com a primeira ainda sendo lida
    page.add_paths([str(tmp_path / "um")])
    qtbot.waitUntil(lambda: len(page.files) == 2 and not page.scanning, timeout=5000)
    assert page.files == first + second


def test_scan_conta_o_que_ficou_de_fora(tmp_path):
    files = games(tmp_path / "jogos")
    (tmp_path / "foto.jpg").write_bytes(b"x")
    found = scan([tmp_path / "jogos", tmp_path / "foto.jpg"], files[:1])
    assert found.files == files and found.ignored == 1
    assert found.sizes[files[0]] == files[0].stat().st_size


def test_instalar_primeiro_muda_a_ordem(open_window, qtbot, tmp_path):
    page = open_window().install_page
    files = games(tmp_path / "jogos", *(f"{n} [0100{n * 4}00000000].nsp" for n in "ABC"))
    add(qtbot, page, *files)
    page.move_first([files[2]])
    assert page.files == [files[2], files[0], files[1]]


def test_instalar_de_novo_com_a_fila_rodando(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    page = window.install_page
    window.connection.method.choose("cabo")
    first, second = games(tmp_path / "jogos")
    add(qtbot, page, first)
    install(qtbot, page)
    hold = cable.hold_sending()
    add(qtbot, page, second)
    page.act_install.trigger()
    qtbot.waitUntil(lambda: statuses(page)[1].startswith(SENDING), timeout=5000)
    page.install_again([first])
    assert statuses(page)[0] == PENDING
    hold.set()
    qtbot.waitUntil(lambda: not page.running, timeout=10000)
    assert [name for _, name, _ in cable.installed] == [first.name, second.name, first.name]
    assert statuses(page) == [SENT, SENT]


def test_fila_salva_diminui_com_pular_desligado(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    page = window.install_page
    window.connection.method.choose("cabo")
    page.skip_installed.setChecked(False)
    page.retries.setValue(1)
    files = games(tmp_path / "jogos")
    cable.fail[files[1].name] = 1
    add(qtbot, page, *files)
    install(qtbot, page)
    assert page.saved_queue.load() == [files[1]]


def test_opcoes_ficam_guardadas_ate_abrir(open_window):
    window = open_window()
    page, place = window.install_page, window.install_page.empty.geometry()
    assert not page.options.isVisible()
    page.btn_options.click()
    assert page.options.isVisible() and page.empty.geometry() == place  # nada sai do lugar
    sheet = window.options_sheet
    for part in (page.wait, page.retries, page.skip_installed, page.sounds):  # e cabe tudo no painel
        assert part.height() >= 14
        assert sheet.rect().contains(part.mapTo(sheet, part.rect().bottomRight()))
    window.open_connection()
    window.go_to(1)
    assert not page.options.isVisible() and not page.btn_options.isChecked()
    window.go_to(0)
    page.btn_options.click()
    page.btn_options.click()
    assert not page.options.isVisible()


def test_um_botao_principal_por_vez(open_window, qtbot, tmp_path):
    page = open_window().install_page
    visible = [b for b in (page.act_stop, page.act_retry, page.act_install) if b.isVisible()]
    assert visible == [page.act_install] and not page.act_install.isEnabled()
    add(qtbot, page, *games(tmp_path / "jogos"))
    assert page.act_install.isEnabled() and statuses(page) == [PENDING, PENDING]


# --- Configuração ---------------------------------------------------------
@pytest.mark.parametrize("saved, port", [
    ({"install_port": 5000}, 6000),  # a 5000 só copia, nunca instala
    ({"install_port": 5000, "config_version": 2}, 6000),
    ({"install_port": 5000, "config_version": 3}, 5000),  # escolha feita já sabendo
    ({"install_port": 7000, "config_version": 2}, 7000),
])
def test_porta_antiga_vira_a_de_instalar(tmp_path, saved, port):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(saved))
    assert settings.load(path)["install_port"] == port


def test_config_estranha_volta_ao_padrao(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"method": "pombo", "cable_destination": "lua", "retries": True}))
    data = settings.load(path)
    assert (data["method"], data["cable_destination"], data["retries"]) == ("rede", mtp.SD, 3)


# --- Tela Arquivos --------------------------------------------------------
@pytest.fixture
def files_page(open_window, fake_switch):
    window = open_window()
    window.host_edit.setText(fake_switch.host)
    page = window.files_page
    page.port.setValue(fake_switch.port)
    return page


def send(qtbot, page):
    page.act_send.trigger()
    qtbot.waitUntil(lambda: not page.busy, timeout=10000)


def test_pergunta_antes_de_trocar_o_que_ja_existe(files_page, fake_switch, qtbot, tmp_path, monkeypatch):
    (fake_switch.root / "save.bin").write_bytes(b"antigo")
    new = tmp_path / "save.bin"
    new.write_bytes(b"novo")
    asked, answer = [], [False]
    monkeypatch.setattr(
        "cartucho.ui.files_page.ask", lambda _parent, text, detail, *_: asked.append((text, detail)) or answer[0]
    )
    files_page.add_paths([str(new)])
    send(qtbot, files_page)
    assert "1 arquivo já existe" in asked[0][0] and "/save.bin" in asked[0][1]
    assert (fake_switch.root / "save.bin").read_bytes() == b"antigo"
    assert files_page.status.text() == "Nada foi enviado."
    answer[0] = True
    send(qtbot, files_page)
    qtbot.waitUntil(lambda: files_page.status.text().startswith("Pronto"), timeout=10000)
    assert (fake_switch.root / "save.bin").read_bytes() == b"novo"


def test_ve_o_que_ja_existe_sem_criar_pastas(fake_switch, tmp_path):
    from cartucho.client import SwitchFTP

    (fake_switch.root / "switch").mkdir()
    (fake_switch.root / "switch" / "a.nro").write_bytes(b"x")
    plan = [(tmp_path / "a.nro", "/switch"), (tmp_path / "b.nro", "/switch"), (tmp_path / "a.nro", "/nova")]
    with SwitchFTP(fake_switch.host, port=fake_switch.port) as sw:
        assert already_there(sw, plan) == ["/switch/a.nro"]
    assert not (fake_switch.root / "nova").exists()


def test_parar_o_envio_de_arquivos(open_window, slow_switch, qtbot, tmp_path):
    window = open_window()
    window.host_edit.setText(slow_switch.host)
    page = window.files_page
    page.port.setValue(slow_switch.port)
    big = tmp_path / "grande.bin"
    big.write_bytes(b"x" * 4_000_000)
    page.add_paths([str(big)])
    page.act_send.trigger()
    qtbot.waitUntil(lambda: page.sending, timeout=10000)
    assert page.act_stop.isVisible() and not page.act_send.isVisible()
    page.act_stop.trigger()
    qtbot.waitUntil(lambda: not page.busy, timeout=10000)
    assert "Envio parado" in page.status.text() and page.local == [big]


def test_arquivos_espera_a_fila_da_rede_terminar(files_page, tmp_path):
    window = files_page.main
    other = tmp_path / "x.nro"
    other.write_bytes(b"x")
    files_page.add_paths([str(other)])
    window.install_page.running = True
    files_page.update_lock()
    try:
        assert not files_page.act_send.isEnabled() and not files_page.btn_open.isEnabled()
        assert "fila de instalação" in files_page.status.text()
    finally:
        window.install_page.running = False
    files_page.update_lock()
    assert files_page.act_send.isEnabled()


def test_a_janela_nao_trava_enquanto_le(open_window, qtbot, tmp_path, monkeypatch):
    """Uma pasta num HD dormindo não pode congelar a janela."""
    from cartucho.ui import install_page

    release, real = threading.Event(), install_page.scan
    monkeypatch.setattr(install_page, "scan", lambda *args: release.wait(5) and real(*args))
    page = open_window().install_page
    page.add_paths([str(games(tmp_path / "jogos")[0])])
    assert page.scanning and page.files == []  # voltou na hora, sem esperar o disco
    assert "Lendo" in page.summary.text()
    release.set()
    qtbot.waitUntil(lambda: len(page.files) == 1, timeout=5000)


# --- O cartão SD pelo cabo ------------------------------------------------
def rows(page):
    return [page.remote_list.item(i).data(Qt.UserRole).name for i in range(page.remote_list.count())]


def test_cartao_aparece_sozinho_pelo_cabo(open_window, cable, qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("cartucho.ui.files_page.CableCard", partial(CableCard, cable))
    monkeypatch.setattr("cartucho.ui.files_page.ask", lambda *args: True)
    window = open_window(cable)
    page = window.files_page
    window.go_to(1)
    assert page.remote_hint.text() == CABLE_ONLY and page.btn_open.text() == "Usar o cabo USB"
    page.btn_open.click()  # troca para o cabo, e o cartão abre quando o DBI aparece
    qtbot.waitUntil(lambda: rows(page) == ["switch", "save.bin"], timeout=5000)
    assert window.connection.uses_cable and page.port.isHidden()
    page.open_item(page.remote_list.item(0))
    qtbot.waitUntil(lambda: rows(page) == ["DBI.nro"], timeout=5000)
    page.go_up()
    qtbot.waitUntil(lambda: rows(page) == ["switch", "save.bin"], timeout=5000)
    new = tmp_path / "save.bin"
    new.write_bytes(b"novo")
    page.add_paths([str(new)])
    page.act_send.trigger()
    qtbot.waitUntil(lambda: page.status.text().startswith("Pronto"), timeout=5000)
    assert cable.card["s1/save.bin"] == b"novo" and cable.card["s1/switch/DBI.nro"] == b"dbi"


def test_pela_rede_o_dbi_que_so_instala_manda_usar_o_cabo(files_page, fake_switch, qtbot):
    (fake_switch.root / "Place NSP, NSZ, XCI, XCZ or MSP files here").write_bytes(b"")
    files_page.refresh()
    qtbot.waitUntil(lambda: not files_page.busy, timeout=10000)
    assert files_page.remote_hint.text() == CABLE_ONLY and not files_page.remote_list.count()
    assert "use o cabo USB" in files_page.status.text()


def test_nao_instala_com_a_tela_arquivos_usando_o_switch(open_window, cable, qtbot, tmp_path):
    window = open_window(cable)
    window.connection.method.choose("cabo")
    add(qtbot, window.install_page, *games(tmp_path / "jogos"))
    window.files_page.busy = True
    window.install_page.act_install.trigger()
    assert not window.install_page.running and "tela Arquivos" in window.install_page.banner.text()
    window.files_page.busy = False


def test_o_tamanho_da_janela_antiga_nao_vale_mais(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"config_version": 3, "geometry": "abc", "host": "1.2.3.4"}))
    assert settings.load(path)["geometry"] == "" and settings.load(path)["host"] == "1.2.3.4"
    path.write_text(json.dumps({"config_version": 4, "geometry": "abc"}))
    assert settings.load(path)["geometry"] == "abc"
