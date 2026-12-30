"""Launch the PySide6 desktop interface."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from nfrenamer.ui.main_window import MainWindow


def main() -> int:
    application = QApplication(sys.argv)
    application.setApplicationName("NF Renamer")
    window = MainWindow()
    window.show()
    return application.exec()
