"""One tab per bullish pattern type (pennant, falling wedge, ascending triangle, symmetrical triangle,
cup & handle, inverse head & shoulders, double bottom). The tabs share this class."""
from __future__ import annotations

from datetime import datetime

import pandas as pd
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from ..patterns import KINDS, Pattern
from . import theme
from .chart import StockChart
from .state import AppState
from .widgets import NumItem, psi_color

SHORT = {"pennant": "Pennant", "wedge": "Wedge", "ascending": "Asc. triangle", "symmetrical": "Sym. triangle",
         "cup": "Cup & handle",
         "ihs": "Inv. H&S", "double": "Double bottom"}
TAB_TITLES = {"pennant": "Bull Pennants", "wedge": "Bull Wedges", "ascending": "Asc. Triangles", "symmetrical": "Sym. Triangles",
              "cup": "Cup & Handle", "ihs": "Inv. Head & Shoulders", "double": "Double Bottoms"}
DESCRIPTIONS = {
    "pennant": "A fast flagpole advance, then a short pause whose highs fall and lows hold or rise, so the range "
               "narrows to a point. Buy above the upper line; the target is the pole's height added on.",
    "wedge": "A bull (falling) wedge: two falling trendlines that converge, with the upper one falling faster, so "
             "sellers lose momentum. Buy above the upper line; the target is the top of the wedge.",
    "ascending": "A flat ceiling tested at least twice while the swing lows keep rising: buyers step in higher each "
                 "time. Buy above the ceiling; the target is the triangle's height added on.",
    "symmetrical": "After an advance, the highs fall and the lows rise so the range squeezes toward a point, each line "
                   "touched at least twice, with price in the upper part. Buy above the upper line; the target is the "
                   "triangle's height added on.",
    "cup": "A rounded, U-shaped base between two similar highs after an advance, then a short, shallow handle on "
           "lighter volume. Buy above the handle; the target is the cup's depth added on.",
    "ihs": "Three lows after a decline, the middle one (the head) deepest, with a neckline across the rallies "
           "between them. Buy above the neckline; the target is the head-to-neckline height added on.",
    "double": "Two similar lows after a decline with a 12%+ rally between them. Buy above the middle peak; the "
              "target is the pattern's height added on.",
}
COLUMNS = ["Ticker", "Stage", "Score", "Also", "ADR%", "Price", "Trigger", "Stop", "Risk", "To Trig.", "Target",
           "Height", "Bars", "RS", "Sector"]
TIPS = {
    "Stage": "Forming = still inside the pattern · Breakout = closed above the trigger in the last 3 sessions "
             "and still holding",
    "Score": "0-100: shape quality 40, closeness to the trigger 20, quiet recent volume 15, trend 15, tight stop 10",
    "Also": "Other patterns the same stock is in right now (PP = pressure point)",
    "Risk": "Distance from the trigger to the stop",
    "To Trig.": "% the stock must rise to hit the trigger (negative = already above)",
    "Target": "Measured-move target",
    "Height": "Pattern height as % of the breakout level",
    "Bars": "Length of the pattern in trading days",
}


def other_patterns(state: AppState) -> dict[str, list[str]]:
    """ticker -> short names of every pattern it's in, from the last scan."""
    tags: dict[str, list[str]] = {}
    for x in state.setups:
        tags.setdefault(x.ticker, []).append("PP")
    for f in state.flags:
        tags.setdefault(f.ticker, []).append("Flag")
    for kind, lst in state.patterns.items():
        for p in lst:
            tags.setdefault(p.ticker, []).append(SHORT[kind])
    return tags


