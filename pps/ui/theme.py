from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

BG = "#0e1217"
PANEL = "#151a21"
PANEL2 = "#1b222b"
BORDER = "#28313d"
TEXT = "#d8dee6"
MUTED = "#8792a2"
ACCENT = "#41b8ff"
GREEN = "#22c07a"
RED = "#f0524f"
AMBER = "#f2a93b"
PURPLE = "#a78bfa"

MA_COLORS = [AMBER, PURPLE, "#2dd4bf", "#f472b6"]  # chart moving-average lines 1-4
FLAG_COLORS = {"Flagging": AMBER, "Breakout": ACCENT, "Failed": RED}
STAGE_COLORS = {"Coiled": GREEN, "Breakout": ACCENT, "Forming": AMBER, "Extended": PURPLE, "Failed": RED}

QSS = f"""
* {{ font-size: 13px; }}
QWidget {{ background: {BG}; color: {TEXT}; }}
QMainWindow::separator {{ background: {BORDER}; width: 1px; }}
QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 9px 18px; border: none;
               border-bottom: 2px solid transparent; font-weight: 600; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QPushButton {{ background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#primary {{ background: {ACCENT}; color: #04121c; border: none; font-weight: 700; }}
QPushButton#primary:hover {{ background: #6ccaff; }}
QPushButton#primary:disabled {{ background: #2b4a5e; color: #6b7f8f; }}
QPushButton:checked {{ background: {ACCENT}; color: #04121c; border: none; font-weight: 700; }}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit {{
    background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 6px; padding: 4px 8px;
    selection-background-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: {PANEL2}; border: 1px solid {BORDER}; }}
QTableView, QTableWidget {{ background: {PANEL}; alternate-background-color: #171d25; gridline-color: {BORDER};
    border: 1px solid {BORDER}; border-radius: 6px; selection-background-color: #23415a; selection-color: {TEXT}; }}
QHeaderView::section {{ background: {PANEL2}; color: {MUTED}; border: none; border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER}; padding: 5px 6px; font-weight: 600; }}
QProgressBar {{ background: {PANEL2}; border: 1px solid {BORDER}; border-radius: 5px; height: 10px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 5px; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 14px; padding: 10px; background: {PANEL}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {ACCENT}; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#h1 {{ font-size: 18px; font-weight: 800; }}
QFrame#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; }}
QScrollArea {{ border: none; }}
QSplitter::handle {{ background: {BORDER}; }}
QToolTip {{ background: {PANEL2}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
QCheckBox {{ background: transparent; spacing: 6px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #4a5666; border-radius: 4px; background: {PANEL2}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QGroupBox QLabel, QFrame#card QLabel {{ background: transparent; }}
QScrollBar:vertical {{ background: {BG}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: {BG}; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in [(QPalette.Window, BG), (QPalette.WindowText, TEXT), (QPalette.Base, PANEL),
                      (QPalette.AlternateBase, "#171d25"), (QPalette.Text, TEXT), (QPalette.Button, PANEL2),
                      (QPalette.ButtonText, TEXT), (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, "#04121c"),
                      (QPalette.ToolTipBase, PANEL2), (QPalette.ToolTipText, TEXT)]:
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(QSS)
