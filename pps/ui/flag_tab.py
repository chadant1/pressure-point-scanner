"""Bull Flags tab: stocks in a bull-flag pattern, and how they overlap with pressure points."""
from __future__ import annotations

from datetime import datetime

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import scanner
from ..flag import Flag
from . import theme
from .chart import StockChart
from .state import AppState
from .widgets import NumItem, psi_color

COLUMNS = ["Ticker", "Stage", "Score", "Pressure Pt", "ADR%", "Price", "Trigger", "Stop", "Risk", "To Trig.",
           "Pole", "Flag", "Retrace", "Flag Vol", "RS", "Sector"]
TIPS = {
    "Stage": "Flagging = still inside the flag · Breakout = cleared the flag high in the last few sessions · "
             "Failed = broke out, then closed back inside or below the flag",
    "Score": "Flag quality 0-100: pole strength and volume, shallow and quiet flag, closeness to the trigger, trend",
    "Trigger": "Buy-stop just above the flag's high",
    "Stop": "Just under the flag's low",
    "Risk": "Distance from trigger to stop",
    "To Trig.": "% the stock must rise to hit the trigger (negative = already above)",
    "Pole": "Size of the flagpole advance and how many bars it took",
    "Flag": "Length of the flag in bars",
    "Retrace": "Share of the pole the flag gave back (lower = tighter flag)",
    "Flag Vol": "Average flag volume ÷ average pole volume (lower = quieter pause)",
    "ADR%": "Average Daily Range %: average (High ÷ Low − 1) over the last 20 bars",
    "RS": "Relative-strength rating 1-99 vs the scanned universe",
    "Pressure Pt": "The stage and PSI if the same stock is also a pressure point in the last scan",
}


def _median(vals) -> float:
    v = [x for x in vals if x == x]
    return float(np.median(v)) if v else float("nan")


def _pct(a: int, b: int) -> str:
    return f"{a / b * 100:.0f}%" if b else "—"


