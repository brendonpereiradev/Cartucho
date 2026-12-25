"""Tela Saves: extrair do Switch e injetar um que está no PC."""

import zipfile
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pytestqt")

from cartucho import mtp  # noqa: E402
from cartucho.client import CartuchoError, StoppedError  # noqa: E402
from cartucho.gui import MainWindow, create_app  # noqa: E402
from cartucho.saves import BrokenSave, SaveStore, extract, new_folder, prepare, swap  # noqa: E402
from fake_cable import DBI, SWITCH, FakeCable, put_saves  # noqa: E402

KART = ("Kart 8", "Ana")
KART_FILES = {"userdata.dat": b"antigo", "fantasmas/f1.dat": b"f1", "fantasmas/f2.dat": b"f2"}


@pytest.fixture
def cable():
    return put_saves(FakeCable(), {
        KART: KART_FILES,
        ("Kart 8", "Device"): {"rp.dat": b"replay"},
        ("Aventura: a Ilha®", "Léo"): {"File1.bin": b"123"},
        ("-Olimpíadas", "Ana"): {"file_story": b"historia"},
        ("-Vazio", "Ana"): {},
    })


def saves(cable):
    with SaveStore(cable) as store:
        return store.list()


def kart(cable):
    return next(save for save in saves(cable) if (save.game, save.owner) == KART)


def on_switch(cable, game="Kart 8", owner="Ana"):
    place = f"s7/Installed games/{game}/{owner}/"
    return {path[len(place):]: data for path, data in cable.card.items() if path.startswith(place)}


