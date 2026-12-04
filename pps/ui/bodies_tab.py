"""Candle Bodies tab: the same pattern scan run on candle bodies (no wicks), compared with the normal scan."""
from __future__ import annotations

import html
from datetime import datetime

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView,
                               QLabel, QLineEdit, QProgressBar, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import bodies
from ..bodies import Compare, body_stats, to_bodies
from ..flag import Flag, detect_flag
from ..pattern import Setup, detect
from . import theme
from .chart import StockChart
from .flag_tab import StatCard
from .state import AppState
from .widgets import NumItem, psi_color

COLUMNS = ["Ticker", "Pattern", "Found On", "Body Stage", "Body Score", "Wick Stage", "Wick Score",
           "Body Trigger", "Wick Trigger", "Body Stop", "Body Risk", "Wick Risk", "ADR%", "RS", "Sector"]
TIPS = {
    "Found On": "Bodies only = the pattern only shows up when wicks are ignored · Wicks only = it needs the wicks · "
                "Both = it shows up either way",
    "Body Stage": "Stage when every candle is cut down to its open-close body",
    "Body Score": "PSI (pressure point) or flag score on bodies",
    "Wick Stage": "Stage in the normal scan (full high-low candles)",
    "Body Trigger": "Buy trigger from the bodies: just above where bodies stalled",
    "Wick Trigger": "Buy trigger in the normal scan: just above the highest wick",
    "Body Stop": "Stop under the lowest body of the final pullback or flag",
    "Body Risk": "Trigger-to-stop distance on bodies",
    "Wick Risk": "Trigger-to-stop distance in the normal scan",
}
COLORS = {"Both": theme.GREEN, "Bodies only": theme.ACCENT, "Wicks only": theme.AMBER}


def _stage_color(x) -> str:
    if isinstance(x, Flag):
        return theme.FLAG_COLORS.get(x.stage, theme.TEXT)
    return theme.STAGE_COLORS.get(x.stage, theme.TEXT) if x is not None else theme.MUTED


