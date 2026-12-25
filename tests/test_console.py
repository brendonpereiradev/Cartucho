"""A janela: as bordas de cor, a barra do alto, a conexão, o botão principal e as linhas da lista."""

import time
import wave
from functools import partial

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
pytest.importorskip("pytestqt")

from fake_cable import DBI, SWITCH, FakeCable  # noqa: E402
from PySide6.QtCore import QMargins, QMimeData, QPoint, QPointF, QRectF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from cartucho import mtp, settings  # noqa: E402
from cartucho.cable_card import CableCard  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.install import DLC, FAILED, SENDING, SENT, UPDATE  # noqa: E402
from cartucho.ui import theme  # noqa: E402
from cartucho.ui.frame import edge_at  # noqa: E402
from cartucho.ui.install_page import describe_kinds  # noqa: E402
from cartucho.ui.shell import EDGE  # noqa: E402
from cartucho.ui.sounds import FOLDER, NAMES, Sounds  # noqa: E402


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("cartucho.ui.window.ask", lambda *args: True)
    monkeypatch.setattr("cartucho.ui.shell.motion", lambda: False)  # sem esperar a animação
    create_app([])
    win = MainWindow(config_path=tmp_path / "config.json")
    win.install_page.state_path = tmp_path / "instalados.json"
    win.discover = lambda *args, **kwargs: []
    qtbot.addWidget(win)
    win.show()
    return win


def add_games(qtbot, page, folder, *names):
    folder.mkdir(exist_ok=True)
    for name in names or ("A [0100AAAA00000000].nsp", "B [0100BBBB00000000].nsp"):
        (folder / name).write_bytes(b"x" * 100)
    page.add_paths([str(folder)])
    qtbot.waitUntil(lambda: not page.scanning, timeout=5000)


# --- A borda do Switch --------------------------------------------------------
def edge_colors(window):
    picture = window.body.grab().toImage()
    middle, last = picture.height() // 2, picture.width() - 1
    return [picture.pixelColor(x, middle).name().upper() for x in (1, last - 1)]


def test_a_borda_vermelha_acende_quando_o_dbi_esta_pronto(window, qtbot, monkeypatch):
    fake = FakeCable({})
    monkeypatch.setattr(mtp, "AVAILABLE", True)
    monkeypatch.setattr(mtp, "CableWatcher", partial(mtp.CableWatcher, backend=fake, interval=0.02))
    window.connection.method.choose("cabo")
    qtbot.waitUntil(lambda: window.btn_connection.text() == "Nada no cabo", timeout=5000)
    assert not window.body.attached and edge_colors(window) == [theme.BLUE, theme.LINE]
    assert "Run MTP responder" in window.install_page.note.text()  # o que fazer, sem abrir nada
    fake.devices = {SWITCH: DBI}
    qtbot.waitUntil(lambda: window.body.attached, timeout=5000)
    assert edge_colors(window) == [theme.BLUE, theme.RED]
    assert window.btn_connection.text() == "DBI pronto" and window.install_page.note.text() == ""
    monkeypatch.setattr("cartucho.ui.files_page.CableCard", partial(CableCard, fake))
    assert not window.connection.destination_box.isHidden()
    window.go_to(1)  # Arquivos usa o mesmo caminho, mas não instala
    assert window.body.attached and window.connection.destination_box.isHidden()
    window.go_to(0)
    assert window.body.attached and not window.connection.destination_box.isHidden()
    qtbot.waitUntil(lambda: not window.files_page.busy, timeout=5000)


def test_mudar_o_ip_apaga_a_borda(window):
    window.connection.on_host_found("192.168.0.7")
    assert window.body.attached and window.pill.text() == "DBI pronto"
    window.host_edit.setText("192.168.0.8")  # o teste era do outro IP
    assert not window.body.attached and window.pill.text() == "Falta testar"
    window.host_edit.setText("")
    assert window.pill.text() == "Falta o IP"


def test_queda_na_rede_solta_e_volta(window):
    panel = window.connection
    panel.on_host_found("192.168.0.7")
    panel.set_locked(True)
    panel.set_waiting(True)
    assert panel.pill.text() == "Esperando o Switch" and not window.body.attached
    panel.set_waiting(False)
    panel.mark_connected()
    assert window.body.attached
    panel.set_waiting(True)
    panel.set_locked(False)  # a fila acabou sem ele voltar
    assert panel.pill.text() == "Falta testar" and not window.body.attached


