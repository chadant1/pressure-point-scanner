"""Pressure-point (supply absorption) detector.

The model, step by step:

1. **Initial impulse** - a sharp advance (default >= 20%) on above-average
   volume proves institutional accumulation.
2. **Ceiling** - after the advance, highs cluster in a horizontal supply zone.
   The base starts at the first bar that reached that zone.
3. **Shallowing pullbacks** - each retreat from the ceiling is shallower than
   the last and the lows rise left-to-right (e.g. 15% -> 8% -> 3%).
4. **Confirmation** - volume dries up during the coil, price holds the 21 EMA,
   and no high-volume weekly breakdown has occurred inside the base.
5. **Execution** - buy trigger just above the ceiling, stop just below the
   final (shallowest) pullback low, targets at multiples of that risk.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import ScanSettings
from .indicators import ema, sma, zigzag


@dataclass
class Contraction:
    hi_idx: int
    lo_idx: int
    high: float
    low: float
    provisional: bool = False
    avg_volume: float = 0.0

    @property
    def depth_pct(self) -> float:
        return (self.high - self.low) / self.high * 100.0


@dataclass
class Setup:
    ticker: str
    stage: str  # Coiled | Forming | Breakout | Extended | Failed
    price: float
    ceiling: float
    buy_trigger: float
    stop: float
    risk_pct: float
    dist_to_trigger_pct: float
    targets: list[float]
    contractions: list[Contraction]
    impulse_pct: float
    impulse_vol_ratio: float
    impulse_start_idx: int
    base_start_idx: int
    base_end_idx: int
    base_len: int
    ceiling_touches: int
    dryup_ratio: float
    contraction_vol_trend: float  # share of steps where pullback volume fell
    updown_vol_ratio: float
    above_ema: bool
    ema_rising: bool
    above_sma50: bool
    sma50_rising: bool
    today_vol_ratio: float
    breakout_idx: int | None = None
    breakout_vol_ratio: float | None = None
    shares: int = 0
    notes: list[str] = field(default_factory=list)
    # filled in later by scoring / footprint / sector stages
    sector: str = ""
    rs_rating: float = 0.0
    adr_pct: float = float("nan")
    footprint: dict = field(default_factory=dict)
    components: dict = field(default_factory=dict)
    psi: float = 0.0

    @property
    def depths_text(self) -> str:
        return " → ".join(f"{c.depth_pct:.0f}%" if c.depth_pct >= 10 else f"{c.depth_pct:.1f}%"
                          for c in self.contractions)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _merge_contractions(cs: list[Contraction], zone_lo: float) -> list[Contraction]:
    """A lower-high / lower-low wiggle that never got back to the ceiling zone is
    the same pullback continuing - merge it into the previous one."""
    out: list[Contraction] = []
    for c in cs:
        if out and c.low <= out[-1].low and c.high < zone_lo:
            prev = out[-1]
            out[-1] = Contraction(prev.hi_idx, c.lo_idx, max(prev.high, c.high), c.low,
                                  provisional=c.provisional)
        else:
            out.append(c)
    return out


def _weekly_breakdown(df: pd.DataFrame, start: int, end: int, ema_arr: np.ndarray,
                      s: ScanSettings) -> str | None:
    """Return a description if a high-volume weekly drop sliced through the EMA."""
    lo = max(0, start - 60)
    sub = df.iloc[lo: end + 1][["Close", "Volume"]].copy()
    if len(sub) < 15:
        return None
    sub["pos"] = np.arange(lo, lo + len(sub))
    g = sub.groupby(sub.index.to_period("W-FRI"))
    wk = pd.DataFrame({
        "close": g["Close"].last(),
        "vol": g["Volume"].sum(),
        "last_pos": g["pos"].last(),
    })
    wk["prev_close"] = wk["close"].shift(1)
    wk["avg_vol"] = wk["vol"].rolling(10, min_periods=4).mean().shift(1)
    base_start_period = df.index[start].to_period("W-FRI")
    for per, row in wk.iterrows():
        if per < base_start_period or np.isnan(row.prev_close) or np.isnan(row.avg_vol):
            continue
        chg = (row.close / row.prev_close - 1) * 100
        if (chg <= -s.weekly_break_drop_pct and row.vol >= s.weekly_break_vol_mult * row.avg_vol
                and row.close < ema_arr[int(row.last_pos)]):
            return f"Week of {per.end_time.date()}: {chg:.1f}% on {row.vol / row.avg_vol:.1f}x volume closed below {s.ema_period} EMA"
    return None


# ---------------------------------------------------------------------------
# core detection at a given "as-of" bar
# ---------------------------------------------------------------------------

def _detect_base(df: pd.DataFrame, b: int, s: ScanSettings, ticker: str,
                 trace: list | None = None) -> tuple[Setup | None, str]:
    """Detect a base as of bar ``b``. If ``trace`` is a list, each rule appends (passed, rule, detail)."""
    tr = trace if trace is not None else []

    def fail(rule: str, why: str, detail: str = ""):
        tr.append((False, rule, detail or why))
        return None, why

    def ok(rule: str, detail: str):
        tr.append((True, rule, detail))
    high = df["High"].to_numpy(float)[: b + 1]
    low = df["Low"].to_numpy(float)[: b + 1]
    close = df["Close"].to_numpy(float)[: b + 1]
    vol = df["Volume"].to_numpy(float)[: b + 1]
    n = len(close)
    if n < 60:
        return fail("History", "not enough history", f"{n} bars; needs at least 60")

    avg50 = float(np.mean(vol[-50:])) or 1.0
    dv = float(np.mean(close[-50:] * vol[-50:])) / 1e6
    if close[-1] < s.min_price:
        return fail("Price & liquidity", "price below minimum", f"price {close[-1]:.2f} is under the ${s.min_price:g} minimum")
    if dv < s.min_avg_dollar_volume_m:
        return fail("Price & liquidity", "illiquid",
                    f"50-day average ${dv:.1f}M a day is under the ${s.min_avg_dollar_volume_m:g}M minimum")
    ok("Price & liquidity", f"price {close[-1]:.2f} · ${dv:.0f}M a day")

    # ---- 2. ceiling / base start -----------------------------------------
    W = min(s.max_base_days, n - 1)
    win_hi = high[n - W:]
    hh = float(win_hi.max())
    zone_lo = hh * (1 - s.ceiling_zone_pct / 100)
    p0 = n - W + int(np.argmax(win_hi >= zone_lo))
    base_len = n - p0
    ceil_txt = (f"ceiling {float(high[p0:].max()):.2f} (highest high of the last {W} bars is {hh:.2f} on "
                f"{df.index[n - W + int(np.argmax(win_hi))]:%b %d}); base started {df.index[p0]:%b %d}, {base_len} bars ago")
    if base_len < s.min_base_days:
        return fail("Ceiling / base", "base too short", f"{ceil_txt}; needs at least {s.min_base_days} bars")
    ceiling = float(high[p0:].max())
    N = max(2, s.tight_range_days)
    if base_len > N and high[-N:].max() > high[p0:n - N].max() * (1 + s.buy_buffer_pct / 100):
        return fail("Ceiling / base", "already broke out of the base",
                    f"{ceil_txt}; the last {N} bars already traded above the earlier base high "
                    f"{high[p0:n - N].max():.2f}, and no valid base existed just before that breakout")
    ok("Ceiling / base", ceil_txt)

    # ---- 1. impulse into the base ------------------------------------------
    seg0 = max(0, p0 - s.impulse_max_days)
    if p0 - seg0 < 3:
        return fail("Impulse", "no room for impulse", "the base starts too close to the start of the data")
    i0 = seg0 + int(np.argmin(low[seg0:p0 + 1]))
    impulse_hi = float(high[i0:p0 + 1].max())
    impulse_pct = (impulse_hi / low[i0] - 1) * 100
    if impulse_pct < s.min_impulse_pct:
        return fail("Impulse", f"impulse only {impulse_pct:.0f}%",
                    f"advance into the base was +{impulse_pct:.0f}% ({low[i0]:.2f} on {df.index[i0]:%b %d} → "
                    f"{impulse_hi:.2f}); needs at least +{s.min_impulse_pct:g}% within {s.impulse_max_days} bars")
    pre = vol[max(0, i0 - 50): i0]
    pre_avg = float(np.mean(pre)) if len(pre) >= 10 else avg50
    imp_vol_ratio = float(np.mean(vol[i0:p0 + 1])) / (pre_avg or 1.0)
    if s.impulse_volume_mult > 0 and imp_vol_ratio < s.impulse_volume_mult:
        return fail("Impulse", f"impulse volume only {imp_vol_ratio:.2f}x",
                    f"+{impulse_pct:.0f}% advance, but on {imp_vol_ratio:.2f}x average volume; "
                    f"needs {s.impulse_volume_mult:g}x")
    ok("Impulse", f"+{impulse_pct:.0f}% on {imp_vol_ratio:.2f}x volume")

    # ---- 3. pullbacks inside the base ---------------------------------------
    piv = zigzag(high[i0:], low[i0:], s.swing_pct)
    piv = [(i + i0, p, t) for i, p, t in piv]
    raw: list[Contraction] = []
    for k in range(len(piv) - 1):
        (hi_i, hi_p, t1), (lo_i, lo_p, t2) = piv[k], piv[k + 1]
        if t1 == "H" and t2 == "L" and hi_i >= p0 - 2:
            raw.append(Contraction(hi_i, lo_i, hi_p, lo_p, provisional=(k + 1 == len(piv) - 1)))
    last_type = piv[-1][2] if piv else None

    if last_type == "H" and piv[-1][0] >= p0 - 2:
        # price is pulling back from the last swing high and has not reversed yet
        hi_i = piv[-1][0]
        if hi_i < n - 1:
            lo_i = hi_i + 1 + int(np.argmin(low[hi_i + 1:]))
            raw.append(Contraction(hi_i, lo_i, high[hi_i], low[lo_i], provisional=True))
    zone_lo_c = ceiling * (1 - s.ceiling_zone_pct / 100)
    cs = _merge_contractions(raw, zone_lo_c)
    reset = False
    if cs:
        # a later, deeper test of the ceiling resets the left-to-right count
        deepest = int(np.argmax([c.depth_pct for c in cs]))
        if deepest > 0:
            cs, reset = cs[deepest:], True

    # final coil: the tight range of the last few bars (if tighter than the last pullback)
    t_hi_i = n - N + int(np.argmax(high[-N:]))
    t_lo_i = n - N + int(np.argmin(low[-N:]))
    tight = Contraction(t_hi_i, t_lo_i, float(high[-N:].max()), float(low[-N:].min()), provisional=True)
    if cs and (n - 1 - cs[-1].lo_idx) >= N and tight.depth_pct < cs[-1].depth_pct and tight.low > cs[-1].low:
        cs.append(tight)

    if len(cs) < s.min_contractions:
        return fail("Shallowing pullbacks", f"only {len(cs)} pullback(s)",
                    f"found {len(cs)} pullback(s) from the ceiling; needs at least {s.min_contractions}")
    if n - cs[0].hi_idx < s.min_base_days:
        return fail("Shallowing pullbacks", "tightening sequence too short",
                    f"the pullback sequence spans {n - cs[0].hi_idx} bars; needs {s.min_base_days}")
    for c in cs:
        seg = vol[c.hi_idx: c.lo_idx + 1]
        c.avg_volume = float(seg.mean()) if len(seg) else 0.0

    depths = [c.depth_pct for c in cs]
    dtxt = " → ".join(f"{d:.1f}%" for d in depths)
    if depths[0] > s.max_first_pullback_pct:
        return fail("Shallowing pullbacks", f"first pullback {depths[0]:.0f}% too deep",
                    f"pullbacks {dtxt}; the first may be at most {s.max_first_pullback_pct:g}%")
    if depths[-1] > s.max_final_pullback_pct:
        return fail("Shallowing pullbacks", f"final pullback {depths[-1]:.1f}% not tight",
                    f"pullbacks {dtxt}; the last may be at most {s.max_final_pullback_pct:g}%")
    for a, b2 in zip(depths, depths[1:]):
        if b2 > a * s.contraction_slack:
            return fail("Shallowing pullbacks", "pullbacks not shallowing",
                        f"pullbacks {dtxt}; each may be at most {s.contraction_slack:g}x the one before")
    if depths[-1] > min(depths[:-1]) or depths[-1] > depths[0] * 0.75:
        return fail("Shallowing pullbacks", "final pullback not the tightest",
                    f"pullbacks {dtxt}; the last must be the shallowest and at most 75% of the first")
    ok("Shallowing pullbacks", dtxt)

    touches = sum(1 for c in cs if c.high >= ceiling * (1 - s.ceiling_zone_pct / 100))
    if s.min_ceiling_touches and touches < s.min_ceiling_touches:
        return fail("Ceiling tests", f"only {touches} ceiling test(s)",
                    f"{touches} test(s) of the ceiling; needs {s.min_ceiling_touches}")
    ok("Ceiling tests", f"{touches} tests of {ceiling:.2f}")

    # ---- 4. volume + trend confirmation ------------------------------------
    final = cs[-1]
    coil_vol = vol[max(final.hi_idx, n - N): n]
    dryup = float(np.mean(coil_vol)) / avg50
    vol_steps = [b2.avg_volume < a.avg_volume for a, b2 in zip(cs, cs[1:])]
    vol_trend = float(np.mean(vol_steps)) if vol_steps else 0.0
    bc, bv = close[p0:], vol[p0:]
    chg = np.diff(close[p0 - 1:]) if p0 > 0 else np.diff(bc, prepend=bc[0])
    up_v = float(bv[chg > 0].sum())
    dn_v = float(bv[chg < 0].sum()) or 1.0
    updown = up_v / dn_v

    e_arr = ema(df["Close"].to_numpy(float), s.ema_period)[: b + 1]
    s50 = sma(df["Close"].to_numpy(float), 50)[: b + 1]
    above_ema = close[-1] >= e_arr[-1] * 0.99
    ema_rising = e_arr[-1] > e_arr[-6]
    above_50 = close[-1] > s50[-1]
    s50_rising = s50[-1] > s50[-11]

    bad_week = _weekly_breakdown(df, p0, b, ema(df["Close"].to_numpy(float), s.ema_period), s)
    if bad_week:
        return fail("No weekly breakdown", "invalidated: " + bad_week, bad_week)
    ok("No weekly breakdown", f"no high-volume weekly drop through the {s.ema_period} EMA")

    # ---- 5. execution -------------------------------------------------------
    trigger = ceiling * (1 + s.buy_buffer_pct / 100)
    stop = final.low * (1 - s.stop_buffer_pct / 100)
    risk_pct = (trigger - stop) / trigger * 100
    if risk_pct > s.max_risk_pct:
        return fail("Stop distance", f"stop distance {risk_pct:.1f}% too wide",
                    f"trigger {trigger:.2f}, stop {stop:.2f}: {risk_pct:.1f}% risk; at most {s.max_risk_pct:g}%")
    ok("Stop distance", f"{risk_pct:.1f}% (trigger {trigger:.2f}, stop {stop:.2f})")
    dist = (trigger / close[-1] - 1) * 100
    if dist > s.max_dist_to_pivot_pct:
        return fail("Near the trigger", f"{dist:.1f}% below trigger",
                    f"price is {dist:.1f}% under the trigger {trigger:.2f}; listed within {s.max_dist_to_pivot_pct:g}%")
    ok("Near the trigger", f"{dist:+.1f}% to the trigger {trigger:.2f}")
    r = trigger - stop
    targets = [trigger + k * r for k in (2, 3, 5)]
    shares = int((s.account_size * s.risk_per_trade_pct / 100) / r) if r > 0 else 0

    notes = []
    if reset:
        notes.append("A deeper ceiling test reset the contraction count")
    if not above_ema:
        notes.append(f"Close below {s.ema_period} EMA")
    if dryup > s.dryup_ratio_max:
        notes.append(f"Volume not dried up ({dryup:.2f}x avg)")
    if updown < 1:
        notes.append("More volume on down days than up days in base")
    stage = "Coiled" if (dist <= 3 and above_ema and dryup <= s.dryup_ratio_max) else "Forming"

    return Setup(
        ticker=ticker, stage=stage, price=float(close[-1]), ceiling=ceiling, buy_trigger=trigger,
        stop=float(stop), risk_pct=float(risk_pct), dist_to_trigger_pct=float(dist), targets=targets, contractions=cs,
        impulse_pct=impulse_pct, impulse_vol_ratio=imp_vol_ratio, impulse_start_idx=i0,
        base_start_idx=p0, base_end_idx=b, base_len=base_len, ceiling_touches=touches,
        dryup_ratio=dryup, contraction_vol_trend=vol_trend, updown_vol_ratio=updown,
        above_ema=bool(above_ema), ema_rising=bool(ema_rising), above_sma50=bool(above_50),
        sma50_rising=bool(s50_rising), today_vol_ratio=float(vol[-1] / avg50), shares=shares, notes=notes,
    ), "ok"


def detect(df: pd.DataFrame, s: ScanSettings, ticker: str = "", trace: list | None = None) -> tuple[Setup | None, str]:
    """Detect a pressure point as of the last bar, including breakouts from a
    valid base within the last few sessions."""
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    e = len(df) - 1
    if e < 60:
        if trace is not None:
            trace.append((False, "History", f"{e + 1} bars; needs at least 60"))
        return None, "not enough history"
    close = df["Close"].to_numpy(float)
    high = df["High"].to_numpy(float)
    vol = df["Volume"].to_numpy(float)

    # Recent breakout from a base that was valid just before it?
    for k in range(1, max(3, s.tight_range_days) + 1):
        b = e - k
        if high[b + 1:].max() <= high[: b + 1][-5:].max():
            continue  # nothing pushed above the recent highs
        st, _ = _detect_base(df, b, s, ticker)
        if not st:
            continue
        brk = [j for j in range(b + 1, e + 1) if high[j] > st.buy_trigger]
        if not brk:
            continue
        j = brk[0]
        avg50 = float(np.mean(vol[j - 50:j])) or 1.0
        st.breakout_idx = j
        st.breakout_vol_ratio = float(vol[j] / avg50)
        st.price = float(close[e])
        st.today_vol_ratio = float(vol[e] / avg50)
        st.dist_to_trigger_pct = float((st.buy_trigger / close[e] - 1) * 100)
        if close[e] < st.stop:
            st.stage = "Failed"
            st.notes.append("Closed below stop after breakout")
        elif close[e] < st.ceiling:
            st.stage = "Failed"
            st.notes.append("Closed back inside the base")
        elif close[e] > st.buy_trigger * (1 + s.max_extended_pct / 100):
            st.stage = "Extended"
        else:
            st.stage = "Breakout"
        if st.breakout_vol_ratio < s.breakout_volume_mult:
            st.notes.append(f"Breakout volume only {st.breakout_vol_ratio:.1f}x avg (want {s.breakout_volume_mult:.1f}x)")
        else:
            st.notes.append(f"Breakout on {st.breakout_vol_ratio:.1f}x avg volume ✓")
        if trace is not None:
            _detect_base(df, b, s, ticker, trace)
            trace.append((True, "Breakout", f"cleared the trigger {st.buy_trigger:.2f} on "
                                            f"{df.index[j]:%b %d} ({st.breakout_vol_ratio:.1f}x volume): {st.stage}"))
        return st, "ok"

    return _detect_base(df, e, s, ticker, trace)
