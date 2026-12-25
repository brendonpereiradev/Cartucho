"""Escolher arquivos e pastas juntos."""

import ctypes
import sys

import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QWidget  # noqa: E402

from cartucho import com  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.ui import pick  # noqa: E402


def test_jogo_atualizacao_e_pasta_de_dlc_entram_juntos(qtbot, tmp_path, monkeypatch):
    dlc = tmp_path / "34 DLC"
    dlc.mkdir()
    for number in range(1, 4):
        (dlc / f"Jogo [DLC {number}] [0100AAAA0000100{number}][v0].nsp").write_bytes(b"x")
    base, update = (tmp_path / f"Jogo [0100AAAA00000{kind}00][v0].nsz" for kind in ("0", "8"))
    base.write_bytes(b"x")
    update.write_bytes(b"x")
    create_app([])
    window = MainWindow(config_path=tmp_path / "config.json")
    window.install_page.state_path = tmp_path / "instalados.json"
    qtbot.addWidget(window)
    asked = []

    def choose(parent, title, folder, kinds):
        asked.append((folder, kinds[1]))
        return [str(base), str(update), str(dlc)]

    monkeypatch.setattr("cartucho.ui.install_page.pick_items", choose)
    window.install_page.pick_files()
    qtbot.waitUntil(lambda: len(window.install_page.files) == 5)
    window.install_page.pick_files()  # a segunda vez começa onde estão os jogos
    assert asked == [("", "*.nsp;*.nsz;*.xci;*.xcz"), (str(dlc), "*.nsp;*.nsz;*.xci;*.xcz")]
    qtbot.waitUntil(lambda: not window.install_page.scanning)


@pytest.mark.parametrize("windows", [False, True])
def test_sem_a_janela_do_windows_usa_a_do_qt(qtbot, monkeypatch, windows):
    parent = QWidget()
    qtbot.addWidget(parent)

    def broken(*_args):
        raise com.ComError(-1)

    monkeypatch.setattr(com, "AVAILABLE", windows)
    monkeypatch.setattr(pick, "_ask_windows", broken)
    monkeypatch.setattr(pick.QFileDialog, "getOpenFileNames", lambda *args: ([args[3]], ""))
    assert pick.pick_items(parent, "Escolha", "", ("Jogos", "*.nsp;*.nsz")) == ["Jogos (*.nsp *.nsz)"]


@pytest.mark.skipif(sys.platform != "win32", reason="só no Windows")
@pytest.mark.parametrize("fails", [False, True])
def test_o_windows_avisa_ao_abrir_e_no_botao(fails):
    calls = []

    def note(what):
        calls.append(what)
        if fails:  # um erro nosso nunca impede a janela de fechar
            raise com.ComError(-1)

    listener = pick._Listener(lambda: note("abrir"), lambda: note("adicionar"))
    events = com.ComPtr(listener.address)
    with events.query(pick.IID_EVENTS) as window, window.query(pick.IID_BUTTON_EVENTS) as button:
        window.method(3, ctypes.c_void_p)(None)  # OnFileOk
        button.method(4, ctypes.c_void_p, ctypes.c_uint32)(None, pick.ADD_BUTTON)  # OnButtonClicked
        assert window.ptr.value != button.ptr.value
    with pytest.raises(com.ComError):
        events.query(pick.IID_ITEM)
    assert calls == ["abrir", "adicionar"]