def test_maximizada_fica_so_na_parte_visivel(window):
    window.body.set_flat(True, QMargins(7, 7, 8, 8))  # o que o Windows deixa passar da tela
    window.body.layout().activate()
    area = window.body.rect()
    assert (window.pages.x(), window.pages.geometry().right()) == (7 + EDGE, area.right() - 8 - EDGE)
    assert window.pages.geometry().bottom() == area.bottom() - 8


def test_cabe_numa_janela_pequena(window, qtbot, tmp_path):
    add_games(qtbot, window.install_page, tmp_path / "jogos", f"{'Nome comprido ' * 12}[0100AAAA00000000].nsp")
    window.install_page.now.tell("Enviando " + "Nome comprido " * 20)
    window.resize(640, 420)
    QApplication.processEvents()
    assert (window.width(), window.height()) == (640, 420) and window.btn_connection.isVisible()
    window.resize(720, 500)


# --- A conexão ----------------------------------------------------------------
def test_painel_da_conexao_abre_e_fecha(window, qtbot):
    window.btn_connection.click()
    assert window.sheet.isVisible() and window.host_edit.isVisible()
    qtbot.mouseClick(window.host_edit, Qt.LeftButton)  # clicar dentro não fecha
    assert window.sheet.isVisible()
    qtbot.mouseClick(window.install_page.empty, Qt.LeftButton)
    assert not window.sheet.isVisible() and not window.btn_connection.isChecked()
    window.btn_connection.click()
    qtbot.keyClick(window.host_edit, Qt.Key_Escape)
    assert not window.sheet.isVisible() and not window.btn_connection.isChecked()
    window.btn_connection.click()
    window.btn_connection.click()
    assert not window.sheet.isVisible()


def test_sem_ip_o_painel_abre_sozinho(window, qtbot, tmp_path):
    add_games(qtbot, window.install_page, tmp_path / "jogos")
    window.install_page.act_install.trigger()
    assert window.sheet.isVisible() and "Falta o IP" in window.install_page.banner.text()
    assert not window.install_page.running


# --- Controles --------------------------------------------------------------
def test_botao_principal_e_a_acao_da_tela(window, qtbot, tmp_path):
    assert (window.main_button.text(), window.main_button.isEnabled()) == ("Instalar", False)
    add_games(qtbot, window.install_page, tmp_path / "jogos")
    assert window.main_button.isEnabled()
    for index, text in ((1, "Enviar"), (2, "Extrair todos"), (3, "Abrir pasta"), (0, "Instalar")):
        window.go_to(index)
        assert window.main_button.text() == text


def test_clique_duplo_em_instalar_nao_para_a_fila(window, qtbot, tmp_path, monkeypatch):
    page, stick = window.install_page, window.main_button
    monkeypatch.setattr(page, "_work", lambda *args: None)  # a fila fica rodando
    window.host_edit.setText("127.0.0.1")
    add_games(qtbot, page, tmp_path / "jogos")
    stick.changed_at = 0
    qtbot.mouseClick(stick, Qt.LeftButton)
    qtbot.mouseClick(stick, Qt.LeftButton)
    assert page.running and not page.stop_flag.is_set() and stick.stops
    stick.changed_at = 0  # um pouco depois, o clique vale
    qtbot.mouseClick(stick, Qt.LeftButton)
    assert page.stop_flag.is_set()
    page.on_done("Parado antes de começar.")
    assert page.now_title.text() == "A fila parou" and stick.text() == "Instalar"


def test_mais_e_menos_seguem_a_lista(window, qtbot, tmp_path):
    page = window.install_page
    assert page.plus.isVisible() and not page.minus.isVisible()  # nada para tirar
    add_games(qtbot, page, tmp_path / "jogos")
    assert page.minus.isVisible()
    assert [a.text() for a in page.minus.menu_of_choices().actions()] == ["Tirar da fila", "Limpar a fila"]
    page.act_clear.trigger()
    assert not page.files and not page.minus.isVisible()


def test_setas_andam_pelas_telas(window, qtbot):
    tabs = window.tabs
    qtbot.keyClick(tabs.buttons[0], Qt.Key_Right)
    assert window.pages.currentIndex() == 1 and tabs.buttons[1].isChecked()
    qtbot.keyClick(tabs.buttons[1], Qt.Key_Left)
    qtbot.keyClick(tabs.buttons[0], Qt.Key_Left)  # dá a volta
    assert window.pages.currentIndex() == 3


