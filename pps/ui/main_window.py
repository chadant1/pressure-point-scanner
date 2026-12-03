from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from PySide6.QtGui import QIcon

from ..config import APP_NAME, APP_VERSION, resource_path
from . import theme
from .flag_tab import FlagTab
from .scanner_tab import ScannerTab
from .sector_tab import SectorTab
from .settings_tab import SettingsTab
from .state import AppState

GUIDE = f"""
<style>
 body {{ color:{theme.TEXT}; font-size:13px; }} h2 {{ color:{theme.ACCENT}; }} h3 {{ color:{theme.TEXT}; margin-bottom:2px }}
 td {{ padding:4px 10px 4px 0; vertical-align:top }} .m {{ color:{theme.MUTED} }}
</style>
<h2>How the scanner finds a pressure point</h2>
<p>A pressure point is the price zone where pent-up supply has been absorbed by persistent institutional demand.
The scanner tests every stock in the chosen universe against five rules:</p>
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
<p>The strip at the top of the tab compares the two patterns: how many flags are also pressure points, how many pressure
points are flagging, and <b>Overlap vs chance</b>, which divides the share of pressure points that are flagging by the
share of all scanned stocks that are flagging. 1.0x means no relationship; well above 1 means the patterns tend to show up
together. With only a handful of either pattern, treat it as a hint rather than a result.</p>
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
        self.flags = FlagTab(state, [self.scanner.universe.itemText(i) for i in range(self.scanner.universe.count())])
        self.sectors = SectorTab(state)
        self.settings = SettingsTab(state)
        guide = QTextBrowser()
        guide.setHtml(GUIDE)
        guide.setOpenExternalLinks(True)
        guide.setStyleSheet(f"background:{theme.BG};border:none;padding:18px 28px")
        self.tabs.addTab(self.scanner, "Pressure Points")
        self.tabs.addTab(self.flags, "Bull Flags")
        self.tabs.addTab(self.sectors, "Sector Leaders")
        self.tabs.addTab(self.settings, "Settings")
        self.tabs.addTab(guide, "Guide")
        self.scanner.setups_changed.connect(self.sectors.render)
        self.scanner.setups_changed.connect(self.flags.render)
        self.scanner.busy_changed.connect(self.flags.set_busy)
        self.scanner.progress_changed.connect(self.flags.on_progress)
        self.scanner.universe.currentIndexChanged.connect(self.flags.set_universe_index)
        self.flags.universe_changed.connect(self.scanner.universe.setCurrentIndex)
        self.flags.scan_requested.connect(self.scanner.start_scan)
        v.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        self.statusBar().setStyleSheet(f"color:{theme.MUTED}")
        self.statusBar().showMessage("Educational tool — not investment advice. Data: Yahoo Finance, SEC EDGAR, FINRA.")