class BodiesTab(QWidget):
    scan_requested = Signal()
    universe_changed = Signal(int)

    def __init__(self, state: AppState, universes: list[str], parent=None):
        super().__init__(parent)
        self.state = state
        self.rows: list[Compare] = []
        self._rows: list[Compare] = []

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
        self.btn.setToolTip("Runs the normal scan; every scan also repeats the pattern rules on candle bodies")
        self.btn.clicked.connect(self.scan_requested.emit)
        bar.addWidget(self.btn)
        bar.addStretch(1)
        self.kind = QComboBox()
        self.kind.addItems(["Both patterns", "Pressure points", "Bull flags"])
        self.kind.currentIndexChanged.connect(self.refresh_table)
        bar.addWidget(self.kind)
        self.found = QComboBox()
        self.found.addItems(["Found on: all", "Both", "Bodies only", "Wicks only"])
        self.found.currentIndexChanged.connect(self.refresh_table)
        bar.addWidget(self.found)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter ticker / sector…")
        self.search.setFixedWidth(160)
        self.search.textChanged.connect(self.refresh_table)
        bar.addWidget(self.search)
        self.btn_export = QPushButton("Export CSV")
        self.btn_export.clicked.connect(self.export_csv)
        bar.addWidget(self.btn_export)
        root.addLayout(bar)

        prog = QHBoxLayout()
        self.status = QLabel("Every scan also runs the pattern rules on candle bodies, ignoring the wicks. "
                             "Click Scan to fill this tab.")
        self.status.setObjectName("muted")
        prog.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setRange(0, 1)
        prog.addWidget(self.progress, 1)
        root.addLayout(prog)

        strip = QHBoxLayout()
        strip.setSpacing(8)
        self.c_pp = StatCard("Pressure points: bodies · wicks", "Found on candle bodies vs in the normal scan")
        self.c_fl = StatCard("Bull flags: bodies · wicks", "Found on candle bodies vs in the normal scan")
        self.c_brk = StatCard("Breakouts a body confirms",
                              "Normal-scan breakouts that are also breakouts on bodies (a close or gap above the "
                              "body-based trigger, not just a wick)")
        self.c_risk = StatCard("Body stop tighter",
                               "For patterns found both ways: how often the body-based stop is closer to the trigger "
                               "than the wick-based one. A small final dip that only shows in the wicks can make the "
                               "wick stop the tighter one")
        self.c_body = StatCard("Body share of the candle",
                               "Median of each stock's average body ÷ full high-low range over 20 bars. "
                               "Low = lots of wick (indecision)")
        for c in (self.c_pp, self.c_fl, self.c_brk, self.c_risk, self.c_body):
            strip.addWidget(c, 1)
        root.addLayout(strip)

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
        split.addWidget(self.table)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        ch = QHBoxLayout()
        ch.addWidget(QLabel("Levels from"))
        self.levels = QComboBox()
        self.levels.currentIndexChanged.connect(self._draw)
        ch.addWidget(self.levels)
        self.hide_wicks = QCheckBox("Draw bodies only (hide wicks)")
        self.hide_wicks.toggled.connect(self._draw)
        ch.addWidget(self.hide_wicks)
        ch.addStretch(1)
        rl.addLayout(ch)
        vs = QSplitter(Qt.Vertical)
        self.chart = StockChart()
        vs.addWidget(self.chart)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(12, 8, 12, 8)
        self.detail = QLabel("Select a row.")
        self.detail.setTextFormat(Qt.RichText)
        self.detail.setWordWrap(True)
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        cl.addWidget(self.detail, 1)
        vs.addWidget(card)
        vs.setSizes([520, 250])
        rl.addWidget(vs, 1)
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

    def render(self):
        st = self.state
        self.rows = bodies.compare(st.setups, st.setups_body, st.flags, st.flags_body)
        pp, fl = bodies.summary(self.rows, "Pressure point"), bodies.summary(self.rows, "Bull flag")
        self.c_pp.set(f"{pp['body']} · {pp['wick']}",
                      f"{pp['both']} both · {pp['body_only']} bodies only · {pp['wick_only']} wicks only")
        self.c_fl.set(f"{fl['body']} · {fl['wick']}",
                      f"{fl['both']} both · {fl['body_only']} bodies only · {fl['wick_only']} wicks only")
        wick_brk = [r for r in self.rows if r.wick is not None and r.wick.stage == "Breakout"]
        conf = sum(r.body is not None and r.body.stage == "Breakout" for r in wick_brk)
        self.c_brk.set(f"{conf} of {len(wick_brk)}" if wick_brk else "—",
                       "wick breakouts with a body breakout too" if wick_brk else "no breakouts in this scan",
                       theme.GREEN if wick_brk and conf == len(wick_brk) else None)
        both = [r for r in self.rows if r.agreement == "Both"]
        if both:
            rb = float(np.median([r.body.risk_pct for r in both]))
            rw = float(np.median([r.wick.risk_pct for r in both]))
            k = sum(r.body.risk_pct < r.wick.risk_pct for r in both)
            self.c_risk.set(f"{k} of {len(both)}", f"median risk {rb:.1f}% bodies · {rw:.1f}% wicks")
        else:
            self.c_risk.set("—", "needs patterns found both ways")
        shares = [body_stats(df)[1] for df in st.prices.values()] if st.prices else []
        shares = [x for x in shares if x == x]
        if shares:
            self.c_body.set(f"{np.median(shares):.0f}%", f"median over {len(shares)} stocks (last 20 bars)")
        if st.prices:
            self.status.setText(
                f"{datetime.now():%H:%M} · {st.universe_name}: on candle bodies {pp['body']} pressure points and "
                f"{fl['body']} bull flags; {pp['body_only'] + fl['body_only']} only show up on bodies, "
                f"{pp['wick_only'] + fl['wick_only']} only with wicks")
        self.refresh_table()
        if self.table.rowCount() and not self.table.selectedItems():
            self.table.selectRow(0)

    def _filtered(self) -> list[Compare]:
        kind = {"Pressure points": "Pressure point", "Bull flags": "Bull flag"}.get(self.kind.currentText())
        found = self.found.currentText()
        q = self.search.text().strip().upper()
        out = []
        for r in self.rows:
            if kind and r.kind != kind:
                continue
            if found in ("Both", "Bodies only", "Wicks only") and r.agreement != found:
                continue
            if not self.state.adr_ok(r.main.adr_pct):
                continue
            if q and q not in r.ticker and q not in r.main.sector.upper():
                continue
            out.append(r)
        return out

    def refresh_table(self):
        cur = self._current()
        rows = self._filtered()
        self._rows = rows
        t = self.table
        t.setSortingEnabled(False)
        t.clearContents()
        t.setRowCount(len(rows))
        bold = QFont()
        bold.setBold(True)
        for i, r in enumerate(rows):
            key = f"{r.ticker}|{r.kind}"

            def put(col, item):
                item.setData(Qt.UserRole, key)
                t.setItem(i, COLUMNS.index(col), item)
            it = QTableWidgetItem(r.ticker)
            it.setFont(bold)
            put("Ticker", it)
            put("Pattern", QTableWidgetItem(r.kind))
            it = QTableWidgetItem(r.agreement)
            it.setForeground(QColor(COLORS[r.agreement]))
            it.setFont(bold)
            put("Found On", it)
            for side, x in (("Body", r.body), ("Wick", r.wick)):
                stg, sc = Compare.stage_score(x)
                it = QTableWidgetItem(stg or "—")
                it.setForeground(QColor(_stage_color(x)))
                put(f"{side} Stage", it)
                it = NumItem(sc if sc == sc else None, f"{sc:.0f}" if sc == sc else "")
                if sc == sc:
                    it.setForeground(QColor(psi_color(sc)))
                put(f"{side} Score", it)
                put(f"{side} Trigger", NumItem(x.buy_trigger if x else None, f"{x.buy_trigger:.2f}" if x else ""))
                put(f"{side} Risk", NumItem(x.risk_pct if x else None, f"{x.risk_pct:.1f}%" if x else ""))
            b = r.body
            put("Body Stop", NumItem(b.stop if b else None, f"{b.stop:.2f}" if b else ""))
            m = r.main
            put("ADR%", NumItem(m.adr_pct, "" if m.adr_pct != m.adr_pct else f"{m.adr_pct:.1f}%"))
            put("RS", NumItem(m.rs_rating, f"{m.rs_rating:.0f}"))
            put("Sector", QTableWidgetItem(m.sector))
        t.setSortingEnabled(True)
        if cur:
            for i in range(t.rowCount()):
                it = t.item(i, 0)
                if it and it.data(Qt.UserRole) == cur:
                    t.selectRow(i)
                    break

    def _current(self) -> str | None:
        it = self.table.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _row(self) -> Compare | None:
        key = self._current()
        return next((r for r in self.rows if f"{r.ticker}|{r.kind}" == key), None) if key else None

    def on_select(self):
        r = self._row()
        if r is None:
            return
        self.levels.blockSignals(True)
        self.levels.clear()
        if r.body:
            self.levels.addItem("Bodies")
        if r.wick:
            self.levels.addItem("Wicks")
        self.levels.blockSignals(False)
        self._draw()
        self.detail.setText(self._detail_html(r))

    def _draw(self):
        r = self._row()
        if r is None:
            return
        df = self.state.prices.get(r.ticker)
        if df is None:
            return
        x = r.body if self.levels.currentText() == "Bodies" else r.wick
        x = x or r.main
        d = to_bodies(df) if self.hide_wicks.isChecked() else df
        ema_p = self.state.settings.ema_period
        if isinstance(x, Flag):
            self.chart.plot_flag(r.ticker, d, x, ema_p)
        else:
            self.chart.plot(r.ticker, d, x, ema_p)

    def _why_not(self, r: Compare, on_bodies: bool) -> str:
        """First rule that stopped the pattern on the side where it wasn't found."""
        df = self.state.prices.get(r.ticker)
        if df is None:
            return ""
        d = to_bodies(df) if on_bodies else df
        tr: list = []
        if r.kind == "Pressure point":
            detect(d, self.state.settings, r.ticker, tr)
        else:
            detect_flag(d, self.state.settings, r.ticker, tr)
        bad = next((x for x in reversed(tr) if x[0] is False), None)
        return f"{bad[1]}: {bad[2]}" if bad else ""

    def _detail_html(self, r: Compare) -> str:
        m = theme.MUTED

        def side(name: str, x, on_bodies: bool) -> str:
            if x is None:
                why = self._why_not(r, on_bodies)
                return (f"<b>{name}</b>: <span style='color:{m}'>not a {r.kind.lower()}</span>"
                        + (f"<br><span style='color:{m}'>stopped by {html.escape(why)}</span>" if why else ""))
            stg, sc = Compare.stage_score(x)
            what = "PSI" if isinstance(x, Setup) else "score"
            return (f"<b>{name}</b>: <b style='color:{_stage_color(x)}'>{stg}</b> · {what} {sc:.0f}<br>"
                    f"buy <b style='color:{theme.GREEN}'>{x.buy_trigger:.2f}</b> · stop "
                    f"<b style='color:{theme.RED}'>{x.stop:.2f}</b> (−{x.risk_pct:.1f}%)")

        df = self.state.prices.get(r.ticker)
        pct, share = body_stats(df) if df is not None else (float("nan"), float("nan"))
        head = (f"<b style='font-size:14px'>{r.ticker}</b> <span style='color:{m}'>· {r.kind} · "
                f"<span style='color:{COLORS[r.agreement]}'>{r.agreement}</span></span>")
        body_line = ("" if share != share else
                     f"<span style='color:{m}'>Last 20 bars: average body {pct:.1f}% of price, "
                     f"{share:.0f}% of the full candle range.</span>")
        diff = ""
        if r.body and r.wick:
            d = (r.body.buy_trigger / r.wick.buy_trigger - 1) * 100
            where = ("matches the wick trigger" if abs(d) < 0.05 else
                     f"is {abs(d):.2f}% {'below' if d < 0 else 'above'} the wick trigger")
            diff = (f"<br><span style='color:{m}'>The body trigger {where}, and the body stop risks "
                    f"{r.body.risk_pct:.1f}% vs {r.wick.risk_pct:.1f}%.</span>")
        return (f"{head}<table width='100%' style='margin-top:6px'><tr>"
                f"<td width='50%' valign='top'>{side('Candle bodies', r.body, True)}</td>"
                f"<td width='50%' valign='top'>{side('With wicks (normal scan)', r.wick, False)}</td>"
                f"</tr></table>{diff}<br>{body_line}")

    def export_csv(self):
        if not self.rows:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export candle-body comparison",
                                              f"candle_bodies_{datetime.now():%Y%m%d_%H%M}.csv", "CSV (*.csv)")
        if path:
            bodies.to_frame(self._filtered()).to_csv(path, index=False)
            self.status.setText(f"Exported to {path}")
