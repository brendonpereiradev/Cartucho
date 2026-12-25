"""Abre a janela do Cartucho (PySide6 / Qt). As telas ficam em ``ui/``."""

from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtCore import QLibraryInfo, QTranslator
from PySide6.QtWidgets import QApplication

from .icons import brand_icon
from .single import already_open
from .ui.theme import STYLE, dark_palette, font, load_fonts
from .ui.window import MainWindow

__all__ = ["MainWindow", "create_app", "main"]


def create_app(argv: Optional[list[str]] = None) -> QApplication:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("Cartucho")
    app.setWindowIcon(brand_icon())
    app.setStyle("Fusion")
    # Os botões e menus do próprio Qt (OK, Cancelar, Copiar) também em português.
    translator = QTranslator(app)
    if translator.load("qtbase_pt_BR", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    load_fonts()
    app.setPalette(dark_palette())
    app.setFont(font(13))
    app.setStyleSheet(STYLE)
    return app


def main() -> int:
    if sys.platform == "win32":
        # Faz o Windows usar o ícone do Cartucho na barra de tarefas, e não o do Python.
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Cartucho.App")
        except (AttributeError, OSError):
            pass
    if already_open():
        return 0
    app = create_app()
    window = MainWindow()
    window.show()
    window.start_update_check()
    window.connection.test_at_start()
    return app.exec()
