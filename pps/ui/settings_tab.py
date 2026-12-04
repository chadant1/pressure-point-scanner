from __future__ import annotations

from dataclasses import fields

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget)

from ..config import APP_DIR, SETTING_CHOICES, SETTING_GROUPS, WATCHLIST_FILE, ScanSettings
from .state import AppState


class SettingsTab(QWidget):
    saved = Signal()

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.editors = {}
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)

        top = QHBoxLayout()
        h = QLabel("Scanner parameters")
        h.setObjectName("h1")
        top.addWidget(h)
        top.addStretch(1)
        self.msg = QLabel("")
        self.msg.setObjectName("muted")
        top.addWidget(self.msg)
        b = QPushButton("Restore defaults")
        b.clicked.connect(self.restore)
        top.addWidget(b)
        b = QPushButton("Save settings")
        b.setObjectName("primary")
        b.clicked.connect(self.save)
        top.addWidget(b)
        outer.addLayout(top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setHorizontalSpacing(14)
        types = {f.name: f.type for f in fields(ScanSettings)}
        for gi, (title, items) in enumerate(SETTING_GROUPS):
            box = QGroupBox(title.replace("&", "&&"))
            form = QFormLayout(box)
            form.setLabelAlignment(Qt.AlignLeft)
            for key, label in items:
                t = types[key]
                if key in SETTING_CHOICES:
                    ed = QComboBox()
                    for val, text in SETTING_CHOICES[key]:
                        ed.addItem(text, val)
                elif t in ("bool", bool):
                    ed = QCheckBox()
                elif t in ("int", int):
                    ed = QSpinBox()
                    ed.setRange(0, 10_000_000)
                elif t in ("float", float):
                    ed = QDoubleSpinBox()
                    ed.setRange(0, 1e9)
                    ed.setDecimals(2)
                    ed.setSingleStep(0.5)
                else:
                    ed = QLineEdit()
                    ed.setMinimumWidth(260)
                self.editors[key] = ed
                form.addRow(label.replace("&", "&&"), ed)  # a single & is a Qt shortcut marker
            grid.addWidget(box, gi // 2, gi % 2)

        idb = QGroupBox("SEC identity")
        il = QHBoxLayout(idb)
        self.id_label = QLabel()
        self.id_label.setWordWrap(True)
        il.addWidget(self.id_label, 1)
        chg = QPushButton("Change…")
        chg.clicked.connect(self._change_identity)
        il.addWidget(chg)
        self._show_identity()
        r0 = (len(SETTING_GROUPS) + 1) // 2

        wl = QGroupBox("My Watchlist  (one ticker per line; optional ', Sector')")
        v = QVBoxLayout(wl)
        self.watch = QPlainTextEdit()
        self.watch.setPlaceholderText("NVDA\nCELH, Consumer Staples\n# comments are ignored")
        self.watch.setMinimumHeight(160)
        v.addWidget(self.watch)
        note = QLabel(f"Settings and cache are stored in {APP_DIR}")
        note.setObjectName("muted")
        v.addWidget(note)
        grid.addWidget(idb, r0, 0, 1, 2)
        grid.addWidget(wl, r0 + 1, 0, 1, 2)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        self.load(state.settings)
        if WATCHLIST_FILE.exists():
            self.watch.setPlainText(WATCHLIST_FILE.read_text())

    def _show_identity(self):
        from ..identity import identity_problem, load_identity
        name, email = load_identity()
        if identity_problem(name, email):
            self.id_label.setText("Not set. The SEC requires your name and email for the insider-buying check.")
        else:
            self.id_label.setText(f"<b>{name}</b> &lt;{email}&gt; — sent only to sec.gov, saved only on this computer.")

    def _change_identity(self):
        from .identity_dialog import IdentityDialog
        IdentityDialog(self, allow_skip=True).exec()
        self._show_identity()

    def load(self, s: ScanSettings):
        for k, ed in self.editors.items():
            v = getattr(s, k)
            if isinstance(ed, QComboBox):
                i = ed.findData(str(v).upper())
                ed.setCurrentIndex(max(i, 0))
            elif isinstance(ed, QCheckBox):
                ed.setChecked(bool(v))
            elif isinstance(ed, (QSpinBox, QDoubleSpinBox)):
                ed.setValue(v)
            else:
                ed.setText(str(v))

    def save(self):
        s = self.state.settings
        for k, ed in self.editors.items():
            if isinstance(ed, QComboBox):
                setattr(s, k, ed.currentData())
            elif isinstance(ed, QCheckBox):
                setattr(s, k, ed.isChecked())
            elif isinstance(ed, (QSpinBox, QDoubleSpinBox)):
                setattr(s, k, type(getattr(s, k))(ed.value()))
            else:
                setattr(s, k, ed.text().strip())
        s.save()
        APP_DIR.mkdir(parents=True, exist_ok=True)
        WATCHLIST_FILE.write_text(self.watch.toPlainText())
        self.msg.setText("Saved. Re-run the scan to apply scan settings; charts update now.")
        self.saved.emit()

    def restore(self):
        self.load(ScanSettings())
        self.msg.setText("Defaults loaded — click Save to keep them.")
