from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
                               QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from PySide6.QtGui import QIcon

from ..config import APP_NAME, APP_VERSION, resource_path
from . import theme
from .bodies_tab import BodiesTab
from .pattern_tab import TAB_TITLES, PatternTab
from .confluence_tab import ConfluenceTab
from .explain_dialog import ExplainDialog
from .flag_tab import FlagTab
from .scanner_tab import ScannerTab
from .sector_tab import SectorTab
from .chart import set_ma_lines
from .settings_tab import SettingsTab
from .state import AppState
from .widgets import Worker

GUIDE = f"""
<style>
 body {{ color:{theme.TEXT}; font-size:13px; }} h2 {{ color:{theme.ACCENT}; }} h3 {{ color:{theme.TEXT}; margin-bottom:2px }}
 td {{ padding:4px 10px 4px 0; vertical-align:top }} .m {{ color:{theme.MUTED} }}
</style>
<h2>How the scanner finds a pressure point</h2>
<p>A pressure point is the price zone where pent-up supply has been absorbed by persistent institutional demand.
The scanner tests every stock in the chosen markets against five rules:</p>
<table>
<tr><td><b>1. Impulse</b></td><td>A sharp advance into the base (default ≥ 20% within 60 bars) on above-average volume.</td></tr>
<tr><td><b>2. Ceiling</b></td><td>The base begins at the first bar that reached the horizontal supply zone; the zone must be tested at least twice.</td></tr>
<tr><td><b>3. Shallowing pullbacks</b></td><td>Each retreat from the ceiling must be shallower than the last, with rising lows
 (e.g. 15% → 8% → 3%). Final pullback ≤ 10%. A later, deeper test restarts the count.</td></tr>
<tr><td><b>4. Confirmation</b></td><td>Volume dries up in the final coil (≤ 0.85× the 50-day average), price holds the 21 EMA, and
 no high-volume weekly drop has sliced through the 21 EMA inside the base (that invalidates the setup).</td></tr>
<tr><td><b>5. Execution</b></td><td>Buy trigger just above the ceiling; stop just under the final pullback low; targets at 2R / 3R / 5R;
 position sized to risk a fixed % of the account.</td></tr>
</table>
<h3>Stages</h3>
<p><b style='color:{theme.GREEN}'>Coiled</b> tight, within 3% of the trigger, volume dried up ·
<b style='color:{theme.AMBER}'>Forming</b> valid structure, not ready ·
<b style='color:{theme.ACCENT}'>Breakout</b> cleared the trigger in the last few sessions (check breakout volume ≥ 1.5×) ·
<b style='color:{theme.PURPLE}'>Extended</b> more than 5% past the trigger ·
<b style='color:{theme.RED}'>Failed</b> fell back into the base or below the stop.</p>
<h3>P.S.I. gauge (0–100)</h3>
<p>Impulse 15 · Structure 25 · Volume 20 · Proximity 10 · Trend 10 · Relative strength 10 · Institutional footprint 10.
Footprint points are only added after a Deep Check.</p>
<h3>Deep Check — institutional footprint</h3>
<p><b>Insider buying:</b> open-market purchases (code P) on SEC Form 4 within the lookback window.<br>
<b>Unusual options:</b> contracts trading at ≥ 2× open interest and ≥ 500 contracts, from Yahoo's end-of-day option chains.
<span class='m'>This approximates sweep activity; true sweep/block detection needs a paid real-time feed.</span><br>
<b>Dark-pool proxy:</b> FINRA's daily off-exchange short-volume ratio. Readings ≥ 50% mean market makers are shorting
to fill large buy orders (the same idea behind the DIX index).</p>
<p class='m'>The SEC requires a name and email for Form 4 lookups. You're asked on first launch; change it under Settings → SEC identity.</p>
<h3>ADR%</h3>
<p><b>Average Daily Range %</b>: the average of (High ÷ Low − 1) over the last 20 bars (change the period in Settings).
A stock with an ADR% of 5 typically travels about 5% from low to high in a day. The trade plan also shows the stop
distance in ADRs: a stop of 1 ADR or less is tight for that stock, one of 2+ ADRs is wide.</p>
<h3>Bull Flags</h3>
<p>The same scan also looks for <b>bull flags</b>: a fast <b>flagpole</b> advance (default ≥ 15% in 3–20 bars, on at
least average volume), then a <b>flag</b> of 3–20 bars that drifts sideways or down, gives back no more than half the
pole, and trades on lighter volume than the pole. The trigger is just above the flag high, the stop just under the flag
low, and the <b>measured move</b> target is the trigger plus the pole's height.</p>
<p>A push above the flag on light volume (under the breakout-volume setting, 1.5× by default) that closes back
inside the flag doesn't count as a failure: the stock stays <b>Flagging</b>, the flag widens to include the push, and the
trigger moves above the push's high. A breakout on strong volume that closes back inside, or any close below the flag low,
is <b>Failed</b>. Turn this off under Settings → Bull flags.</p>
<p>The strip at the top of the tab compares the two patterns: how many flags are also pressure points, how many pressure
points are flagging, and <b>Overlap vs chance</b>, which divides the share of pressure points that are flagging by the
share of all scanned stocks that are flagging. 1.0x means no relationship; well above 1 means the patterns tend to show up
together. With only a handful of either pattern, treat it as a hint rather than a result.</p>
<h3>More bullish patterns</h3>
<p>Seven more tabs, each found by the same scan: <b>Bull Pennants</b> (a flagpole, then a short pause that narrows to a
point), <b>Bull Wedges</b> (falling wedges: two falling, converging lines with the upper one steeper), <b>Ascending
Triangles</b> (a flat ceiling tested twice or more with rising lows), <b>Sym. Triangles</b> (after an advance,
falling highs and rising lows squeezing toward a point), <b>Cup &amp; Handle</b> (a rounded base between two
similar highs after an advance, then a short, shallow handle), <b>Inverse Head &amp; Shoulders</b> (three lows after a
decline, the middle one deepest, under a neckline) and <b>Double Bottoms</b> (two similar lows after a decline with a
12%+ rally between them). Each lists stocks still <b>Forming</b> within 10% of the trigger, or that closed above it in the
last 3 sessions (<b>Breakout</b>), with a buy trigger above the breakout level, a stop under the pattern's last support, a
measured-move target, and a 0–100 score (shape 40, closeness to the trigger 20, quiet recent volume 15, trend 15, tight stop
10). <b>Also</b> shows the other patterns the same stock is in. Thresholds are under Settings → Other bullish patterns.</p>
<p class='m'>Swing highs and lows need 3 bars on each side to count, so a pattern's newest swing appears 3 days after it
happens. Chart patterns are partly in the eye of the beholder: these rules aim to catch the clear cases, and on random price
data they still match a few percent of the time.</p>
<h3>Candle Bodies</h3>
<p>Every scan also runs the pressure-point and bull-flag rules a second time on <b>candle bodies</b>: each candle's high
becomes the top of its open-close body and its low the bottom, so wicks are ignored. Ceilings, flag highs and triggers
then sit where bodies stalled rather than where a wick spiked, a breakout needs a body (a close or a gap open) above the
trigger, and stops go under the lowest body. That stop is often tighter, but bodies also smooth out small dips, so
a tiny final pullback that only shows in the wicks can leave the wick stop closer. The tab lists each pattern as found on
<b>Both</b>, <b>Bodies only</b> or <b>Wicks only</b>, with both sets of levels side by side, and for a pattern missing on
one side it names the rule that stopped it. The cards compare the counts, how many breakouts a body confirms, median stop
distance on bodies vs wicks, and how much of a typical candle is body. ADR% still uses the full candle.</p>
<h3>Confluence</h3>
<p>Keeps only the pressure points and bull flags whose sector ranks in the <b>top N</b> of the 11 SPDR sectors on the
Sector Leaders ranking (default top 3, ranked by the composite score or any single timeframe). <b>Find Confluence</b>
runs the stock scan and the sector refresh together. Each stock gets a <b>confluence score</b> (0–100):
pattern quality 40 (the better of PSI and flag score, plus 10 when it is both a pressure point and a bull flag) ·
sector leadership 30 · the stock's RS 15 · sector momentum 15 (sector rotating up, sector ETF above its 21 EMA).
Trade levels come from the actionable pattern, the pressure point first.</p>
<p class='m'>Stocks are matched to sectors by their GICS sector, so industry-group ETFs (semis, biotech…) are not used
here. Watchlist tickers need a sector after the comma (e.g. <code>NVDA, Information Technology</code>).</p>
<h3>Choosing markets</h3>
<p>The <b>Markets</b> box at the top of every scan tab is a list you can tick: pick one market or any combination, for
example S&amp;P 500 plus Russell 2000. A stock that is in several is scanned once. <b>Select all</b>, <b>Clear</b> and two
presets (S&amp;P 1500, S&amp;P 500 + Nasdaq-100) are at the bottom of the list, and the selection is remembered. More markets
means more stocks to download, so a big combination takes longer the first time.</p>
<h3>Russell 2000</h3>
<p>Tick <b>Russell 2000</b> in any Markets list. The list comes from the holdings file of iShares' Russell 2000 ETF (IWM),
refreshed weekly, since Wikipedia doesn't publish the full membership. It's about 1,950 stocks, so the first scan downloads
for a minute or two; later scans use the cache. Many of them trade under $10 or thinly, so with the default filters
(Settings → minimum price $10, $20M a day) roughly a third get scanned. Lower those to include more small caps.</p>
<h3>ADR% filter</h3>
<p>Tick <b>ADR%</b> at the top right and set a range (say 3% to 10%) to show only stocks that typically move that much in a
day. It filters every results table at once: Pressure Points, Bull Flags, the seven pattern tabs, Candle Bodies and
Confluence, and CSV exports follow it. It only hides rows; the scan itself doesn't change. Stocks whose ADR% is unknown are
hidden while the filter is on. Your range is remembered.</p>
<h3>Chart moving averages</h3>
<p>Charts show four moving averages, named in the legend next to the title: by default the 21-day exponential (orange),
50-day simple (purple), 100-day simple (teal) and 200-day simple (pink). Under <b>Settings → Chart moving averages</b> you can
hide any of them or change its type (Simple, Exponential, Weighted or Hull) and length; open charts redraw when you save.
A line only starts once there's enough history (a 200-day line needs 200 days). These lines are display only: the scan rules
keep using the <b>Trend EMA period</b> setting and the 50- and 200-day simple averages.</p>
<h3>Explain a ticker</h3>
<p>Type any symbol in the <b>Explain a ticker</b> box at the top right. It shows which index lists (and your watchlist)
hold it, then runs the pressure-point and bull-flag rules on it one by one: ✓ for each rule it passes and ✗ for the first
one that stops it, with the actual numbers and the threshold. It also shows where its sector ranks and whether it would
make the Confluence tab.</p>
<h3>Sector Leaders</h3>
<p>Returns for the 11 SPDR sector ETFs (plus optional industry-group ETFs) over 1D, 1W, 2W, 3W, 1M and 2M, shown
absolute or relative to SPY. <b>Score</b> is the weighted average rank across all six timeframes. <b>Rotation</b> compares
the short-term rank with the 2-month rank to show which groups are gaining or losing leadership. <b>Setups</b> counts the
pressure points the last scan found in that sector.</p>
<p class='m'>Educational tool, not investment advice. Data comes from free public sources and may be delayed or incomplete.</p>
"""


