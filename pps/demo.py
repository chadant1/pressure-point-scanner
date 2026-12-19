"""Synthetic market data so the app can be explored (and tested) offline.

Run the app with ``--demo`` to use it. All tickers are fictional.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SECTORS = ["Information Technology", "Health Care", "Financials", "Industrials",
           "Consumer Discretionary", "Energy", "Communication Services", "Materials"]


def _path(waypoints, start_price, rng, noise=0.004, base_vol=2_000_000):
    """waypoints: list of (bars, target_close, volume_multiplier)."""
    closes, vols = [], []
    p = start_price
    for bars, target, vm in waypoints:
        steps = np.linspace(p, target, bars + 1)[1:]
        for i, c in enumerate(steps):
            last = i == bars - 1
            closes.append(c if last else c * (1 + rng.normal(0, noise)))
            vols.append(base_vol * vm * rng.uniform(0.75, 1.25))
        p = target
    closes = np.array(closes)
    opens = np.r_[closes[0], closes[:-1]] * (1 + rng.normal(0, noise / 2, len(closes)))
    wig = np.abs(rng.normal(0, noise, len(closes)))
    highs = np.maximum(opens, closes) * (1 + wig * 0.6)
    lows = np.minimum(opens, closes) * (1 - wig * 0.6)
    return opens, highs, lows, closes, np.array(vols)


def _frame(o, h, l, c, v, end=None):
    end = end or pd.Timestamp.today().normalize()
    idx = pd.bdate_range(end=end, periods=len(c))
    return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v.astype(float)}, index=idx)


def pressure_point(seed=0, depths=(15, 8, 3), ceiling=70.0, breakout=False, extra_bars=0):
    rng = np.random.default_rng(seed)
    base = ceiling * 0.7
    wp = [(120, base, 1.0), (8, base * 0.98, 0.9), (25, ceiling, 2.2)]
    for i, d in enumerate(depths):
        low = ceiling * (1 - d / 100)
        if i < len(depths) - 1:
            wp += [(max(4, int(d * 0.8)), low, 1.0 - 0.15 * i), (max(4, int(d * 0.7)), ceiling * 0.997, 1.0 - 0.15 * i)]
        else:  # final tight coil, drying volume
            wp += [(3, low, 0.5), (3, ceiling * 0.99, 0.45), (2, ceiling * 0.985, 0.4)]
    if breakout:
        wp += [(1, ceiling * 1.035, 2.8)]
    if extra_bars:
        wp += [(extra_bars, ceiling * 1.05, 1.2)]
    return _frame(*_path(wp, base * 0.9, rng))


def bull_flag(seed=0, pole_pct=25.0, pole_bars=8, flag_bars=7, retrace=0.35, start=50.0, breakout=False):
    """An uptrend, a fast flagpole on heavy volume, then a quiet flag drifting down."""
    rng = np.random.default_rng(seed)
    top = start * (1 + pole_pct / 100)
    flag_low = top - (top - start) * retrace
    wp = [(150, start * 0.97, 1.0), (6, start, 0.9), (pole_bars, top, 2.4)]
    half = max(1, flag_bars // 2)
    wp += [(half, (top + flag_low) / 2 * 1.01, 0.8), (flag_bars - half, flag_low * 1.01, 0.6)]
    if breakout:
        wp += [(1, top * 1.02, 2.5)]
    return _frame(*_path(wp, start * 0.8, rng, noise=0.003))


def _zig(seed, start, lead, swings, end_vol=0.6, noise=0.003):
    """Uptrend (or ``lead`` waypoints), then swings: list of (bars, price) with fading volume."""
    rng = np.random.default_rng(seed)
    wp = list(lead)
    n = len(swings)
    for i, (bars, px) in enumerate(swings):
        wp.append((bars, px, 1.0 - (1.0 - end_vol) * i / max(n - 1, 1)))
    return _frame(*_path(wp, start, rng, noise=noise))


def bull_pennant(seed=0):
    T = 62.5
    return _zig(seed, 40, [(150, 48, 1.0), (6, 50, 0.9), (8, T, 2.4)],
                [(2, T * 0.94), (2, T * 0.985), (2, T * 0.955), (2, T * 0.975), (2, T * 0.962), (1, T * 0.968)])


def falling_wedge(seed=0):
    return _zig(seed, 70, [(140, 100, 1.0)],
                [(5, 90), (4, 97), (5, 86), (4, 91.5), (5, 84), (4, 87.5), (5, 82.5), (4, 84.8), (3, 82), (2, 83.6)])


def ascending_triangle(seed=0):
    return _zig(seed, 30, [(150, 44, 1.0)],
                [(8, 50), (5, 45), (5, 49.9), (4, 46.8), (4, 49.95), (3, 48), (3, 49.4)])


def symmetrical_triangle(seed=0):
    # a sharp advance, then a six-week squeeze: highs 100 -> 88, lows 80 -> 85.5
    return _zig(seed, 60, [(140, 72, 1.0), (8, 100, 1.6)],
                [(6, 80), (6, 95), (5, 82.5), (5, 92), (4, 84.5), (4, 89.5), (3, 85.5), (2, 87.5)])


def cup_handle(seed=0):
    return _zig(seed, 55, [(110, 70, 1.0), (40, 100, 1.1)],
                [(10, 88), (10, 79), (10, 76), (8, 75.5), (10, 82), (10, 92), (8, 99.5), (4, 94), (3, 96), (2, 95.5)],
                end_vol=0.7)


def inverse_hs(seed=0):
    return _zig(seed, 90, [(120, 82, 1.0), (30, 60, 1.1)],
                [(8, 68), (10, 54), (10, 68.5), (8, 60.5), (6, 65.5)], end_vol=0.9)


def double_bottom(seed=0):
    return _zig(seed, 95, [(120, 92, 1.0), (30, 70, 1.1)], [(10, 80), (10, 70.6), (8, 76.5)], end_vol=0.9)


PATTERN_DEMOS = {"PNNT": bull_pennant, "WEDG": falling_wedge, "ASCT": ascending_triangle,
                 "SYMT": symmetrical_triangle, "CUPH": cup_handle, "IHSX": inverse_hs, "DBTM": double_bottom}


def random_stock(seed=0, drift=0.0004, vol=0.02, n=300, start=40.0):
    rng = np.random.default_rng(seed)
    r = rng.normal(drift, vol, n)
    c = start * np.exp(np.cumsum(r))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, vol / 2, n)))
    l = np.minimum(o, c) * (1 - np.abs(rng.normal(0, vol / 2, n)))
    v = 1_500_000 * rng.uniform(0.6, 1.6, n)
    return _frame(o, h, l, c, v)


def demo_universe(n_random=40):
    """Return (prices: dict[ticker, DataFrame], sectors: dict[ticker, sector])."""
    prices, sectors = {}, {}
    specs = [
        ("DMOA", dict(depths=(15, 8, 3))),
        ("DMOB", dict(depths=(22, 11, 5, 2.5), ceiling=120)),
        ("DMOC", dict(depths=(12, 6, 2.5), ceiling=45, breakout=True)),
        ("DMOD", dict(depths=(18, 9, 4), ceiling=88)),
        ("DMOE", dict(depths=(25, 12, 6, 3), ceiling=210)),
        ("DMOF", dict(depths=(10, 5, 2.5), ceiling=33, breakout=True)),
    ]
    for i, (t, kw) in enumerate(specs):
        prices[t] = pressure_point(seed=i + 1, **kw)
        sectors[t] = SECTORS[i % 3]
    flags = [
        ("FLGA", dict(pole_pct=28, pole_bars=7, flag_bars=6, retrace=0.3)),
        ("FLGB", dict(pole_pct=22, pole_bars=10, flag_bars=9, retrace=0.4, start=80)),
        ("FLGC", dict(pole_pct=35, pole_bars=6, flag_bars=5, retrace=0.25, start=25, breakout=True)),
        ("FLGD", dict(pole_pct=19, pole_bars=9, flag_bars=8, retrace=0.45, start=140)),
    ]
    for i, (t, kw) in enumerate(flags):
        prices[t] = bull_flag(seed=50 + i, **kw)
        sectors[t] = SECTORS[(i + 3) % len(SECTORS)]
    for i, (t, fn) in enumerate(PATTERN_DEMOS.items()):
        prices[t] = fn(seed=70 + i)
        sectors[t] = SECTORS[(i + 1) % len(SECTORS)]
    for i in range(n_random):
        t = f"RND{i:02d}"
        prices[t] = random_stock(seed=100 + i, drift=np.random.default_rng(i).normal(0.0004, 0.0008))
        sectors[t] = SECTORS[i % len(SECTORS)]
    return prices, sectors


def demo_etfs(tickers):
    out = {}
    for i, t in enumerate(tickers):
        rng = np.random.default_rng(1000 + i)
        out[t] = random_stock(seed=1000 + i, drift=rng.normal(0.0004, 0.0012), vol=0.011, start=100)
    return out
