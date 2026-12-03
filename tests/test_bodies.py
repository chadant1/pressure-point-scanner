"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from pps import bodies, scanner
from pps.config import ScanSettings
from pps.demo import bull_flag, demo_universe
from pps.flag import detect_flag

S = ScanSettings()


def test_to_bodies_drops_wicks():
    df = bull_flag(seed=0)
    b = bodies.to_bodies(df)
    assert np.allclose(b["High"], np.maximum(df["Open"], df["Close"]))
    assert np.allclose(b["Low"], np.minimum(df["Open"], df["Close"]))
    assert (b["High"] <= df["High"] + 1e-9).all() and (b["Low"] >= df["Low"] - 1e-9).all()
    assert (b["Close"] == df["Close"]).all() and (b["Volume"] == df["Volume"]).all()
    assert (df["High"] != b["High"]).any()  # the original frame is untouched


def test_body_stats():
    idx = pd.bdate_range("2026-01-01", periods=20)
    df = pd.DataFrame({"Open": 100.0, "High": 104.0, "Low": 99.0, "Close": 102.0, "Volume": 1e6}, index=idx)
    pct, share = bodies.body_stats(df)
    assert abs(pct - 2.0) < 1e-9 and abs(share - 40.0) < 1e-9


def test_wick_only_breakout_is_not_a_body_breakout():
    """A spike above the flag that closes back inside is a wick; on bodies the flag never broke."""
    df = bull_flag(seed=3)
    last = df.iloc[-1]
    fh = df["High"].iloc[-6:].max()
    spike = dict(Open=last.Close, High=fh * 1.03, Low=last.Close * 0.995, Close=last.Close * 1.001,
                 Volume=float(df["Volume"].iloc[-50:].mean() * 2.5))  # heavy volume: Failed on wicks
    df = pd.concat([df, pd.DataFrame([spike], index=[df.index[-1] + pd.offsets.BDay(1)])])
    wick = detect_flag(df, S, "T")
    body = detect_flag(bodies.to_bodies(df), S, "T")
    assert wick is not None and wick.stage == "Failed"
    assert body is not None and body.stage == "Flagging"
    assert body.buy_trigger < wick.buy_trigger * 1.03


def test_scan_and_compare():
    px, sec = demo_universe()
    sw, fw = scanner.scan(px, sec, S), scanner.scan_flags(px, sec, S)
    sb, fb = scanner.scan_bodies(px, sec, S)
    rows = bodies.compare(sw, sb, fw, fb)
    for kind, w, b in (("Pressure point", sw, sb), ("Bull flag", fw, fb)):
        sm = bodies.summary(rows, kind)
        assert sm["wick"] == len(w) and sm["body"] == len(b)
        assert sm["both"] + sm["body_only"] + sm["wick_only"] == len({x.ticker for x in w} | {x.ticker for x in b})
    # the synthetic patterns show up on bodies too, with body stops tighter in most of them
    both = [r for r in rows if r.agreement == "Both"]
    assert {"DMOA", "FLGA"} <= {r.ticker for r in both}
    assert sum(r.body.risk_pct < r.wick.risk_pct for r in both) > len(both) / 2
    # ADR% still describes the full candles
    adr = {x.ticker: x.adr_pct for x in sw}
    assert all(abs(x.adr_pct - adr[x.ticker]) < 1e-9 for x in sb if x.ticker in adr)
    df = bodies.to_frame(rows)
    assert {"Found On", "Body Trigger", "Wick Trigger", "Body Risk %"} <= set(df.columns)
