"""Confluence tab: pressure points and bull flags inside the leading sectors."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QProgressBar, QPushButton, QSpinBox, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import confluence
from ..confluence import Candidate
from ..flag import Flag
from ..sectors import TIMEFRAMES
from . import theme
from .chart import StockChart
from .flag_tab import StatCard
from .state import AppState
from .widgets import ComponentBars, NumItem, PsiGauge, psi_color

COLUMNS = ["Ticker", "Conf.", "Patterns", "Sector", "Sect. Score", "Pressure Pt", "Bull Flag", "ADR%", "RS",
           "Price", "Trigger", "Stop", "Risk", "Sector Name"]
TIPS = {
    "Conf.": "Confluence score 0-100: pattern quality (40, +10 inside it when both patterns), sector leadership (30), "
             "the stock's RS (15), sector momentum (15)",
    "Patterns": "Which patterns the stock is in: pressure point, bull flag, or both",
    "Sector": "The stock's sector ETF and its rank among the 11 SPDR sectors",
    "Sect. Score": "Sector leadership score from the Sector Leaders tab (0-100)",
    "Pressure Pt": "Pressure-point stage and PSI",
    "Bull Flag": "Bull-flag stage and flag score",
    "ADR%": "Average Daily Range % over the last 20 bars",
    "RS": "Relative-strength rating 1-99 vs the scanned universe",
    "Trigger": "Buy trigger of the actionable pattern (pressure point first, then bull flag)",
    "Stop": "Stop of the same pattern",
}
RANK_BY = {"Composite": "Score", **{k: k for k in TIMEFRAMES}}
SHOW = ["All setups", "Actionable only", "Both patterns only"]


def _ok(flag: bool) -> str:
    return f"<span style='color:{theme.GREEN}'>✓</span>" if flag else f"<span style='color:{theme.MUTED}'>✗</span>"


class ConfluenceTab(QWidget):
    build_requested = Signal()
    universe_changed = Signal(int)

    def __init__(self, state: AppState, universes: list[str], parent=None):
        super().__init__(parent)
        self.state = state
        self.cands: list[Candidate] = []
        self._rows: list[Candidate] = []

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
        self.btn = QPushButton("Find Confluence")
        self.btn.setObjectName("primary")
        self.btn.setToolTip("Scans the universe for pressure points and bull flags and refreshes sector leadership, "
                            "then keeps the setups in the leading sectors")
        self.btn.clicked.connect(self.build_requested.emit)
        bar.addWidget(self.btn)
        bar.addSpacing(12)
        bar.addWidget(QLabel("Leading sectors: top"))
        self.top_n = QSpinBox()
        self.top_n.setRange(1, 11)
        self.top_n.setValue(int(getattr(state.settings, "confluence_top_sectors", 3) or 3))
        self.top_n.valueChanged.connect(self._top_changed)
        bar.addWidget(self.top_n)
        bar.addWidget(QLabel("ranked by"))
        self.rank_by = QComboBox()
        self.rank_by.addItems(list(RANK_BY))
        self.rank_by.currentIndexChanged.connect(self.render)
        bar.addWidget(self.rank_by)
        bar.addStretch(1)
        self.show_mode = QComboBox()
        self.show_mode.addItems(SHOW)
        self.show_mode.currentIndexChanged.connect(self.refresh_table)
        bar.addWidget(self.show_mode)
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
        self.status = QLabel("Click Find Confluence. It runs the stock scan and the sector ranking together.")
        self.status.setObjectName("muted")
        prog.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setRange(0, 1)
        prog.addWidget(self.progress, 1)
        root.addLayout(prog)

        self.strip = QHBoxLayout()
        self.strip.setSpacing(8)
        root.addLayout(self.strip)
        self.cards: list[StatCard] = []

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

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        ch = QHBoxLayout()
        ch.addWidget(QLabel("Chart"))
        self.chart_pick = QComboBox()
        self.chart_pick.currentIndexChanged.connect(self._draw_chart)
        ch.addWidget(self.chart_pick)
        ch.addStretch(1)
        rl.addLayout(ch)
        vs = QSplitter(Qt.Vertical)
        self.chart = StockChart()
        vs.addWidget(self.chart)
        vs.addWidget(self._details())
        vs.setSizes([520, 260])
        rl.addWidget(vs, 1)
        split.addWidget(right)
        split.setSizes([800, 740])
        root.addWidget(split, 1)

    def _details(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(8)
        c1 = QFrame()
        c1.setObjectName("card")
        l1 = QVBoxLayout(c1)
        l1.setContentsMargins(12, 8, 12, 8)
        self.gauge = PsiGauge()
        self.gauge.label = "CONFLUENCE"
        self.gauge.setMinimumSize(170, 110)
        l1.addWidget(self.gauge, 1)
        self.bars = ComponentBars()
        l1.addWidget(self.bars)
        lay.addWidget(c1, 4)
        c2 = QFrame()
        c2.setObjectName("card")
        l2 = QVBoxLayout(c2)
        l2.setContentsMargins(12, 8, 12, 8)
        self.detail = QLabel("Select a row.")
        self.detail.setTextFormat(Qt.RichText)
        self.detail.setWordWrap(True)
        self.detail.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        l2.addWidget(self.detail, 1)
        lay.addWidget(c2, 5)
        return w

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

    def _top_changed(self, v: int):
        self.state.settings.confluence_top_sectors = int(v)
        self.render()

    def _set_cards(self, ranking, counts: dict[str, int]):
        while self.strip.count():
            it = self.strip.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.cards = []
        if ranking is None or ranking.empty:
            return
        n = self.top_n.value()
        show = ranking.head(min(n, 6))
        for r in show.itertuples():
            rot = "▲ rotating up" if r.Rotation > 0.5 else ("▼ fading" if r.Rotation < -0.5 else "• steady")
            c = StatCard(f"#{r.SectorRank}  {r.ETF}",
                         f"{r.Name}: sector leadership score, rotation and setups found in this sector")
            k = counts.get(r.ETF, 0)
            c.set(f"{r.Score:.0f}", f"{r.Name}\n{rot} · {k} setup{'s' if k != 1 else ''}",
                  theme.GREEN if r.Score >= 65 else (theme.AMBER if r.Score >= 40 else theme.RED))
            self.strip.addWidget(c, 1)
            self.cards.append(c)
        if n > 6:
            more = QLabel(f"+{n - 6} more")
            more.setObjectName("muted")
            self.strip.addWidget(more)

    def render(self):
        """Rebuild after a scan, a sector refresh or a change of the top-N / ranking."""
        st = self.state
        by = RANK_BY[self.rank_by.currentText()]
        self.cands, ranking, unknown = confluence.build(st.setups, st.flags, st.sector_table, self.top_n.value(), by)
        counts: dict[str, int] = {}
        for c in self.cands:
            counts[c.etf] = counts.get(c.etf, 0) + 1
        self._set_cards(ranking, counts)
        have_scan, have_sec = bool(st.prices), ranking is not None and not ranking.empty
        if not have_scan and not have_sec:
            pass
        elif not have_sec:
            self.status.setText("Scan loaded. Sector ranking still needed: click Find Confluence "
                                "(or Refresh on the Sector Leaders tab).")
        elif not have_scan:
            self.status.setText("Sector ranking loaded. Stock scan still needed: click Find Confluence.")
        else:
            both = sum(c.both for c in self.cands)
            act = sum(c.actionable for c in self.cands)
            msg = (f"{datetime.now():%H:%M} · {len(self.cands)} setups in the top {self.top_n.value()} sectors "
                   f"({both} with both patterns, {act} actionable) out of {len(st.setups)} pressure points "
                   f"and {len(st.flags)} bull flags")
            if unknown:
                msg += f" · {unknown} skipped (sector unknown)"
            self.status.setText(msg)
        self.refresh_table()
        if self.table.rowCount() and not self.table.selectedItems():
            self.table.selectRow(0)

    def _filtered(self) -> list[Candidate]:
        mode = self.show_mode.currentText()
        q = self.search.text().strip().upper()
        out = []
        for c in self.cands:
            if mode == "Actionable only" and not c.actionable:
                continue
            if mode == "Both patterns only" and not c.both:
                continue
            if not self.state.adr_ok(c.adr_pct):
                continue
            if q and q not in c.ticker and q not in c.sector.upper() and q not in c.etf:
                continue
            out.append(c)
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
        for r, c in enumerate(rows):
            def put(col, item):
                item.setData(Qt.UserRole, c.ticker)
                t.setItem(r, COLUMNS.index(col), item)
            p = c.primary
            it = QTableWidgetItem(c.ticker)
            it.setFont(bold)
            put("Ticker", it)
            it = NumItem(c.score, f"{c.score:.0f}")
            it.setForeground(QColor(psi_color(c.score)))
            it.setFont(bold)
            put("Conf.", it)
            it = QTableWidgetItem(c.patterns)
            if c.both:
                it.setForeground(QColor(theme.GREEN))
                it.setFont(bold)
            put("Patterns", it)
            it = NumItem(c.sector_rank, f"#{c.sector_rank} {c.etf}")
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            put("Sector", it)
            put("Sect. Score", NumItem(c.sector_score, f"{c.sector_score:.0f}"))
            if c.setup:
                it = NumItem(c.setup.psi, f"{c.setup.stage} · {c.setup.psi:.0f}")
                it.setForeground(QColor(theme.STAGE_COLORS.get(c.setup.stage, theme.TEXT)))
            else:
                it = NumItem(None, "")
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            put("Pressure Pt", it)
            if c.flag:
                it = NumItem(c.flag.score, f"{c.flag.stage} · {c.flag.score:.0f}")
                it.setForeground(QColor(theme.FLAG_COLORS.get(c.flag.stage, theme.TEXT)))
            else:
                it = NumItem(None, "")
            it.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            put("Bull Flag", it)
            put("ADR%", NumItem(c.adr_pct, "" if c.adr_pct != c.adr_pct else f"{c.adr_pct:.1f}%"))
            put("RS", NumItem(c.rs_rating, f"{c.rs_rating:.0f}"))
            put("Price", NumItem(p.price, f"{p.price:.2f}"))
            put("Trigger", NumItem(p.buy_trigger, f"{p.buy_trigger:.2f}"))
            put("Stop", NumItem(p.stop, f"{p.stop:.2f}"))
            put("Risk", NumItem(p.risk_pct, f"{p.risk_pct:.1f}%"))
            put("Sector Name", QTableWidgetItem(c.sector_name))
        t.setSortingEnabled(True)
        hdr = t.horizontalHeader()
        if not self._user_sorted:
            t.sortItems(COLUMNS.index("Conf."), Qt.DescendingOrder)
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

    def _cand(self) -> Candidate | None:
        tk = self._current()
        return next((c for c in self.cands if c.ticker == tk), None) if tk else None

    def on_select(self):
        c = self._cand()
        if c is None:
            return
        self.chart_pick.blockSignals(True)
        self.chart_pick.clear()
        if c.setup:
            self.chart_pick.addItem("Pressure point")
        if c.flag:
            self.chart_pick.addItem("Bull flag")
        self.chart_pick.setCurrentText("Pressure point" if c.primary is c.setup else "Bull flag")
        self.chart_pick.blockSignals(False)
        self._draw_chart()
        self.gauge.set_value(c.score)
        self.bars.set_items([(k, c.components.get(k, 0), m) for k, m in confluence.MAX_POINTS.items()])
        self.detail.setText(self._detail_html(c))

    def _draw_chart(self):
        c = self._cand()
        if c is None:
            return
        df = self.state.prices.get(c.ticker)
        if df is None:
            return
        ema_p = self.state.settings.ema_period
        if self.chart_pick.currentText() == "Bull flag" and c.flag:
            self.chart.plot_flag(c.ticker, df, c.flag, ema_p)
        elif c.setup:
            self.chart.plot(c.ticker, df, c.setup, ema_p)

    def _detail_html(self, c: Candidate) -> str:
        m = theme.MUTED
        n_sec = 11
        s, f, p = c.setup, c.flag, c.primary
        lines = [f"<b style='font-size:14px'>{c.ticker}</b> <span style='color:{m}'>· {c.sector}</span>", ""]
        lines.append(f"{_ok(bool(s))} Pressure point" + (f": <b style='color:{theme.STAGE_COLORS.get(s.stage, theme.TEXT)}'>"
                                                       f"{s.stage}</b>, PSI {s.psi:.0f}" if s else ""))
        lines.append(f"{_ok(bool(f))} Bull flag" + (f": <b style='color:{theme.FLAG_COLORS.get(f.stage, theme.TEXT)}'>"
                                                  f"{f.stage}</b>, score {f.score:.0f}" if f else ""))
        lines.append(f"{_ok(True)} Sector {c.etf} ranks <b>#{c.sector_rank} of {n_sec}</b> (score {c.sector_score:.0f})")
        lines.append(f"{_ok(c.rotation > 0)} Sector rotating up ({c.rotation:+.1f})")
        lines.append(f"{_ok(c.sector_above_ema)} Sector ETF above its 21 EMA")
        lines.append(f"{_ok(c.rs_rating >= 80)} Stock RS {c.rs_rating:.0f}" + (" (≥ 80)" if c.rs_rating >= 80 else ""))
        lines.append(f"{_ok(c.actionable)} Actionable now")
        kind = "flag" if isinstance(p, Flag) else "pressure point"
        adr = "" if c.adr_pct != c.adr_pct or c.adr_pct <= 0 else f" · stop = {p.risk_pct / c.adr_pct:.1f} ADR"
        lines.append("")
        lines.append(f"<span style='color:{m}'>Levels from the {kind}:</span> buy "
                     f"<b style='color:{theme.GREEN}'>{p.buy_trigger:.2f}</b> · stop "
                     f"<b style='color:{theme.RED}'>{p.stop:.2f}</b> (−{p.risk_pct:.1f}%){adr}")
        return "<br>".join(lines)

    def export_csv(self):
        if not self.cands:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export confluence",
                                              f"confluence_{datetime.now():%Y%m%d_%H%M}.csv", "CSV (*.csv)")
        if path:
            confluence.to_frame(self._filtered()).to_csv(path, index=False)
            self.status.setText(f"Exported to {path}")
