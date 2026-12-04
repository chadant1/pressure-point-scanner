from __future__ import annotations

import numpy as np
import pandas as pd
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPicture
from PySide6.QtWidgets import QGraphicsRectItem, QVBoxLayout, QWidget

from ..flag import Flag
from ..patterns import Pattern
import weakref

from ..config import ScanSettings, chart_ma_lines
from ..indicators import moving_average, sma
from ..pattern import Setup
from . import theme

pg.setConfigOptions(antialias=True, background=theme.PANEL, foreground=theme.MUTED)


class DateAxis(pg.AxisItem):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.dates: pd.DatetimeIndex | None = None

    def tickStrings(self, values, scale, spacing):
        out = []
        for v in values:
            i = int(round(v))
            if self.dates is not None and 0 <= i < len(self.dates):
                out.append(self.dates[i].strftime("%b %d"))
            else:
                out.append("")
        return out


class VolAxis(pg.AxisItem):
    def tickStrings(self, values, scale, spacing):
        return [f"{v / 1e6:.1f}M" if v >= 1e6 else (f"{v / 1e3:.0f}K" if v >= 1e3 else f"{v:.0f}") for v in values]


class Candles(pg.GraphicsObject):
    def __init__(self, x, o, h, l, c):
        super().__init__()
        self.pic = QPicture()
        p = QPainter(self.pic)
        w = 0.36
        up, dn = QColor(theme.GREEN), QColor(theme.RED)
        for xi, oi, hi, li, ci in zip(x, o, h, l, c):
            col = up if ci >= oi else dn
            pen = QPen(col)
            pen.setWidthF(0)
            p.setPen(pen)
            p.drawLine(QPointF(xi, li), QPointF(xi, hi))
            p.setBrush(QBrush(col))
            top, bot = max(oi, ci), min(oi, ci)
            if top - bot < 1e-9:
                p.drawLine(QPointF(xi - w, ci), QPointF(xi + w, ci))
            else:
                p.drawRect(QRectF(xi - w, bot, 2 * w, top - bot))
        p.end()
        self._rect = QRectF(self.pic.boundingRect())

    def paint(self, p, *a):
        p.drawPicture(0, 0, self.pic)

    def boundingRect(self):
        return self._rect


# The chart's moving-average lines, shared by every chart; set from Settings.
_MA_LINES: list = chart_ma_lines(ScanSettings())
_CHARTS: "weakref.WeakSet" = weakref.WeakSet()


def set_ma_lines(s: ScanSettings) -> None:
    """Apply the Settings' chart moving averages and redraw every chart that's showing something."""
    global _MA_LINES
    _MA_LINES = chart_ma_lines(s)
    for ch in list(_CHARTS):
        ch.redraw()


def ma_legend_html() -> str:
    parts = []
    for i, line in enumerate(_MA_LINES):
        if line:
            kind, period = line
            parts.append(f"<span style='color:{theme.MA_COLORS[i]}'>━</span>"
                         f"<span style='color:{theme.MUTED}'>&nbsp;{period} {kind}</span>")
    return ("&nbsp;&nbsp;&nbsp;<span style='font-size:11px;font-weight:600'>" + " &nbsp; ".join(parts) + "</span>"
            if parts else "")


def _hline(plot, x0, x1, y, color, style=Qt.SolidLine, width=1.5):
    pen = pg.mkPen(color, width=width, style=style)
    plot.addItem(pg.PlotDataItem([x0, x1], [y, y], pen=pen))


def _label(plot, x, y, text, color, anchor=(0, 0.5), bold=False):
    t = pg.TextItem(html=f"<span style='color:{color};font-size:11px;{'font-weight:700;' if bold else ''}'>{text}</span>",
                    anchor=anchor)
    t.setPos(x, y)
    plot.addItem(t)
    return t


class StockChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.glw = pg.GraphicsLayoutWidget()
        lay.addWidget(self.glw)
        self.ax_p = DateAxis(orientation="bottom")
        self.ax_v = DateAxis(orientation="bottom")
        self.price = self.glw.addPlot(row=0, col=0, axisItems={"bottom": self.ax_p})
        self.vol = self.glw.addPlot(row=1, col=0, axisItems={"bottom": self.ax_v, "left": VolAxis("left")})
        self.glw.ci.layout.setRowStretchFactor(0, 4)
        self.glw.ci.layout.setRowStretchFactor(1, 1)
        self.vol.setXLink(self.price)
        for pl in (self.price, self.vol):
            pl.showGrid(x=False, y=True, alpha=0.12)
            pl.getAxis("left").setWidth(56)
            pl.setMenuEnabled(False)
        self.price.getAxis("bottom").setStyle(showValues=False)
        self.price.hideButtons()
        self.vol.hideButtons()
        self.vol.setMouseEnabled(y=False)
        self.df: pd.DataFrame | None = None
        self.title = pg.TextItem(anchor=(0, 0))
        self._last = None  # (method name, args) of the last chart drawn, for redraw()
        self._inner = False
        _CHARTS.add(self)
        self.hover = pg.TextItem(anchor=(0, 0))
        self.price.scene().sigMouseMoved.connect(self._mouse)
        self.vline = pg.InfiniteLine(angle=90, pen=pg.mkPen(theme.BORDER, width=1))
        self.show_message("Run a scan, then select a row to see its chart")

    # ------------------------------------------------------------------
    def show_message(self, msg: str):
        self.price.clear()
        self.vol.clear()
        t = pg.TextItem(html=f"<span style='color:{theme.MUTED};font-size:14px'>{msg}</span>", anchor=(0.5, 0.5))
        t.setPos(0.5, 0.5)
        self.price.addItem(t)
        self.price.setXRange(0, 1)
        self.price.setYRange(0, 1)

    def _mouse(self, pos):
        if self.df is None or not self.price.sceneBoundingRect().contains(pos):
            return
        x = int(round(self.price.vb.mapSceneToView(pos).x()))
        if 0 <= x < len(self.df):
            r = self.df.iloc[x]
            self.vline.setPos(x)
            chg = (r.Close / self.df["Close"].iloc[x - 1] - 1) * 100 if x > 0 else 0
            col = theme.GREEN if chg >= 0 else theme.RED
            self.hover.setHtml(
                f"<span style='color:{theme.MUTED};font-size:11px'>{self.df.index[x]:%a %b %d, %Y} &nbsp; "
                f"O <b style='color:{theme.TEXT}'>{r.Open:.2f}</b> H <b style='color:{theme.TEXT}'>{r.High:.2f}</b> "
                f"L <b style='color:{theme.TEXT}'>{r.Low:.2f}</b> C <b style='color:{theme.TEXT}'>{r.Close:.2f}</b> "
                f"<b style='color:{col}'>{chg:+.2f}%</b> &nbsp; Vol <b style='color:{theme.TEXT}'>{r.Volume / 1e6:.2f}M</b></span>")
            vr = self.price.vb.viewRange()
            self.hover.setPos(vr[0][0], vr[1][1] - (vr[1][1] - vr[1][0]) * 0.07)

    # ------------------------------------------------------------------
    def redraw(self):
        """Draw the last chart again (after the moving-average settings change)."""
        if self._last:
            name, args = self._last
            getattr(self, name)(*args)

    def _title(self, html: str):
        self.title.setHtml(html + ma_legend_html())
        vr = self.price.vb.viewRange()
        self.title.setPos(vr[0][0], vr[1][1])

    def plot(self, ticker: str, df: pd.DataFrame, st: Setup | None, ema_period: int = 21, bars: int = 130):
        if not self._inner:
            self._last = ("plot", (ticker, df, st, ema_period, bars))
        df = df.dropna(subset=["Open", "High", "Low", "Close"])
        self.df = df
        self.price.clear()
        self.vol.clear()
        n = len(df)
        if n == 0:
            self.show_message("No data")
            return
        x = np.arange(n)
        o, h, l, c, v = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close", "Volume"))
        self.ax_p.dates = self.ax_v.dates = df.index

        s0 = max(0, n - bars)
        if st is not None:
            s0 = max(0, min(s0, st.impulse_start_idx - 10))
        right = n + max(16, (n - s0) // 5)

        # base shading
        if st is not None:
            b0, b1 = st.base_start_idx, n - 1
            base_lo = float(l[b0:].min())
            rect = QGraphicsRectItem(QRectF(b0 - 0.5, base_lo, b1 - b0 + 1, st.ceiling - base_lo))
            col = QColor(theme.ACCENT)
            col.setAlpha(18)
            rect.setBrush(QBrush(col))
            rect.setPen(QPen(Qt.NoPen))
            self.price.addItem(rect)

        self.price.addItem(Candles(x[s0:], o[s0:], h[s0:], l[s0:], c[s0:]))
        for i, line in enumerate(_MA_LINES):  # ema_period is a scan-rule setting; the chart lines come from Settings
            if line:
                kind, period = line
                ma = moving_average(c, kind, period)
                self.price.plot(x[s0:], ma[s0:], pen=pg.mkPen(theme.MA_COLORS[i], width=1.6 if i == 0 else 1.3),
                                name=f"{period} {kind}", connect="finite")

        ylo, yhi = float(l[s0:].min()), float(h[s0:].max())
        if st is not None:
            ylo, yhi = min(ylo, st.stop), max(yhi, st.buy_trigger)
            if st.stage in ("Breakout", "Extended"):
                yhi = max(yhi, st.targets[1])
            self._overlay(st, n, right, h, l)

        pad = (yhi - ylo) * 0.08
        self.price.setXRange(s0 - 1, right, padding=0)
        self.price.setYRange(ylo - pad, yhi + pad * 1.6, padding=0)

        # volume
        up = c >= o
        cols = [QColor(theme.GREEN) if u else QColor(theme.RED) for u in up[s0:]]
        for cc in cols:
            cc.setAlpha(150)
        bars_item = pg.BarGraphItem(x=x[s0:], height=v[s0:], width=0.7, brushes=cols, pens=[pg.mkPen(None)] * len(cols))
        self.vol.addItem(bars_item)
        self.vol.plot(x[s0:], sma(v, 50)[s0:], pen=pg.mkPen(theme.ACCENT, width=1.2))
        if st is not None:
            fin = st.contractions[-1]
            col = QColor(theme.ACCENT)
            col.setAlpha(28)
            r = QGraphicsRectItem(QRectF(fin.hi_idx - 0.5, 0, n - fin.hi_idx, float(v[s0:].max()) * 1.1))
            r.setBrush(QBrush(col))
            r.setPen(QPen(Qt.NoPen))
            self.vol.addItem(r)
        self.vol.setYRange(0, float(v[s0:].max()) * 1.1, padding=0)

        stage = f" · <span style='color:{theme.STAGE_COLORS.get(st.stage, theme.TEXT)}'>{st.stage}</span>" if st else ""
        self._title(f"<span style='color:{theme.TEXT};font-size:15px;font-weight:800'>{ticker}</span>"
                    f"<span style='font-size:13px;font-weight:700'>{stage}</span>")
        self.price.addItem(self.title)
        self.price.addItem(self.hover)
        self.price.addItem(self.vline)
        self.hover.setHtml("")

    def _overlay(self, st: Setup, n: int, right: int, h, l):
        # impulse
        i0, p0 = st.impulse_start_idx, st.base_start_idx
        self.price.plot([i0, p0], [l[i0], h[i0:p0 + 1].max()], pen=pg.mkPen(theme.GREEN, width=1.2, style=Qt.DotLine))
        _label(self.price, (i0 + p0) / 2, (l[i0] + h[i0:p0 + 1].max()) / 2, f"+{st.impulse_pct:.0f}% impulse",
               theme.GREEN, anchor=(1.05, 0.5))
        # ceiling / trigger / stop / targets
        _hline(self.price, p0, right, st.ceiling, theme.TEXT, Qt.SolidLine, 1.2)
        _hline(self.price, n - 8, right, st.buy_trigger, theme.GREEN, Qt.DashLine, 1.8)
        _hline(self.price, n - 8, right, st.stop, theme.RED, Qt.DashLine, 1.8)
        _label(self.price, right, st.buy_trigger, f"BUY {st.buy_trigger:.2f}", theme.GREEN, anchor=(1, 1.1), bold=True)
        _label(self.price, right, st.stop, f"STOP {st.stop:.2f}  (-{st.risk_pct:.1f}%)", theme.RED, anchor=(1, -0.1), bold=True)
        _label(self.price, p0, st.ceiling, "ceiling / supply", theme.MUTED, anchor=(0, 1.1))
        if st.stage in ("Breakout", "Extended"):
            for k, t in zip((2, 3), st.targets[:2]):
                _hline(self.price, n - 4, right, t, theme.ACCENT, Qt.DotLine, 1.2)
                _label(self.price, right, t, f"{k}R {t:.2f}", theme.ACCENT, anchor=(1, 1.1))
        # contractions
        for i, cn in enumerate(st.contractions):
            col = theme.AMBER if i < len(st.contractions) - 1 else theme.GREEN
            self.price.plot([cn.hi_idx, cn.lo_idx], [cn.high, cn.low], pen=pg.mkPen(col, width=2))
            self.price.plot([cn.lo_idx], [cn.low], pen=None, symbol="o", symbolSize=7,
                            symbolBrush=col, symbolPen=None)
            _label(self.price, cn.lo_idx, cn.low, f"-{cn.depth_pct:.1f}%", col, anchor=(0.5, -0.25), bold=True)
        if st.breakout_idx is not None:
            j = st.breakout_idx
            self.price.plot([j], [l[j] * 0.985], pen=None, symbol="t1", symbolSize=14,
                            symbolBrush=theme.ACCENT, symbolPen=None)

    # ------------------------------------------------------------------
    def plot_flag(self, ticker: str, df: pd.DataFrame, f: Flag, ema_period: int = 21, bars: int = 75):
        """Chart a bull flag: the pole, the shaded flag, trigger / stop and the measured-move target."""
        bars = max(bars, len(df) - f.pole_start_idx + 15)
        self._last = ("plot_flag", (ticker, df, f, ema_period, bars))
        self._inner = True
        try:
            self.plot(ticker, df, None, ema_period, bars)
        finally:
            self._inner = False
        df = self.df
        n = len(df)
        if n == 0:
            return
        h = df["High"].to_numpy(float)
        l = df["Low"].to_numpy(float)
        s0 = max(0, min(n - bars, f.pole_start_idx - 10))
        right = n + max(16, (n - s0) // 5)
        i0, p, e = f.pole_start_idx, f.pole_top_idx, f.flag_end_idx

        rect = QGraphicsRectItem(QRectF(p + 0.5, f.flag_low, e - p, f.flag_high - f.flag_low))
        col = QColor(theme.AMBER)
        col.setAlpha(30)
        rect.setBrush(QBrush(col))
        rect.setPen(QPen(QColor(theme.AMBER), 0))
        self.price.addItem(rect)
        self.price.plot([i0, p], [f.pole_low, f.pole_high], pen=pg.mkPen(theme.GREEN, width=2.2))
        _label(self.price, (i0 + p) / 2, (f.pole_low + f.pole_high) / 2, f"+{f.pole_pct:.0f}% pole",
               theme.GREEN, anchor=(1.05, 0.5), bold=True)
        _label(self.price, p, f.flag_low, f"flag {f.flag_bars}d · -{f.flag_depth_pct:.1f}%",
               theme.AMBER, anchor=(1.05, -0.1), bold=True)
        _hline(self.price, e - 2, right, f.buy_trigger, theme.GREEN, Qt.DashLine, 1.8)
        _hline(self.price, e - 2, right, f.stop, theme.RED, Qt.DashLine, 1.8)
        _label(self.price, right, f.buy_trigger, f"BUY {f.buy_trigger:.2f}", theme.GREEN, anchor=(1, 1.1), bold=True)
        _label(self.price, right, f.stop, f"STOP {f.stop:.2f}  (-{f.risk_pct:.1f}%)", theme.RED,
               anchor=(1, -0.1), bold=True)
        ylo, yhi = float(l[s0:].min()), float(h[s0:].max())
        ylo, yhi = min(ylo, f.stop), max(yhi, f.buy_trigger)
        if f.stage == "Breakout":
            _hline(self.price, e, right, f.target, theme.ACCENT, Qt.DotLine, 1.2)
            _label(self.price, right, f.target, f"Measured move {f.target:.2f}", theme.ACCENT, anchor=(1, 1.1))
            yhi = max(yhi, f.target)
        if f.breakout_idx is not None:
            j = f.breakout_idx
            self.price.plot([j], [l[j] * 0.985], pen=None, symbol="t1", symbolSize=14,
                            symbolBrush=theme.ACCENT, symbolPen=None)
        if f.false_breakout_idx is not None:
            j = f.false_breakout_idx
            self.price.plot([j], [h[j] * 1.012], pen=None, symbol="x", symbolSize=11,
                            symbolBrush=theme.AMBER, symbolPen=pg.mkPen(theme.AMBER, width=1.5))
            _label(self.price, j, h[j] * 1.012, "false breakout", theme.AMBER, anchor=(0.5, 1.3))
        pad = (yhi - ylo) * 0.08
        self.price.setXRange(s0 - 1, right, padding=0)
        self.price.setYRange(ylo - pad, yhi + pad * 1.6, padding=0)
        col = theme.FLAG_COLORS.get(f.stage, theme.TEXT)
        self._title(f"<span style='color:{theme.TEXT};font-size:15px;font-weight:800'>{ticker}</span>"
                           f"<span style='font-size:13px;font-weight:700'> · <span style='color:{col}'>"
                           f"Bull flag · {f.stage}</span></span>")

    # ------------------------------------------------------------------
    def plot_pattern(self, ticker: str, df: pd.DataFrame, p: Pattern, ema_period: int = 21, bars: int = 90):
        """Chart one of the other bullish patterns: its trendlines and key points, trigger / stop / target."""
        bars = max(bars, len(df) - p.start_idx + 15)
        self._last = ("plot_pattern", (ticker, df, p, ema_period, bars))
        self._inner = True
        try:
            self.plot(ticker, df, None, ema_period, bars)
        finally:
            self._inner = False
        df = self.df
        n = len(df)
        if n == 0:
            return
        h = df["High"].to_numpy(float)
        l = df["Low"].to_numpy(float)
        s0 = max(0, min(n - bars, p.start_idx - 10))
        right = n + max(16, (n - s0) // 5)
        styles = {"upper": (theme.AMBER, Qt.SolidLine, 1.8), "lower": (theme.AMBER, Qt.SolidLine, 1.8),
                  "neck": (theme.ACCENT, Qt.SolidLine, 2.0), "pole": (theme.GREEN, Qt.SolidLine, 2.2),
                  "rim": (theme.MUTED, Qt.DotLine, 1.4)}
        for x0, y0, x1, y1, role in p.lines:
            col, style, w = styles.get(role, (theme.AMBER, Qt.SolidLine, 1.6))
            self.price.plot([x0, x1], [y0, y1], pen=pg.mkPen(col, width=w, style=style))
        for x, y, label in p.points:
            below = y <= l[int(x)] * 1.001
            self.price.plot([x], [y * (0.992 if below else 1.008)], pen=None, symbol="o", symbolSize=7,
                            symbolBrush=theme.ACCENT, symbolPen=None)
            if label:
                _label(self.price, x, y * (0.992 if below else 1.008), label, theme.ACCENT,
                       anchor=(0.5, -0.3) if below else (0.5, 1.3), bold=True)
        e = p.end_idx
        _hline(self.price, e - 2, right, p.buy_trigger, theme.GREEN, Qt.DashLine, 1.8)
        _hline(self.price, e - 2, right, p.stop, theme.RED, Qt.DashLine, 1.8)
        _label(self.price, right, p.buy_trigger, f"BUY {p.buy_trigger:.2f}", theme.GREEN, anchor=(1, 1.1), bold=True)
        _label(self.price, right, p.stop, f"STOP {p.stop:.2f}  (-{p.risk_pct:.1f}%)", theme.RED,
               anchor=(1, -0.1), bold=True)
        ylo, yhi = float(l[s0:].min()), float(h[s0:].max())
        ylo, yhi = min(ylo, p.stop), max(yhi, p.buy_trigger)
        if p.stage == "Breakout" or p.target <= yhi * 1.08:
            _hline(self.price, e, right, p.target, theme.ACCENT, Qt.DotLine, 1.2)
            _label(self.price, right, p.target, f"Target {p.target:.2f}", theme.ACCENT, anchor=(1, 1.1))
            yhi = max(yhi, p.target)
        if p.breakout_idx is not None:
            j = p.breakout_idx
            self.price.plot([j], [l[j] * 0.985], pen=None, symbol="t1", symbolSize=14,
                            symbolBrush=theme.ACCENT, symbolPen=None)
        pad = (yhi - ylo) * 0.08
        self.price.setXRange(s0 - 1, right, padding=0)
        self.price.setYRange(ylo - pad, yhi + pad * 1.6, padding=0)
        col = theme.ACCENT if p.stage == "Breakout" else theme.AMBER
        self._title(f"<span style='color:{theme.TEXT};font-size:15px;font-weight:800'>{ticker}</span>"
                           f"<span style='font-size:13px;font-weight:700'> · <span style='color:{col}'>"
                           f"{p.name} · {p.stage}</span></span>")
