import json
import threading

from cartucho import settings
from cartucho.files import write_json
from cartucho.install import game_title, group_queue, InstallState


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


def test_group_e_estado(tmp_path):
    files = []
    for name in ["A [0100AAAA00000000].nsp", "A [0100AAAA00000800].nsp", "B [0100BBBB00000000].nsp"]:
        f = tmp_path / name
        f.write_bytes(b"12")
        files.append(f)
    groups = group_queue(files)
    assert [(g.title, len(g.items)) for g in groups] == [("A", 2), ("B", 1)]
    state = InstallState(tmp_path / "s.json")
    state.mark_done(files[0])
    assert [state.is_done(f) for f in files] == [True, False, False]
    assert state.is_done(files[0], size=2) and not state.is_done(files[0], size=3)
    assert groups[0].items[1].kind == "atualização"
    state.forget(files[:1])
    assert not InstallState(state.path).is_done(files[0])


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


def test_grava_mesmo_com_alguem_lendo(tmp_path):
    """No Windows, trocar um arquivo que está aberto falha: um jogo instalado sumia da lista."""
    path = tmp_path / "instalados.json"
    assert write_json(path, {"antes": 1})
    reading = path.open(encoding="utf-8")
    threading.Timer(0.1, reading.close).start()
    assert write_json(path, {"depois": 2})
    assert json.loads(path.read_text(encoding="utf-8")) == {"depois": 2}
