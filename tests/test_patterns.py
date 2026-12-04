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
WANT = {"PNNT": "pennant", "WEDG": "wedge", "ASCT": "ascending", "CUPH": "cup", "IHSX": "ihs", "DBTM": "double"}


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
