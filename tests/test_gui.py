import socket
import time
import urllib.request

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from cartucho import settings  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.install import COPIED, FAILED, FINISHING, SENDING, SENT, SKIPPED, STOPPED  # noqa: E402


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    # Se um teste falhar com a fila rodando, fechar não pode travar num diálogo.
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    create_app([])
    win = MainWindow(config_path=tmp_path / "config.json")
    win.install_page.state_path = tmp_path / "instalados.json"
    win.discover = lambda *args, **kwargs: []  # não varrer a rede de verdade nos testes
    qtbot.addWidget(win)
    win.show()
    return win


def big_file(folder, name, size=8 * 1024 * 1024):
    folder.mkdir(exist_ok=True)
    path = folder / name
    with path.open("wb") as handle:
        handle.truncate(size)
    return path


def make_games(folder):
    folder.mkdir()
    names = {
        "Jogo A [0100AAAA00001001][v0].nsp": 30,
        "Jogo A [0100AAAA00000800][v65536].nsp": 20,
        "Jogo A [0100AAAA00000000][v0].nsp": 100,
        "Jogo B [0100BBBB00000000][v0].nsz": 50,
    }
    for name, size in names.items():
        (folder / name).write_bytes(b"x" * size)
    (folder / "leia-me.txt").write_text("ignorado")
    return folder


def child_rows(tree):
    rows = []
    for i in range(tree.topLevelItemCount()):
        game = tree.topLevelItem(i)
        rows.append((game.text(0), [(game.child(j).text(1), game.child(j).text(3)) for j in range(game.childCount())]))
    return rows


def test_previa_agrupa_por_jogo_na_ordem_certa(window, tmp_path):
    page = window.install_page
    page.add_paths([str(make_games(tmp_path / "jogos"))])
    assert child_rows(page.tree) == [
        ("Jogo A", [("base", "na fila"), ("atualização", "na fila"), ("DLC", "na fila")]),
        ("Jogo B", [("base", "na fila")]),
    ]
    assert "2 jogos" in page.summary.text() and "4 para instalar" in page.summary.text()
    assert page.btn_install.isEnabled()


def test_sem_ip_avisa(window, tmp_path):
    page = window.install_page
    page.add_paths([str(make_games(tmp_path / "jogos"))])
    window.host_edit.setText("")
    page.btn_install.click()
    assert not page.banner.isHidden()
    assert "IP" in page.banner.text()
    assert not page.running


def test_instala_tudo_no_switch_falso(window, qtbot, tmp_path, fake_switch):
    page = window.install_page
    page.add_paths([str(make_games(tmp_path / "jogos"))])
    window.host_edit.setText(fake_switch.host)
    page.port.setValue(fake_switch.port)
    page.wait.setValue(0)

    page.btn_install.click()
    qtbot.waitUntil(lambda: not page.running, timeout=15000)

    assert sorted(p.name for p in fake_switch.root.iterdir()) == sorted(
        p.name for p in (tmp_path / "jogos").glob("*.ns*")
    )
    assert all(status == SENT for _, rows in child_rows(page.tree) for _, status in rows)
    assert "Pronto" in page.banner.text()
    assert page.progress.value() == 1000

    # Lembra o que foi instalado e pula na próxima vez.
    page.refresh_tree()
    assert all(status == SKIPPED for _, rows in child_rows(page.tree) for _, status in rows)
    assert not page.btn_install.isEnabled()

    # E a configuração (IP) ficou salva.
    assert settings.load(window.config_path)["host"] == fake_switch.host


def test_falha_mostra_tentar_de_novo(window, qtbot, tmp_path, fake_switch):
    page = window.install_page
    jogo = tmp_path / "Jogo [0100AAAA00000000].nsp"
    jogo.write_bytes(b"x")
    page.add_paths([str(jogo)])
    window.host_edit.setText("127.0.0.1")
    page.port.setValue(1)  # ninguém escutando
    page.wait.setValue(0)
    page.retries.setValue(1)

    page.btn_install.click()
    qtbot.waitUntil(lambda: not page.running, timeout=15000)
    assert child_rows(page.tree)[0][1][0][1] == FAILED
    assert not page.btn_retry.isHidden()

    # Agora o "Switch" aparece e a nova tentativa funciona.
    window.host_edit.setText(fake_switch.host)
    page.port.setValue(fake_switch.port)
    page.btn_retry.click()
    qtbot.waitUntil(lambda: not page.running, timeout=15000)
    assert child_rows(page.tree)[0][1][0][1] == SENT
    assert (fake_switch.root / jogo.name).exists()


