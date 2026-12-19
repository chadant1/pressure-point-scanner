"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pandas as pd
import pytest

from pps import scanner
from pps.config import ScanSettings
from pps.demo import PATTERN_DEMOS, demo_universe, random_stock
from pps.patterns import KINDS, Why, detect_all, detect_pattern

S = ScanSettings()
WANT = {"PNNT": "pennant", "WEDG": "wedge", "ASCT": "ascending", "SYMT": "symmetrical", "CUPH": "cup", "IHSX": "ihs", "DBTM": "double"}


@pytest.mark.parametrize("ticker", list(PATTERN_DEMOS))
def test_each_demo_pattern_is_found(ticker):
    kind = WANT[ticker]
    hits = 0
    for seed in range(5):
        p = detect_all(PATTERN_DEMOS[ticker](seed=seed), S, ticker).get(kind)
        if p is None:
            continue
        hits += 1
        assert p.kind == kind and p.stage in ("Forming", "Breakout")
        assert p.stop < p.price and p.stop < p.buy_trigger < p.target
        assert 0 < p.risk_pct <= S.pattern_max_risk_pct
        assert p.dist_to_trigger_pct <= S.pattern_max_dist_pct
        assert 0 <= p.score <= 100 and 0 <= p.quality <= 1
        assert p.lines and p.metrics
        assert 0 <= p.start_idx < p.end_idx
    assert hits >= 4


def _break_out(df, pct=0.04, vol=2.5):
    last = df.iloc[-1]
    rows, px = [], last.Close
    for k in range(2):
        o, px = px, px * (1 + pct)
        rows.append(dict(Open=o, High=px * 1.005, Low=o * 0.997, Close=px, Volume=float(df.Volume.iloc[-50:].mean() * vol)))
    return pd.concat([df, pd.DataFrame(rows, index=pd.bdate_range(df.index[-1] + pd.offsets.BDay(1), periods=2))])


@pytest.mark.parametrize("ticker", ["ASCT", "CUPH", "DBTM"])
def test_breakout_stage(ticker):
    kind = WANT[ticker]
    p0 = detect_pattern(PATTERN_DEMOS[ticker](seed=0), kind, S, ticker)
    df = _break_out(PATTERN_DEMOS[ticker](seed=0), pct=(p0.dist_to_trigger_pct + 3) / 200)
    p = detect_pattern(df, kind, S, ticker)
    assert p is not None and p.stage == "Breakout" and p.breakout_idx is not None
    assert abs(p.buy_trigger - p0.buy_trigger) < 1e-6


def test_random_walks_rarely_match():
    hits = {k: 0 for k in KINDS}
    for i in range(150):
        for k in detect_all(random_stock(seed=i, drift=0.0), S, "R"):
            hits[k] += 1
    assert all(v <= 12 for v in hits.values()), hits  # at most 8% of random walks


def test_reasons_when_missing():
    why = {}
    got = detect_all(random_stock(seed=5), S, "R", why)
    for k in KINDS:
        assert k in got or (k in why and why[k])
    w = Why()
    assert detect_pattern(random_stock(seed=1).iloc[:80], "cup", S, "R", w) is None and "history" in w.msg


def test_scan_patterns():
    px, sec = demo_universe()
    out = scanner.scan_patterns(px, sec, S)
    assert set(out) == set(KINDS)
    for t, kind in WANT.items():
        assert any(p.ticker == t for p in out[kind]), kind
    for kind, lst in out.items():
        assert all(p.adr_pct > 0 and p.sector for p in lst)
        assert [p.score for p in lst if p.stage == "Breakout"] == sorted(
            [p.score for p in lst if p.stage == "Breakout"], reverse=True)