def test_linha_do_andamento_tem_um_trecho_por_arquivo(window):
    page = window.install_page
    page.progress.set_segments([100, 300])
    page.progress.setValue(500)
    assert page.trail.spans() == [(0.0, 0.25, 1.0), (0.25, 0.75, pytest.approx(1 / 3))]
    assert not page.percent.isVisible()  # parada, não há o que contar
    page.running = True
    page._update_buttons()
    assert page.trail.active and page.percent.isVisible() and page.percent.text() == "50%"
    page.progress.set_segments([1] * 100)  # 99 DLCs: uma linha só
    assert len(page.trail.spans()) == 1
    page.running = False
    page._update_buttons()


# --- Sons -------------------------------------------------------------------
def test_sons_nos_momentos_certos(window, qtbot, tmp_path, monkeypatch):
    page, heard = window.install_page, []
    monkeypatch.setattr(window.sounds, "play", heard.append)
    monkeypatch.setattr(page, "_work", lambda *args: None)
    add_games(qtbot, page, tmp_path / "jogos")
    window.connection.on_host_found("127.0.0.1")
    page.start()
    page.on_problem(str(page.files[0]), "caiu")
    page.on_done("Parado antes de começar.")
    window.nav_buttons[2].click()
    window.nav_buttons[2].click()  # já estava nela
    assert heard == ["add", "connect", "start", "attention", "attention", "tap"]


def test_sons_desligam_e_ficam_desligados(window):
    window.install_page.sounds.setChecked(False)
    assert not window.sounds.on
    assert settings.load(window.config_path)["sounds"] is False


def test_todo_som_existe_e_e_curto():
    for name in NAMES:
        with wave.open(str(FOLDER / f"{name}.wav")) as sound:
            assert 0 < sound.getnframes() / sound.getframerate() < 1.5
    Sounds().play("não existe")  # nunca derruba a janela


def test_fila_aparece_no_botao_de_outra_tela(window):
    page, button = window.install_page, window.nav_buttons[0]
    page.running = True
    page.progress.setValue(400)
    assert button.share is None  # na própria tela quem mostra é a linha do pé
    window.go_to(3)
    assert button.share == 0.4
    page.progress.setValue(500)
    assert button.share == 0.5
    page.running = False
    window.go_to(0)
    assert button.share is None


# --- Lista ------------------------------------------------------------------
def test_linha_do_jogo_conta_o_que_importa(window, qtbot, tmp_path):
    page = window.install_page
    add_games(qtbot, page, tmp_path / "jogos", "A [0100AAAA00000000].nsp", "A [0100AAAA00000800].nsp")
    game, (base, update) = page.tree.topLevelItem(0), page.files
    row = page.describe(game)
    assert (row.title, row.detail, row.status, row.share, row.open) == ("A", "Jogo e atualização", "", 0.0, False)
    page.running = True
    page.on_status(str(base), SENDING)
    page.on_progress(str(base), 50, 100)
    row = page.describe(game)
    assert (row.status, row.share) == ("Enviando 50%", 0.25)
    page.on_status(str(base), SENT)
    assert page.describe(game).status == "1 de 2"
    page.problems[str(update)] = "O Switch saiu do cabo."
    page.on_status(str(update), FAILED)
    row = page.describe(game)
    assert row.problem and (row.status, row.detail) == ("Falhou", "O Switch saiu do cabo.")
    page.running = False


def test_jogo_aberto_e_selecionado_continuam_assim(window, qtbot, tmp_path):
    page = window.install_page
    folder = tmp_path / "jogos"
    add_games(qtbot, page, folder, "A [0100AAAA00000000].nsp", "A [0100AAAA00000800].nsp")
    page.tree.topLevelItem(0).setExpanded(True)
    page.tree.topLevelItem(0).child(1).setSelected(True)
    add_games(qtbot, page, folder, "C [0100CCCC00000000].nsp")
    assert page.tree.topLevelItem(0).isExpanded() and not page.tree.topLevelItem(1).isExpanded()
    assert [f.name for f in page.selected_files()] == ["A [0100AAAA00000800].nsp"]
    page.tree.topLevelItem(0).setExpanded(False)  # o que ficou escondido não pode ser removido sem ver
    assert page.selected_files() == []


@pytest.mark.parametrize("kinds, text", [
    (["base"], "Jogo"),
    (["base", UPDATE], "Jogo e atualização"),
    (["base", UPDATE, DLC, DLC], "Jogo, atualização e 2 DLCs"),
    ([UPDATE, UPDATE], "2 atualizações"),
])
def test_descreve_os_arquivos_do_jogo(kinds, text):
    assert describe_kinds(kinds) == text


