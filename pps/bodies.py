"""Candle-body analysis: run the same pattern rules on the open-close body of each candle, ignoring wicks.

Many traders draw levels from candle bodies because wicks are intraday noise: a spike that
didn't hold into the close. Here every candle's High becomes max(Open, Close) and its Low
becomes min(Open, Close); Close and Volume are unchanged. So on bodies:

* a ceiling, flag high or trigger is where *bodies* stalled, not where a wick reached;
* a breakout needs a body (a close, or a gap open) above the trigger, not just a wick;
* a stop sits under the lowest *body*. That is often tighter, though bodies also smooth away small dips, so a
  tiny final pullback that only shows in the wicks can leave the wick stop closer.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .flag import Flag
from .pattern import Setup


def to_bodies(df: pd.DataFrame) -> pd.DataFrame:
    """Same frame with High/Low replaced by the top/bottom of each candle's body."""
    out = df.copy()
    o, c = df["Open"].to_numpy(float), df["Close"].to_numpy(float)
    out["High"] = np.fmax(o, c)
    out["Low"] = np.fmin(o, c)
    return out


def body_stats(df: pd.DataFrame, period: int = 20) -> tuple[float, float]:
    """(average body as % of price, average body as % of the full high-low range) over ``period`` bars."""
    d = df.dropna(subset=["Open", "High", "Low", "Close"]).iloc[-period:]
    o, h, lo, c = (d[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    if not len(c):
        return float("nan"), float("nan")
    body = np.abs(c - o)
    rng = h - lo
    pct = float(np.mean(body / np.where(o > 0, o, np.nan)) * 100)
    share = float(np.nanmean(np.where(rng > 0, body / np.where(rng > 0, rng, 1), np.nan)) * 100)
    return pct, share


@dataclass
class Compare:
    ticker: str
    kind: str  # "Pressure point" | "Bull flag"
    body: Setup | Flag | None
    wick: Setup | Flag | None

    @property
    def agreement(self) -> str:
        if self.body and self.wick:
            return "Both"
        return "Bodies only" if self.body else "Wicks only"

    @staticmethod
    def stage_score(x) -> tuple[str, float]:
        if x is None:
            return "", float("nan")
        return x.stage, float(x.psi if isinstance(x, Setup) else x.score)

    @property
    def main(self):
        return self.body or self.wick


def compare(wick_setups: list[Setup], body_setups: list[Setup],
            wick_flags: list[Flag], body_flags: list[Flag]) -> list[Compare]:
    rows: list[Compare] = []
    for kind, w, b in (("Pressure point", wick_setups, body_setups), ("Bull flag", wick_flags, body_flags)):
        wm, bm = {x.ticker: x for x in w}, {x.ticker: x for x in b}
        for t in dict.fromkeys([*bm, *wm]):
            rows.append(Compare(t, kind, bm.get(t), wm.get(t)))
    order = {"Both": 0, "Bodies only": 1, "Wicks only": 2}
    rows.sort(key=lambda r: (order[r.agreement], -(Compare.stage_score(r.main)[1] or 0)))
    return rows


def summary(rows: list[Compare], kind: str) -> dict[str, int]:
    r = [x for x in rows if x.kind == kind]
    return {"wick": sum(x.wick is not None for x in r), "body": sum(x.body is not None for x in r),
            "both": sum(x.agreement == "Both" for x in r), "body_only": sum(x.agreement == "Bodies only" for x in r),
            "wick_only": sum(x.agreement == "Wicks only" for x in r)}


def to_frame(rows: list[Compare]) -> pd.DataFrame:
    out = []
    for r in rows:
        bs, bsc = Compare.stage_score(r.body)
        ws, wsc = Compare.stage_score(r.wick)
        out.append({
            "Ticker": r.ticker, "Pattern": r.kind, "Found On": r.agreement,
            "Body Stage": bs, "Body Score": round(bsc, 1) if bsc == bsc else "",
            "Wick Stage": ws, "Wick Score": round(wsc, 1) if wsc == wsc else "",
            "Body Trigger": round(r.body.buy_trigger, 2) if r.body else "",
            "Wick Trigger": round(r.wick.buy_trigger, 2) if r.wick else "",
            "Body Stop": round(r.body.stop, 2) if r.body else "",
            "Wick Stop": round(r.wick.stop, 2) if r.wick else "",
            "Body Risk %": round(r.body.risk_pct, 2) if r.body else "",
            "Wick Risk %": round(r.wick.risk_pct, 2) if r.wick else "",
            "Sector": r.main.sector, "RS": r.main.rs_rating,
        })
    return pd.DataFrame(out)
