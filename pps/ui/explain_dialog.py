"""'Explain a ticker' window: every scan rule the stock passes or fails, plus its chart."""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QSplitter, QTextBrowser, QVBoxLayout

from .. import data
from ..explain import Report, explain
from ..universe import INDEXES, load_index, load_watchlist
from . import theme
from .chart import StockChart
from .state import AppState
from .widgets import Worker


def report_html(rep: Report) -> str:
    m = theme.MUTED
    out = [f"<style>td{{padding:2px 8px 2px 0;vertical-align:top}} .m{{color:{m}}}</style>"]
    for sec in rep.sections:
        col = theme.GREEN if sec.good else (theme.RED if sec.good is False else theme.TEXT)
        out.append(f"<h3 style='margin:12px 0 2px 0'>{html.escape(sec.title)}"
                   + (f" &nbsp;<span style='color:{col};font-size:13px'>{html.escape(sec.verdict)}</span>"
                      if sec.verdict else "") + "</h3>")
        if sec.steps:
            out.append("<table>")
            for ok, rule, detail in sec.steps:
                mark = ("<span style='color:%s'>✓</span>" % theme.GREEN if ok
                        else "<span style='color:%s'>✗</span>" % theme.RED if ok is False
                        else "<span class='m'>•</span>")
                out.append(f"<tr><td>{mark}</td><td><b>{html.escape(rule)}</b></td>"
                           f"<td class='m'>{html.escape(str(detail))}</td></tr>")
            out.append("</table>")
    out.append("<p class='m'>Rules are checked in order and stop at the first failure, so a ✗ marks the rule that "
               "stopped it and later rules weren't checked. Thresholds are under Settings.</p>")
    return "".join(out)


class ExplainDialog(QDialog):
    def __init__(self, state: AppState, ticker: str, top_n: int = 3, parent=None):
        super().__init__(parent)
        self.state = state
        self.ticker = ticker.upper().strip().replace(".", "-")
        self.setWindowTitle(f"Explain {self.ticker}")
        self.resize(1380, 820)
        lay = QVBoxLayout(self)
        self.head = QLabel(f"<span style='font-size:17px;font-weight:800'>{self.ticker}</span>"
                           f"<span style='color:{theme.MUTED}'> &nbsp;checking the scan rules…</span>")
        lay.addWidget(self.head)
        split = QSplitter(Qt.Horizontal)
        self.text = QTextBrowser()
        self.text.setStyleSheet(f"background:{theme.PANEL};border:1px solid {theme.BORDER};padding:8px 14px")
        split.addWidget(self.text)
        self.chart = StockChart()
        split.addWidget(self.chart)
        split.setSizes([640, 740])
        lay.addWidget(split, 1)

        s, demo, t = state.settings, state.demo, self.ticker
        prices, sectors, uname = state.prices, dict(state.sectors), state.universe_name
        uprices = dict(prices)

        def job(progress, cancelled):
            mem, wl = None, None
            sector = sectors.get(t, "")
            if not demo:
                progress(0, 3, "Checking index lists…")
                mem = {}
                for name in INDEXES:
                    try:
                        lst = load_index(name)
                    except Exception:
                        continue
                    mem[name] = t in lst
                    sector = sector or lst.get(t, "")
                wlist = load_watchlist()
                wl = t in wlist
                sector = sector or wlist.get(t, "")
            df = prices.get(t)
            if df is None and not demo:
                progress(1, 3, f"Downloading {t}…")
                df = data.download([t], s.history_days).get(t)
            progress(2, 3, "Running the rules…")
            return explain(t, df, s, memberships=mem, watchlist=wl, sector=sector, last_universe=uname,
                           in_last_scan=(t in prices) if prices else None, universe_prices=uprices,
                           sector_table=state.sector_table, top_n=top_n)

        self.worker = Worker(job, self)
        self.worker.done.connect(self._done)
        self.worker.failed.connect(lambda msg: self.head.setText(f"<b>{t}</b> &nbsp;<span style='color:{theme.RED}'>"
                                                                 f"{html.escape(msg.splitlines()[0])}</span>"))
        self.worker.start()

    def _done(self, rep: Report):
        self.text.setHtml(report_html(rep))
        self.head.setText(f"<span style='font-size:17px;font-weight:800'>{rep.ticker}</span>"
                          f"<span style='color:{theme.MUTED}'> &nbsp;which scan rules it passes and fails</span>")
        if rep.df is None or not len(rep.df):
            self.chart.show_message("No price data")
            return
        ema_p = self.state.settings.ema_period
        if rep.flag is not None and (rep.setup is None or rep.flag.stage != "Failed"):
            self.chart.plot_flag(rep.ticker, rep.df, rep.flag, ema_p)
        elif rep.setup is None and rep.patterns:
            best = max(rep.patterns.values(), key=lambda p: p.score)
            self.chart.plot_pattern(rep.ticker, rep.df, best, ema_p)
        else:
            self.chart.plot(rep.ticker, rep.df, rep.setup, ema_p)
