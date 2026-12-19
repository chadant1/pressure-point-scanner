"""Other bullish chart patterns: pennant, falling wedge, ascending triangle, symmetrical triangle,
cup & handle, inverse head & shoulders and double bottom.

Each detector looks at daily bars as of the last bar and reports a pattern that is still
**Forming** (price inside the pattern, within ``pattern_max_dist_pct`` of the breakout level) or
one that **broke out** in the last 3 sessions and is still holding above its trigger.

Every pattern gets the same execution plan as the rest of the app: a buy trigger just above the
breakout level (``buy_buffer_pct``), a stop just under the pattern's last support
(``stop_buffer_pct``), and a measured-move target. Swing highs/lows are ``PIVOT_K``-bar pivots,
so a swing low only counts once ``PIVOT_K`` bars have printed after it (no look-ahead).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import ScanSettings
from .indicators import sma

PIVOT_K = 3
KINDS = {
    "pennant": "Bull Pennant",
    "wedge": "Falling Wedge",
    "ascending": "Ascending Triangle",
    "symmetrical": "Symmetrical Triangle",
    "cup": "Cup & Handle",
    "ihs": "Inverse Head & Shoulders",
    "double": "Double Bottom",
}


@dataclass
class Pattern:
    ticker: str
    kind: str
    stage: str  # Forming | Breakout
    price: float
    level: float  # breakout level (no buffer) projected to the next bar
    buy_trigger: float
    stop: float
    risk_pct: float
    dist_to_trigger_pct: float
    target: float
    height_pct: float  # pattern height as % of the breakout level
    start_idx: int
    end_idx: int
    quality: float  # 0-1, pattern-specific shape quality
    lines: list = field(default_factory=list)  # (x0, y0, x1, y1, role)
    points: list = field(default_factory=list)  # (x, y, label)
    metrics: dict = field(default_factory=dict)  # label -> text, for the detail panel
    notes: list = field(default_factory=list)
    breakout_idx: int | None = None
    breakout_vol_ratio: float | None = None
    score: float = 0.0
    sector: str = ""
    rs_rating: float = 0.0
    adr_pct: float = float("nan")

    @property
    def name(self) -> str:
        return KINDS[self.kind]

    @property
    def bars(self) -> int:
        return self.end_idx - self.start_idx + 1

    @property
    def reward_risk(self) -> float:
        r = self.buy_trigger - self.stop
        return (self.target - self.buy_trigger) / r if r > 0 else 0.0


class Why:
    """Keeps the reason from the candidate that got furthest through the rules."""

    def __init__(self):
        self.rank, self.msg = -1, "no candidate shape found"

    def at(self, rank: int, msg: str):
        if rank > self.rank:
            self.rank, self.msg = rank, msg


class Ctx:
    """Arrays and swing points for one stock, computed once and shared by every detector."""

    def __init__(self, df: pd.DataFrame):
        df = df.dropna(subset=["Open", "High", "Low", "Close"])
        self.df = df
        self.idx = df.index
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
        self.v = df["Volume"].to_numpy(float)
        self.n = len(self.c)
        self.sma50 = sma(self.c, 50) if self.n >= 50 else np.full(self.n, np.nan)
        self.sma200 = sma(self.c, 200) if self.n >= 200 else np.full(self.n, np.nan)
        k = PIVOT_K
        ph, pl = [], []
        for i in range(k, self.n - k):
            hw, lw = self.h[i - k:i + k + 1], self.l[i - k:i + k + 1]
            if self.h[i] == hw.max() and self.h[i] > self.h[i - k:i].max():
                ph.append(i)
            if self.l[i] == lw.min() and self.l[i] < self.l[i - k:i].min():
                pl.append(i)
        self.ph, self.pl = np.array(ph, int), np.array(pl, int)

    def piv_hi(self, a: int, b: int) -> np.ndarray:
        """Confirmed swing highs in [a, b] as of bar b."""
        p = self.ph
        return p[(p >= a) & (p <= b - PIVOT_K)]

    def piv_lo(self, a: int, b: int) -> np.ndarray:
        p = self.pl
        return p[(p >= a) & (p <= b - PIVOT_K)]

    def avg_vol(self, b: int, n: int = 50) -> float:
        return float(np.mean(self.v[max(0, b - n + 1): b + 1])) or 1.0

    def date(self, i: int) -> str:
        return f"{self.idx[i]:%b %d}"


def _line(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Least-squares line (slope, intercept)."""
    if len(x) < 2:
        return 0.0, float(y[0]) if len(y) else 0.0
    m, q = np.polyfit(x.astype(float), y.astype(float), 1)
    return float(m), float(q)


def _c(x: float) -> float:
    return float(np.clip(x, 0.0, 1.0))