def on_pc(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def make(folder, files):
    for name, data in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return folder


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as packed:
        for name, data in files.items():
            packed.writestr(name, data)
    return path


# --- Extrair -------------------------------------------------------------------
def test_lista_os_saves(cable):
    found = saves(cable)
    assert [(s.game, s.owner_name, s.installed) for s in found] == [
        ("Aventura: a Ilha®", "Léo", True), ("Kart 8", "Ana", True), ("Kart 8", "Do console", True),
        ("Olimpíadas", "Ana", False), ("Vazio", "Ana", False),
    ]
    assert (found[1].files, found[1].size) == (3, 10)


def test_extrai_igual_e_nao_muda_nada_no_switch(cable, tmp_path):
    before, seen = dict(cable.card), []
    result = extract(saves(cable), tmp_path, lambda *a: seen.append(a), backend=cable)
    assert len(result.folders) == 5 and not result.failed and cable.card == before
    copy = next(f for f in result.folders if f.parent.name == "Kart 8" and f.name.startswith("Ana 20"))
    assert on_pc(copy) == KART_FILES
    assert (tmp_path / "Aventura a Ilha®").is_dir()  # o Windows não aceita dois-pontos
    assert seen[-1][1] == seen[-1][2] == sum(s.size for s in saves(cable))
    assert not list(tmp_path.rglob("*.parcial"))


def test_extrair_que_falha_ou_para_nao_deixa_copia_pela_metade(cable, tmp_path):
    cable.fail["ler f2.dat"] = 1
    result = extract(saves(cable), tmp_path, backend=cable)
    assert [(s.game, s.owner) for s, _ in result.failed] == [KART] and len(result.folders) == 4
    assert not any("Ana" in p.name for p in (tmp_path / "Kart 8").iterdir())
    done = []
    with pytest.raises(StoppedError):
        extract([kart(cable)], tmp_path / "b", lambda *a: done.append(a), lambda: len(done) > 1, cable)
    assert not on_pc(tmp_path / "b")


def test_nome_que_o_windows_nao_aceita_avisa_em_vez_de_mudar(cable, tmp_path):
    cable.card["s7/Installed games/Kart 8/Ana/a:b.dat"] = b"1"
    with pytest.raises(CartuchoError, match="nome que o Windows não aceita: a:b.dat"):
        extract([kart(cable)], tmp_path, backend=cable)


def test_duas_copias_no_mesmo_segundo_nao_se_misturam(cable, tmp_path, monkeypatch):
    monkeypatch.setattr("cartucho.saves.time.strftime", lambda _f: "2026-12-25 15h30m00")
    first = extract([kart(cable)], tmp_path, backend=cable).folders[0]
    assert first.name == "Ana 2026-12-25 15h30m00"
    assert new_folder(tmp_path, kart(cable)).name == "Ana 2026-12-25 15h30m00 (2)"


def test_dbi_sem_os_saves_diz_o_que_ligar(tmp_path):
    cable = FakeCable({SWITCH: DBI[:-1]})
    with pytest.raises(CartuchoError, match="ligue 7: Saves"):
        saves(cable)


# --- Entender o que foi baixado --------------------------------------------------
NEW = {"userdata.dat": b"novo!", "fantasmas/f1.dat": b"F1"}


@pytest.mark.parametrize("wrap", ["", "Kart 8/", "backups/Kart 8 [0100152000022000]/2024-01-02/"])
def test_acha_o_save_dentro_das_pastas(cable, tmp_path, wrap):
    files = {f"{wrap}{name}": data for name, data in NEW.items()}
    files |= {"__MACOSX/lixo": b"x", f"{wrap}.nx_save_meta.bin": b"JKSV", "leia-me.txt": b"oi"} if wrap else {}
    for source in (make(tmp_path / "pasta", files), make_zip(tmp_path / "save.zip", files)):
        plan = prepare(kart(cable), [source], cable)
        assert set(plan.new.files) == set(NEW) and plan.familiar and plan.leftover == ["fantasmas/f2.dat"]
        plan.close()


def test_save_de_outro_jogo_avisa(cable, tmp_path):
    plan = prepare(kart(cable), [make(tmp_path / "x", {"Zelda/slot0/game.sav": b"1", "Zelda/slot1/game.sav": b"2"})], cable)
    assert not plan.familiar and set(plan.new.files) == {"slot0/game.sav", "slot1/game.sav"}


def test_dois_saves_na_mesma_pasta_nao_escolhe_sozinho(cable, tmp_path):
    source = make(tmp_path / "Kart 8", {"dia 1/userdata.dat": b"1", "dia 2/userdata.dat": b"2"})
    with pytest.raises(CartuchoError, match="mais de um save aí dentro .dia 1 e dia 2."):
        prepare(kart(cable), [source], cable)


def test_maiusculas_seguem_o_que_o_jogo_usa(cable, tmp_path):
    source = make(tmp_path / "x", {"USERDATA.DAT": b"n", "Fantasmas/F1.dat": b"1", "Fantasmas/novo.dat": b"2"})
    plan = prepare(kart(cable), [source], cable)
    assert set(plan.new.files) == {"userdata.dat", "fantasmas/f1.dat", "fantasmas/novo.dat"}
    assert plan.new.folders == {"fantasmas"}


def test_arquivos_soltos(cable, tmp_path):
    make(tmp_path, {"userdata.dat": b"n", "b.zip": b""})
    assert set(prepare(kart(cable), [tmp_path / "userdata.dat"], cable).new.files) == {"userdata.dat"}
    with pytest.raises(CartuchoError, match="Escolha um save só"):
        prepare(kart(cable), [tmp_path / "userdata.dat", tmp_path / "b.zip"], cable)


@pytest.mark.parametrize("name", ["../fora.dat", "/raiz.dat", "C:/x.dat", "a/../../b.dat", "nul", "a?.dat"])
def test_zip_malicioso_nao_escreve_fora(cable, tmp_path, name):
    source = make_zip(tmp_path / "mau.zip", {"userdata.dat": b"1", name: b"2"})
    with pytest.raises(CartuchoError, match="nome de arquivo que não dá para usar"):
        prepare(kart(cable), [source], cable)
    assert [p.name for p in tmp_path.iterdir()] == ["mau.zip"]


def test_arquivo_que_nao_abre_diz_o_que_fazer(cable, tmp_path, monkeypatch):
    make(tmp_path, {"a.rar": b"Rar!", "quebrado.zip": b"PK nada"})
    with pytest.raises(CartuchoError, match="Extraia a.rar antes"):
        prepare(kart(cable), [tmp_path / "a.rar"], cable)
    with pytest.raises(CartuchoError, match="Não consegui abrir quebrado.zip"):
        prepare(kart(cable), [tmp_path / "quebrado.zip"], cable)
    monkeypatch.setattr("cartucho.saves.MOST_BYTES", 3)
    with pytest.raises(CartuchoError, match="grande demais"):
        prepare(kart(cable), [make_zip(tmp_path / "bomba.zip", {"userdata.dat": b"1234"})], cable)
    (tmp_path / "vazia").mkdir()
    with pytest.raises(CartuchoError, match="Não achei nenhum arquivo"):
        prepare(kart(cable), [tmp_path / "vazia"], cable)


# --- Injetar ---------------------------------------------------------------------
def ready(cable, tmp_path, files=None):
    return prepare(kart(cable), [make(tmp_path / "novo", files or NEW)], cable)


def test_troca_o_save_inteiro_e_guarda_o_anterior(cable, tmp_path):
    others = {path: data for path, data in cable.card.items() if "Kart 8/Ana" not in path}
    backup = swap(ready(cable, tmp_path), tmp_path / "saves", backend=cable)
    assert on_switch(cable) == NEW
    assert on_pc(backup) == KART_FILES and backup.name.endswith("antes de injetar")
    assert {path: data for path, data in cable.card.items() if "Kart 8/Ana" not in path} == others


def test_manter_o_que_so_o_atual_tem(cable, tmp_path):
    swap(ready(cable, tmp_path), tmp_path / "saves", keep=True, backend=cable)
    assert on_switch(cable) == {**NEW, "fantasmas/f2.dat": b"f2"}


def test_pastas_novas_e_pastas_que_saem(cable, tmp_path):
    files = {"userdata.dat": b"n", "0/a/data": b"1", "0/b/data": b"2"}
    swap(ready(cable, tmp_path, files), tmp_path / "saves", backend=cable)
    assert on_switch(cable) == files
    assert not any("fantasmas" in folder for folder in cable.folders)


def test_pasta_que_ja_era_vazia_fica(cable, tmp_path):
    """Um save baixado não traz as pastas vazias, e o jogo pode contar com elas."""
    place = "s7/Installed games/Kart 8/Ana"
    cable.folders |= {f"{place}/stage", f"{place}/fantasmas/vazia"}
    swap(ready(cable, tmp_path, {"userdata.dat": b"n"}), tmp_path / "saves", backend=cable)
    assert on_switch(cable) == {"userdata.dat": b"n"}
    with SaveStore(cable) as store:
        assert set(store.read(kart(cable)).folders) == {"stage", "fantasmas", "fantasmas/vazia"}


def test_o_que_o_console_baixa_nao_e_save(cable):
    before = saves(cable)
    put_saves(cable, {("Kart 8", "BCAT"): {"passphrase.bin": b"1"}, ("Kart 8", "SD_Cache.0000"): {}})
    assert saves(cable) == before


def test_o_que_foi_extraido_volta_igual(cable, tmp_path):
    copy = extract([kart(cable)], tmp_path, backend=cable).folders[0]
    swap(ready(cable, tmp_path), tmp_path / "saves", backend=cable)
    swap(prepare(kart(cable), [copy], cable), tmp_path / "saves", backend=cable)
    assert on_switch(cable) == KART_FILES


def test_sem_a_copia_do_atual_nada_e_trocado(cable, tmp_path):
    plan, before = ready(cable, tmp_path), dict(cable.card)
    cable.fail["ler f1.dat"] = 1
    with pytest.raises(CartuchoError, match="Não consegui ler f1.dat"):
        swap(plan, tmp_path / "saves", backend=cable)
    assert cable.card == before


def test_dbi_que_nao_deixa_gravar_nao_apaga_nada(cable, tmp_path):
    plan, before = ready(cable, tmp_path), dict(cable.card)
    cable.fail[".cartucho"] = 1
    with pytest.raises(CartuchoError, match="não deixou gravar.*continua como estava"):
        swap(plan, tmp_path / "saves", backend=cable)
    cable.read_only = True
    with pytest.raises(CartuchoError, match="não deixou gravar.*continua como estava"):
        swap(plan, tmp_path / "saves", backend=cable)
    assert cable.card == before


def test_falha_no_meio_volta_o_anterior(cable, tmp_path):
    plan = ready(cable, tmp_path)
    cable.fail["f1.dat"] = 1
    with pytest.raises(CartuchoError, match="saiu do cabo.*O save anterior já voltou"):
        swap(plan, tmp_path / "saves", backend=cable)
    assert on_switch(cable) == KART_FILES


def test_se_nem_voltar_da_diz_onde_esta_o_anterior(cable, tmp_path):
    plan = ready(cable, tmp_path)
    cable.fail["f1.dat"] = 9
    with pytest.raises(BrokenSave, match="pode ter ficado incompleto") as error:
        swap(plan, tmp_path / "saves", backend=cable)
    backup = error.value.backup
    assert str(backup) in str(error.value)
    assert on_pc(backup) == KART_FILES
    cable.fail.clear()
    swap(prepare(kart(cable), [backup], cable), tmp_path / "saves", backend=cable)
    assert on_switch(cable) == KART_FILES


def test_gravou_errado_a_conferencia_percebe(cable, tmp_path):
    plan, real, bad = ready(cable, tmp_path), cable.Session, [True]

    class Corrupts(real(SWITCH).__class__):
        def send(self, storage, file, name, *args, **kwargs):
            super().send(storage, file, name, *args, **kwargs)
            if name == "f1.dat" and bad:
                bad.clear()
                self.cable.card[f"{storage.id}/{name}"] = b"XX"

    cable.Session = lambda device: Corrupts(cable, device)
    with pytest.raises(CartuchoError, match="fantasmas/f1.dat ficou diferente.*já voltou"):
        swap(plan, tmp_path / "saves", backend=cable)
    assert on_switch(cable) == KART_FILES


# --- A tela ------------------------------------------------------------------------
@pytest.fixture
def page(qtbot, tmp_path, monkeypatch, cable):
    create_app([])
    monkeypatch.setattr(mtp, "AVAILABLE", True)
    win = MainWindow(config_path=tmp_path / "config.json")
    win.config["saves_folder"] = str(tmp_path / "saves")
    win.discover = lambda *args, **kwargs: []
    win.connection._watch = lambda: None
    win.saves_page.backend = cable
    qtbot.addWidget(win)
    win.show()
    return win.saves_page


def plug(page, qtbot, kind=mtp.READY):
    page.main.connection.method.choose("cabo")
    page.main.connection._on_cable(mtp.CableStatus(kind, SWITCH, DBI))
    page.main.go_to(2)
    if kind == mtp.READY:
        qtbot.waitUntil(lambda: page.loaded and not page.busy, timeout=5000)


def pick(page, *names):
    page.table.clearSelection()
    for index in range(page.table.topLevelItemCount()):
        row = page.table.topLevelItem(index)
        row.setSelected(f"{row.text(0)}/{row.text(1)}" in names)


def test_so_pelo_cabo_e_explica(page, qtbot):
    page.main.go_to(2)
    assert "só mostra os saves pelo cabo USB" in page.hint.text() and not page.btn_inject.isVisible()
    page.btn_hint.click()
    assert page.main.connection.uses_cable and "Run MTP responder" in page.hint.text()
    assert not page.btn_hint.isVisible()
    plug(page, qtbot)  # o Switch entrou no cabo: a lista aparece sozinha
    assert page.table.isVisible() and page.table.topLevelItemCount() == 5
    page.main.connection._on_cable(mtp.CableStatus(mtp.NOTHING))
    assert not page.saves and page.hint.isVisible()


def test_extrair_pela_tela(page, qtbot, tmp_path):
    plug(page, qtbot)
    assert page.main_button.text() == "Extrair todos" and not page.btn_inject.isEnabled()
    page.search.setText("kart")
    assert page.main_button.text() == "Extrair 2"
    pick(page, "Kart 8/Ana")
    assert page.main_button.text() == "Extrair" and page.btn_inject.isEnabled()
    assert page.now.text() == "Kart 8" and "3 arquivos" in page.note.text()
    page.act_extract.trigger()
    qtbot.waitUntil(lambda: not page.busy, timeout=5000)
    assert page.now.text() == "1 save extraído"
    assert on_pc(next((tmp_path / "saves" / "Kart 8").iterdir())) == KART_FILES


def test_o_filtro_solta_o_que_escondeu(page, qtbot):
    plug(page, qtbot)
    pick(page, "Kart 8/Ana")
    page.search.setText("aventura")
    assert not page.selected() and [s.owner for s in page.chosen()] == ["Léo"]


@pytest.mark.parametrize("answer, expected", [
    (-1, KART_FILES), (0, NEW), (1, {**NEW, "fantasmas/f2.dat": b"f2"}),
])
def test_injetar_pela_tela(page, qtbot, tmp_path, monkeypatch, cable, answer, expected):
    asked = []
    monkeypatch.setattr("cartucho.ui.saves_page.choose", lambda *args: asked.append(args[1:]) or answer)
    monkeypatch.setattr("cartucho.ui.saves_page.pick_items", lambda *args: [str(make(tmp_path / "novo", NEW))])
    plug(page, qtbot)
    pick(page, "Kart 8/Ana")
    page.btn_inject.click()
    qtbot.waitUntil(lambda: bool(asked) and not page.busy, timeout=5000)
    title, detail, options, _no = asked[0]
    assert title == "Trocar o save de Kart 8?" and "Ana" in detail and "fantasmas/f2.dat" in detail
    assert "outro jogo" not in detail and options == ["Trocar o save inteiro", "Manter esses arquivos"]
    assert on_switch(cable) == expected
    assert page.now.text() == ("" if answer < 0 else "Save injetado e conferido")
    assert [s.owner for s in page.selected()] == ["Ana"]  # a lista nova mantém o escolhido


def test_erro_ao_injetar_aparece_inteiro(page, qtbot, tmp_path, monkeypatch, cable):
    asked = []
    monkeypatch.setattr("cartucho.ui.saves_page.choose", lambda *args: asked.append(args[2]) or 0)
    plug(page, qtbot)
    pick(page, "Kart 8/Ana")
    cable.read_only = True
    page.compare([make(tmp_path / "x", {"outro.sav": b"1"})])
    qtbot.waitUntil(lambda: page.now.text() == "O save não foi trocado", timeout=5000)
    assert "Este save pode ser de outro jogo" in asked[0]
    assert page.now.kind == "bad" and "continua como estava" in page.note.text()
    page.compare([tmp_path / "x", tmp_path / "x"])
    qtbot.waitUntil(lambda: page.now.text() == "Nada foi trocado", timeout=5000)


def test_save_incompleto_abre_um_aviso_com_a_pasta(page, qtbot, tmp_path, monkeypatch, cable):
    asked, opened = [], []
    monkeypatch.setattr("cartucho.ui.saves_page.choose", lambda *args: asked.append(args[1:]) or 0)
    monkeypatch.setattr(page, "_show_folder", opened.append)
    plug(page, qtbot)
    pick(page, "Kart 8/Ana")
    cable.fail["f1.dat"] = 9
    page.compare([make(tmp_path / "novo", NEW)])
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)
    assert asked[1][0] == "O save pode ter ficado incompleto" and str(opened[0]) in asked[1][1]
    assert on_pc(opened[0]) == KART_FILES and page.note.toolTip() == str(opened[0])


