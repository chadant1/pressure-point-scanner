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
    false_breakout_idx: int | None = None  # a light-volume push above the flag that closed back inside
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


def _flag_at(df: pd.DataFrame, b: int, s: ScanSettings, ticker: str, trace: list | None = None) -> Flag | None:
    """The best bull flag whose last flag bar is ``b`` (or None).

    If ``trace`` is a list it receives (passed, rule, detail) steps: those of the flag found, or else of the
    candidate pole top that got furthest through the rules."""
    tr = trace if trace is not None else []
    high = df["High"].to_numpy(float)[: b + 1]
    low = df["Low"].to_numpy(float)[: b + 1]
    close = df["Close"].to_numpy(float)[: b + 1]
    vol = df["Volume"].to_numpy(float)[: b + 1]
    n = len(close)
    if n < 60:
        tr.append((False, "History", f"{n} bars; needs at least 60"))
        return None
    dv = float(np.mean(close[-50:] * vol[-50:])) / 1e6
    if close[-1] < s.min_price or dv < s.min_avg_dollar_volume_m:
        tr.append((False, "Price & liquidity", f"price {close[-1]:.2f} (min ${s.min_price:g}) · ${dv:.1f}M a day "
                                               f"(min ${s.min_avg_dollar_volume_m:g}M)"))
        return None
    base_steps = [(True, "Price & liquidity", f"price {close[-1]:.2f} · ${dv:.0f}M a day")]

    best: Flag | None = None
    best_steps: list = []
    attempts: list[list] = []
    for L in range(max(1, s.flag_min_bars), s.flag_max_bars + 1):
        p = n - 1 - L  # pole top
        if p < 55:
            break
        # the pole top must be the highest point of the pole + flag
        if high[p] < high[p + 1:].max():
            continue
        steps = list(base_steps)
        attempts.append(steps)
        top = f"pole top {high[p]:.2f} on {df.index[p]:%b %d}, flag {L} bars"

        def bad(rule, detail):
            steps.append((False, rule, f"{top}: {detail}"))
        seg0 = max(0, p - s.flag_max_pole_bars)
        seg_lo = low[seg0:p + 1]
        # start the pole where the run began: the last bar within 1% of the window's low
        i0 = seg0 + int(np.flatnonzero(seg_lo <= seg_lo.min() * 1.01)[-1])
        if high[i0:p].size and high[i0:p].max() > high[p]:
            attempts.pop()  # a bar inside the flag, not the top of the pole
            continue
        pole_bars = p - i0
        pole_pct = (high[p] / low[i0] - 1) * 100  # low[i0] is within 1% of the true low
        pole_txt = f"+{pole_pct:.0f}% in {pole_bars} bars ({low[i0]:.2f} on {df.index[i0]:%b %d} → {high[p]:.2f})"
        if pole_bars < s.flag_min_pole_bars:
            bad("Flagpole", f"{pole_txt}; needs at least {s.flag_min_pole_bars} bars")
            continue
        if pole_pct < s.flag_min_pole_pct:
            bad("Flagpole", f"{pole_txt}; needs at least +{s.flag_min_pole_pct:g}% within {s.flag_max_pole_bars} bars")
            continue
        pre = vol[max(0, i0 - 50): i0]
        pre_avg = float(np.mean(pre)) if len(pre) >= 10 else float(np.mean(vol[-50:]))
        pole_avg = float(np.mean(vol[i0 + 1: p + 1])) if p > i0 else float(vol[p])
        pole_vol_ratio = pole_avg / (pre_avg or 1.0)
        if s.flag_pole_volume_mult > 0 and pole_vol_ratio < s.flag_pole_volume_mult:
            bad("Flagpole", f"{pole_txt} on {pole_vol_ratio:.2f}x volume; needs {s.flag_pole_volume_mult:g}x")
            continue
        steps.append((True, "Flagpole", f"{pole_txt} on {pole_vol_ratio:.1f}x volume"))

        fh, fl, fc, fv = high[p + 1:], low[p + 1:], close[p + 1:], vol[p + 1:]
        flag_low = float(fl.min())
        pole_h = high[p] - low[i0]
        retrace = (high[p] - flag_low) / pole_h * 100 if pole_h > 0 else 100.0
        if retrace > s.flag_max_retrace_pct:
            bad("Flag depth", f"{L}-bar flag gave back {retrace:.0f}% of the pole (low {flag_low:.2f}); "
                              f"at most {s.flag_max_retrace_pct:g}%")
            continue
        steps.append((True, "Flag depth", f"{L}-bar flag gave back {retrace:.0f}% of the pole (low {flag_low:.2f})"))
        flag_vol_ratio = float(fv.mean()) / (pole_avg or 1.0)
        if flag_vol_ratio > s.flag_volume_ratio_max:
            bad("Flag volume", f"flag volume {flag_vol_ratio:.2f}x the pole's; at most {s.flag_volume_ratio_max:g}x")
            continue
        steps.append((True, "Flag volume", f"{flag_vol_ratio:.2f}x the pole's volume"))
        if len(fc) >= 2:
            slope = float(np.polyfit(np.arange(len(fc)), fc, 1)[0]) / float(np.mean(fc)) * 100
        else:
            slope = 0.0
        if slope > s.flag_max_slope_pct:
            bad("Flag drift", f"closes rising {slope:+.2f}% a bar; a flag may drift up at most {s.flag_max_slope_pct:g}%")
            continue
        steps.append((True, "Flag drift", f"{slope:+.2f}% a bar (sideways or down)"))

        flag_high = float(fh.max())
        trigger = flag_high * (1 + s.buy_buffer_pct / 100)
        stop = flag_low * (1 - s.stop_buffer_pct / 100)
        risk = (trigger - stop) / trigger * 100
        if risk > s.max_risk_pct * 1.5:
            bad("Stop distance", f"trigger {trigger:.2f}, stop {stop:.2f}: {risk:.1f}%; at most {s.max_risk_pct * 1.5:g}%")
            continue
        steps.append((True, "Stop distance", f"{risk:.1f}% (trigger {trigger:.2f}, stop {stop:.2f})"
                                             + (" — wide" if risk > s.max_risk_pct else "")))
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
            best, best_steps = f, steps
    if best is not None:
        tr.extend(best_steps)
    elif attempts:
        tr.extend(max(attempts, key=lambda st: (sum(ok for ok, _, _ in st), -len(st))))
    else:
        lo = max(0, n - 1 - s.flag_max_bars)
        k = lo + int(np.argmax(high[lo:]))
        tr.extend(base_steps)
        tr.append((False, "Pole top", f"needs a high {s.flag_min_bars}–{s.flag_max_bars} bars ago that is still the "
                                       f"highest since; the highest of the last {n - lo} bars is {high[k]:.2f} on "
                                       f"{df.index[k]:%b %d} ({n - 1 - k} bars ago)"))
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