def test_remover_jogo_inteiro(window, tmp_path):
    page = window.install_page
    page.add_paths([str(make_games(tmp_path / "jogos"))])
    page.tree.topLevelItem(0).setSelected(True)
    page.btn_remove.click()
    assert [title for title, _ in child_rows(page.tree)] == ["Jogo B"]


def test_tela_de_arquivos_envia_e_lista(window, qtbot, tmp_path, fake_switch):
    page = window.files_page
    window.host_edit.setText(fake_switch.host)
    page.port.setValue(fake_switch.port)
    page.path.setText("/switch/app")
    arquivo = tmp_path / "app.nro"
    arquivo.write_bytes(b"homebrew")
    page.add_paths([str(arquivo)])
    assert page.btn_send.isEnabled()

    page.btn_send.click()
    qtbot.waitUntil(lambda: not page.busy, timeout=10000)
    assert (fake_switch.root / "switch" / "app" / "app.nro").read_bytes() == b"homebrew"
    assert page.remote_list.count() == 1
    assert window.pill.text() == "Conectado"

    page.make_folder("saves")
    qtbot.waitUntil(lambda: not page.busy, timeout=10000)
    assert (fake_switch.root / "switch" / "app" / "saves").is_dir()


def test_testar_conexao(window, qtbot, fake_switch):
    window.host_edit.setText(fake_switch.host)
    window.files_page.port.setValue(1)
    window.install_page.port.setValue(fake_switch.port)
    window.btn_test.click()
    qtbot.waitUntil(lambda: window.btn_test.isEnabled(), timeout=10000)
    assert window.pill.text() == "DBI pronto"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_home_server_liga_e_desliga(window, tmp_path):
    page = window.server_page
    (tmp_path / "Jogo.nsp").write_bytes(b"x")
    port = free_port()
    page.folder.setText(str(tmp_path))
    page.port.setValue(port)
    page.toggle.click()
    try:
        assert page.pill.text().startswith("Ligado")
        html = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read().decode()
        assert "Jogo.nsp" in html
        assert page.line.text().endswith(f":{port}/")
    finally:
        page.toggle.click()
    assert page.pill.text() == "Desligado"


def test_testar_cola_endereco_do_dbi(window, qtbot, fake_switch):
    # Colar o endereço como o DBI mostra (ftp://IP:porta) também funciona.
    window.host_edit.setText(f"ftp://{fake_switch.host}:{fake_switch.port}/")
    window.files_page.port.setValue(fake_switch.port)
    window.install_page.port.setValue(free_port())
    window.btn_test.click()
    qtbot.waitUntil(lambda: window.btn_test.isEnabled(), timeout=10000)
    assert window.host_edit.text() == fake_switch.host
    assert window.pill.text() == "FTP ok, DBI off"
    assert "Run FTP server" in window.conn_hint.text()


def test_testar_dbi_fechado(window, qtbot):
    window.host_edit.setText("127.0.0.1")
    window.files_page.port.setValue(free_port())
    window.install_page.port.setValue(free_port())
    window.btn_test.click()
    qtbot.waitUntil(lambda: window.btn_test.isEnabled(), timeout=10000)
    assert window.pill.text() == "DBI fechado"
    assert "Run FTP server" in window.conn_hint.text()


def test_procurar_acha_o_switch(window, qtbot, fake_switch):
    window.install_page.port.setValue(fake_switch.port)
    window.discover = lambda ports, **kwargs: [(fake_switch.host, fake_switch.port)]
    window.btn_find.click()
    qtbot.waitUntil(lambda: window.btn_test.isEnabled() and window.pill.text() not in ("Procurando...", "Testando..."),
                    timeout=10000)
    assert window.host_edit.text() == fake_switch.host
    assert window.pill.text() == "DBI pronto"


def test_procurar_sem_switch(window, qtbot):
    window.btn_find.click()
    qtbot.waitUntil(lambda: window.btn_find.isEnabled(), timeout=10000)
    assert window.pill.text() == "Não achei"
    assert "Run FTP server" in window.conn_hint.text()