def _noisy_pause(seed, L, shape):
    """Realistic pole + pause: smooth multi-day swings, wicks, noisy volume. shape: pennant | flag | widening."""
    import numpy as np
    rng = np.random.default_rng(seed)
    n0, pole_bars = 250, 8
    c = list(40 * np.exp(np.cumsum(rng.normal(0.0004, 0.018, n0))))
    v = list(rng.normal(1e6, 1.5e5, n0).clip(3e5))
    for _ in range(3):  # short dip so the flagpole starts at a clear low
        c.append(c[-1] * 0.985); v.append(1e6)
    for _ in range(pole_bars):
        c.append(c[-1] * (1 + 0.04 * rng.uniform(0.6, 1.4))); v.append(rng.normal(2.5e6, 2e5))
    top = c[-1]
    half0, mid0 = 0.035 * top, top * 0.955
    period, phase = rng.uniform(3.5, 6.0), rng.uniform(0, 6.28)
    hi, lo = [], []
    for t in range(L):
        f = t / max(L - 1, 1)
        half = {"pennant": half0 * (1 - 0.75 * f), "flag": half0 * 0.6, "widening": half0 * (0.4 + 1.2 * f)}[shape]
        mid = mid0 * (1 - 0.004 * t) if shape == "flag" else mid0
        close = mid + 0.75 * half * np.cos(2 * np.pi * t / period + phase) + rng.normal(0, 0.004 * mid)
        c.append(close)
        hi.append(close + abs(rng.normal(0, 0.006)) * mid)
        lo.append(close - abs(rng.normal(0, 0.006)) * mid)
        v.append(rng.normal(1.5e6, 2e5))
    c, v = np.array(c), np.array(v)
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.004, len(c))))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, 0.004, len(c))))
    h[-L:], l[-L:] = hi, lo
    idx = pd.bdate_range(end="2026-12-17", periods=len(c))
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}, index=idx)


def _pennant_rate(shape, n=100):
    hits = 0
    for sd in range(n):
        L = 6 + sd % 11
        hits += detect_pattern(_noisy_pause(sd, L, shape), "pennant", S, "X") is not None
    return hits / n


def test_noisy_real_world_pennants_are_found():
    # regression: a least-squares trendline fit over the pause rejected almost every real pennant
    assert _pennant_rate("pennant") >= 0.5  # ~66% today; the old code found 0%


def test_pennant_ignores_parallel_flags_and_widening_ranges():
    assert _pennant_rate("flag") <= 0.15
    assert _pennant_rate("widening") <= 0.05


def _sym_shape(seed, kind, noise=0.012):
    """A WING-like run-up then ~30 bars of swings; kind: converging | parallel | widening."""
    from pps.demo import _zig
    lead = [(150, 120, 1.0), (60, 97, 1.0), (30, 118, 1.0), (9, 178, 1.8)]
    swings = {"converging": [(9, 143), (9, 169), (5, 151), (3, 161), (3, 149.5), (3, 157.3)],
              "parallel": [(9, 143), (9, 175), (5, 143), (3, 173), (3, 142), (3, 171)],
              "widening": [(9, 158), (9, 169), (5, 146), (3, 177), (3, 136), (3, 176)]}[kind]
    return _zig(seed, 290, lead, swings, end_vol=0.6, noise=noise)


def _sym_rate(kind, n=40):
    return sum(detect_pattern(_sym_shape(sd, kind), "symmetrical", S, "X") is not None for sd in range(n)) / n


def test_symmetrical_triangle_found_on_noisy_wing_like_chart():
    assert _sym_rate("converging") >= 0.8
    p = detect_pattern(_sym_shape(0, "converging"), "symmetrical", S, "WING")
    assert p.stage == "Forming" and 155 < p.level < 165 and p.stop < p.price < p.buy_trigger < p.target


def test_symmetrical_triangle_ignores_channels_and_widening_ranges():
    assert _sym_rate("parallel") == 0
    assert _sym_rate("widening") == 0


def test_symmetrical_triangle_needs_a_prior_advance():
    from pps.demo import _zig
    # steady drift down into a squeeze: no advance before the top
    df = _zig(0, 150, [(250, 120, 1.0)], [(6, 118), (6, 108), (5, 116), (5, 109), (4, 114), (4, 110.5), (3, 113)],
              noise=0.006)
    w = Why()
    assert detect_pattern(df, "symmetrical", S, "X", w) is None
