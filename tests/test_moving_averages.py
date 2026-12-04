"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import json
from dataclasses import replace

import numpy as np
import pandas as pd

from pps import config
from pps.config import ScanSettings, chart_ma_lines
from pps.indicators import hma, moving_average, wma

X = np.arange(1, 301, dtype=float)


def test_sma_ema_warm_up_and_values():
    s = moving_average(X, "SMA", 200)
    assert np.isnan(s[:199]).all() and s[199] == np.mean(X[:200]) and s[-1] == np.mean(X[-200:])
    e = moving_average(X, "EMA", 21)
    assert np.isnan(e[:20]).all()
    ref = pd.Series(X).ewm(span=21, adjust=False).mean().to_numpy()
    assert np.allclose(e[20:], ref[20:])


def test_wma_weights_newest_most():
    w = wma(np.array([1.0, 2.0, 3.0, 10.0]), 3)
    assert np.isnan(w[:2]).all()
    assert abs(w[2] - (1 * 1 + 2 * 2 + 3 * 3) / 6) < 1e-12
    assert abs(w[3] - (2 * 1 + 3 * 2 + 10 * 3) / 6) < 1e-12


def test_hull_tracks_a_trend_with_less_lag():
    h = hma(X, 20)
    ok = ~np.isnan(h)
    assert ok.sum() > 250
    # on a straight line a 20-day Hull average trails by under a bar; a 20-day SMA trails by (n-1)/2 = 9.5
    lag_hull = float(np.median((X - h)[ok]))
    assert 0 < lag_hull < 1
    assert abs((X - moving_average(X, "SMA", 20))[-1] - 9.5) < 1e-9


def test_unknown_type_falls_back_to_sma():
    assert np.allclose(moving_average(X, "nonsense", 10)[9:], moving_average(X, "SMA", 10)[9:])


def test_default_chart_lines_and_hiding():
    s = ScanSettings()
    assert chart_ma_lines(s) == [("EMA", 21), ("SMA", 50), ("SMA", 100), ("SMA", 200)]
    s2 = replace(s, chart_ma3_show=False, chart_ma4_type="hma", chart_ma4_period=1)
    assert chart_ma_lines(s2) == [("EMA", 21), ("SMA", 50), None, None]
    assert chart_ma_lines(replace(s, chart_ma2_type="WMA", chart_ma2_period=34))[1] == ("WMA", 34)


def test_settings_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "settings.json")
    monkeypatch.setattr(config, "APP_DIR", tmp_path)
    s = replace(ScanSettings(), chart_ma1_type="HMA", chart_ma1_period=9, chart_ma4_show=False)
    s.save()
    t = ScanSettings.load()
    assert chart_ma_lines(t)[0] == ("HMA", 9) and chart_ma_lines(t)[3] is None
    # an old settings file without the new keys gets the defaults
    (tmp_path / "settings.json").write_text(json.dumps({"min_price": 5.0}))
    assert chart_ma_lines(ScanSettings.load()) == chart_ma_lines(ScanSettings())


def test_choices_cover_every_type_setting():
    for i in range(1, 5):
        assert {v for v, _ in config.SETTING_CHOICES[f"chart_ma{i}_type"]} == {"SMA", "EMA", "WMA", "HMA"}


def test_adr_filter():
    from pps.config import adr_passes
    s = ScanSettings()
    assert adr_passes(s, 1.0) and adr_passes(s, float("nan"))  # off: everything shows
    s = replace(s, adr_filter_on=True, adr_min=3, adr_max=8)
    assert adr_passes(s, 3.0) and adr_passes(s, 8.0) and adr_passes(s, 5.5)
    assert not adr_passes(s, 2.9) and not adr_passes(s, 8.1) and not adr_passes(s, float("nan"))
    assert adr_passes(replace(s, adr_min=8, adr_max=3), 5.0)  # reversed range still works
