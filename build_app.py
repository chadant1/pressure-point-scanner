"""Build the standalone app with PyInstaller (used by Build_EXE.bat and the GitHub build).

    pip install -r requirements.txt pyinstaller
    python build_app.py

Output: dist/PressurePointScanner/  (PressurePointScanner.exe on Windows, plus its _internal folder).
A folder build starts in about a second; a single-file build would unpack ~150 MB on every launch.
"""
import os

import PyInstaller.__main__

sep = os.pathsep  # ';' on Windows, ':' elsewhere
icon = os.path.join("assets", "app.ico")

PyInstaller.__main__.run([
    "app.py",
    "--name=PressurePointScanner",
    "--windowed",
    "--noconfirm",
    "--clean",
    f"--icon={icon}",
    f"--add-data=assets{sep}assets",
    "--collect-all=curl_cffi",      # yfinance's HTTP client ships native libraries
    "--collect-data=certifi",
    "--hidden-import=lxml.etree",   # pandas.read_html loads lxml lazily
    "--hidden-import=lxml.html",
    "--exclude-module=matplotlib",
    "--exclude-module=tkinter",
    "--exclude-module=PyQt5",
    "--exclude-module=PyQt6",
    "--exclude-module=pyqtgraph.examples",
    "--exclude-module=pyqtgraph.opengl",
    "--exclude-module=scipy",
    "--exclude-module=sklearn",
    "--exclude-module=IPython",
    "--exclude-module=pytest",
])