def _extend_after_poke(f: Flag, df: pd.DataFrame, e: int, s: ScanSettings) -> None:
    """A light-volume push above the flag that closed back inside it: the flag is still intact, so keep it
    as Flagging and widen it to include the push (the trigger moves above the push's high)."""
    high = df["High"].to_numpy(float)
    low = df["Low"].to_numpy(float)
    close = df["Close"].to_numpy(float)
    vol = df["Volume"].to_numpy(float)
    p, j = f.pole_top_idx, f.breakout_idx
    old = f.buy_trigger
    f.false_breakout_idx, f.breakout_idx, f.breakout_vol_ratio = j, None, None
    f.stage = "Flagging"
    f.flag_end_idx = e
    f.flag_bars = e - p
    f.flag_high = float(high[p + 1:e + 1].max())
    f.flag_low = float(low[p + 1:e + 1].min())
    pole_h = f.pole_high - f.pole_low
    f.retrace_pct = float((f.pole_high - f.flag_low) / pole_h * 100) if pole_h > 0 else 100.0
    f.flag_depth_pct = float((f.pole_high - f.flag_low) / f.pole_high * 100)
    pole_avg = float(np.mean(vol[f.pole_start_idx + 1: p + 1])) if p > f.pole_start_idx else float(vol[p])
    f.flag_vol_ratio = float(vol[p + 1:e + 1].mean()) / (pole_avg or 1.0)
    f.buy_trigger = f.flag_high * (1 + s.buy_buffer_pct / 100)
    f.stop = f.flag_low * (1 - s.stop_buffer_pct / 100)
    f.risk_pct = float((f.buy_trigger - f.stop) / f.buy_trigger * 100)
    f.price = float(close[e])
    f.dist_to_trigger_pct = float((f.buy_trigger / close[e] - 1) * 100)
    f.target = float(f.buy_trigger + pole_h)
    f.notes = [n for n in f.notes if not n.startswith("Wide stop")]
    if f.risk_pct > s.max_risk_pct:
        f.notes.append(f"Wide stop ({f.risk_pct:.1f}%)")
    f.notes.append(f"False breakout {df.index[j]:%b %d}: pushed to {high[j]:.2f} on light volume "
                   f"({vol[j] / (float(np.mean(vol[max(0, j - 50):j])) or 1.0):.1f}x avg) and closed back inside; "
                   f"trigger moved from {old:.2f} to {f.buy_trigger:.2f}")


