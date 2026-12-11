from cartucho import settings
from cartucho.install import game_title, group_queue, preview_queue, InstallState
from cartucho.serve import dbi_config_line


def test_settings_ida_e_volta(tmp_path):
    path = tmp_path / "c.json"
    assert settings.load(path)["send_port"] == 5000
    settings.save({"host": "10.0.0.5", "retries": 5, "lixo": 1}, path)
    data = settings.load(path)
    assert data["host"] == "10.0.0.5" and data["retries"] == 5 and "lixo" not in data


def test_settings_ignora_tipo_errado(tmp_path):
    path = tmp_path / "c.json"
    path.write_text('{"send_port": "abc", "host": "1.2.3.4"}')
    data = settings.load(path)
    assert data["send_port"] == 5000 and data["host"] == "1.2.3.4"


def test_game_title():
    from pathlib import Path

    assert game_title(Path("Jogo Legal [0100AAAA00000000][v0].nsp")) == "Jogo Legal"
    assert game_title(Path("Jogo_Legal_UPD.nsp")) == "Jogo Legal"
    assert game_title(Path("Jogo Legal (DLC).nsp")) == "Jogo Legal"


def test_group_e_preview(tmp_path):
    files = []
    for name in ["A [0100AAAA00000000].nsp", "A [0100AAAA00000800].nsp", "B [0100BBBB00000000].nsp"]:
        f = tmp_path / name
        f.write_bytes(b"12")
        files.append(f)
    groups = group_queue(files)
    assert [(g.title, len(g.items)) for g in groups] == [("A", 2), ("B", 1)]
    state = InstallState(tmp_path / "s.json")
    state.mark_done(files[0])
    rows = preview_queue(files, state)
    assert [r.already_installed for r in rows] == [True, False, False]
    assert rows[1].item.kind == "atualização" and rows[1].size == 2


def test_dbi_config_line():
    assert dbi_config_line("192.168.0.10", 8000) == "Cartucho=ApacheHTTP|http://192.168.0.10:8000/"


def test_brand_icon_has_all_sizes(qtbot):
    from cartucho.icons import brand_icon, brand_pixmap

    icon = brand_icon()
    assert not icon.isNull()
    sizes = {s.width() for s in icon.availableSizes()}
    assert {16, 32, 48, 256} <= sizes
    image = brand_pixmap(36).toImage()
    # O canto do ladrilho é transparente e o centro (o cartucho) não.
    assert image.pixelColor(0, 0).alpha() == 0
    assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255
