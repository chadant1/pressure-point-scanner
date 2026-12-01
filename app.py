"""Pressure Point Scanner - desktop entry point.

    python app.py                  # live data
    python app.py --demo           # synthetic offline data to explore the UI
    python app.py --selftest FILE  # check the (frozen) app's dependencies, write a report, exit
"""
import os
import sys
import traceback

from pps.config import APP_DIR, APP_NAME, APP_VERSION, LOG_FILE, resource_path


def _setup_logging():
    """A windowed .exe has no console: send output to a log file instead of nowhere."""
    if getattr(sys, "frozen", False) or sys.stdout is None or sys.stderr is None:
        try:
            APP_DIR.mkdir(parents=True, exist_ok=True)
            if LOG_FILE.exists() and LOG_FILE.stat().st_size > 2_000_000:
                LOG_FILE.unlink()
            fh = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
            sys.stdout = sys.stderr = fh
        except Exception:
            sys.stdout = sys.stderr = open(os.devnull, "w")


def selftest(path: str) -> int:
    """Import everything the frozen build needs and run an offline scan. Used by the CI build."""
    lines, ok = [], True

    def check(label, fn):
        nonlocal ok
        try:
            fn()
            lines.append(f"OK    {label}")
        except Exception as ex:
            ok = False
            lines.append(f"FAIL  {label}: {ex!r}")

    def scan():
        from pps import scanner
        from pps.config import ScanSettings
        from pps.demo import demo_universe
        px, sec = demo_universe()
        assert len(scanner.scan(px, sec, ScanSettings())) >= 3

    def html():
        import io

        import pandas as pd
        t = pd.read_html(io.StringIO("<table><tr><th>Symbol</th></tr><tr><td>AAPL</td></tr></table>"))
        assert t[0].iloc[0, 0] == "AAPL"

    def assets():
        assert resource_path("assets/app.ico").exists() and resource_path("assets/app.png").exists()

    check("yfinance + curl_cffi", lambda: (__import__("yfinance"), __import__("curl_cffi")))
    check("requests + certifi", lambda: (__import__("requests"), __import__("certifi")))
    check("pandas.read_html (lxml)", html)
    check("pyqtgraph + PySide6", lambda: (__import__("pyqtgraph"), __import__("PySide6.QtWidgets")))
    check("user interface modules", lambda: __import__("pps.ui.main_window"))
    check("bundled icon", assets)
    check("offline demo scan", scan)
    lines.insert(0, f"{APP_NAME} {APP_VERSION} self-test: {'PASS' if ok else 'FAIL'}")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def main():
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else "selftest.txt"
        sys.exit(selftest(out))

    _setup_logging()
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from pps.config import ScanSettings
    from pps.identity import has_identity
    from pps.ui import theme
    from pps.ui.identity_dialog import IdentityDialog
    from pps.ui.main_window import MainWindow
    from pps.ui.state import AppState

    if sys.platform == "win32":  # own taskbar icon instead of the generic Python one
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PressurePointScanner")
        except Exception:
            pass

    demo = "--demo" in sys.argv
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(resource_path("assets/app.ico"))))
    theme.apply(app)

    def excepthook(etype, value, tb):
        msg = "".join(traceback.format_exception(etype, value, tb))
        print(msg, file=sys.stderr)
        QMessageBox.critical(None, APP_NAME, f"Something went wrong:\n\n{value}\n\nDetails were saved to:\n{LOG_FILE}")

    sys.excepthook = excepthook

    if not demo and not has_identity():
        IdentityDialog(allow_skip=True).exec()

    win = MainWindow(AppState(settings=ScanSettings.load(), demo=demo))
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
