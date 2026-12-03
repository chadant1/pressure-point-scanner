"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np

from pps.config import ScanSettings
from pps.demo import bull_flag, demo_universe, random_stock
from pps.flag import detect_flag
from pps.indicators import adr_pct
from pps import scanner

S = ScanSettings()


def test_adr_pct():
    high = np.array([105.0] * 30)
    low = np.array([100.0] * 30)
    assert abs(adr_pct(high, low, 20) - 5.0) < 1e-9
    # only the last `period` bars count
    high[-20:] = 102.0
    assert abs(adr_pct(high, low, 20) - 2.0) < 1e-9
    assert adr_pct(np.array([]), np.array([]), 20) != adr_pct(np.array([]), np.array([]), 20)  # NaN


def test_flag_detected():
    for seed in range(5):
        f = detect_flag(bull_flag(seed=seed), S, "T")
        assert f is not None
        assert f.stage == "Flagging"
        assert f.pole_pct >= S.flag_min_pole_pct
        assert f.retrace_pct <= S.flag_max_retrace_pct
        assert f.flag_vol_ratio <= S.flag_volume_ratio_max
        assert f.stop < f.price < f.buy_trigger * 1.01
        assert f.target > f.buy_trigger
        assert 0 <= f.score <= 100


def test_flag_breakout():
    for seed in range(5):
        f = detect_flag(bull_flag(seed=seed, breakout=True), S, "T")
        assert f is not None and f.stage == "Breakout"
        assert f.breakout_idx is not None


def test_deep_pullback_is_not_a_flag():
    for seed in range(5):
        assert detect_flag(bull_flag(seed=seed, retrace=0.8), S, "T") is None


def test_weak_pole_is_not_a_flag():
    for seed in range(5):
        assert detect_flag(bull_flag(seed=seed, pole_pct=6), S, "T") is None


def test_random_walks_rarely_flag():
    hits = sum(detect_flag(random_stock(seed=i, drift=0.001), S, "R") is not None for i in range(300))
    assert hits <= 15


def test_demo_scan_adds_adr_and_flags():
    px, sec = demo_universe()
    setups = scanner.scan(px, sec, S)
    flags = scanner.scan_flags(px, sec, S)
    assert setups and all(x.adr_pct > 0 for x in setups)
    assert {"FLGA", "FLGB", "FLGC", "FLGD"} <= {f.ticker for f in flags}
    assert all(f.adr_pct > 0 for f in flags)
    assert "ADR %" in scanner.setups_to_frame(setups).columns
    assert "Pressure Point" in scanner.flags_to_frame(flags, setups).columns