def detect_flag(df: pd.DataFrame, s: ScanSettings, ticker: str = "", trace: list | None = None) -> Flag | None:
    """Bull flag as of the last bar, including breakouts from a valid flag in the last few sessions.

    If ``trace`` is a list it receives (passed, rule, detail) steps explaining the result."""
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    e = len(df) - 1
    if e < 60:
        if trace is not None:
            trace.append((False, "History", f"{e + 1} bars; needs at least 60"))
        return None
    close = df["Close"].to_numpy(float)
    high = df["High"].to_numpy(float)
    vol = df["Volume"].to_numpy(float)

    for k in range(1, 4):
        b = e - k
        steps: list = []
        f = _flag_at(df, b, s, ticker, steps)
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
        light = f.breakout_vol_ratio < s.breakout_volume_mult
        if close[e] < f.flag_low:
            f.stage = "Failed"
            f.notes.append("Closed back below the flag low")
            outcome = (False, "After the breakout", f"broke out {df.index[j]:%b %d}, then closed below the flag low "
                                                    f"{f.flag_low:.2f}: Failed")
        elif close[e] < f.flag_high and light and s.flag_light_poke_keeps_flag:
            _extend_after_poke(f, df, e, s)
            outcome = (True, "After the breakout", f.notes[-1] + " → still Flagging")
        elif close[e] < f.flag_high:
            f.stage = "Failed"
            f.notes.append(f"Closed back inside the flag after a {f.breakout_vol_ratio:.1f}x-volume breakout")
            outcome = (False, "After the breakout", f"broke out {df.index[j]:%b %d} on {f.breakout_vol_ratio:.1f}x "
                                                    f"volume, then closed back inside the flag: Failed")
        else:
            f.stage = "Breakout"
            f.notes.append(f"Breakout on {f.breakout_vol_ratio:.1f}x avg volume")
            outcome = (True, "Breakout", f"cleared the trigger {f.buy_trigger:.2f} on {df.index[j]:%b %d} "
                                         f"({f.breakout_vol_ratio:.1f}x volume)")
        _score(f, s)
        if trace is not None:
            trace.extend(steps)
            trace.append(outcome)
        return f

    # An older light-volume push above a flag (more than 3 sessions ago) that never closed above it:
    # the flag is still intact. Without this it would vanish once the push is the highest high.
    if s.flag_light_poke_keeps_flag:
        for k in range(4, s.flag_max_bars):
            b = e - k
            if b < 60 or high[b + 1:].max() <= high[: b + 1][-s.flag_max_bars:].max():
                continue  # nothing after b pushed above the recent highs
            f = _flag_at(df, b, s, ticker)
            if not f:
                continue
            brk = [j for j in range(b + 1, e + 1) if high[j] > f.buy_trigger]
            if not brk:
                continue
            j = brk[0]
            avg50 = float(np.mean(vol[max(0, j - 50):j])) or 1.0
            if (vol[j] / avg50 >= s.breakout_volume_mult or close[j:].max() >= f.flag_high
                    or close[e] < f.flag_low or e - f.pole_top_idx > s.flag_max_bars):
                break  # a real breakout, a breakdown, or the flag has run too long
            f.breakout_idx, f.breakout_vol_ratio = j, float(vol[j] / avg50)
            _extend_after_poke(f, df, e, s)
            if f.retrace_pct > s.flag_max_retrace_pct:
                break
            _score(f, s)
            if trace is not None:
                steps: list = []
                _flag_at(df, b, s, ticker, steps)
                trace.extend(steps)
                trace.append((True, "After the push", f.notes[-1] + " → still Flagging"))
            return f

    return _flag_at(df, e, s, ticker, trace)