def _finish(ctx: Ctx, b: int, s: ScanSettings, why: Why, kind: str, ticker: str, *, level: float, support: float,
            height: float, start: int, quality: float, lines: list, points: list, metrics: dict,
            notes: list | None = None) -> Pattern | None:
    """Common execution plan, filters and score for a shape found as of bar b."""
    c = ctx.c[b]
    if c >= level:
        why.at(8, f"already closed above the breakout level {level:.2f}")
        return None
    trigger = level * (1 + s.buy_buffer_pct / 100)
    stop = support * (1 - s.stop_buffer_pct / 100)
    risk = (trigger - stop) / trigger * 100
    dist = (trigger / c - 1) * 100
    if dist > s.pattern_max_dist_pct:
        why.at(9, f"price {c:.2f} is {dist:.1f}% under the trigger {trigger:.2f}; "
                  f"listed within {s.pattern_max_dist_pct:g}%")
        return None
    if risk > s.pattern_max_risk_pct or stop >= trigger:
        why.at(10, f"stop {stop:.2f} is {risk:.1f}% under the trigger {trigger:.2f}; at most {s.pattern_max_risk_pct:g}%")
        return None
    notes = list(notes or [])
    if risk > s.max_risk_pct:
        notes.append(f"Wide stop ({risk:.1f}%)")
    trend_up = bool(c > ctx.sma50[b]) if ctx.sma50[b] == ctx.sma50[b] else False
    long_up = bool(ctx.sma50[b] > ctx.sma200[b]) if ctx.sma200[b] == ctx.sma200[b] else False
    if not trend_up:
        notes.append("Close below the 50-day SMA")
    vol_ratio = float(np.mean(ctx.v[max(0, b - 9): b + 1])) / ctx.avg_vol(b, 50)
    p = Pattern(ticker=ticker, kind=kind, stage="Forming", price=float(c), level=float(level),
                buy_trigger=float(trigger), stop=float(stop), risk_pct=float(risk), dist_to_trigger_pct=float(dist),
                target=float(trigger + height), height_pct=float(height / level * 100), start_idx=int(start),
                end_idx=int(b), quality=float(quality), lines=lines, points=points, metrics=metrics, notes=notes)
    p.metrics.setdefault("Volume, last 10 days", f"{vol_ratio:.2f}x the 50-day average")
    p.score = round(40 * _c(quality) + 20 * _c(1 - max(dist, 0) / max(s.pattern_max_dist_pct, 0.1))
                    + 15 * _c(1.3 - vol_ratio) + 7.5 * trend_up + 7.5 * long_up
                    + 10 * _c(1 - risk / max(s.pattern_max_risk_pct, 0.1)), 1)
    return p


# ---------------------------------------------------------------------------------------------
# Bull pennant: flagpole + a short symmetrical triangle (falling highs, rising or flat lows)
def _pennant_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l, c, v = ctx.h, ctx.l, ctx.c, ctx.v
    best = None
    for L in range(max(5, s.flag_min_bars), s.flag_max_bars + 1):
        p = b - L
        if p < 60:
            break
        if h[p] < h[p + 1:b + 1].max():
            continue
        seg0 = max(0, p - s.flag_max_pole_bars)
        seg = l[seg0:p + 1]
        i0 = seg0 + int(np.flatnonzero(seg <= seg.min() * 1.01)[-1])
        if h[i0:p].size and h[i0:p].max() > h[p]:
            continue
        pole_pct = (h[p] / l[i0] - 1) * 100
        if p - i0 < s.flag_min_pole_bars or pole_pct < s.flag_min_pole_pct:
            why.at(1, f"no flagpole: best run-up into a top was +{pole_pct:.0f}% in {p - i0} bars; "
                      f"needs +{s.flag_min_pole_pct:g}% in {s.flag_min_pole_bars}-{s.flag_max_pole_bars} bars")
            continue
        pre = ctx.avg_vol(i0, 50)
        pole_vol = float(np.mean(v[i0 + 1:p + 1])) / pre
        if pole_vol < s.flag_pole_volume_mult:
            why.at(2, f"pole +{pole_pct:.0f}% came on {pole_vol:.2f}x volume; needs {s.flag_pole_volume_mult:g}x")
            continue
        # Compare the first half of the pause with the second half. A least-squares line through every
        # bar's high/low of a 5-20 bar window mostly measures where in the swing cycle the window ends,
        # not whether the range is narrowing, and it rejected nearly every real-world pennant.
        x = np.arange(p + 1, b + 1)
        hh, ll = h[p + 1:b + 1], l[p + 1:b + 1]
        m = L // 2
        iA, iB = int(np.argmax(hh[:m])), m + int(np.argmax(hh[m:]))  # highest high of each half
        jA, jB = int(np.argmin(ll[:m])), m + int(np.argmin(ll[m:]))  # lowest low of each half
        mid = float(np.mean(c[p + 1:b + 1]))
        mu = (hh[iB] - hh[iA]) / max(iB - iA, m)  # slope per bar; spacing floored so adjacent extremes can't spike it
        ml = (ll[jB] - ll[jA]) / max(jB - jA, m)
        su, sl = mu / mid * 100, ml / mid * 100
        if not (su < 0 and sl > -0.05):
            why.at(3, f"after the +{pole_pct:.0f}% pole the {L}-bar pause isn't converging: highs "
                      f"{su:+.2f}%/bar, lows {sl:+.2f}%/bar (needs falling highs, flat or rising lows)")
            continue
        rw = float((hh[m:].max() - ll[m:].min()) / (hh[:m].max() - ll[:m].min()))  # range now vs. at the start
        max_rw = s.pennant_max_range_pct / 100
        if rw > max_rw:
            why.at(4, f"{L}-bar pause narrows only to {rw:.0%} of its starting range; a pennant needs "
                      f"≤ {max_rw:.0%}")
            continue
        qu = float(hh[iB] - mu * (p + 1 + iB))
        ql = float(ll[jB] - ml * (p + 1 + jB))
        qu += float((hh - (mu * x + qu)).max())  # upper line rides the highs
        ql += float((ll - (ml * x + ql)).min())  # lower line under the lows
        retrace = (h[p] - l[p + 1:b + 1].min()) / (h[p] - l[i0]) * 100
        if retrace > s.flag_max_retrace_pct:
            why.at(5, f"pennant gave back {retrace:.0f}% of the pole; at most {s.flag_max_retrace_pct:g}%")
            continue
        fvr = float(np.mean(v[p + 1:b + 1])) / (pre * pole_vol)
        if fvr > s.pennant_volume_ratio_max:
            why.at(6, f"pennant volume {fvr:.2f}x the pole's; at most {s.pennant_volume_ratio_max:g}x")
            continue
        level = mu * (b + 1) + qu
        support = min(ml * b + ql, float(l[b - 2:b + 1].min()))
        q = 0.4 * _c((1 - rw) / max(1 - max_rw, 0.05)) + 0.3 * _c(1 - retrace / 60) + 0.3 * _c(1 - fvr)
        pat = _finish(ctx, b, s, why, "pennant", t, level=level, support=support, height=h[p] - l[i0], start=i0,
                      quality=q,
                      lines=[(i0, l[i0], p, h[p], "pole"), (p + 1, mu * (p + 1) + qu, b + 1, level, "upper"),
                             (p + 1, ml * (p + 1) + ql, b + 1, ml * (b + 1) + ql, "lower")],
                      points=[],
                      metrics={"Flagpole": f"+{pole_pct:.0f}% in {p - i0} bars on {pole_vol:.1f}x volume",
                               "Pennant": f"{L} bars, narrowed to {rw:.0%} of its starting range, gave back {retrace:.0f}%",
                               "Pennant volume": f"{fvr:.2f}x the pole's"})
        if pat and (best is None or pat.score > best.score):
            best = pat
    return best


