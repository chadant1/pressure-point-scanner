"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from pps import backtest
from pps.config import ScanSettings
from pps.demo import bull_flag

S = ScanSettings()


def _bars(rows):
    a = np.array(rows, float)
    return a[:, 0], a[:, 1], a[:, 2], a[:, 3]


def test_exit_target_stop_time():
    # entry 100, stop 95 (R = 5): target 2R = 110
    o, h, l, c = _bars([[99, 101, 98, 100], [100, 104, 99, 103], [103, 111, 102, 109]])
    assert backtest.exit_path(o, h, l, c, 0, 100, 95, 2.0, 20) == (2.0, 2, "target")
    # stop first
    o, h, l, c = _bars([[99, 101, 98, 100], [100, 101, 94, 95]])
    assert backtest.exit_path(o, h, l, c, 0, 100, 95, 2.0, 20) == (-1.0, 1, "stop")
    # gap down through the stop exits at the open
    o, h, l, c = _bars([[99, 101, 98, 100], [90, 92, 89, 91]])
    r, held, why = backtest.exit_path(o, h, l, c, 0, 100, 95, 2.0, 20)
    assert why == "stop" and abs(r + 2.0) < 1e-9
    # same bar touches stop and target: stop assumed first
    o, h, l, c = _bars([[99, 101, 98, 100], [100, 112, 94, 105]])
    assert backtest.exit_path(o, h, l, c, 0, 100, 95, 2.0, 20)[2] == "stop"
    # time exit at the close after max_hold bars
    o, h, l, c = _bars([[99, 101, 98, 100]] + [[100, 102, 99, 101]] * 5)
    assert backtest.exit_path(o, h, l, c, 0, 100, 95, 2.0, 3) == (0.2, 3, "time")
    # no target: hold
    assert backtest.exit_path(o, h, l, c, 0, 100, 95, None, 3)[2] == "time"


def _breakout_world():
    """A clean bull flag, then a breakout and a run-up after the signal window starts."""
    df = bull_flag(seed=0)
    last = df.iloc[-1]
    trig = df["High"].iloc[-7:].max() * 1.002
    rows, px = [], last.Close
    for k in range(25):
        o = px
        px = px * (1.03 if k < 8 else 1.0)
        hi = max(o, px) * 1.01 if k else max(trig * 1.01, px * 1.01)
        rows.append(dict(Open=o, High=hi, Low=min(o, px) * 0.999, Close=px, Volume=last.Volume * 2))
    ext = pd.DataFrame(rows, index=pd.bdate_range(df.index[-1] + pd.offsets.BDay(1), periods=25))
    return pd.concat([df, ext]), df.index[-3]


def test_flag_breakout_trade_no_lookahead():
    df, start = _breakout_world()
    rows = backtest.simulate_ticker(("T", df, "Industrials", S, start, df.index[-1], {}, {}, 5, 20))
    fl = [r for r in rows if r["strategy"] == "flag_wick"]
    assert fl, rows
    t = fl[0]
    assert t["signal_date"] < t["fill_date"]  # signal at a close, filled on a later bar
    assert t["entry"] > t["stop"] and t["r"]["2R"] > 0 and t["exit_reason"]["2R"] == "target"
    assert set(t["r"]) == set(backtest.EXIT_PLANS)


def test_summary_and_report():
    df, start = _breakout_world()
    rows = backtest.simulate_ticker(("T", df, "Industrials", S, start, df.index[-1], {}, {}, 5, 20))
    tr = pd.DataFrame(rows)
    for plan in backtest.EXIT_PLANS:
        tr[f"r_{plan}"] = tr["r"].map(lambda x, p=plan: x[p])
        tr[f"days_{plan}"] = tr["days"].map(lambda x, p=plan: x[p])
    st = backtest.stats(tr[tr["strategy"] == "flag_wick"])
    assert st["trades"] >= 1 and 0 <= st["win_rate"] <= 100
    summ = backtest.summarize(tr)
    md = backtest.report_md(tr, summ, {"universe": "test"})
    assert "Bull flag" in md and "Win rate" in md