def test_soltar_em_cima_de_um_save(page, qtbot, tmp_path, monkeypatch):
    compared = []
    monkeypatch.setattr(page, "compare", lambda paths: compared.append((page.selected()[0].owner, paths)))
    plug(page, qtbot)
    pick(page, "Kart 8/Ana")
    row = page.table.topLevelItem(0)
    page.on_drop([str(tmp_path)], page.table.visualItemRect(row).center())
    assert compared == [("Léo", [Path(tmp_path)])]


def test_uma_tela_de_cada_vez_usa_o_switch(page, qtbot, cable, monkeypatch):
    window = page.main
    plug(page, qtbot)
    window.install_page.running = True
    window.update_locks()
    assert not page.act_extract.isEnabled() and "A fila de instalação está usando" in page.note.text()
    page.act_extract.setEnabled(True)
    page.extract()
    window.files_page.refresh()  # o F5 passava por cima do botão desligado
    assert not page.busy and not window.files_page.busy
    window.install_page.running = False
    window.update_locks()
    assert page.act_extract.isEnabled() and "está usando" not in page.note.text()
    page.task = "injetando"
    window.update_locks()
    assert not window.files_page.btn_open.isEnabled() and not window.connection.method.isEnabled()
    window.install_page.start()
    assert "A tela Saves ainda está usando" in window.install_page.banner.text()
    asked = []
    monkeypatch.setattr("cartucho.ui.window.ask", lambda *args: asked.append(args[1]))
    assert not window.close() and "ainda está sendo trocado" in asked[0]
    page.task = ""
    window.update_locks()


def test_lista_que_nao_abre_deixa_tentar_de_novo(page, qtbot, cable):
    cable.broken.add(SWITCH)
    page.main.connection.method.choose("cabo")
    page.main.connection._on_cable(mtp.CableStatus(mtp.READY, SWITCH, DBI))
    page.main.go_to(2)
    qtbot.waitUntil(lambda: bool(page.problem), timeout=5000)
    assert "ocupado" in page.hint.text() and page.btn_hint.isVisible()
    cable.broken.clear()
    page.btn_hint.click()
    qtbot.waitUntil(lambda: page.loaded, timeout=5000)
    assert page.table.isVisible()
