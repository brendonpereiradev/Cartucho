# Gera o Cartucho.exe: pyinstaller --noconfirm packaging/Cartucho.spec
#
# O .exe é um arquivo só e se abre numa pasta temporária a cada vez que
# começa. Por isso vale tirar o que a janela não usa: o OpenGL por software
# (sozinho, 20 MB), a rede do Qt, formatos de imagem e traduções que não são
# as do português.
from pathlib import Path

ROOT = Path(SPECPATH).parent
UNUSED_FILES = (
    "opengl32sw", "qdirect2d", "qt6network", "qt6pdf", "qt6svgwidgets", "qoffscreen", "qminimal",
    "qtiff", "qwebp", "qjpeg", "qgif", "qicns", "qtga", "qwbmp", "qpdf",
)


def used(name: str) -> bool:
    path = Path(name.lower())
    if path.suffix == ".qm":
        return path.stem == "qtbase_pt_br"
    if "tls" in path.parts or "networkinformation" in path.parts:
        return False
    return not path.name.startswith(UNUSED_FILES)


a = Analysis(
    [str(ROOT / "packaging" / "cartucho_app.py")],
    pathex=[str(ROOT / "src")],
    datas=[(str(ROOT / "src" / "cartucho" / folder), f"cartucho/{folder}") for folder in ("fonts", "sounds")],
    excludes=["PySide6.QtNetwork", "tkinter", "unittest", "pydoc"],
)
a.binaries = [entry for entry in a.binaries if used(entry[0])]
a.datas = [entry for entry in a.datas if used(entry[0])]

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    a.binaries,
    a.datas,
    name="Cartucho",
    icon=str(ROOT / "packaging" / "cartucho.ico"),
    console=False,
    upx=False,
)