class MainWindow(QMainWindow):
    def __init__(self, state: AppState):
        super().__init__()
        self.state = state
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}" + ("  —  DEMO DATA" if state.demo else ""))
        self.setWindowIcon(QIcon(str(resource_path("assets/app.ico"))))
        self.resize(1560, 940)

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        head = QWidget()
        head.setStyleSheet(f"background:{theme.PANEL};border-bottom:1px solid {theme.BORDER}")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 10, 16, 10)
        logo = QLabel(f"<img src='{resource_path('assets/app.png').as_posix()}' width='26' height='26' "
                      f"style='vertical-align:middle'>"
                      f"<span style='font-size:17px;font-weight:800'>&nbsp;Pressure Point</span>"
                      f"<span style='font-size:17px;font-weight:300;color:{theme.MUTED}'>&nbsp;Scanner</span>")
        logo.setStyleSheet("background:transparent;border:none")
        hl.addWidget(logo)
        hl.addStretch(1)
        # ADR% filter: applies to every results table
        s0 = state.settings
        self.adr_on = QCheckBox("ADR%")
        self.adr_on.setToolTip("Only show results whose ADR% (average daily range) is in this range, on every tab")
        self.adr_on.setChecked(bool(s0.adr_filter_on))
        hl.addWidget(self.adr_on)
        self.adr_min = QDoubleSpinBox()
        self.adr_max = QDoubleSpinBox()
        for sp, val in ((self.adr_min, s0.adr_min), (self.adr_max, s0.adr_max)):
            sp.setRange(0, 100)
            sp.setDecimals(1)
            sp.setSingleStep(0.5)
            sp.setSuffix("%")
            sp.setFixedWidth(78)
            sp.setValue(float(val))
            sp.setEnabled(self.adr_on.isChecked())
        hl.addWidget(self.adr_min)
        hl.addWidget(QLabel("to"))
        hl.addWidget(self.adr_max)
        self.adr_on.toggled.connect(self._adr_changed)
        self.adr_min.valueChanged.connect(self._adr_changed)
        self.adr_max.valueChanged.connect(self._adr_changed)
        hl.addSpacing(16)
        self.explain_box = QLineEdit()
        self.explain_box.setPlaceholderText("Explain a ticker…")
        self.explain_box.setToolTip("Type a symbol to see which universes hold it and which scan rules it passes or fails")
        self.explain_box.setFixedWidth(170)
        self.explain_box.returnPressed.connect(self.explain_ticker)
        hl.addWidget(self.explain_box)
        b = QPushButton("Explain")
        b.clicked.connect(self.explain_ticker)
        hl.addWidget(b)
        hl.addSpacing(16)
        ver = QLabel(f"v{APP_VERSION}")
        ver.setStyleSheet(f"color:{theme.MUTED};background:transparent;border:none")
        if state.demo:
            d = QLabel("DEMO MODE · synthetic data")
            d.setStyleSheet(f"color:{theme.AMBER};font-weight:700;background:transparent;border:none")
            hl.addWidget(d)
        hl.addWidget(ver)
        v.addWidget(head)

        self.tabs = QTabWidget()
        self.scanner = ScannerTab(state)
        unis = self.scanner.universe.items()
        self.flags = FlagTab(state, unis)
        self.confluence = ConfluenceTab(state, unis)
        self.bodies = BodiesTab(state, unis)
        self.pattern_tabs = {k: PatternTab(state, k, unis) for k in TAB_TITLES}
        self._conf_worker: Worker | None = None
        self.sectors = SectorTab(state)
        self.settings = SettingsTab(state)
        set_ma_lines(state.settings)
        self.settings.saved.connect(lambda: set_ma_lines(self.state.settings))
        guide = QTextBrowser()
        guide.setHtml(GUIDE)
        guide.setOpenExternalLinks(True)
        guide.setStyleSheet(f"background:{theme.BG};border:none;padding:18px 28px")
        self.tabs.addTab(self.scanner, "Pressure Points")
        self.tabs.addTab(self.flags, "Bull Flags")
        for k, tab in self.pattern_tabs.items():
            self.tabs.addTab(tab, TAB_TITLES[k].replace("&", "&&"))  # a single & is a Qt shortcut marker
        self.tabs.addTab(self.bodies, "Candle Bodies")
        self.tabs.addTab(self.sectors, "Sector Leaders")
        self.tabs.addTab(self.confluence, "Confluence")
        self.tabs.addTab(self.settings, "Settings")
        self.tabs.addTab(guide, "Guide")
        self.scanner.setups_changed.connect(self.sectors.render)
        self.scanner.setups_changed.connect(self.flags.render)
        self.scanner.busy_changed.connect(self.flags.set_busy)
        self.scanner.progress_changed.connect(self.flags.on_progress)
        self.scanner.universe.changed.connect(self.flags.set_markets)
        self.flags.universe_changed.connect(self.scanner.universe.set_markets)
        self.flags.scan_requested.connect(self.scanner.start_scan)
        # confluence: re-rank whenever the scan or the sector table changes
        self.scanner.setups_changed.connect(self.confluence.render)
        self.sectors.table_changed.connect(self.confluence.render)
        self.scanner.busy_changed.connect(self.confluence.set_busy)
        self.scanner.progress_changed.connect(self.confluence.on_progress)
        self.scanner.universe.changed.connect(self.confluence.set_markets)
        self.confluence.universe_changed.connect(self.scanner.universe.set_markets)
        self.confluence.build_requested.connect(self.build_confluence)
        self.scanner.setups_changed.connect(self.bodies.render)
        self.scanner.busy_changed.connect(self.bodies.set_busy)
        self.scanner.progress_changed.connect(self.bodies.on_progress)
        self.scanner.universe.changed.connect(self.bodies.set_markets)
        self.bodies.universe_changed.connect(self.scanner.universe.set_markets)
        self.bodies.scan_requested.connect(self.scanner.start_scan)
        for tab in self.pattern_tabs.values():
            self.scanner.setups_changed.connect(tab.render)
            self.scanner.busy_changed.connect(tab.set_busy)
            self.scanner.progress_changed.connect(tab.on_progress)
            self.scanner.universe.changed.connect(tab.set_markets)
            tab.universe_changed.connect(self.scanner.universe.set_markets)
            tab.scan_requested.connect(self.scanner.start_scan)
        for t in (self.flags, self.confluence, self.bodies, *self.pattern_tabs.values()):
            t.set_markets(self.scanner.universe.markets())  # start every tab on the remembered selection
        v.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        self.statusBar().setStyleSheet(f"color:{theme.MUTED}")
        self.statusBar().showMessage("Educational tool — not investment advice. Data: Yahoo Finance, SEC EDGAR, FINRA.")

    def build_confluence(self):
        """One click: stock scan (pressure points + bull flags) and sector leadership, then the Confluence tab."""
        if self._conf_worker and self._conf_worker.isRunning():
            return
        scan_job, sector_job = self.scanner.scan_job(), self.sectors.refresh_job()

        def job(progress, cancelled):
            progress(0, 1, "Ranking sectors…")
            etf_prices = sector_job(progress, cancelled)
            if cancelled():
                raise RuntimeError("Cancelled.")
            return scan_job(progress, cancelled), etf_prices

        def done(res):
            scan_res, etf_prices = res
            self.sectors.loaded(etf_prices)
            self.scanner._scan_done(scan_res)  # emits setups_changed -> every tab re-renders

        def failed(msg):
            self.confluence.status.setText("Error: " + msg.splitlines()[0])
            self.scanner._failed(msg)

        self.scanner.set_busy(True)
        self.confluence.btn.setEnabled(False)
        w = Worker(job, self)
        w.progress.connect(self.scanner._on_progress)
        w.done.connect(done)
        w.failed.connect(failed)
        w.finished.connect(lambda: self.scanner.set_busy(False))
        self.scanner.worker = w  # so the Pressure Points tab's Cancel button works too
        self._conf_worker = w
        w.start()

    def explain_ticker(self):
        t = self.explain_box.text().strip().upper()
        if not t:
            return
        ExplainDialog(self.state, t, self.confluence.top_n.value(), self).show()

    def _adr_changed(self, *_):
        s = self.state.settings
        s.adr_filter_on = self.adr_on.isChecked()
        s.adr_min, s.adr_max = float(self.adr_min.value()), float(self.adr_max.value())
        self.adr_min.setEnabled(s.adr_filter_on)
        self.adr_max.setEnabled(s.adr_filter_on)
        try:
            s.save()
        except Exception:
            pass
        tabs = [self.scanner, self.flags, self.bodies, self.confluence, *self.pattern_tabs.values()]
        for tab in tabs:
            tab.refresh_table()