class PatternTab(QWidget):
    scan_requested = Signal()
    universe_changed = Signal(int)

    def __init__(self, state: AppState, kind: str, universes: list[str], parent=None):
        super().__init__(parent)
        self.state = state
        self.kind = kind
        self._rows: list[Pattern] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Universe"))
        self.universe = QComboBox()
        self.universe.addItems(universes)
        self.universe.setMinimumWidth(190)
        self.universe.currentIndexChanged.connect(self.universe_changed.emit)
        bar.addWidget(self.universe)
        self.btn = QPushButton("Scan")
        self.btn.setObjectName("primary")
        self.btn.setToolTip("Runs the normal scan; it finds every pattern type in one pass")
        self.btn.clicked.connect(self.scan_requested.emit)
        bar.addWidget(self.btn)
        bar.addStretch(1)
        bar.addWidget(QLabel("Stage"))
        self.stage = QComboBox()
        self.stage.addItems(["All", "Forming", "Breakout"])
        self.stage.currentIndexChanged.connect(self.refresh_table)
        bar.addWidget(self.stage)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter ticker / sector…")
        self.search.setFixedWidth(170)
        self.search.textChanged.connect(self.refresh_table)
        bar.addWidget(self.search)
        b = QPushButton("Export CSV")
        b.clicked.connect(self.export_csv)
        bar.addWidget(b)
        root.addLayout(bar)

        desc = QLabel(f"<b>{KINDS[kind]}</b> &nbsp;<span style='color:{theme.MUTED}'>{DESCRIPTIONS[kind]}</span>")
        desc.setWordWrap(True)
        root.addWidget(desc)
        prog = QHBoxLayout()
        self.status = QLabel("Click Scan. Every pattern type is found in the same pass.")
        self.status.setObjectName("muted")
        prog.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setRange(0, 1)
        prog.addWidget(self.progress, 1)
        root.addLayout(prog)

        split = QSplitter(Qt.Horizontal)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        for i, c in enumerate(COLUMNS):
            if c in TIPS:
                self.table.horizontalHeaderItem(i).setToolTip(TIPS[c])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        self.table.setSortingEnabled(True)
        self.table.setShowGrid(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeToContents)
        hh.setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.on_select)
        self._user_sorted = False
        hh.sectionClicked.connect(lambda _i: setattr(self, "_user_sorted", True))
        split.addWidget(self.table)

        right = QSplitter(Qt.Vertical)
        self.chart = StockChart()
        right.addWidget(self.chart)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)
        self.grid = QGridLayout()
        self.grid.setVerticalSpacing(4)
        self.grid.setHorizontalSpacing(18)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(3, 1)
        cl.addLayout(self.grid)
        self.notes = QLabel("")
        self.notes.setWordWrap(True)
        self.notes.setTextFormat(Qt.RichText)
        cl.addWidget(self.notes)
        right.addWidget(card)
        right.setSizes([560, 230])
        split.addWidget(right)
        split.setSizes([820, 720])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def set_busy(self, busy: bool):
        self.btn.setEnabled(not busy)
        self.universe.setEnabled(not busy)

    def on_progress(self, i: int, n: int, msg: str):
        self.progress.setRange(0, max(n, 1))
        self.progress.setValue(i)
        self.status.setText(msg)

    def set_universe_index(self, i: int):
        if self.universe.currentIndex() != i:
            self.universe.blockSignals(True)
            self.universe.setCurrentIndex(i)
            self.universe.blockSignals(False)

    def items(self) -> list[Pattern]:
        return self.state.patterns.get(self.kind, [])

    def render(self):
        lst = self.items()
        if self.state.prices:
            nb = sum(p.stage == "Breakout" for p in lst)
            self.status.setText(f"{datetime.now():%H:%M} · {self.state.universe_name}: {len(lst)} "
                                f"{KINDS[self.kind].lower()} pattern(s), {nb} breaking out, in "
                                f"{len(self.state.prices)} symbols")
        self.refresh_table()
        if self.table.rowCount() and not self.table.selectedItems():
            self.table.selectRow(0)

    def _filtered(self) -> list[Pattern]:
        st = self.stage.currentText()
        q = self.search.text().strip().upper()
        return [p for p in self.items() if (st == "All" or p.stage == st) and self.state.adr_ok(p.adr_pct)
                and (not q or q in p.ticker or q in p.sector.upper())]

    def refresh_table(self):
        cur = self._current()
        rows = self._filtered()
        self._rows = rows
        tags = other_patterns(self.state)
        me = SHORT[self.kind]
        t = self.table
        t.setSortingEnabled(False)
        t.clearContents()
        t.setRowCount(len(rows))
        bold = QFont()
        bold.setBold(True)
        for r, p in enumerate(rows):
            def put(col, item):
                item.setData(Qt.UserRole, p.ticker)
                t.setItem(r, COLUMNS.index(col), item)
            it = QTableWidgetItem(p.ticker)
            it.setFont(bold)
            put("Ticker", it)
            it = QTableWidgetItem(p.stage)
            it.setForeground(QColor(theme.ACCENT if p.stage == "Breakout" else theme.AMBER))
            it.setFont(bold)
            put("Stage", it)
            it = NumItem(p.score, f"{p.score:.0f}")
            it.setForeground(QColor(psi_color(p.score)))
            it.setFont(bold)
            put("Score", it)
            also = [x for x in tags.get(p.ticker, []) if x != me]
            it = QTableWidgetItem(", ".join(also))
            if "PP" in also or "Flag" in also:
                it.setForeground(QColor(theme.GREEN))
            put("Also", it)
            put("ADR%", NumItem(p.adr_pct, "" if p.adr_pct != p.adr_pct else f"{p.adr_pct:.1f}%"))
            put("Price", NumItem(p.price, f"{p.price:.2f}"))
            put("Trigger", NumItem(p.buy_trigger, f"{p.buy_trigger:.2f}"))
            put("Stop", NumItem(p.stop, f"{p.stop:.2f}"))
            put("Risk", NumItem(p.risk_pct, f"{p.risk_pct:.1f}%"))
            put("To Trig.", NumItem(p.dist_to_trigger_pct, f"{p.dist_to_trigger_pct:+.1f}%"))
            put("Target", NumItem(p.target, f"{p.target:.2f}"))
            put("Height", NumItem(p.height_pct, f"{p.height_pct:.0f}%"))
            put("Bars", NumItem(p.bars, f"{p.bars}"))
            put("RS", NumItem(p.rs_rating, f"{p.rs_rating:.0f}"))
            put("Sector", QTableWidgetItem(p.sector))
        t.setSortingEnabled(True)
        hdr = t.horizontalHeader()
        if not self._user_sorted:
            t.sortItems(COLUMNS.index("Score"), Qt.DescendingOrder)
        else:
            t.sortItems(hdr.sortIndicatorSection(), hdr.sortIndicatorOrder())
        if cur:
            for i in range(t.rowCount()):
                it = t.item(i, 0)
                if it and it.text() == cur:
                    t.selectRow(i)
                    break

    def _current(self) -> str | None:
        it = self.table.currentItem()
        return it.data(Qt.UserRole) if it else None

    def on_select(self):
        tk = self._current()
        p = next((x for x in self.items() if x.ticker == tk), None) if tk else None
        df = self.state.prices.get(tk) if tk else None
        if p is None or df is None:
            return
        self.chart.plot_pattern(tk, df, p, self.state.settings.ema_period)
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()
        rows = [("Buy trigger", f"<span style='color:{theme.GREEN}'>{p.buy_trigger:.2f}</span>"),
                ("Stop", f"<span style='color:{theme.RED}'>{p.stop:.2f}</span>  (−{p.risk_pct:.1f}%)"),
                ("Target", f"{p.target:.2f}  (+{(p.target / p.buy_trigger - 1) * 100:.1f}%, {p.reward_risk:.1f}R)"),
                ("ADR%", "—" if not p.adr_pct == p.adr_pct or p.adr_pct <= 0
                 else f"{p.adr_pct:.1f}%  (stop = {p.risk_pct / p.adr_pct:.1f} ADR)")]
        rows += list(p.metrics.items())
        half = (len(rows) + 1) // 2
        for i, (k, v) in enumerate(rows):
            a = QLabel(k)
            a.setObjectName("muted")
            b = QLabel(v)
            b.setTextFormat(Qt.RichText)
            b.setStyleSheet("font-weight:600")
            b.setWordWrap(True)
            self.grid.addWidget(a, i % half, (i // half) * 2)
            self.grid.addWidget(b, i % half, (i // half) * 2 + 1)
        also = [x for x in other_patterns(self.state).get(tk, []) if x != SHORT[self.kind]]
        m = theme.MUTED
        notes = [f"• {n}" for n in p.notes] or [f"<span style='color:{m}'>No warnings.</span>"]
        if also:
            notes.append(f"<span style='color:{theme.GREEN}'>Also: {', '.join(also)}</span>")
        self.notes.setText("<b>Notes</b>&nbsp; " + " &nbsp;".join(notes))

    def export_csv(self):
        rows = self._filtered()
        if not rows:
            return
        path, _ = QFileDialog.getSaveFileName(self, f"Export {KINDS[self.kind]}",
                                              f"{self.kind}_{datetime.now():%Y%m%d_%H%M}.csv", "CSV (*.csv)")
        if not path:
            return
        tags = other_patterns(self.state)
        pd.DataFrame([{
            "Ticker": p.ticker, "Pattern": p.name, "Stage": p.stage, "Score": p.score, "Price": round(p.price, 2),
            "Buy Trigger": round(p.buy_trigger, 2), "Stop": round(p.stop, 2), "Risk %": round(p.risk_pct, 2),
            "To Trigger %": round(p.dist_to_trigger_pct, 2), "Target": round(p.target, 2),
            "Height %": round(p.height_pct, 1), "Bars": p.bars, "ADR %": round(p.adr_pct, 2), "RS": p.rs_rating,
            "Also": ", ".join(x for x in tags.get(p.ticker, []) if x != SHORT[self.kind]), "Sector": p.sector,
            **p.metrics, "Notes": "; ".join(p.notes)} for p in rows]).to_csv(path, index=False)
        self.status.setText(f"Exported to {path}")
