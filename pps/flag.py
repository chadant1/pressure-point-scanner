"""Bull-flag detector.

A bull flag is a short, orderly pause after a sharp advance:

1. **Flagpole** - a fast advance (default >= 15% within 3-20 bars) on at least
   average volume.
2. **Flag** - 3-20 bars that drift sideways or down from the pole top, without
   giving back more than half of the pole, on lighter volume than the pole.
3. **Execution** - buy trigger just above the flag's high, stop just under the
   flag's low, and a measured-move target (trigger + the pole's height).

The scan reports a flag that is still forming (``Flagging``) and one that broke
out of a valid flag in the last few sessions (``Breakout`` / ``Failed``).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import ScanSettings
from .indicators import ema, sma


@dataclass
class Flag:
    ticker: str
    stage: str  # Flagging | Breakout | Failed
    price: float
    pole_start_idx: int
    pole_top_idx: int
    flag_end_idx: int  # last bar of the flag (the as-of bar it was found on)
    pole_low: float
    pole_high: float
    pole_pct: float
    pole_bars: int
    pole_vol_ratio: float  # pole avg volume / prior 50-day avg
    flag_bars: int
    flag_high: float
    flag_low: float
    retrace_pct: float  # share of the pole given back by the flag low
    flag_depth_pct: float  # pole top to flag low, in %
    slope_pct: float  # regression slope of flag closes, % per bar
    flag_vol_ratio: float  # flag avg volume / pole avg volume
    buy_trigger: float
    stop: float
    risk_pct: float
    dist_to_trigger_pct: float
    target: float  # measured move
    above_ema: bool
    above_sma50: bool
    breakout_idx: int | None = None
    breakout_vol_ratio: float | None = None
    notes: list[str] = field(default_factory=list)
    # filled in by the scan
    sector: str = ""
    rs_rating: float = 0.0
    adr_pct: float = float("nan")
    score: float = 0.0

    @property
    def reward_risk(self) -> float:
        r = self.buy_trigger - self.stop
        return (self.target - self.buy_trigger) / r if r > 0 else 0.0


def _flag_at(df: pd.DataFrame, b: int, s: ScanSettings, ticker: str) -> Flag | None:
    """The best bull flag whose last flag bar is ``b`` (or None)."""
    high = df["High"].to_numpy(float)[: b + 1]
    low = df["Low"].to_numpy(float)[: b + 1]
    close = df["Close"].to_numpy(float)[: b + 1]
    vol = df["Volume"].to_numpy(float)[: b + 1]
    n = len(close)
    if n < 60:
        return None
    if close[-1] < s.min_price or np.mean(close[-50:] * vol[-50:]) < s.min_avg_dollar_volume_m * 1e6:
        return None

    best: Flag | None = None
    for L in range(max(1, s.flag_min_bars), s.flag_max_bars + 1):
        p = n - 1 - L  # pole top
        if p < 55:
            break
        # the pole top must be the highest point of the pole + flag
        if high[p] < high[p + 1:].max():
            continue
        seg0 = max(0, p - s.flag_max_pole_bars)
        seg_lo = low[seg0:p + 1]
        # start the pole where the run began: the last bar within 1% of the window's low
        i0 = seg0 + int(np.flatnonzero(seg_lo <= seg_lo.min() * 1.01)[-1])
        if high[i0:p].size and high[i0:p].max() > high[p]:
            continue  # a bar inside the flag, not the top of the pole
        pole_bars = p - i0
        if pole_bars < s.flag_min_pole_bars:
            continue
        pole_pct = (high[p] / low[i0] - 1) * 100  # low[i0] is within 1% of the true low
        if pole_pct < s.flag_min_pole_pct:
            continue
        pre = vol[max(0, i0 - 50): i0]
        pre_avg = float(np.mean(pre)) if len(pre) >= 10 else float(np.mean(vol[-50:]))
        pole_avg = float(np.mean(vol[i0 + 1: p + 1])) if p > i0 else float(vol[p])
        pole_vol_ratio = pole_avg / (pre_avg or 1.0)
        if s.flag_pole_volume_mult > 0 and pole_vol_ratio < s.flag_pole_volume_mult:
            continue

        fh, fl, fc, fv = high[p + 1:], low[p + 1:], close[p + 1:], vol[p + 1:]
        flag_low = float(fl.min())
        pole_h = high[p] - low[i0]
        retrace = (high[p] - flag_low) / pole_h * 100 if pole_h > 0 else 100.0
        if retrace > s.flag_max_retrace_pct:
            continue
        flag_vol_ratio = float(fv.mean()) / (pole_avg or 1.0)
        if flag_vol_ratio > s.flag_volume_ratio_max:
            continue
        if len(fc) >= 2:
            slope = float(np.polyfit(np.arange(len(fc)), fc, 1)[0]) / float(np.mean(fc)) * 100
        else:
            slope = 0.0
        if slope > s.flag_max_slope_pct:
            continue

        flag_high = float(fh.max())
        trigger = flag_high * (1 + s.buy_buffer_pct / 100)
        stop = flag_low * (1 - s.stop_buffer_pct / 100)
        risk = (trigger - stop) / trigger * 100
        if risk > s.max_risk_pct * 1.5:
            continue
        e = ema(close, s.ema_period)
        m50 = sma(close, 50)
        notes = []
        if close[-1] < e[-1]:
            notes.append(f"Close below {s.ema_period} EMA")
        if close[-1] < m50[-1]:
            notes.append("Close below 50 SMA")
        if risk > s.max_risk_pct:
            notes.append(f"Wide stop ({risk:.1f}%)")
        f = Flag(
            ticker=ticker, stage="Flagging", price=float(close[-1]), pole_start_idx=i0, pole_top_idx=p,
            flag_end_idx=b, pole_low=float(low[i0]), pole_high=float(high[p]), pole_pct=float(pole_pct),
            pole_bars=int(pole_bars), pole_vol_ratio=float(pole_vol_ratio), flag_bars=int(L),
            flag_high=flag_high, flag_low=flag_low, retrace_pct=float(retrace),
            flag_depth_pct=float((high[p] - flag_low) / high[p] * 100), slope_pct=slope,
            flag_vol_ratio=flag_vol_ratio, buy_trigger=float(trigger), stop=float(stop), risk_pct=float(risk),
            dist_to_trigger_pct=float((trigger / close[-1] - 1) * 100), target=float(trigger + pole_h),
            above_ema=bool(close[-1] >= e[-1]), above_sma50=bool(close[-1] >= m50[-1]), notes=notes,
        )
        _score(f, s)
        if best is None or f.score > best.score:
            best = f
    return best


def _score(f: Flag, s: ScanSettings) -> float:
    """0-100 flag quality: strong pole, shallow + quiet flag, near the trigger, in an uptrend."""
    c = lambda x: float(np.clip(x, 0, 1))  # noqa: E731
    pts = (25 * c((f.pole_pct - s.flag_min_pole_pct) / max(s.flag_min_pole_pct * 2, 1) + 0.3)
           + 10 * c((f.pole_vol_ratio - 1) / 1.0)
           + 20 * c(1 - f.retrace_pct / max(s.flag_max_retrace_pct, 1))
           + 15 * c(1 - f.flag_vol_ratio / max(s.flag_volume_ratio_max, 0.01))
           + 15 * c(1 - max(f.dist_to_trigger_pct, 0) / 8)
           + 7.5 * f.above_ema + 7.5 * f.above_sma50)
    f.score = round(pts, 1)
    return f.score


def detect_flag(df: pd.DataFrame, s: ScanSettings, ticker: str = "") -> Flag | None:
    """Bull flag as of the last bar, including breakouts from a valid flag in the last few sessions."""
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    e = len(df) - 1
    if e < 60:
        return None
    close = df["Close"].to_numpy(float)
    high = df["High"].to_numpy(float)
    vol = df["Volume"].to_numpy(float)

    for k in range(1, 4):
        b = e - k
        f = _flag_at(df, b, s, ticker)
        if not f:
            continue
        brk = [j for j in range(b + 1, e + 1) if high[j] > f.buy_trigger]
        if not brk:
            continue
        j = brk[0]
        avg50 = float(np.mean(vol[max(0, j - 50):j])) or 1.0
        f.breakout_idx = j
        f.breakout_vol_ratio = float(vol[j] / avg50)
        f.price = float(close[e])
        f.dist_to_trigger_pct = float((f.buy_trigger / close[e] - 1) * 100)
        if close[e] < f.flag_low:
            f.stage = "Failed"
            f.notes.append("Closed back below the flag low")
        elif close[e] < f.flag_high:
            f.stage = "Failed"
            f.notes.append("Closed back inside the flag")
        else:
            f.stage = "Breakout"
            f.notes.append(f"Breakout on {f.breakout_vol_ratio:.1f}x avg volume")
        _score(f, s)
        return f

    return _flag_at(df, e, s, ticker)
