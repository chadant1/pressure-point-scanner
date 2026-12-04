"""Scan orchestration: relative-strength ranking, detection, scoring."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import ScanSettings
from .flag import Flag, detect_flag
from .indicators import adr_pct, weighted_rs_return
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


def scan_patterns(prices: dict[str, pd.DataFrame], sectors: dict[str, str], s: ScanSettings,
                  progress=None, cancelled=lambda: False, rs: dict[str, float] | None = None) -> dict:
    """{kind: [Pattern]} for the other bullish patterns (pennant, wedge, triangle, cup, inverse H&S, double bottom)."""
    from .patterns import KINDS, detect_all
    rs = rs if rs is not None else rs_ratings(prices)
    out: dict = {k: [] for k in KINDS}
    items = list(prices.items())
    for i, (t, df) in enumerate(items):
        if cancelled():
            break
        if progress and i % 25 == 0:
            progress(i, len(items), f"Other bullish patterns: {t}…")
        try:
            found = detect_all(df, s, t)
        except Exception:
            continue
        if not found:
            continue
        adr = adr_of(df, s.adr_period)
        for kind, p in found.items():
            p.sector, p.rs_rating, p.adr_pct = sectors.get(t, ""), float(rs.get(t, 0)), adr
            out[kind].append(p)
    for lst in out.values():
        lst.sort(key=lambda p: (p.stage != "Breakout", -p.score))
    return out


def scan_bodies(prices: dict[str, pd.DataFrame], sectors: dict[str, str], s: ScanSettings,
                progress=None, cancelled=lambda: False,
                rs: dict[str, float] | None = None) -> tuple[list[Setup], list[Flag]]:
    """Pressure points and bull flags found on candle bodies (High/Low = top/bottom of the body)."""
    from .bodies import to_bodies
    rs = rs if rs is not None else rs_ratings(prices)
    bp = {t: to_bodies(df) for t, df in prices.items()}
    wrap = (lambda i, n, m: progress(i, n, "Candle bodies: " + m)) if progress else None
    setups = scan(bp, sectors, s, progress=wrap, cancelled=cancelled, rs=rs)
    flags = scan_flags(bp, sectors, s, progress=wrap, cancelled=cancelled, rs=rs)
    # ADR% describes the real candles, wicks included
    for x in [*setups, *flags]:
        x.adr_pct = adr_of(prices[x.ticker], s.adr_period)
    return setups, flags


def adr_of(df: pd.DataFrame, period: int = 20) -> float:
    return adr_pct(df["High"].to_numpy(float), df["Low"].to_numpy(float), period)


def scan(prices: dict[str, pd.DataFrame], sectors: dict[str, str], s: ScanSettings,
         progress=None, cancelled=lambda: False, rs: dict[str, float] | None = None) -> list[Setup]:
    rs = rs if rs is not None else rs_ratings(prices)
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
        st.adr_pct = adr_of(df, s.adr_period)
        score(st, s)
        out.append(st)
    if progress:
        progress(len(items), len(items), f"Found {len(out)} pressure point(s) in {len(items)} symbols")
    order = {"Breakout": 0, "Coiled": 1, "Forming": 2, "Extended": 3, "Failed": 4}
    out.sort(key=lambda x: (-x.psi, order.get(x.stage, 9)))
    return out


def scan_flags(prices: dict[str, pd.DataFrame], sectors: dict[str, str], s: ScanSettings,
               progress=None, cancelled=lambda: False, rs: dict[str, float] | None = None) -> list[Flag]:
    rs = rs if rs is not None else rs_ratings(prices)
    out: list[Flag] = []
    items = list(prices.items())
    for i, (t, df) in enumerate(items):
        if cancelled():
            break
        if progress and i % 25 == 0:
            progress(i, len(items), f"Looking for bull flags: {t}…")
        try:
            f = detect_flag(df, s, t)
        except Exception:
            f = None
        if f is None:
            continue
        f.sector = sectors.get(t, "")
        f.rs_rating = float(rs.get(t, 0))
        f.adr_pct = adr_of(df, s.adr_period)
        out.append(f)
    order = {"Breakout": 0, "Flagging": 1, "Failed": 2}
    out.sort(key=lambda x: (order.get(x.stage, 9), -x.score))
    return out


def flags_to_frame(flags: list[Flag], setups: list[Setup] | None = None) -> pd.DataFrame:
    pp = {x.ticker: x for x in (setups or [])}
    rows = []
    for f in flags:
        p = pp.get(f.ticker)
        rows.append({
            "Ticker": f.ticker, "Sector": f.sector, "Stage": f.stage, "Flag Score": f.score,
            "Price": round(f.price, 2), "Buy Trigger": round(f.buy_trigger, 2), "Stop": round(f.stop, 2),
            "Risk %": round(f.risk_pct, 2), "To Trigger %": round(f.dist_to_trigger_pct, 2),
            "Target": round(f.target, 2), "Pole %": round(f.pole_pct, 1), "Pole Bars": f.pole_bars,
            "Flag Bars": f.flag_bars, "Retrace %": round(f.retrace_pct, 1),
            "Flag Vol / Pole Vol": round(f.flag_vol_ratio, 2), "ADR %": round(f.adr_pct, 2),
            "RS": f.rs_rating, "Pressure Point": f"{p.stage} (PSI {p.psi:.0f})" if p else "",
            "Notes": "; ".join(f.notes),
        })
    return pd.DataFrame(rows)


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
            "ADR %": round(x.adr_pct, 2) if x.adr_pct == x.adr_pct else "",
            "Target 2R": round(x.targets[0], 2), "Target 3R": round(x.targets[1], 2), "Target 5R": round(x.targets[2], 2),
            "Shares": x.shares, "Insider Buys": fp.get("insider_buys", ""),
            "Unusual Calls": fp.get("unusual_calls", ""),
            "Off-Ex Short Ratio": round(fp["offex_short_ratio"], 3) if fp.get("offex_short_ratio") is not None else "",
            "Notes": "; ".join(x.notes),
        })
    return pd.DataFrame(rows)