# --- Moldura e cores --------------------------------------------------------
@pytest.mark.parametrize("x, y, edge", [
    (500, 300, (0, 0)), (2, 300, (0, -1)), (998, 300, (0, 1)), (500, 1, (-1, 0)), (500, 598, (1, 0)),
    (2, 15, (-1, -1)), (985, 598, (1, 1)),  # perto do canto já puxa na diagonal
])
def test_bordas_redimensionam(x, y, edge):
    assert edge_at(QPointF(x, y), QRectF(0, 0, 1000, 600)) == edge


def test_so_o_alto_arrasta_a_janela(window):
    def middle(widget):
        return QPointF(widget.mapTo(window, widget.rect().center()))

    assert window._grabbable(QPointF(400, 20))  # entre as telas e a conexão
    assert not window._grabbable(QPointF(400, 250))
    for widget in (window.main_button, window.nav_buttons[2], window.install_page.plus, window.btn_connection):
        assert not window._grabbable(middle(widget)), widget


def contrast(one, other):
    def light(color):
        parts = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in QColor(color).getRgbF()[:3]]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    high, low = sorted((light(one), light(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("text, back", [
    (theme.INK, theme.BLUE), (theme.INK, theme.TEXT), (theme.TEXT, theme.LINE),
    *((text, back) for text in (theme.TEXT, theme.TEXT_SOFT, theme.MUTED, theme.FAINT, theme.BLUE, theme.ATTENTION)
      for back in (theme.SCREEN, theme.RAISED)),
])
def test_texto_tem_contraste(text, back):
    assert contrast(text, back) >= 4.5


@pytest.mark.parametrize("filled", [False, True])
def test_arrastar_mostra_onde_soltar(window, qtbot, tmp_path, filled):
    """Os eventos chegam no que está por cima (a lista), como no arrasto de verdade."""
    page = window.install_page
    if filled:
        first = tmp_path / "Primeiro [0100000000010000].nsp"
        first.write_bytes(b"x")
        page.add_paths([str(first)])
        qtbot.waitUntil(lambda: len(page.files) == 1)
    before = len(page.files)
    new = tmp_path / "Novo [0100000000020000].nsp"
    new.write_bytes(b"x")
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(new))])
    target = page.tree.viewport() if filled else page.empty
    enter = QDragEnterEvent(QPoint(20, 20), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(target, enter)
    assert enter.isAccepted() and page.drop.outline.isVisible()
    assert page.drop.outline.size() == page.drop.size()
    drop = QDropEvent(QPointF(20, 20), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(target, drop)
    assert not page.drop.outline.isVisible()
    qtbot.waitUntil(lambda: len(page.files) == before + 1)


@pytest.mark.parametrize(
    "cable, speed, slow", [(True, 3, True), (True, 6, False), (False, 1, True), (False, 5, False)]
)
def test_avisa_uma_vez_quando_o_envio_esta_lento(window, qtbot, tmp_path, monkeypatch, cable, speed, slow):
    page = window.install_page
    add_games(qtbot, page, tmp_path / "jogos")
    monkeypatch.setattr(type(window.connection), "uses_cable", cable)
    clock = [1000.0]
    monkeypatch.setattr("cartucho.ui.install_page.time", FakeTime(clock))
    page.running = True
    path, mega = str(page.files[0]), 1 << 20
    page.on_status(path, SENDING)

    def send(seconds):
        for _ in range(seconds):
            clock[0] += 1
            send.done += speed * mega
            page.on_progress(path, send.done, 10_000 * mega)

    send.done = 0
    send(40)
    assert page.banner.isHidden()  # cedo demais para dizer que é lento
    send(30)
    assert page.banner.isHidden() is not slow
    if slow:
        assert f"{speed},0 MB/s" in page.banner.text() and "segue normal" in page.banner.text()
        assert "Envio lento" in window.log_path.read_text(encoding="utf-8")
        page.banner.hide()  # quem fechou não vê de novo na mesma fila
        send(120)
        assert page.banner.isHidden()
    page.running = False


def test_a_linha_muda_na_tela_sem_passar_o_mouse(window, qtbot, tmp_path):
    page = window.install_page
    add_games(qtbot, page, tmp_path / "jogos", "A [0100AAAA00000000][v0].nsp", "A [0100AAAA00000800][v65536].nsp")
    row = page.rows[str(page.files[0])]
    row.parent().setExpanded(True)
    page.tree.scrollToItem(row)
    painted, paint = [], page.tree.itemDelegate().paint

    def spy(painter, option, index):
        if page.tree.itemFromIndex(index) is row:
            painted.append(row.text(3))
        paint(painter, option, index)

    page.tree.itemDelegate().paint = spy
    QApplication.processEvents()
    painted.clear()
    row.setText(3, "enviando 40%")
    qtbot.waitUntil(lambda: painted[-1:] == ["enviando 40%"], timeout=1000)
    row.setText(3, SENT)
    qtbot.waitUntil(lambda: painted[-1:] == [SENT], timeout=1000)


def test_a_lista_fica_onde_voce_deixou(window, qtbot, tmp_path):
    page, folder = window.install_page, tmp_path / "muitos"
    folder.mkdir()
    for number in range(1, 41):
        (folder / f"Jogo A [DLC {number}] [0100AAAA0000{0x1000 + number:04X}][v0].nsp").write_bytes(b"x")
    for number in range(30):
        (folder / f"Outro {number:02} [0100BB{number:02}00000000][v0].nsp").write_bytes(b"x")
    page.add_paths([folder])
    qtbot.waitUntil(lambda: len(page.files) == 70)
    page.running, bar = True, page.tree.verticalScrollBar()
    first = page.rows[str(page.files[0])]
    first.parent().setExpanded(True)
    QApplication.processEvents()
    page.on_status(str(page.files[0]), SENDING)
    assert bar.maximum() > 1000
    bar.setValue(500)
    for file in page.files[1:4]:  # as DLCs do mesmo jogo, uma por segundo
        page.on_status(str(file), SENDING)
        assert bar.value() == 500
    page.on_status(str(page.files[-1]), SENDING)  # outro jogo, mas você está lendo a lista
    assert bar.value() == 500
    bar.setValue(bar.maximum())  # com o jogo atual à vista, a lista volta a acompanhar
    page.on_status(str(page.files[0]), SENDING)
    assert bar.value() == 0
    page.running = False


def test_final_devagar_pelo_cabo_nao_parece_defeito(window, qtbot, tmp_path, monkeypatch):
    page = window.install_page
    add_games(qtbot, page, tmp_path / "jogos")
    monkeypatch.setattr(type(window.connection), "uses_cable", True)
    clock = [1000.0]
    monkeypatch.setattr("cartucho.ui.install_page.time", FakeTime(clock))
    page.running = True
    path, mega = str(page.files[0]), 1_000_000
    page.on_status(path, SENDING)
    for second in range(90):
        clock[0] += 1
        page.on_progress(path, (900 + second) * mega, 990 * mega)
    assert "o DBI está gravando" in page.progress_label.text() and "faltam" not in page.progress_label.text()
    assert page.banner.isHidden()
    page.running = False


def test_avisa_quando_o_switch_para_de_receber(window, qtbot, tmp_path, monkeypatch):
    page, panel = window.install_page, window.connection
    add_games(qtbot, page, tmp_path / "jogos")
    monkeypatch.setattr(type(panel), "uses_cable", True)
    clock = [1000.0]
    monkeypatch.setattr("cartucho.ui.install_page.time", FakeTime(clock))
    page.running = True
    panel.set_locked(True)
    path = str(page.files[0])
    page.on_status(path, SENDING)
    page.on_progress(path, 40, 100)
    clock[0] += 10
    page._tell_if_stopped()
    assert page.now_title.text().startswith("Enviando")
    clock[0] += 25
    page._tell_if_stopped()
    page._tell_if_stopped()
    assert page.now_title.text() == "O Switch parou de receber" and "há 35s" in page.progress_label.text()
    assert window.log_path.read_text(encoding="utf-8").count("parou de receber em 40 B") == 1
    page.on_progress(path, 50, 100)  # voltou
    assert page.now_title.text().startswith("Enviando")

    page.on_problem(path, "Falha ao enviar.")  # o Windows desistiu: vale o motivo, e a dica é o DBI
    clock[0] += 60
    page._tell_if_stopped()
    assert page.progress_label.text() == "Falha ao enviar."
    assert panel.cable_hint.text() == mtp.HOW_TO_REOPEN

    page.on_status(path, SENDING)
    page.on_progress(path, 100, 100)  # tudo saiu: esperar o DBI gravar é normal
    clock[0] += 60
    page._tell_if_stopped()
    assert page.now_title.text().startswith("Finalizando")
    page.running = False


class FakeTime:
    """O relógio da tela, andando só quando o teste manda."""

    strftime, localtime, time = time.strftime, time.localtime, time.time

    def __init__(self, clock):
        self.monotonic = lambda: clock[0]
