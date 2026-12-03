from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QMessageBox, QProgressBar, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from .. import data
from ..demo import demo_etfs
from ..sectors import GICS_TO_ETF, TIMEFRAMES, etf_universe, leadership_table, relative_strength_lines
from . import theme
from .state import AppState
from .widgets import NumItem, Worker

LINE_COLORS = [theme.ACCENT, theme.GREEN, theme.AMBER, theme.PURPLE, "#ff7ab6", "#4dd4c6", "#e6e15c", "#9aa5b1"]


def heat(v: float, vmax: float) -> QColor:
    if v != v or vmax <= 0:
        return QColor(theme.PANEL)
    a = min(1.0, abs(v) / vmax)
    base = QColor(theme.GREEN if v >= 0 else theme.RED)
    base.setAlpha(int(25 + 150 * a))
    return base


class LabelAxis(pg.AxisItem):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.labels: list[str] = []

    def tickStrings(self, values, scale, spacing):
        return [self.labels[int(v)] if 0 <= int(v) < len(self.labels) and abs(v - int(v)) < 1e-6 else "" for v in values]


class LeaderStrip(QWidget):
    """Six compact cards: the top 3 groups for each timeframe."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)
        self.cards = {}
        for lab in TIMEFRAMES:
            f = QFrame()
            f.setObjectName("card")
            v = QVBoxLayout(f)
            v.setContentsMargins(10, 8, 10, 8)
            v.setSpacing(2)
            t = QLabel({"1D": "TODAY", "1W": "1 WEEK", "2W": "2 WEEKS", "3W": "3 WEEKS", "1M": "1 MONTH",
                        "2M": "2 MONTHS"}[lab])
            t.setStyleSheet(f"color:{theme.MUTED};font-size:11px;font-weight:700;letter-spacing:1px;background:transparent")
            v.addWidget(t)
            body = QLabel("—")
            body.setTextFormat(Qt.RichText)
            body.setStyleSheet("background:transparent")
            v.addWidget(body)
            self.cards[lab] = body
            self.lay.addWidget(f, 1)

    def update_from(self, tab: pd.DataFrame, rel: bool):
        for lab, body in self.cards.items():
            col = f"rel_{lab}" if rel else lab
            top = tab.sort_values(col, ascending=False).head(3)
            lines = []
            for i, (_, r) in enumerate(top.iterrows()):
                c = theme.GREEN if r[col] >= 0 else theme.RED
                lines.append(f"<span style='color:{theme.MUTED}'>{i + 1}</span> <b>{r['ETF']}</b> "
                             f"<span style='color:{theme.MUTED};font-size:11px'>{r['Name'][:20]}</span> "
                             f"<b style='color:{c}'>{r[col]:+.1f}%</b>")
            body.setText("<br>".join(lines))


class SectorTab(QWidget):
    table_changed = Signal()

    def __init__(self, state: AppState, parent=None):
        super().__init__(parent)
        self.state = state
        self.worker: Worker | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        bar = QHBoxLayout()
        self.btn = QPushButton("Refresh Sector Leadership")
        self.btn.setObjectName("primary")
        self.btn.clicked.connect(self.refresh)
        bar.addWidget(self.btn)
        self.ind = QCheckBox("Include industry groups")
        self.ind.setChecked(state.settings.include_industry_groups)
        self.ind.toggled.connect(self._toggle_ind)
        bar.addWidget(self.ind)
        bar.addSpacing(16)
        bar.addWidget(QLabel("Show"))
        self.mode = QComboBox()
        self.mode.addItems(["Absolute return", f"Relative to {state.settings.benchmark}"])
        self.mode.currentIndexChanged.connect(self.render)
        bar.addWidget(self.mode)
        bar.addWidget(QLabel("Rank by"))
        self.tf_btns = {}
        for lab in ["Composite"] + list(TIMEFRAMES):
            b = QPushButton(lab)
            b.setCheckable(True)
            b.setStyleSheet("padding:5px 8px")
            b.setMinimumWidth(40)
            b.clicked.connect(lambda _=False, l=lab: self._pick_tf(l))
            bar.addWidget(b)
            self.tf_btns[lab] = b
        self.tf_btns["Composite"].setChecked(True)
        self.tf = "Composite"
        bar.addStretch(1)
        self.status = QLabel("Click Refresh to load sector ETFs.")
        self.status.setObjectName("muted")
        bar.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setFixedSize(160, 8)
        self.progress.setRange(0, 1)
        bar.addWidget(self.progress)
        root.addLayout(bar)

        self.strip = LeaderStrip()
        root.addWidget(self.strip)

        split = QSplitter(Qt.Horizontal)
        self.cols = ["ETF", "Name", *TIMEFRAMES, "Score", "Rotation", ">21EMA", "Setups"]
        self.table = QTableWidget(0, len(self.cols))
        self.table.setHorizontalHeaderLabels(self.cols)
        tips = {"Score": "Composite leadership 0-100: weighted average rank percentile across all six timeframes",
                "Rotation": "2-month rank minus average 1W/2W rank. Positive = gaining leadership, negative = fading",
                "Setups": "Pressure points found in this sector by the last scan (SPDR sectors only)"}
        for i, c in enumerate(self.cols):
            if c in tips:
                self.table.horizontalHeaderItem(i).setToolTip(tips[c])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(27)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._draw_rs)
        split.addWidget(self.table)

        right = QSplitter(Qt.Vertical)
        self.lab_axis = LabelAxis("left")
        self.barplot = pg.PlotWidget(axisItems={"left": self.lab_axis})
        self.barplot.showGrid(x=True, y=False, alpha=0.12)
        self.barplot.setMenuEnabled(False)
        self.barplot.hideButtons()
        self.barplot.setMouseEnabled(x=False, y=False)
        self.barplot.getAxis("left").setWidth(56)
        self.bar_title = QLabel()
        right.addWidget(self._wrap("Top 15 leaders", self.barplot, self.bar_title))
        self.rsplot = pg.PlotWidget()
        self.rsplot.showGrid(x=False, y=True, alpha=0.12)
        self.rsplot.setMenuEnabled(False)
        self.rsplot.hideButtons()
        self.rs_legend = self.rsplot.addLegend(offset=(8, 8), labelTextColor=theme.TEXT, brush=pg.mkBrush(theme.PANEL2))
        self.rs_title = QLabel()
        right.addWidget(self._wrap("Relative strength vs benchmark · 2 months (rebased to 100)", self.rsplot, self.rs_title))
        split.addWidget(right)
        split.setSizes([820, 640])
        root.addWidget(split, 1)

    def _wrap(self, title, w, extra=None):
        f = QFrame()
        f.setObjectName("card")
        v = QVBoxLayout(f)
        v.setContentsMargins(10, 8, 10, 8)
        t = QLabel(title.upper())
        t.setStyleSheet(f"color:{theme.MUTED};font-size:11px;font-weight:700;letter-spacing:1px;background:transparent")
        v.addWidget(t)
        if extra is not None:
            extra.setStyleSheet(f"color:{theme.MUTED};background:transparent")
            v.addWidget(extra)
        v.addWidget(w, 1)
        return f

    # ------------------------------------------------------------------
    def _toggle_ind(self, on):
        self.state.settings.include_industry_groups = on
        if self.state.etf_prices:
            self._compute()

    def _pick_tf(self, lab):
        self.tf = lab
        for k, b in self.tf_btns.items():
            b.setChecked(k == lab)
        self.render()

    def refresh_job(self):
        """Sector-ETF download as a background job; reused by the Confluence tab."""
        s = self.state.settings
        demo = self.state.demo
        tickers = list(etf_universe(True)) + [s.benchmark]

        def job(progress, cancelled):
            if demo:
                return demo_etfs(tickers)
            return data.cached_download(tickers, 200, max_age_min=15, progress=progress, cancelled=cancelled)

        return job

    def refresh(self):
        job = self.refresh_job()
        self.btn.setEnabled(False)
        self.worker = Worker(job, self)
        self.worker.progress.connect(lambda i, n, m: (self.progress.setRange(0, max(n, 1)), self.progress.setValue(i),
                                                      self.status.setText(m)))
        self.worker.done.connect(self._loaded)
        self.worker.failed.connect(lambda m: (self.status.setText("Error"), QMessageBox.warning(self, "Sectors", m)))
        self.worker.finished.connect(lambda: self.btn.setEnabled(True))
        self.worker.start()

    def loaded(self, prices):
        self._loaded(prices)

    def _loaded(self, prices):
        self.state.etf_prices = prices
        self._compute()
        last = max((df.index[-1] for df in prices.values() if len(df)), default=None)
        self.status.setText(f"Updated {datetime.now():%H:%M}" + (f" · data through {last:%b %d}" if last is not None else ""))

    def _compute(self):
        s = self.state.settings
        self.state.sector_table = leadership_table(self.state.etf_prices, etf_universe(self.ind.isChecked()), s.benchmark)
        self.render()
        self.table_changed.emit()

    # ------------------------------------------------------------------
    def render(self):
        tab = self.state.sector_table
        if tab is None or tab.empty:
            return
        rel = self.mode.currentIndex() == 1
        key = "Score" if self.tf == "Composite" else (f"rel_{self.tf}" if rel else self.tf)
        tab = tab.sort_values(key, ascending=False).reset_index(drop=True)
        self.strip.update_from(tab, rel)

        counts = {}
        for x in self.state.setups:
            etf = GICS_TO_ETF.get(x.sector)
            if etf:
                counts[etf] = counts.get(etf, 0) + 1

        t = self.table
        t.setSortingEnabled(False)
        t.setRowCount(len(tab))
        vmax = {lab: np.nanmax(np.abs(tab[f"rel_{lab}" if rel else lab].to_numpy(float))) for lab in TIMEFRAMES}
        bold = QFont()
        bold.setBold(True)
        for r, row in tab.iterrows():
            it = QTableWidgetItem(row["ETF"])
            it.setFont(bold)
            t.setItem(r, 0, it)
            nm = QTableWidgetItem(row["Name"])
            if row["Group"] == "Sector":
                nm.setFont(bold)
                nm.setToolTip("SPDR sector ETF")
            else:
                nm.setForeground(QColor(theme.MUTED))
                nm.setToolTip("Industry-group ETF")
            t.setItem(r, 1, nm)
            for j, lab in enumerate(TIMEFRAMES):
                v = float(row[f"rel_{lab}" if rel else lab])
                it = NumItem(v, f"{v:+.2f}%")
                it.setBackground(heat(v, vmax[lab]))
                it.setToolTip(f"Rank #{row[f'rank_{lab}']} of {len(tab)} · abs {row[lab]:+.2f}% · vs benchmark {row[f'rel_{lab}']:+.2f}%")
                if lab == self.tf:
                    it.setFont(bold)
                t.setItem(r, 2 + j, it)
            c0 = 2 + len(TIMEFRAMES)
            it = NumItem(row["Score"], f"{row['Score']:.0f}")
            it.setFont(bold)
            it.setForeground(QColor(theme.GREEN if row["Score"] >= 65 else (theme.AMBER if row["Score"] >= 40 else theme.RED)))
            t.setItem(r, c0, it)
            rot = float(row["Rotation"])
            it = NumItem(rot, ("▲ " if rot > 0.5 else "▼ " if rot < -0.5 else "• ") + f"{rot:+.1f}")
            it.setForeground(QColor(theme.GREEN if rot > 0.5 else theme.RED if rot < -0.5 else theme.MUTED))
            t.setItem(r, c0 + 1, it)
            it = QTableWidgetItem("✓" if row["Above21EMA"] else "✗")
            it.setForeground(QColor(theme.GREEN if row["Above21EMA"] else theme.RED))
            it.setTextAlignment(Qt.AlignCenter)
            t.setItem(r, c0 + 2, it)
            n = counts.get(row["ETF"])
            t.setItem(r, c0 + 3, NumItem(n or 0, str(n) if n else ""))
        t.setSortingEnabled(True)
        sort_col = self.cols.index("Score") if self.tf == "Composite" else self.cols.index(self.tf)
        t.sortItems(sort_col, Qt.DescendingOrder)
        self._draw_bars(tab, key)
        self._draw_rs()

    def _draw_bars(self, tab, key):
        p = self.barplot
        p.clear()
        sub = tab.head(15).iloc[::-1].reset_index(drop=True)  # best at the top
        rel = self.mode.currentIndex() == 1
        self.bar_title.setText("Composite leadership score" if key == "Score" else
                               f"{self.tf} return" + (f" relative to {self.state.settings.benchmark}" if rel else ""))
        vals = sub[key].to_numpy(float)
        brushes = [pg.mkBrush(theme.GREEN if v >= 0 else theme.RED) for v in vals]
        if key == "Score":
            brushes = [pg.mkBrush(theme.ACCENT)] * len(vals)
        p.addItem(pg.BarGraphItem(x0=np.zeros(len(vals)), y=np.arange(len(vals)), height=0.66, width=vals,
                                  brushes=brushes, pens=[pg.mkPen(None)] * len(vals)))
        self.lab_axis.labels = list(sub["ETF"])
        self.lab_axis.setTicks([[(i, e) for i, e in enumerate(sub["ETF"])]])
        for i, v in enumerate(vals):
            txt = f"{v:.0f}" if key == "Score" else f"{v:+.1f}%"
            ti = pg.TextItem(html=f"<span style='color:{theme.TEXT};font-size:10px'>{txt}</span>",
                             anchor=(0 if v >= 0 else 1, 0.5))
            ti.setPos(v, i)
            p.addItem(ti)
        lo, hi = min(0, np.nanmin(vals)), max(0, np.nanmax(vals))
        pad = (hi - lo) * 0.18 or 1
        p.setXRange(lo - (pad if lo < 0 else 0), hi + pad)
        p.setYRange(-0.7, len(vals) - 0.3)

    def _draw_rs(self):
        tab = self.state.sector_table
        if tab is None or tab.empty:
            return
        sel = [self.table.item(i.row(), 0).text() for i in self.table.selectionModel().selectedRows()]
        if not sel:
            sel = [self.table.item(r, 0).text() for r in range(min(5, self.table.rowCount()))]
            self.rs_title.setText("Top 5 shown · select rows (Ctrl/⌘-click) to compare others")
        else:
            self.rs_title.setText(f"{len(sel)} selected")
        lines = relative_strength_lines(self.state.etf_prices, sel[:8], self.state.settings.benchmark, 42)
        p = self.rsplot
        p.clear()
        self.rs_legend.clear()
        p.addItem(pg.InfiniteLine(pos=100, angle=0, pen=pg.mkPen(theme.BORDER, width=1, style=Qt.DashLine)))
        for i, (t, ser) in enumerate(lines.items()):
            p.plot(np.arange(len(ser)), ser.to_numpy(), pen=pg.mkPen(LINE_COLORS[i % len(LINE_COLORS)], width=2),
                   name=f"{t}  {ser.iloc[-1] - 100:+.1f}%")
        if lines:
            idx = next(iter(lines.values())).index
            ax = p.getAxis("bottom")
            ax.setTicks([[(i, idx[i].strftime("%b %d")) for i in range(0, len(idx), max(1, len(idx) // 6))]])
