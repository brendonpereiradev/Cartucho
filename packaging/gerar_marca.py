"""Gera as marcas do Cartucho (SVG, PNG e ICO).

Uso: python packaging/gerar_marca.py
Só precisa do PySide6. O desenho da logo fica em ``src/cartucho/icons.py``.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from PySide6.QtCore import QBuffer, QByteArray  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402

from cartucho import icons  # noqa: E402
from cartucho.gui import create_app  # noqa: E402

BRAND = REPO / "docs/brand"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def png(image: QPixmap) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def ico(blobs: dict[int, bytes]) -> bytes:
    """Cada tamanho com o seu desenho (reduzir o maior deixaria os pequenos borrados)."""
    offset = 6 + 16 * len(blobs)
    head = struct.pack("<HHH", 0, 1, len(blobs))
    for size, blob in blobs.items():
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    return head + b"".join(blobs.values())


def main() -> None:
    app = create_app([])
    BRAND.mkdir(parents=True, exist_ok=True)
    for name, svg in (("", icons.BRAND_SVG), ("-small", icons.BRAND_SMALL_SVG), ("-tiny", icons.BRAND_TINY_SVG)):
        (BRAND / f"cartucho-mark{name}.svg").write_text(svg + "\n", encoding="utf-8", newline="\n")
    pictures = {size: png(icons._render(icons._brand_svg(size), size)) for size in ICO_SIZES}
    (BRAND / "cartucho-mark-256.png").write_bytes(pictures[256])
    (REPO / "packaging/cartucho.ico").write_bytes(ico(pictures))
    del app


if __name__ == "__main__":
    main()
