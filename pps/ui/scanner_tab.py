from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                               QProgressBar, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import data, footprint, scanner
from ..demo import demo_universe
from ..pattern import Setup
from ..scoring import MAX_POINTS, score
from ..universe import MARKET_CHOICES, load_saved_markets, load_universes, save_markets
from . import theme
from .chart import StockChart
from .market_picker import MarketPicker
from .state import AppState
from .widgets import ComponentBars, NumItem, PsiGauge, Worker, psi_color

COLUMNS = ["Ticker", "Stage", "PSI", "ADR%", "Flag", "Price", "Trigger", "Stop", "Risk", "To Trig.",
           "Pullbacks", "Base", "Impulse", "Dry-up", "RS", "Footprint", "Sector"]
TIPS = {
    "PSI": "Pressure Score Index (0-100): impulse, tightening, volume, proximity, trend, RS, footprint",
    "Stage": "Coiled = tight & within 3% of trigger · Forming = valid but not ready · Breakout = cleared the ceiling "
             "in the last few sessions · Extended = too far above the trigger · Failed = fell back into the base",
    "Trigger": "Buy-stop level just above the ceiling",
    "Risk": "Distance from trigger to stop",
    "To Trig.": "% the stock must rise to hit the buy trigger (negative = already above)",
    "Pullbacks": "Depth of each retreat from the ceiling, left to right",
    "Dry-up": "Volume in the final coil ÷ 50-day average volume (lower = sellers exhausted)",
    "RS": "Relative-strength rating 1-99 vs the scanned universe (weighted 12-month performance)",
    "Impulse": "Size of the advance into the base",
    "ADR%": "Average Daily Range %: average (High ÷ Low − 1) over the last 20 bars (period set in Settings). "
            "How far the stock typically moves in a day",
    "Flag": "Also in a bull-flag pattern right now (see the Bull Flags tab)",
    "Base": "Length of the base in trading days",
    "Footprint": "Institutional footprint (run Deep Check): insider buys · unusual calls · off-exchange short ratio",
}


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName("card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(12, 10, 12, 10)
    lay.setSpacing(6)
    t = QLabel(title.upper())
    t.setStyleSheet(f"color:{theme.MUTED};font-size:11px;font-weight:700;letter-spacing:1px;background:transparent")
    lay.addWidget(t)
    return f, lay


def footprint_summary(fp: dict) -> str:
    if not fp:
        return ""
    parts = []
    if fp.get("insider_buys"):
        parts.append(f"Ins {fp['insider_buys']}")
    if fp.get("unusual_calls"):
        parts.append(f"Calls {fp['unusual_calls']}")
    if fp.get("offex_short_ratio") is not None:
        parts.append(f"DP {fp['offex_short_ratio'] * 100:.0f}%")
    return " · ".join(parts) or "none"


def fmt_adr(v: float) -> str:
    return "" if v != v else f"{v:.1f}%"


class ScannerTab(QWidget):
    setups_changed = Signal()
    busy_changed = Signal(bool)
    progress_changed = Signal(int, int, str)

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.worker: Worker | None = None
        self._rows: list[Setup] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # ---- toolbar ------------------------------------------------------
        bar = QHBoxLayout()
        bar.addWidget(QLabel("Markets"))
        if state.demo:
            self.universe = MarketPicker(["Demo data (offline)"])
        else:
            self.universe = MarketPicker(MARKET_CHOICES, load_saved_markets())
            self.universe.changed.connect(save_markets)  # remembered for next time
        bar.addWidget(self.universe)
        self.btn_scan = QPushButton("Scan for Pressure Points")
        self.btn_scan.setObjectName("primary")
        self.btn_scan.clicked.connect(self.start_scan)
        bar.addWidget(self.btn_scan)
        self.btn_deep = QPushButton("Deep Check (Footprint)")
        self.btn_deep.setToolTip("Insider buying (SEC Form 4), unusual options activity and off-exchange volume "
                                 "for the selected rows, or the top setups if nothing is selected")
        self.btn_deep.clicked.connect(self.start_deep)
        self.btn_deep.setEnabled(False)
        bar.addWidget(self.btn_deep)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_cancel.setEnabled(False)
        bar.addWidget(self.btn_cancel)
        self.force = QCheckBox("Force refresh")
        self.force.setToolTip("Ignore cached prices (cache is reused for 30 minutes)")
        bar.addWidget(self.force)
        bar.addStretch(1)
        bar.addWidget(QLabel("Stage"))
        self.stage = QComboBox()
        self.stage.addItems(["All", "Actionable (Coiled + Breakout)", "Coiled", "Forming", "Breakout", "Extended", "Failed"])
        self.stage.currentIndexChanged.connect(self.refresh_table)
        bar.addWidget(self.stage)
        bar.addWidget(QLabel("Min PSI"))
        self.min_psi = QDoubleSpinBox()
        self.min_psi.setRange(0, 100)
        self.min_psi.setDecimals(0)
        self.min_psi.valueChanged.connect(self.refresh_table)
        bar.addWidget(self.min_psi)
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
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.status = QLabel("Ready.")
        self.status.setObjectName("muted")
        prog.addWidget(self.status, 1)
        prog.addWidget(self.progress, 1)
        root.addLayout(prog)

        # ---- main split -----------------------------------------------------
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
        right.addWidget(self._details_panel())
        right.setStretchFactor(0, 3)
        right.setStretchFactor(1, 2)
        right.setSizes([520, 330])
        split.addWidget(right)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 6)
        split.setSizes([800, 740])
        root.addWidget(split, 1)

    # ------------------------------------------------------------------
    def _details_panel(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 8, 0, 0)
        lay.setSpacing(8)

        c1, l1 = _card("Pressure gauge")
        self.gauge = PsiGauge()
        l1.addWidget(self.gauge, 1)
        self.bars = ComponentBars()
        l1.addWidget(self.bars)
        lay.addWidget(c1, 4)

        c2, l2 = _card("Trade plan")
        self.plan = QGridLayout()
        self.plan.setVerticalSpacing(5)
        self.plan_labels = {}
        rows = ["Buy trigger", "Stop", "Risk / share", "Position size", "Target 2R", "Target 3R", "Target 5R",
                "Ceiling tests", "Volume today", "ADR%"]
        for i, r in enumerate(rows):
            k = QLabel(r)
            k.setObjectName("muted")
            k.setStyleSheet("background:transparent")
            v = QLabel("—")
            v.setStyleSheet("background:transparent;font-weight:600")
            v.setAlignment(Qt.AlignRight)
            self.plan.addWidget(k, i, 0)
            self.plan.addWidget(v, i, 1)
            self.plan_labels[r] = v
        l2.addLayout(self.plan)
        l2.addStretch(1)
        lay.addWidget(c2, 3)

        c3, l3 = _card("Institutional footprint & notes")
        self.fp_text = QLabel("Select a setup.")
        self.fp_text.setWordWrap(True)
        self.fp_text.setTextFormat(Qt.RichText)
        self.fp_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.fp_text.setStyleSheet("background:transparent")
        l3.addWidget(self.fp_text, 1)
        lay.addWidget(c3, 4)
        return w

    # ------------------------------------------------------------------
    def set_busy(self, busy: bool):
        self._busy(busy)

    def _busy(self, busy: bool):
        self.btn_scan.setEnabled(not busy)
        self.btn_deep.setEnabled(not busy and bool(self.state.setups))
        self.btn_cancel.setEnabled(busy)
        self.universe.setEnabled(not busy)
        self.busy_changed.emit(busy)

    def _on_progress(self, i, n, msg):
        self.progress.setRange(0, max(n, 1))
        self.progress.setValue(i)
        self.status.setText(msg)
        self.progress_changed.emit(i, n, msg)

    def cancel(self):
        if self.worker:
            self.worker.cancel()
            self.status.setText("Cancelling…")

    def start_scan(self):
        self._run(self.scan_job(), self._scan_done)

    def scan_job(self):
        """The scan as a background job ``fn(progress, cancelled)``; reused by the Confluence tab."""
        s = self.state.settings
        names = self.universe.markets()
        name = self.universe.label()
        demo = self.state.demo
        force = self.force.isChecked()

        def job(progress, cancelled):
            if demo:
                prices, sectors = demo_universe()
            else:
                if not names:
                    raise RuntimeError("Pick at least one market first: open the Markets list and tick the "
                                       "ones you want to scan.")
                progress(0, 1, f"Loading {name} constituents…")
                sectors = load_universes(names)
                if not sectors:
                    raise RuntimeError("The universe is empty. For 'My Watchlist', add tickers in Settings.")
                prices = data.cached_download(list(sectors), s.history_days, force=force,
                                              progress=progress, cancelled=cancelled)
                if not prices:
                    raise RuntimeError("No price data was downloaded. Check your internet connection.")
            rs = scanner.rs_ratings(prices)
            setups = scanner.scan(prices, sectors, s, progress=progress, cancelled=cancelled, rs=rs)
            flags = scanner.scan_flags(prices, sectors, s, progress=progress, cancelled=cancelled, rs=rs)
            body = scanner.scan_bodies(prices, sectors, s, progress=progress, cancelled=cancelled, rs=rs)
            pats = scanner.scan_patterns(prices, sectors, s, progress=progress, cancelled=cancelled, rs=rs)
            progress(1, 1, f"Found {len(setups)} pressure point(s) and {len(flags)} bull flag(s) "
                           f"in {len(prices)} symbols")
            return prices, sectors, setups, flags, body, pats

        return job

    def _run(self, job, on_done):
        self._busy(True)
        self.worker = Worker(job, self)
        self.worker.progress.connect(self._on_progress)
        self.worker.done.connect(on_done)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(lambda: self._busy(False))
        self.worker.start()

    def _failed(self, msg):
        self.status.setText("Error: " + msg.splitlines()[0])
        QMessageBox.warning(self, "Pressure Point Scanner", msg)

    def _scan_done(self, res):
        prices, sectors, setups, flags, (setups_body, flags_body), pats = res
        self.state.patterns = pats
        self.state.prices, self.state.sectors, self.state.setups = prices, sectors, setups
        self.state.flags = flags
        self.state.setups_body, self.state.flags_body = setups_body, flags_body
        self.state.universe_name = self.universe.label()
        n_act = sum(1 for x in setups if x.stage in ("Coiled", "Breakout"))
        self.status.setText(f"{datetime.now():%H:%M} · scanned {len(prices)} symbols · "
                            f"{len(setups)} pressure points ({n_act} actionable) · {len(flags)} bull flags")
        self.refresh_table()
        self.setups_changed.emit()
        if self.table.rowCount():
            self.table.selectRow(0)

    def start_deep(self):
        if not self.state.setups:
            return
        picked = self.table.selectionModel().selectedRows()
        sel = {self.table.item(i.row(), 0).text() for i in picked} if len(picked) > 1 else set()
        targets = [x for x in self._rows if x.ticker in sel] if sel else self._rows[: self.state.settings.footprint_top_n]
        tickers = [x.ticker for x in targets]
        if self.state.demo:
            QMessageBox.information(self, "Demo mode", "Deep Check needs live data (SEC, Yahoo options, FINRA). "
                                                       "Start the app without --demo to use it.")
            return
        from ..identity import has_identity
        from .identity_dialog import IdentityDialog
        if not has_identity():
            IdentityDialog(self).exec()  # skipping still runs the options + off-exchange checks
        s, prices = self.state.settings, self.state.prices

        def job(progress, cancelled):
            return footprint.deep_check(tickers, prices, s, progress=progress, cancelled=cancelled)

        self._run(job, self._deep_done)

    def _deep_done(self, res: dict):
        errs = 0
        for x in self.state.setups:
            if x.ticker in res:
                x.footprint = res[x.ticker]
                errs += bool(x.footprint.get("errors"))
                score(x, self.state.settings)
        self.state.setups.sort(key=lambda x: -x.psi)
        self.status.setText(f"Deep check complete for {len(res)} setups" + (f" ({errs} with partial data)" if errs else ""))
        self.refresh_table()
        self.setups_changed.emit()

    # ------------------------------------------------------------------
    def _filtered(self) -> list[Setup]:
        st = self.stage.currentText()
        q = self.search.text().strip().upper()
        out = []
        for x in self.state.setups:
            if st.startswith("Actionable"):
                if x.stage not in ("Coiled", "Breakout"):
                    continue
            elif st != "All" and x.stage != st:
                continue
            if x.psi < self.min_psi.value():
                continue
            if not self.state.adr_ok(x.adr_pct):
                continue
            if q and q not in x.ticker and q not in x.sector.upper():
                continue
            out.append(x)
        return out

    def refresh_table(self):
        cur = self._current()
        rows = self._filtered()
        self._rows = rows
        t = self.table
        t.setSortingEnabled(False)
        t.clearContents()
        t.setRowCount(len(rows))
        flags = {f.ticker: f for f in self.state.flags}
        bold = QFont()
        bold.setBold(True)
        for r, x in enumerate(rows):
            def put(col, item):
                item.setData(Qt.UserRole, x.ticker)
                t.setItem(r, COLUMNS.index(col), item)
            it = QTableWidgetItem(x.ticker)
            it.setFont(bold)
            put("Ticker", it)
            it = QTableWidgetItem(x.stage)
            it.setForeground(QColor(theme.STAGE_COLORS.get(x.stage, theme.TEXT)))
            it.setFont(bold)
            put("Stage", it)
            it = NumItem(x.psi, f"{x.psi:.0f}")
            it.setForeground(QColor(psi_color(x.psi)))
            it.setFont(bold)
            put("PSI", it)
            put("Price", NumItem(x.price, f"{x.price:.2f}"))
            put("Trigger", NumItem(x.buy_trigger, f"{x.buy_trigger:.2f}"))
            put("Stop", NumItem(x.stop, f"{x.stop:.2f}"))
            put("Risk", NumItem(x.risk_pct, f"{x.risk_pct:.1f}%"))
            it = NumItem(x.dist_to_trigger_pct, f"{x.dist_to_trigger_pct:+.1f}%")
            put("To Trig.", it)
            put("Pullbacks", QTableWidgetItem(x.depths_text))
            put("Base", NumItem(x.base_len, f"{x.base_len}d"))
            put("Impulse", NumItem(x.impulse_pct, f"+{x.impulse_pct:.0f}%"))
            it = NumItem(x.dryup_ratio, f"{x.dryup_ratio:.2f}x")
            it.setForeground(QColor(theme.GREEN if x.dryup_ratio <= self.state.settings.dryup_ratio_max else theme.AMBER))
            put("Dry-up", it)
            put("RS", NumItem(x.rs_rating, f"{x.rs_rating:.0f}"))
            put("ADR%", NumItem(x.adr_pct, fmt_adr(x.adr_pct)))
            fl = flags.get(x.ticker)
            it = QTableWidgetItem(fl.stage if fl else "")
            if fl:
                it.setForeground(QColor(theme.FLAG_COLORS.get(fl.stage, theme.TEXT)))
            put("Flag", it)
            put("Footprint", QTableWidgetItem(footprint_summary(x.footprint)))
            put("Sector", QTableWidgetItem(x.sector))
        t.setSortingEnabled(True)
        hdr = t.horizontalHeader()
        if not self._user_sorted:
            t.sortItems(COLUMNS.index("PSI"), Qt.DescendingOrder)
        else:
            t.sortItems(hdr.sortIndicatorSection(), hdr.sortIndicatorOrder())
        if cur:
            self._select_ticker(cur)

    def _current(self) -> str | None:
        it = self.table.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _select_ticker(self, tk):
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            if it and it.text() == tk:
                self.table.selectRow(r)
                return

    def on_select(self):
        tk = self._current()
        if not tk:
            return
        x = next((s for s in self.state.setups if s.ticker == tk), None)
        df = self.state.prices.get(tk)
        if x is None or df is None:
            return
        self.chart.plot(tk, df, x, self.state.settings.ema_period)
        self.gauge.set_value(x.psi)
        self.bars.set_items([(k, x.components.get(k, 0), m) for k, m in MAX_POINTS.items()])
        L = self.plan_labels
        risk_ps = x.buy_trigger - x.stop
        L["Buy trigger"].setText(f"<span style='color:{theme.GREEN}'>{x.buy_trigger:.2f}</span>")
        L["Stop"].setText(f"<span style='color:{theme.RED}'>{x.stop:.2f}</span>  (−{x.risk_pct:.1f}%)")
        L["Risk / share"].setText(f"${risk_ps:.2f}")
        s = self.state.settings
        L["Position size"].setText(f"{x.shares:,} sh  (${x.shares * x.buy_trigger:,.0f})")
        L["Position size"].setToolTip(f"Risking {s.risk_per_trade_pct}% of ${s.account_size:,.0f}")
        for k, t in zip(("Target 2R", "Target 3R", "Target 5R"), x.targets):
            L[k].setText(f"{t:.2f}  (+{(t / x.buy_trigger - 1) * 100:.1f}%)")
        L["Ceiling tests"].setText(str(x.ceiling_touches))
        L["Volume today"].setText(f"{x.today_vol_ratio:.2f}x avg")
        if x.adr_pct == x.adr_pct and x.adr_pct > 0:
            L["ADR%"].setText(f"{x.adr_pct:.1f}%  (stop = {x.risk_pct / x.adr_pct:.1f} ADR)")
        else:
            L["ADR%"].setText("—")
        self.fp_text.setText(self._fp_html(x))

    def _fp_html(self, x: Setup) -> str:
        m = theme.MUTED
        h = []
        fp = x.footprint
        if not fp:
            h.append(f"<span style='color:{m}'>Not checked yet — click <b>Deep Check</b>.</span>")
        else:
            ib = fp.get("insider_buys")
            if ib is not None:
                col = theme.GREEN if ib else m
                h.append(f"<b style='color:{col}'>Insider buys ({s_days(self)}d):</b> {ib}"
                         + (f" · ${fp.get('insider_buy_value', 0):,.0f}" if ib else ""))
                for b in fp.get("insider_detail", [])[:3]:
                    h.append(f"&nbsp;&nbsp;<span style='color:{m}'>{b['date']} {b['owner']} {b['title']} "
                             f"{b['shares']:,.0f} @ {b['price']:.2f}</span>")
            if "call_volume" in fp:
                cpr = fp.get("call_put_ratio", 0)
                cpr_s = "∞" if cpr == float("inf") else f"{cpr:.2f}"
                col = theme.GREEN if fp.get("unusual_calls") else m
                h.append(f"<b style='color:{col}'>Options:</b> C/P vol {cpr_s} · unusual calls {fp.get('unusual_calls', 0)}"
                         f" (${fp.get('unusual_call_premium', 0) / 1e6:.2f}M) · unusual puts {fp.get('unusual_puts', 0)}")
                for u in fp.get("unusual_top", [])[:3]:
                    h.append(f"&nbsp;&nbsp;<span style='color:{m}'>{u['exp']} {u['strike']:g}{u['type']} "
                             f"vol {u['volume']:,} vs OI {u['oi']:,} · ${u['premium'] / 1e3:,.0f}K</span>")
            if fp.get("offex_short_ratio") is not None:
                r = fp["offex_short_ratio"]
                col = theme.GREEN if r >= 0.5 else (theme.AMBER if r >= 0.45 else m)
                extra = f" · {fp['offex_share'] * 100:.0f}% of volume off-exchange" if fp.get("offex_share") else ""
                h.append(f"<b style='color:{col}'>Dark-pool short ratio (5d):</b> {r * 100:.1f}% "
                         f"(20d {fp.get('offex_short_ratio_20', 0) * 100:.1f}%){extra}")
            for e in fp.get("errors", [])[:3]:
                h.append(f"<span style='color:{theme.AMBER}'>⚠ {e[:120]}</span>")
        if x.notes:
            h.append("<br><b>Notes</b>")
            h += [f"• {n}" for n in x.notes]
        h.append(f"<br><span style='color:{m}'>Impulse +{x.impulse_pct:.0f}% on {x.impulse_vol_ratio:.2f}x volume · "
                 f"up/down volume in base {x.updown_vol_ratio:.2f} · "
                 f"{'above' if x.above_ema else 'below'} {self.state.settings.ema_period} EMA "
                 f"({'rising' if x.ema_rising else 'flat/falling'})</span>")
        return "<br>".join(h)

    def export_csv(self):
        if not self.state.setups:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export setups",
                                              f"pressure_points_{datetime.now():%Y%m%d_%H%M}.csv", "CSV (*.csv)")
        if path:
            scanner.setups_to_frame(self._filtered()).to_csv(path, index=False)
            self.status.setText(f"Exported to {path}")


def s_days(tab: ScannerTab) -> int:
    return tab.state.settings.insider_lookback_days
