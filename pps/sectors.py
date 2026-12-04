"""Sector & industry-group leadership across 1D / 1W / 2W / 3W / 1M / 2M."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .indicators import ema

TIMEFRAMES: dict[str, int] = {"1D": 1, "1W": 5, "2W": 10, "3W": 15, "1M": 21, "2M": 42}

SECTOR_ETFS = {
    "XLK": "Technology", "XLC": "Communication Services", "XLY": "Consumer Discretionary",
    "XLP": "Consumer Staples", "XLE": "Energy", "XLF": "Financials", "XLV": "Health Care",
    "XLI": "Industrials", "XLB": "Materials", "XLRE": "Real Estate", "XLU": "Utilities",
}
INDUSTRY_ETFS = {
    "SMH": "Semiconductors", "IGV": "Software", "CIBR": "Cybersecurity", "SKYY": "Cloud Computing",
    "BOTZ": "Robotics & AI", "XBI": "Biotech", "IHI": "Medical Devices", "KRE": "Regional Banks",
    "IAI": "Broker-Dealers", "KIE": "Insurance", "ITA": "Aerospace & Defense", "XHB": "Homebuilders",
    "XRT": "Retail", "JETS": "Airlines", "IYT": "Transportation", "PAVE": "Infrastructure",
    "XOP": "Oil & Gas E&P", "OIH": "Oil Services", "TAN": "Solar", "URA": "Uranium & Nuclear",
    "XME": "Metals & Mining", "GDX": "Gold Miners", "COPX": "Copper Miners", "LIT": "Lithium & Battery",
}
# GICS sector (from the index lists) -> SPDR ETF, so scan results can be grouped
GICS_TO_ETF = {
    "Information Technology": "XLK", "Communication Services": "XLC", "Consumer Discretionary": "XLY",
    "Consumer Staples": "XLP", "Energy": "XLE", "Financials": "XLF", "Health Care": "XLV",
    "Industrials": "XLI", "Materials": "XLB", "Real Estate": "XLRE", "Utilities": "XLU",
}


_SECTOR_ALIASES = {k.lower(): v for k, v in GICS_TO_ETF.items()}
_SECTOR_ALIASES.update({v.lower(): k for k, v in SECTOR_ETFS.items()})
_SECTOR_ALIASES.update({k.lower(): k for k in SECTOR_ETFS})
_SECTOR_ALIASES.update({"tech": "XLK", "information technology": "XLK", "healthcare": "XLV",
                        "communications": "XLC", "communication": "XLC", "telecommunication services": "XLC",
                        "consumer cyclical": "XLY", "consumer defensive": "XLP", "basic materials": "XLB",
                        "financial services": "XLF", "financial": "XLF", "realestate": "XLRE"})


def sector_etf(sector: str) -> str | None:
    """SPDR sector ETF for a stock's sector name (GICS, Yahoo-style or the ETF symbol); None if unknown."""
    return _SECTOR_ALIASES.get((sector or "").strip().lower())


def sector_ranking(tab: pd.DataFrame | None, by: str = "Score") -> pd.DataFrame:
    """The 11 SPDR sectors only, best first, with a 1-based ``SectorRank``.

    ``by`` is "Score" (composite) or a timeframe label such as "1M"."""
    if tab is None or tab.empty:
        return pd.DataFrame()
    sec = tab[tab["Group"] == "Sector"].copy()
    if by not in sec.columns:
        by = "Score"
    sec = sec.sort_values(by, ascending=False).reset_index(drop=True)
    sec["SectorRank"] = np.arange(1, len(sec) + 1)
    return sec


def etf_universe(include_industries: bool) -> dict[str, tuple[str, str]]:
    """{etf: (name, group)}"""
    out = {k: (v, "Sector") for k, v in SECTOR_ETFS.items()}
    if include_industries:
        out.update({k: (v, "Industry") for k, v in INDUSTRY_ETFS.items()})
    return out


def leadership_table(prices: dict[str, pd.DataFrame], etfs: dict[str, tuple[str, str]],
                     benchmark: str = "SPY") -> pd.DataFrame:
    """One row per ETF: absolute return per timeframe, return relative to the
    benchmark, rank per timeframe, a composite leadership score and rotation."""
    bench = prices.get(benchmark)
    rows = []
    for t, (name, group) in etfs.items():
        df = prices.get(t)
        if df is None or len(df) < max(TIMEFRAMES.values()) + 2:
            continue
        c = df["Close"].to_numpy(float)
        row = {"ETF": t, "Name": name, "Group": group, "Price": c[-1]}
        for lab, k in TIMEFRAMES.items():
            r = (c[-1] / c[-1 - k] - 1) * 100
            row[lab] = r
            if bench is not None and len(bench) > k + 1:
                b = bench["Close"].to_numpy(float)
                row[f"rel_{lab}"] = r - (b[-1] / b[-1 - k] - 1) * 100
            else:
                row[f"rel_{lab}"] = np.nan
        e21 = ema(c, 21)
        row["Above21EMA"] = bool(c[-1] > e21[-1])
        rows.append(row)
    tab = pd.DataFrame(rows)
    if tab.empty:
        return tab
    n = len(tab)
    for lab in TIMEFRAMES:
        tab[f"rank_{lab}"] = tab[lab].rank(ascending=False, method="min").astype(int)
    # composite: average percentile across all timeframes (shorter frames weigh slightly more)
    w = {"1D": 0.10, "1W": 0.20, "2W": 0.20, "3W": 0.15, "1M": 0.20, "2M": 0.15}
    pct = sum(w[l] * (1 - (tab[f"rank_{l}"] - 1) / max(n - 1, 1)) for l in TIMEFRAMES)
    tab["Score"] = (pct * 100).round(0)
    # rotation: is leadership improving (short-term rank better than 2M rank)?
    short = (tab["rank_1W"] + tab["rank_2W"]) / 2
    tab["Rotation"] = (tab["rank_2M"] - short).round(1)
    return tab.sort_values("Score", ascending=False).reset_index(drop=True)


def relative_strength_lines(prices: dict[str, pd.DataFrame], tickers: list[str],
                            benchmark: str = "SPY", bars: int = 42) -> dict[str, pd.Series]:
    """Ratio of each ETF to the benchmark, rebased to 100 ``bars`` sessions ago."""
    bench = prices.get(benchmark)
    out = {}
    if bench is None:
        return out
    for t in tickers:
        df = prices.get(t)
        if df is None:
            continue
        j = pd.concat([df["Close"], bench["Close"]], axis=1, keys=["a", "b"]).dropna().tail(bars + 1)
        if len(j) < 2:
            continue
        ratio = j["a"] / j["b"]
        out[t] = ratio / ratio.iloc[0] * 100
    return out