class StatCard(QFrame):
    def __init__(self, title: str, tip: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        t = QLabel(title.upper())
        t.setStyleSheet(f"color:{theme.MUTED};font-size:10px;font-weight:700;letter-spacing:1px")
        self.value = QLabel("—")
        self.value.setStyleSheet("font-size:18px;font-weight:800")
        self.sub = QLabel("")
        self.sub.setObjectName("muted")
        self.sub.setStyleSheet(f"color:{theme.MUTED};font-size:11px")
        self.sub.setWordWrap(True)
        t.setWordWrap(True)
        for w in (t, self.value, self.sub):
            lay.addWidget(w)
        if tip:
            self.setToolTip(tip)

    def set(self, value: str, sub: str = "", color: str | None = None):
        self.value.setText(value)
        self.value.setStyleSheet(f"font-size:18px;font-weight:800;color:{color or theme.TEXT}")
        self.sub.setText(sub)


class FlagTab(QWidget):
    scan_requested = Signal()
    universe_changed = Signal(int)

    def __init__(self, state: AppState, universes: list[str], parent=None):
        super().__init__(parent)
        self.state = state
        self._rows: list[Flag] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("Universe"))
        self.universe = QComboBox()
        self.universe.addItems(universes)
        self.universe.setMinimumWidth(200)
        self.universe.currentIndexChanged.connect(self.universe_changed.emit)
        bar.addWidget(self.universe)
        self.btn_scan = QPushButton("Scan for Bull Flags")
        self.btn_scan.setObjectName("primary")
        self.btn_scan.setToolTip("Runs the same scan as the Pressure Points tab: one download finds both patterns")
        self.btn_scan.clicked.connect(self.scan_requested.emit)
        bar.addWidget(self.btn_scan)
        bar.addStretch(1)
        bar.addWidget(QLabel("Stage"))
        self.stage = QComboBox()
        self.stage.addItems(["All", "Flagging", "Breakout", "Failed"])
        self.stage.currentIndexChanged.connect(self.refresh_table)
        bar.addWidget(self.stage)
        self.only_pp = QCheckBox("Only pressure points too")
        self.only_pp.toggled.connect(self.refresh_table)
        bar.addWidget(self.only_pp)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter ticker / sector…")
        self.search.setFixedWidth(170)
        self.search.textChanged.connect(self.refresh_table)
        bar.addWidget(self.search)
        self.btn_export = QPushButton("Export CSV")
        self.btn_export.clicked.connect(self.export_csv)
        bar.addWidget(self.btn_export)
        root.addLayout(bar)

        prog = QHBoxLayout()
        self.status = QLabel("Click Scan. Bull flags and pressure points are found in the same pass.")
        self.status.setObjectName("muted")
        prog.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setRange(0, 1)
        prog.addWidget(self.progress, 1)
        root.addLayout(prog)

        # ---- overlap / correlation strip ------------------------------------
        strip = QHBoxLayout()
        strip.setSpacing(8)
        self.c_flags = StatCard("Bull flags", "Stocks in the scanned universe that are in a bull flag now")
        self.c_overlap = StatCard("Flags that are also pressure points",
                                  "How many of the bull flags the pressure-point scan also found")
        self.c_pp = StatCard("Pressure points that are flagging",
                             "How many pressure points are also in a bull flag")
        self.c_lift = StatCard("Overlap vs chance",
                               "How much more often a pressure point is in a bull flag than a random stock from the "
                               "same universe. 1.0x = no relationship; above 1 = the patterns tend to appear together")
        self.c_adr = StatCard("Median ADR%", "Median Average Daily Range %: bull flags · pressure points · whole universe")
        for c in (self.c_flags, self.c_overlap, self.c_pp, self.c_lift, self.c_adr):
            strip.addWidget(c, 1)
        root.addLayout(strip)

        # ---- table + chart --------------------------------------------------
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
        right.addWidget(self._details())
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 1)
        right.setSizes([560, 220])
        split.addWidget(right)
        split.setSizes([820, 720])
        root.addWidget(split, 1)

    def _details(self) -> QWidget:
        f = QFrame()
        f.setObjectName("card")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        self.plan = QGridLayout()
        self.plan.setVerticalSpacing(4)
        self.plan.setHorizontalSpacing(18)
        self.labels: dict[str, QLabel] = {}
        keys = ["Buy trigger", "Stop", "Measured move", "Reward / risk", "Flagpole", "Flag",
                "Flag volume", "ADR%", "Pressure point"]
        for i, k in enumerate(keys):
            a = QLabel(k)
            a.setObjectName("muted")
            v = QLabel("—")
            v.setStyleSheet("font-weight:600")
            self.plan.addWidget(a, i % 5, (i // 5) * 2)
            self.plan.addWidget(v, i % 5, (i // 5) * 2 + 1)
            self.labels[k] = v
        self.plan.setColumnStretch(1, 1)
        self.plan.setColumnStretch(3, 1)
        lay.addLayout(self.plan)
        self.notes = QLabel("")
        self.notes.setWordWrap(True)
        self.notes.setTextFormat(Qt.RichText)
        self.notes.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        lay.addWidget(self.notes, 1)
        return f

    # ------------------------------------------------------------------
    def set_busy(self, busy: bool):
        self.btn_scan.setEnabled(not busy)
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

    def render(self):
        """Called after every scan (and Deep Check): refresh the overlap strip and the table."""
        flags, setups, prices = self.state.flags, self.state.setups, self.state.prices
        u = len(prices)
        pp = {x.ticker for x in setups}
        fl = {f.ticker for f in flags}
        both = pp & fl
        if u:
            self.status.setText(f"{datetime.now():%H:%M} · {self.state.universe_name or 'scan'}: "
                                f"{len(flags)} bull flags in {u} symbols")
        self.c_flags.set(str(len(flags)), f"{_pct(len(flags), u)} of {u} scanned" if u else "")
        self.c_overlap.set(f"{len(both)}", f"{_pct(len(both), len(fl))} of bull flags",
                           theme.GREEN if both else None)
        self.c_pp.set(f"{len(both)} of {len(pp)}", f"{_pct(len(both), len(pp))} of pressure points")
        if pp and fl and u:
            base = len(fl) / u
            lift = (len(both) / len(pp)) / base if base else float("nan")
            txt = f"{lift:.1f}x"
            if len(pp) < 10 or len(fl) < 10:
                sub = "small sample: treat as a hint"
            elif lift >= 1.5:
                sub = "pressure points flag more than chance"
            elif lift <= 0.67:
                sub = "less overlap than chance"
            else:
                sub = "about what chance would give"
            self.c_lift.set(txt, sub, theme.GREEN if lift >= 1.5 else None)
        else:
            self.c_lift.set("—", "needs a scan with both patterns")
        adr_u = _median(scanner.adr_of(df, self.state.settings.adr_period) for df in prices.values()) if u else float("nan")
        adr_f = _median(f.adr_pct for f in flags)
        adr_p = _median(x.adr_pct for x in setups)
        fmt = lambda v: "—" if v != v else f"{v:.1f}%"  # noqa: E731
        self.c_adr.set(f"{fmt(adr_f)} · {fmt(adr_p)}", f"flags · pressure pts  (universe {fmt(adr_u)})")
        self.refresh_table()
        if self.table.rowCount() and not self.table.selectedItems():
            self.table.selectRow(0)

    def _filtered(self) -> list[Flag]:
        st = self.stage.currentText()
        q = self.search.text().strip().upper()
        pp = {x.ticker for x in self.state.setups}
        out = []
        for f in self.state.flags:
            if st != "All" and f.stage != st:
                continue
            if self.only_pp.isChecked() and f.ticker not in pp:
                continue
            if not self.state.adr_ok(f.adr_pct):
                continue
            if q and q not in f.ticker and q not in f.sector.upper():
                continue
            out.append(f)
        return out

    def refresh_table(self):
        cur = self._current()
        rows = self._filtered()
        self._rows = rows
        pp = {x.ticker: x for x in self.state.setups}
        t = self.table
        t.setSortingEnabled(False)
        t.clearContents()
        t.setRowCount(len(rows))
        bold = QFont()
        bold.setBold(True)
        for r, f in enumerate(rows):
            def put(col, item):
                item.setData(Qt.UserRole, f.ticker)
                t.setItem(r, COLUMNS.index(col), item)
            it = QTableWidgetItem(f.ticker)
            it.setFont(bold)
            put("Ticker", it)
            it = QTableWidgetItem(f.stage)
            it.setForeground(QColor(theme.FLAG_COLORS.get(f.stage, theme.TEXT)))
            it.setFont(bold)
            put("Stage", it)
            it = NumItem(f.score, f"{f.score:.0f}")
            it.setForeground(QColor(psi_color(f.score)))
            it.setFont(bold)
            put("Score", it)
            put("Price", NumItem(f.price, f"{f.price:.2f}"))
            put("Trigger", NumItem(f.buy_trigger, f"{f.buy_trigger:.2f}"))
            put("Stop", NumItem(f.stop, f"{f.stop:.2f}"))
            put("Risk", NumItem(f.risk_pct, f"{f.risk_pct:.1f}%"))
            put("To Trig.", NumItem(f.dist_to_trigger_pct, f"{f.dist_to_trigger_pct:+.1f}%"))
            put("Pole", NumItem(f.pole_pct, f"+{f.pole_pct:.0f}% / {f.pole_bars}d"))
            put("Flag", NumItem(f.flag_bars, f"{f.flag_bars}d"))
            put("Retrace", NumItem(f.retrace_pct, f"{f.retrace_pct:.0f}%"))
            it = NumItem(f.flag_vol_ratio, f"{f.flag_vol_ratio:.2f}x")
            it.setForeground(QColor(theme.GREEN if f.flag_vol_ratio <= 0.7 else theme.TEXT))
            put("Flag Vol", it)
            put("ADR%", NumItem(f.adr_pct, "" if f.adr_pct != f.adr_pct else f"{f.adr_pct:.1f}%"))
            put("RS", NumItem(f.rs_rating, f"{f.rs_rating:.0f}"))
            p = pp.get(f.ticker)
            if p:
                it = NumItem(p.psi, f"{p.stage} · {p.psi:.0f}")
                it.setForeground(QColor(theme.STAGE_COLORS.get(p.stage, theme.TEXT)))
                it.setFont(bold)
                it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            else:
                it = NumItem(None, "")
            put("Pressure Pt", it)
            put("Sector", QTableWidgetItem(f.sector))
        t.setSortingEnabled(True)
        hdr = t.horizontalHeader()
        if not self._user_sorted:
            t.sortItems(COLUMNS.index("Score"), Qt.DescendingOrder)
        else:
            t.sortItems(hdr.sortIndicatorSection(), hdr.sortIndicatorOrder())
        if cur:
            for r in range(t.rowCount()):
                it = t.item(r, 0)
                if it and it.text() == cur:
                    t.selectRow(r)
                    break

    def _current(self) -> str | None:
        it = self.table.currentItem()
        return it.data(Qt.UserRole) if it else None

    def on_select(self):
        tk = self._current()
        if not tk:
            return
        f = next((x for x in self.state.flags if x.ticker == tk), None)
        df = self.state.prices.get(tk)
        if f is None or df is None:
            return
        self.chart.plot_flag(tk, df, f, self.state.settings.ema_period)
        L = self.labels
        L["Buy trigger"].setText(f"<span style='color:{theme.GREEN}'>{f.buy_trigger:.2f}</span>")
        L["Stop"].setText(f"<span style='color:{theme.RED}'>{f.stop:.2f}</span>  (−{f.risk_pct:.1f}%)")
        L["Measured move"].setText(f"{f.target:.2f}  (+{(f.target / f.buy_trigger - 1) * 100:.1f}%)")
        L["Reward / risk"].setText(f"{f.reward_risk:.1f}R")
        L["Flagpole"].setText(f"+{f.pole_pct:.0f}% in {f.pole_bars}d on {f.pole_vol_ratio:.1f}x volume")
        L["Flag"].setText(f"{f.flag_bars}d · gave back {f.retrace_pct:.0f}% · drift {f.slope_pct:+.2f}%/d")
        L["Flag volume"].setText(f"{f.flag_vol_ratio:.2f}x pole volume")
        if f.adr_pct == f.adr_pct and f.adr_pct > 0:
            L["ADR%"].setText(f"{f.adr_pct:.1f}%  (stop = {f.risk_pct / f.adr_pct:.1f} ADR)")
        else:
            L["ADR%"].setText("—")
        p = next((x for x in self.state.setups if x.ticker == tk), None)
        if p:
            L["Pressure point"].setText(f"<span style='color:{theme.STAGE_COLORS.get(p.stage, theme.TEXT)}'>"
                                        f"{p.stage}</span> · PSI {p.psi:.0f} · trigger {p.buy_trigger:.2f}")
        else:
            L["Pressure point"].setText(f"<span style='color:{theme.MUTED}'>no</span>")
        m = theme.MUTED
        notes = [f"• {n}" for n in f.notes] or [f"<span style='color:{m}'>No warnings.</span>"]
        self.notes.setText("<b>Notes</b>&nbsp; " + " &nbsp;".join(notes)
                           + f" &nbsp;<span style='color:{m}'>· Measured move = trigger + the pole's height.</span>")

    def export_csv(self):
        if not self.state.flags:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export bull flags",
                                              f"bull_flags_{datetime.now():%Y%m%d_%H%M}.csv", "CSV (*.csv)")
        if path:
            scanner.flags_to_frame(self._filtered(), self.state.setups).to_csv(path, index=False)
            self.status.setText(f"Exported to {path}")
