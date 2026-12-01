"""Build a standalone, double-clickable app with PyInstaller.

    pip install pyinstaller
    python build_app.py

Output: dist/PressurePointScanner/ (Windows: PressurePointScanner.exe inside it;
macOS: dist/PressurePointScanner.app). Build on the OS you want to run it on.
"""
import PyInstaller.__main__

PyInstaller.__main__.run([
    "app.py",
    "--name=PressurePointScanner",
    "--windowed",
    "--noconfirm",
    "--collect-data=yfinance",
    "--exclude-module=matplotlib",
    "--exclude-module=tkinter",
    "--exclude-module=pyqtgraph.examples",
])
