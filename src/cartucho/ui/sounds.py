"""Sons curtos para o que vale notar sem olhar a janela.

Só no Windows, que toca um .wav sem precisar de mais nada. Quem gera os
arquivos é ``packaging/gerar_sons.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

if sys.platform == "win32":
    import winsound

FOLDER = Path(__file__).resolve().parent.parent / "sounds"
NAMES = ("tap", "add", "start", "connect", "disconnect", "done", "attention")


class Sounds:
    def __init__(self, on: bool = True):
        self.on = on

    def play(self, name: str) -> None:
        """Toca sem esperar. O som novo corta o anterior, para nunca virar bagunça."""
        if self.on and sys.platform == "win32" and QApplication.platformName() == "windows":
            try:
                winsound.PlaySound(
                    str(FOLDER / f"{name}.wav"), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
                )
            except RuntimeError:
                pass  # sem placa de som, ou ocupada: a janela continua igual
