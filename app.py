"""Pressure Point Scanner - desktop entry point.

    python app.py            # live data
    python app.py --demo     # synthetic offline data to explore the UI
"""
import sys

from PySide6.QtWidgets import QApplication

from pps.config import APP_NAME, ScanSettings
from pps.ui import theme
from pps.ui.main_window import MainWindow
from pps.ui.state import AppState


def main():
    demo = "--demo" in sys.argv
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    theme.apply(app)
    win = MainWindow(AppState(settings=ScanSettings.load(), demo=demo))
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