# ---------------------------------------------------------------------------------------------
# Falling wedge: two falling, converging trendlines (the upper falls faster), each touched twice
def _wedge_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l, c, v = ctx.h, ctx.l, ctx.c, ctx.v
    best = None
    for W in range(s.wedge_min_bars, s.wedge_max_bars + 1, 5):
        a = b - W + 1
        if a < 60:
            break
        phs, pls = ctx.piv_hi(a, b), ctx.piv_lo(a, b)
        if len(phs) < 2 or len(pls) < 2:
            why.at(0, f"needs 2+ swing highs and 2+ swing lows to draw two lines; the last {W} bars have "
                      f"{len(phs)} and {len(pls)}")
            continue
        mu, qu = _line(phs, h[phs])
        ml, ql = _line(pls, l[pls])
        qu += float((h[phs] - (mu * phs + qu)).max())
        ql += float((l[pls] - (ml * pls + ql)).min())
        mid = float(np.mean(c[a:b + 1]))
        su, sl = mu / mid * 100, ml / mid * 100
        if not (su < 0 and sl < 0):
            why.at(1, f"over {W} bars the lines slope {su:+.2f}% and {sl:+.2f}% a bar; a falling wedge needs both falling")
            continue
        if su >= sl:
            why.at(2, f"over {W} bars the upper line ({su:+.2f}%/bar) isn't falling faster than the lower "
                      f"({sl:+.2f}%/bar), so they don't converge")
            continue
        up = lambda i: mu * i + qu  # noqa: E731
        lo = lambda i: ml * i + ql  # noqa: E731
        w0, w1 = up(a) - lo(a), up(b) - lo(b)
        if w0 <= 0 or w1 <= 0 or w1 > 0.7 * w0:
            why.at(3, f"over {W} bars the wedge narrows only to {w1 / w0:.0%} of its width; needs ≤ 70%"
                   if w0 > 0 and w1 > 0 else f"over {W} bars the lines cross before today")
            continue
        tu = int(np.sum(np.abs(h[phs] - up(phs)) / up(phs) <= 0.015))
        tl = int(np.sum(np.abs(l[pls] - lo(pls)) / lo(pls) <= 0.015))
        if tu < 2 or tl < 2 or tu + tl < 5:
            why.at(4, f"{W}-bar wedge: upper line touched {tu}x, lower {tl}x (within 1.5%); "
                      f"needs 2+ each and 5+ in all")
            continue
        xs = np.arange(a, b + 1)
        if (c[a:b + 1] > up(xs) * 1.01).any() or (h[a:b + 1] > up(xs) * 1.025).any():
            why.at(5, f"{W}-bar wedge: price pushed through the upper line inside the pattern")
            continue
        if (l[a:b + 1] < lo(xs) * 0.975).any():
            why.at(5, f"{W}-bar wedge: price broke below the lower line inside the pattern")
            continue
        decline = (h[a:a + max(3, W // 4)].max() / l[a:b + 1].min() - 1) * 100
        if decline < 10:
            why.at(6, f"{W}-bar wedge only declined {decline:.0f}%; needs 10%")
            continue
        if h[a] < h[max(0, a - 10):a + max(3, W // 4)].max() * 0.97:
            why.at(6, f"{W}-bar window doesn't start at the top of the decline")
            continue
        level = up(b + 1)
        last_low = int(pls[-1])
        support = min(float(l[last_low]), float(l[b - 4:b + 1].min()))
        vfade = float(np.mean(v[b - W // 3 + 1:b + 1])) / (float(np.mean(v[a:a + W // 3])) or 1.0)
        q = 0.35 * _c((tu + tl - 4) / 3 + 0.4) + 0.35 * _c(1 - w1 / w0) / 0.7 + 0.3 * _c(1.2 - vfade)
        pat = _finish(ctx, b, s, why, "wedge", t, level=level, support=support,
                      height=float(h[a:b + 1].max()) - level, start=a, quality=q,
                      lines=[(a, up(a), b + 1, level, "upper"), (a, lo(a), b + 1, lo(b + 1), "lower")],
                      points=[(last_low, l[last_low], "last low")],
                      metrics={"Wedge": f"{W} bars, fell {decline:.0f}%, narrowed to {w1 / w0:.0%} of its width",
                               "Lines": f"upper {su:+.2f}%/bar ({tu} touches), lower {sl:+.2f}%/bar ({tl} touches)",
                               "Volume": f"last third {vfade:.2f}x the first third"},
                      notes=[] if vfade <= 1 else ["Volume didn't fade through the wedge"])
        if pat and (best is None or pat.score > best.score):
            best = pat
    return best


# ---------------------------------------------------------------------------------------------
# Ascending triangle: flat resistance tested 2+ times, rising swing lows
def _ascending_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l = ctx.h, ctx.l
    best = None
    tol = s.tri_flat_tol_pct / 100
    for W in range(s.tri_min_bars, s.tri_max_bars + 1, 5):
        a = b - W + 1
        if a < 60:
            break
        phs = ctx.piv_hi(a, b)
        if len(phs) < 2:
            why.at(0, f"needs 2+ swing highs for a flat top; the last {W} bars have {len(phs)}")
            continue
        R = float(h[phs].max())
        touch = phs[h[phs] >= R * (1 - tol)]
        if len(touch) < 2 or touch[-1] - touch[0] < W // 3:
            why.at(1, f"{W} bars: only {len(touch)} swing high(s) within {s.tri_flat_tol_pct:g}% of the top "
                      f"{R:.2f}" + ("" if len(touch) < 2 else " and they're too close together"))
            continue
        if h[a:b + 1].max() > R * (1 + tol):
            why.at(2, f"{W} bars: price traded above the flat top {R:.2f}")
            continue
        pls = ctx.piv_lo(int(touch[0]) - 5, b)
        if len(pls) < 2:
            why.at(3, f"{W} bars: needs 2+ swing lows after the first test of {R:.2f}; found {len(pls)}")
            continue
        ml, ql = _line(pls, l[pls])
        rise = (l[pls[-1]] / l[pls[0]] - 1) * 100
        if ml <= 0 or rise < 2:
            why.at(4, f"{W}-bar triangle: swing lows {l[pls[0]]:.2f} → {l[pls[-1]]:.2f} ({rise:+.1f}%); "
                      f"needs rising lows (+2%)")
            continue
        ql_ = ql + float((l[pls] - (ml * pls + ql)).min())
        xs = np.arange(int(pls[0]), b + 1)
        if (l[int(pls[0]):b + 1] < (ml * xs + ql_) * 0.98).any():
            why.at(4, f"{W}-bar triangle: price broke below the rising support line")
            continue
        height = R - float(l[pls[0]])
        if height / R * 100 < 5:
            why.at(5, f"{W}-bar triangle is only {height / R * 100:.1f}% tall; needs 5%")
            continue
        support = min(float(l[pls[-1]]), float(l[b - 2:b + 1].min()))
        comp = 1 - (R - l[pls[-1]]) / height
        q = 0.4 * _c((len(touch) - 1) / 3) + 0.3 * _c(rise / 10) + 0.3 * _c(comp)
        pat = _finish(ctx, b, s, why, "ascending", t, level=R, support=support, height=height, start=a, quality=q,
                      lines=[(int(touch[0]), R, b + 1, R, "upper"),
                             (int(pls[0]), ml * pls[0] + ql_, b + 1, ml * (b + 1) + ql_, "lower")],
                      points=[(int(i), h[i], "") for i in touch],
                      metrics={"Resistance": f"{R:.2f}, tested {len(touch)}x from {ctx.date(int(touch[0]))}",
                               "Rising lows": f"{l[pls[0]]:.2f} → {l[pls[-1]]:.2f} ({rise:+.1f}%) over {len(pls)} swings",
                               "Triangle": f"{W} bars, {height / R * 100:.1f}% tall"})
        if pat and (best is None or pat.score > best.score):
            best = pat
    return best


# ---------------------------------------------------------------------------------------------
# Symmetrical triangle: falling highs and rising lows squeezing toward an apex, after an advance.
# Unlike the pennant there is no flagpole rule and no length cap beyond ``sym_max_bars``; the pattern
# starts at a swing high that is the top of the window, so the window lines up with the real pattern.
def _symmetrical_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l, c, v = ctx.h, ctx.l, ctx.c, ctx.v
    best = None
    first = max(60, b - s.sym_max_bars + 1)
    starts = [int(i) for i in ctx.piv_hi(first, b) if i <= b - s.sym_min_bars + 1]
    if not starts:
        why.at(0, f"no swing high {s.sym_min_bars}-{s.sym_max_bars} bars ago to start a triangle from")
    for a in starts:
        W = b - a + 1
        if h[a:b + 1].max() > h[a] * 1.01:
            why.at(1, f"price traded above the {ctx.date(a)} high {h[a]:.2f} since, so it isn't the triangle's top")
            continue
        phs, pls = ctx.piv_hi(a, b), ctx.piv_lo(a, b)
        if len(phs) < 2 or len(pls) < 2:
            why.at(1, f"triangle from {ctx.date(a)}: needs 2+ swing highs and 2+ swing lows to draw two lines; "
                      f"found {len(phs)} and {len(pls)}")
            continue

        def fit(ph, pl):
            m1, q1 = _line(ph, h[ph])
            m2, q2 = _line(pl, l[pl])
            return (m1, q1 + float((h[ph] - (m1 * ph + q1)).max()),  # upper line rides the swing highs
                    m2, q2 + float((l[pl] - (m2 * pl + q2)).min()))  # lower line sits under the swing lows

        mu, qu, ml, ql = fit(phs, pls)
        # A swing needs PIVOT_K bars after it to be confirmed, so the newest high or low can still be missing.
        # If one would poke through the line fitted so far, count it as a touch instead of rejecting the shape.
        if b - int(pls[-1]) > PIVOT_K:
            j = int(pls[-1]) + 1 + int(np.argmin(l[int(pls[-1]) + 1:b + 1]))
            if j - int(pls[-1]) >= PIVOT_K and j < b and l[j] < ml * j + ql:
                pls = np.append(pls, j)
        if b - int(phs[-1]) > PIVOT_K:
            j = int(phs[-1]) + 1 + int(np.argmax(h[int(phs[-1]) + 1:b + 1]))
            if j - int(phs[-1]) >= PIVOT_K and j < b and h[j] > mu * j + qu:
                phs = np.append(phs, j)
        mu, qu, ml, ql = fit(phs, pls)
        mid = float(np.mean(c[a:b + 1]))
        su, sl = mu / mid * 100, ml / mid * 100
        if not (su < -0.05 and sl > 0.05):
            why.at(2, f"triangle from {ctx.date(a)}: upper line {su:+.2f}%/bar, lower line {sl:+.2f}%/bar; "
                      f"needs falling highs (below -0.05) and rising lows (above +0.05)")
            continue
        up = lambda i: mu * i + qu  # noqa: E731
        lo = lambda i: ml * i + ql  # noqa: E731
        w0, w1 = up(a) - lo(a), up(b + 1) - lo(b + 1)
        max_w = s.sym_max_width_pct / 100
        if w0 <= 0 or w1 <= 0:
            why.at(3, f"triangle from {ctx.date(a)}: the two lines cross before tomorrow")
            continue
        if w1 > max_w * w0:
            why.at(3, f"triangle from {ctx.date(a)} narrows only to {w1 / w0:.0%} of its starting width; needs ≤ {max_w:.0%}")
            continue
        tu = int(np.sum(np.abs(h[phs] - up(phs)) / up(phs) <= 0.025))
        tl = int(np.sum(np.abs(l[pls] - lo(pls)) / lo(pls) <= 0.025))
        if tu < 2 or tl < 2 or tu + tl < 4:
            why.at(4, f"{W}-bar triangle from {ctx.date(a)}: upper line touched {tu}x, lower {tl}x (within 2.5%); "
                      f"needs 2+ each and 4+ in all")
            continue
        xs = np.arange(a, b + 1)
        if (c[a:b + 1] > up(xs) * 1.01).any() or (h[a:b + 1] > up(xs) * 1.025).any():
            why.at(5, f"{W}-bar triangle from {ctx.date(a)}: price pushed through the upper line inside the pattern")
            continue
        if (l[a:b + 1] < lo(xs) * 0.975).any():
            why.at(5, f"{W}-bar triangle from {ctx.date(a)}: price broke below the lower line inside the pattern")
            continue
        prior = (h[a] / l[max(0, a - 40):a + 1].min() - 1) * 100
        if prior < s.sym_min_prior_pct:
            why.at(6, f"triangle from {ctx.date(a)}: only +{prior:.0f}% advance in the 40 bars before its top; "
                      f"needs {s.sym_min_prior_pct:g}%")
            continue
        pos = (c[b] - lo(b)) / max(up(b) - lo(b), 1e-9)
        if pos < 0.4:
            why.at(7, f"triangle from {ctx.date(a)}: price sits {pos:.0%} of the way up the triangle; "
                      f"needs the upper 60% (a bullish lean)")
            continue
        level = up(b + 1)
        last_low = int(pls[-1])
        support = min(float(l[last_low]), float(l[b - 4:b + 1].min()))
        third = max(W // 3, 1)
        vfade = float(np.mean(v[b - third + 1:b + 1])) / (float(np.mean(v[a:a + third])) or 1.0)
        q = (0.3 * _c((tu + tl - 3) / 4) + 0.3 * _c((1 - w1 / w0) / 0.6) + 0.2 * _c(1.2 - vfade)
             + 0.2 * _c(prior / 30))
        pat = _finish(ctx, b, s, why, "symmetrical", t, level=level, support=support,
                      height=float(h[a:b + 1].max() - l[a:b + 1].min()), start=a, quality=q,
                      lines=[(a, up(a), b + 1, level, "upper"), (a, lo(a), b + 1, lo(b + 1), "lower")],
                      points=[(a, h[a], "top"), (last_low, l[last_low], "last low")],
                      metrics={"Triangle": f"{W} bars from {ctx.date(a)}, narrowed to {w1 / w0:.0%} of its starting width",
                               "Lines": f"upper {su:+.2f}%/bar ({tu} touches), lower {sl:+.2f}%/bar ({tl} touches)",
                               "Advance before": f"+{prior:.0f}% into the top",
                               "Volume": f"last third {vfade:.2f}x the first third"},
                      notes=[] if vfade <= 1 else ["Volume didn't fade through the triangle"])
        if pat and (best is None or pat.score > best.score):
            best = pat
    return best


# ---------------------------------------------------------------------------------------------
# Cup & handle: rounded cup between two similar rims, then a short, shallow handle
def _cup_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l, v = ctx.h, ctx.l, ctx.v
    best = None
    for H in range(3, s.handle_max_bars + 1):
        r = b - H  # right rim (top of the handle)
        if r < s.cup_min_bars + 60:
            break
        if h[r] < h[r + 1:b + 1].max() or h[r] < h[max(0, r - 3):r].max():
            continue
        hlow = float(l[r + 1:b + 1].min())
        hdepth = (h[r] - hlow) / h[r] * 100
        if hdepth > s.handle_max_depth_pct or hdepth < 2:
            why.at(1, f"handle after the {h[r]:.2f} rim is {hdepth:.1f}% deep; needs 2-{s.handle_max_depth_pct:g}%")
            continue
        lefts = ctx.piv_hi(max(0, r - s.cup_max_bars), r - s.cup_min_bars + PIVOT_K)
        for li in lefts[::-1]:
            if li > r - s.cup_min_bars:
                continue
            rims = min(h[li], h[r])
            if abs(h[r] / h[li] - 1) > 0.05:
                why.at(2, f"rims {h[li]:.2f} ({ctx.date(li)}) and {h[r]:.2f} differ by more than 5%")
                continue
            inner = h[li + 1:r]
            if inner.size and inner.max() > rims * 1.02:
                continue
            bi = li + int(np.argmin(l[li:r + 1]))
            bottom = float(l[bi])
            depth = (max(h[li], h[r]) - bottom) / max(h[li], h[r]) * 100
            if not (s.cup_min_depth_pct <= depth <= s.cup_max_depth_pct):
                why.at(3, f"cup from {ctx.date(li)} is {depth:.0f}% deep; needs {s.cup_min_depth_pct:g}-"
                          f"{s.cup_max_depth_pct:g}%")
                continue
            pos = (bi - li) / (r - li)
            low_zone = np.mean(l[li:r + 1] <= bottom + (rims - bottom) / 3)
            if not (0.25 <= pos <= 0.75) or low_zone < 0.15:
                why.at(4, f"cup from {ctx.date(li)} isn't rounded: bottom at {pos:.0%} of the way across, "
                          f"{low_zone:.0%} of bars near the bottom (needs 25-75% and 15%+)")
                continue
            if hlow < bottom + (rims - bottom) / 2:
                why.at(5, f"handle low {hlow:.2f} drops into the lower half of the cup")
                continue
            prior = (h[li] / l[max(0, li - 60):li + 1].min() - 1) * 100
            if prior < 20:
                why.at(6, f"cup from {ctx.date(li)}: only +{prior:.0f}% advance in the 60 bars before it; needs 20%")
                continue
            hv = float(np.mean(v[r + 1:b + 1])) / (float(np.mean(v[li:r + 1])) or 1.0)
            q = (0.3 * _c(1 - abs(pos - 0.5) * 2) + 0.2 * _c(low_zone / 0.35) + 0.2 * _c(1 - abs(hdepth - 8) / 8)
                 + 0.15 * _c(1.2 - hv) + 0.15 * _c(prior / 30))
            notes = [] if hv <= 1 else ["Handle volume isn't lighter than the cup's"]
            pat = _finish(ctx, b, s, why, "cup", t, level=float(h[r]), support=hlow, height=rims - bottom,
                          start=li, quality=q,
                          lines=[(li, h[li], r, h[r], "rim"), (r, h[r], b + 1, h[r], "upper")],
                          points=[(li, h[li], "left rim"), (bi, bottom, "bottom"), (r, h[r], "right rim"),
                                  (r + 1 + int(np.argmin(l[r + 1:b + 1])), hlow, "handle low")],
                          metrics={"Cup": f"{r - li} bars, {depth:.0f}% deep, bottom {pos:.0%} of the way across",
                                   "Handle": f"{H} bars, {hdepth:.1f}% deep, volume {hv:.2f}x the cup's",
                                   "Advance before the cup": f"+{prior:.0f}% in 60 bars"},
                          notes=notes)
            if pat and (best is None or pat.score > best.score):
                best = pat
    return best


# ---------------------------------------------------------------------------------------------
# Inverse head & shoulders: three swing lows, the middle one deepest, under a neckline
def _ihs_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l, c = ctx.h, ctx.l, ctx.c
    pls = ctx.piv_lo(max(0, b - s.ihs_max_bars), b)
    if len(pls) < 3:
        why.at(0, f"needs 3 swing lows in the last {s.ihs_max_bars} bars; found {len(pls)}")
        return None
    best = None
    for k3 in range(len(pls) - 1, 1, -1):
        rs = int(pls[k3])
        if b - rs > 25:
            why.at(1, f"latest possible right shoulder ({ctx.date(rs)}) is more than 25 bars old")
            break
        for k2 in range(k3 - 1, 0, -1):
            hd = int(pls[k2])
            for k1 in range(k2 - 1, -1, -1):
                ls = int(pls[k1])
                if rs - ls < 20 or rs - ls > s.ihs_max_bars:
                    continue
                if not (l[hd] < l[ls] and l[hd] < l[rs]):
                    continue
                if min(l[ls], l[rs]) / l[hd] - 1 < 0.05:
                    why.at(2, f"head {l[hd]:.2f} isn't 5% below both shoulders ({l[ls]:.2f}, {l[rs]:.2f})")
                    continue
                if abs(l[ls] / l[rs] - 1) > 0.08:
                    why.at(3, f"shoulders {l[ls]:.2f} and {l[rs]:.2f} differ by more than 8%")
                    continue
                if l[max(0, ls - 40):b + 1].min() < l[hd]:
                    continue  # the head must be the lowest point of the whole area
                sym = (hd - ls) / max(rs - hd, 1)
                if not (0.4 <= sym <= 2.5):
                    why.at(3, "shoulders are too lopsided in time")
                    continue
                p1 = ls + int(np.argmax(h[ls:hd + 1]))
                p2 = hd + int(np.argmax(h[hd:rs + 1]))
                m = (h[p2] - h[p1]) / (p2 - p1) if p2 != p1 else 0.0
                neck = lambda i: h[p1] + m * (i - p1)  # noqa: E731
                if (c[rs:b + 1] > neck(np.arange(rs, b + 1))).any():
                    continue  # already through the neckline
                if l[rs + 1:b + 1].size and l[rs + 1:b + 1].min() < l[rs] * 0.97:
                    why.at(4, f"price undercut the right shoulder {l[rs]:.2f}")
                    continue
                prior = h[max(0, ls - 40):ls + 1].max() / l[ls] - 1
                if prior < 0.15:
                    why.at(5, f"no decline into the left shoulder ({prior * 100:.0f}% in 40 bars; needs 15%)")
                    continue
                height = neck(hd) - l[hd]
                if height / neck(hd) < 0.05:
                    why.at(6, "pattern is less than 5% tall")
                    continue
                q = (0.4 * _c(1 - abs(l[ls] / l[rs] - 1) / 0.08) + 0.3 * _c(1 - abs(np.log(sym)) / 0.9)
                     + 0.3 * _c((min(l[ls], l[rs]) / l[hd] - 1) / 0.12))
                pat = _finish(ctx, b, s, why, "ihs", t, level=float(neck(b + 1)),
                              support=min(float(l[rs]), float(l[rs:b + 1].min())), height=float(height), start=ls,
                              quality=q,
                              lines=[(p1, h[p1], b + 1, neck(b + 1), "neck")],
                              points=[(ls, l[ls], "LS"), (hd, l[hd], "H"), (rs, l[rs], "RS")],
                              metrics={"Shoulders / head": f"{l[ls]:.2f} · {l[hd]:.2f} · {l[rs]:.2f}",
                                       "Neckline": f"{neck(b + 1):.2f}, sloping {m / l[hd] * 100:+.2f}%/bar",
                                       "Span": f"{rs - ls} bars from {ctx.date(ls)}"})
                if pat and (best is None or pat.score > best.score):
                    best = pat
    return best


# ---------------------------------------------------------------------------------------------
# Double bottom: two similar swing lows with a rally between, after a decline
def _double_at(ctx: Ctx, b: int, s: ScanSettings, why: Why, t: str) -> Pattern | None:
    h, l, c = ctx.h, ctx.l, ctx.c
    pls = ctx.piv_lo(max(0, b - s.db_max_bars - 30), b)
    if len(pls) < 2:
        why.at(0, f"needs 2 swing lows; found {len(pls)}")
        return None
    best = None
    tol = s.db_tol_pct / 100
    for j in range(len(pls) - 1, 0, -1):
        b2 = int(pls[j])
        if b - b2 > 30:
            why.at(1, f"latest possible second bottom ({ctx.date(b2)}) is more than 30 bars old")
            break
        for i in range(j - 1, -1, -1):
            b1 = int(pls[i])
            gap = b2 - b1
            if gap < s.db_min_bars or gap > s.db_max_bars:
                continue
            if abs(l[b2] / l[b1] - 1) > tol:
                why.at(2, f"lows {l[b1]:.2f} ({ctx.date(b1)}) and {l[b2]:.2f} differ by more than {s.db_tol_pct:g}%")
                continue
            low = min(l[b1], l[b2])
            if l[b1:b2 + 1].min() < low * 0.995:
                continue
            m = b1 + int(np.argmax(h[b1:b2 + 1]))
            bounce = (h[m] / low - 1) * 100
            if bounce < 12:
                why.at(3, f"rally between the lows was only +{bounce:.0f}%; needs 12%")
                continue
            if l[max(0, b1 - 60):b1].size and l[max(0, b1 - 60):b1].min() < low:
                why.at(3, f"lows {l[b1]:.2f}/{l[b2]:.2f} aren't the bottom of the last 60 bars")
                continue
            if (c[b2:b + 1] > h[m]).any():
                continue
            if l[b2 + 1:b + 1].size and l[b2 + 1:b + 1].min() < low * 0.98:
                why.at(4, "price undercut the double bottom")
                continue
            prior = (h[max(0, b1 - 40):b1 + 1].max() / l[b1] - 1) * 100
            if prior < 15:
                why.at(5, f"no decline into the first low ({prior:.0f}% in 40 bars; needs 15%)")
                continue
            q = 0.4 * _c(1 - abs(l[b2] / l[b1] - 1) / tol) + 0.3 * _c(bounce / 25) + 0.3 * _c(prior / 40)
            notes = ["Second low undercut the first (shakeout)"] if l[b2] < l[b1] else []
            pat = _finish(ctx, b, s, why, "double", t, level=float(h[m]), support=float(l[b2:b + 1].min()),
                          height=float(h[m] - low), start=b1, quality=q,
                          lines=[(m, h[m], b + 1, h[m], "upper"), (b1, low, b2, low, "lower")],
                          points=[(b1, l[b1], "1st low"), (m, h[m], "middle peak"), (b2, l[b2], "2nd low")],
                          metrics={"Lows": f"{l[b1]:.2f} ({ctx.date(b1)}) and {l[b2]:.2f} ({ctx.date(b2)}), {gap} bars apart",
                                   "Middle peak": f"{h[m]:.2f}, +{bounce:.0f}% off the lows",
                                   "Decline before": f"{prior:.0f}% in 40 bars"},
                          notes=notes)
            if pat and (best is None or pat.score > best.score):
                best = pat
    return best


DETECTORS = {"pennant": _pennant_at, "wedge": _wedge_at, "ascending": _ascending_at,
             "symmetrical": _symmetrical_at, "cup": _cup_at,
             "ihs": _ihs_at, "double": _double_at}


def detect_pattern(df: pd.DataFrame | Ctx, kind: str, s: ScanSettings, ticker: str = "",
                   why: Why | None = None) -> Pattern | None:
    """One pattern type as of the last bar: Forming, or a breakout in the last 3 sessions that still holds."""
    ctx = df if isinstance(df, Ctx) else Ctx(df)
    why = why if why is not None else Why()
    e = ctx.n - 1
    if e < 120:
        why.at(99, f"only {ctx.n} bars of history; needs 120")
        return None
    dv = float(np.mean(ctx.c[-50:] * ctx.v[-50:])) / 1e6
    if ctx.c[e] < s.min_price or dv < s.min_avg_dollar_volume_m:
        why.at(99, f"price {ctx.c[e]:.2f} / ${dv:.1f}M a day is under the minimums "
                   f"(${s.min_price:g}, ${s.min_avg_dollar_volume_m:g}M)")
        return None
    at = DETECTORS[kind]
    for k in range(1, 4):
        b = e - k
        p = at(ctx, b, s, Why(), ticker)
        if p is None:
            continue
        brk = [j for j in range(b + 1, e + 1) if ctx.c[j] > p.buy_trigger]
        if not brk or ctx.c[e] < p.level:
            continue
        j = brk[0]
        p.stage = "Breakout"
        p.breakout_idx = j
        p.breakout_vol_ratio = float(ctx.v[j] / ctx.avg_vol(j - 1, 50))
        p.price = float(ctx.c[e])
        p.dist_to_trigger_pct = float((p.buy_trigger / ctx.c[e] - 1) * 100)
        p.notes.append(f"Broke out {ctx.date(j)} on {p.breakout_vol_ratio:.1f}x volume")
        if p.breakout_vol_ratio < s.breakout_volume_mult:
            p.notes.append("Breakout volume below the breakout-volume setting")
        return p
    return at(ctx, e, s, why, ticker)


def detect_all(df: pd.DataFrame, s: ScanSettings, ticker: str = "",
               reasons: dict | None = None) -> dict[str, Pattern]:
    """Every pattern type for one stock (shares the swing-point work). ``reasons`` gets kind -> why-not."""
    ctx = Ctx(df)
    out = {}
    for kind in KINDS:
        why = Why()
        p = detect_pattern(ctx, kind, s, ticker, why)
        if p is not None:
            out[kind] = p
        elif reasons is not None:
            reasons[kind] = why.msg
    return out