def test_ip_mudou_acha_sozinho(window, qtbot, tmp_path, fake_switch):
    page = window.install_page
    jogo = tmp_path / "Jogo [0100AAAA00000000].nsp"
    jogo.write_bytes(b"x")
    page.add_paths([str(jogo)])
    window.host_edit.setText("192.0.2.1")  # endereço de exemplo, ninguém responde
    page.port.setValue(fake_switch.port)
    page.wait.setValue(0)
    window.discover = lambda ports, **kwargs: [(fake_switch.host, fake_switch.port)]
    page.btn_install.click()
    qtbot.waitUntil(lambda: not page.running, timeout=20000)
    assert window.host_edit.text() == fake_switch.host
    assert child_rows(page.tree)[0][1][0][1] == SENT
    window.go_to(3)
    assert window.history_page.table.topLevelItemCount() == 1
    assert window.history_page.table.topLevelItem(0).text(4) == "enviado"


def test_fila_que_parou_aparece_ao_abrir(window, qtbot, tmp_path):
    page = window.install_page
    jogo = tmp_path / "Jogo [0100AAAA00000000].nsp"
    jogo.write_bytes(b"x")
    page.add_paths([str(jogo)])
    window.host_edit.setText("127.0.0.1")
    page.port.setValue(1)
    page.wait.setValue(0)
    page.retries.setValue(1)
    page.btn_install.click()
    qtbot.waitUntil(lambda: not page.running, timeout=15000)
    assert page.saved_queue.load() == [jogo]

    again = MainWindow(config_path=tmp_path / "config.json")
    qtbot.addWidget(again)
    again.show()
    assert not again.install_page.resume_bar.isHidden()
    assert "1 arquivo" in again.install_page.resume_text.text()
    again.install_page.btn_discard.click()
    assert again.install_page.resume_bar.isHidden()
    assert again.install_page.saved_queue.load() == []


def test_parar_libera_a_janela(window, qtbot, tmp_path, slow_switch):
    page = window.install_page
    big_file(tmp_path / "jogos", "Grande [0100AAAA00000000].nsp")
    page.add_paths([str(tmp_path / "jogos")])
    window.host_edit.setText(slow_switch.host)
    page.port.setValue(slow_switch.port)
    page.wait.setValue(0)

    page.btn_install.click()
    qtbot.waitUntil(lambda: SENDING in child_rows(page.tree)[0][1][0][1], timeout=10000)
    assert page.btn_stop.isEnabled()
    started = time.monotonic()
    page.btn_stop.click()
    qtbot.waitUntil(lambda: not page.running, timeout=5000)
    assert time.monotonic() - started < 5
    assert child_rows(page.tree)[0][1][0][1] == STOPPED
    assert page.btn_add.isEnabled() and page.btn_retry.isEnabled() and not page.btn_retry.isHidden()
    assert "parada" in page.banner.text()


def test_mexer_na_fila_durante_o_envio(window, qtbot, tmp_path, slow_switch):
    page = window.install_page
    pasta = tmp_path / "jogos"
    big_file(pasta, "Grande [0100AAAA00000000].nsp")
    big_file(pasta, "Outro [0100BBBB00000000].nsp", 10)
    page.add_paths([str(pasta)])
    window.host_edit.setText(slow_switch.host)
    page.port.setValue(slow_switch.port)
    page.wait.setValue(0)

    page.btn_install.click()
    qtbot.waitUntil(lambda: SENDING in child_rows(page.tree)[0][1][0][1], timeout=10000)
    assert page.btn_add.isEnabled() and page.btn_remove.isEnabled() and page.btn_clear.isEnabled()

    # Adiciona um jogo novo e tira o "Outro" com a fila rodando.
    novo = big_file(tmp_path / "mais", "Novo [0100CCCC00000000].nsp", 10)
    page.add_paths([str(novo)])
    assert [t for t, _ in child_rows(page.tree)] == ["Grande", "Outro", "Novo"]
    assert SENDING in child_rows(page.tree)[0][1][0][1]  # não perdeu a situação
    page.tree.topLevelItem(1).setSelected(True)
    page.btn_remove.click()
    assert [p.name for p in page.live.pending()] == [novo.name]

    # O que está indo não sai da fila.
    page.tree.clearSelection()
    page.tree.topLevelItem(0).setSelected(True)
    page.btn_remove.click()
    assert [t for t, _ in child_rows(page.tree)] == ["Grande", "Novo"]
    assert "Parar" in page.banner.text()

    page.btn_stop.click()
    qtbot.waitUntil(lambda: not page.running, timeout=5000)


