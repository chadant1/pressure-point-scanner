"""Scan orchestration: relative-strength ranking, detection, scoring."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import ScanSettings
from .indicators import weighted_rs_return
from .pattern import Setup, detect
from .scoring import score


def rs_ratings(prices: dict[str, pd.DataFrame]) -> dict[str, float]:
    """1-99 percentile rank of weighted 12-month performance across the universe."""
    perf = {t: weighted_rs_return(df["Close"].to_numpy(float)) for t, df in prices.items() if len(df) > 0}
    s = pd.Series(perf).dropna()
    if s.empty:
        return {}
    r = s.rank(pct=True) * 98 + 1
    return r.round(0).to_dict()


def scan(prices: dict[str, pd.DataFrame], sectors: dict[str, str], s: ScanSettings,
         progress=None, cancelled=lambda: False) -> list[Setup]:
    rs = rs_ratings(prices)
    out: list[Setup] = []
    items = list(prices.items())
    for i, (t, df) in enumerate(items):
        if cancelled():
            break
        if progress and i % 25 == 0:
            progress(i, len(items), f"Analyzing {t}…")
        try:
            st, _ = detect(df, s, t)
        except Exception:
            st = None
        if st is None:
            continue
        st.sector = sectors.get(t, "")
        st.rs_rating = float(rs.get(t, 0))
        score(st, s)
        out.append(st)
    if progress:
        progress(len(items), len(items), f"Found {len(out)} pressure point(s) in {len(items)} symbols")
    order = {"Breakout": 0, "Coiled": 1, "Forming": 2, "Extended": 3, "Failed": 4}
    out.sort(key=lambda x: (-x.psi, order.get(x.stage, 9)))
    return out


def setups_to_frame(setups: list[Setup]) -> pd.DataFrame:
    rows = []
    for x in setups:
        fp = x.footprint or {}
        rows.append({
            "Ticker": x.ticker, "Sector": x.sector, "Stage": x.stage, "PSI": x.psi,
            "Price": round(x.price, 2), "Ceiling": round(x.ceiling, 2), "Buy Trigger": round(x.buy_trigger, 2),
            "Stop": round(x.stop, 2), "Risk %": round(x.risk_pct, 2), "To Trigger %": round(x.dist_to_trigger_pct, 2),
            "Pullbacks": x.depths_text, "Base Days": x.base_len, "Impulse %": round(x.impulse_pct, 1),
            "Vol Dry-up": round(x.dryup_ratio, 2), "RS": x.rs_rating,
            "Target 2R": round(x.targets[0], 2), "Target 3R": round(x.targets[1], 2), "Target 5R": round(x.targets[2], 2),
            "Shares": x.shares, "Insider Buys": fp.get("insider_buys", ""),
            "Unusual Calls": fp.get("unusual_calls", ""),
            "Off-Ex Short Ratio": round(fp["offex_short_ratio"], 3) if fp.get("offex_short_ratio") is not None else "",
            "Notes": "; ".join(x.notes),
        })
    return pd.DataFrame(rows)