def test_arquivo_que_sumiu_nao_quebra_a_janela(window, tmp_path):
    page = window.install_page
    page.add_paths([str(make_games(tmp_path / "jogos"))])
    alvo = next((tmp_path / "jogos").glob("Jogo B*"))
    alvo.unlink()
    page.refresh_tree()
    status = dict((name, rows) for name, rows in child_rows(page.tree))["Jogo B"][0][1]
    assert status == "sumiu"
    assert "3 para instalar" in page.summary.text()


def test_soltar_jogos_com_outros_arquivos(window, tmp_path):
    page = window.install_page
    pasta = make_games(tmp_path / "jogos")
    page.add_paths([str(p) for p in pasta.iterdir()])
    assert len(page.files) == 4
    assert "Deixei de fora 1 arquivo" in page.banner.text()


def test_parar_com_pular_desligado_nao_reenvia_o_que_foi(window, qtbot, tmp_path, slow_switch):
    page = window.install_page
    pasta = tmp_path / "jogos"
    big_file(pasta, "A Pequeno [0100AAAA00000000].nsp", 10)
    big_file(pasta, "B Grande [0100BBBB00000000].nsp")
    page.add_paths([str(pasta)])
    page.skip_installed.setChecked(False)
    window.host_edit.setText(slow_switch.host)
    page.port.setValue(slow_switch.port)
    page.wait.setValue(0)
    page.btn_install.click()
    assert not window.btn_test.isEnabled() and not window.btn_find.isEnabled()
    qtbot.waitUntil(lambda: child_rows(page.tree)[1][1][0][1].startswith(SENDING), timeout=10000)
    page.btn_stop.click()
    qtbot.waitUntil(lambda: not page.running, timeout=5000)
    assert [f.name for f in page.saved_queue.load()] == ["B Grande [0100BBBB00000000].nsp"]
    assert window.btn_test.isEnabled() and window.btn_find.isEnabled()
    assert "Fila parada" in window.log_path.read_text(encoding="utf-8")


def sd_folders(switch):
    for name in ("atmosphere", "switch"):
        (switch.root / name).mkdir()


def test_porta_que_so_copia_avisa_e_da_para_repetir(window, qtbot, tmp_path, fake_switch):
    sd_folders(fake_switch)
    page = window.install_page
    page.add_paths([str(make_games(tmp_path / "jogos"))])
    window.host_edit.setText(fake_switch.host)
    page.port.setValue(fake_switch.port)
    page.wait.setValue(0)
    page.btn_install.click()
    qtbot.waitUntil(lambda: not page.running, timeout=15000)
    statuses = [status for _, rows in child_rows(page.tree) for _, status in rows]
    assert statuses == [COPIED, STOPPED, STOPPED, STOPPED]
    assert "só copiado" in page.banner.text() and "6000" in page.banner.text()
    assert not page.btn_retry.isHidden()
    assert len(page.saved_queue.load()) == 4  # nada foi dado como instalado


def test_testar_avisa_porta_do_sd(window, qtbot, fake_switch):
    sd_folders(fake_switch)
    window.host_edit.setText(fake_switch.host)
    window.files_page.port.setValue(fake_switch.port)
    window.install_page.port.setValue(fake_switch.port)
    window.btn_test.click()
    qtbot.waitUntil(lambda: window.btn_test.isEnabled(), timeout=10000)
    assert window.pill.text() == "Porta só copia?"
    assert "6000" in window.conn_hint.text()


def test_mostra_velocidade_tempo_e_finalizando(window, tmp_path, monkeypatch):
    from cartucho import gui

    page = window.install_page
    jogo = big_file(tmp_path / "jogos", "Jogo [0100AAAA00000000].nsp")
    page.add_paths([str(jogo)])
    path = next(iter(page.rows))
    page.total_bytes = 8 * 1024 * 1024
    now = [100.0]
    monkeypatch.setattr(gui.time, "monotonic", lambda: now[0])
    page.on_progress(path, 0, page.total_bytes)
    now[0] += 2
    page.on_progress(path, 4 * 1024 * 1024, page.total_bytes)
    assert "2.0 MB/s" in page.progress_label.text() and "faltam 2s" in page.progress_label.text()
    page.on_progress(path, page.total_bytes, page.total_bytes)
    assert page.rows[path].text(3) == FINISHING
    assert "Finalizando no Switch" in page.progress_label.text()
