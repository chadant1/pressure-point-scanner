"""Ticker universes (index constituents from Wikipedia, cached weekly) + custom watchlist."""
from __future__ import annotations

import io
import json
import time

import pandas as pd
import requests

from .config import CACHE_DIR, WATCHLIST_FILE

UA = {"User-Agent": "Mozilla/5.0 (PressurePointScanner; desktop app)"}

SOURCES = {
    "S&P 500": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
    "S&P 400 MidCap": "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
    "S&P 600 SmallCap": "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies",
    "Nasdaq-100": "https://en.wikipedia.org/wiki/Nasdaq-100",
}
COMPOSITES = {
    "S&P 1500 (500+400+600)": ["S&P 500", "S&P 400 MidCap", "S&P 600 SmallCap"],
    "S&P 500 + Nasdaq-100": ["S&P 500", "Nasdaq-100"],
}
UNIVERSES = list(SOURCES) + list(COMPOSITES) + ["My Watchlist"]

# Used only if Wikipedia cannot be reached.
FALLBACK = {
    "Information Technology": "AAPL MSFT NVDA AVGO ORCL CRM AMD ADBE CSCO ACN NOW INTU IBM QCOM TXN AMAT MU LRCX KLAC ANET PANW CRWD SNPS CDNS PLTR APP DELL SMCI MRVL FTNT",
    "Communication Services": "GOOGL META NFLX TMUS DIS T VZ CMCSA SPOT TTWO EA RDDT",
    "Consumer Discretionary": "AMZN TSLA HD MCD BKNG LOW TJX SBUX NKE CMG ORLY ABNB DASH RCL DECK LULU",
    "Consumer Staples": "WMT COST PG KO PEP PM MDLZ CL MO KR",
    "Health Care": "LLY UNH JNJ ABBV MRK TMO ABT ISRG AMGN DHR VRTX BSX REGN GILD SYK HIMS",
    "Financials": "JPM V MA BAC WFC GS MS AXP BLK SCHW C SPGI KKR APO COIN HOOD IBKR",
    "Industrials": "GE CAT RTX UBER HON BA ETN DE UNP LMT PH GEV AXON VRT PWR TT",
    "Energy": "XOM CVX COP EOG SLB OXY MPC PSX VST CEG",
    "Materials": "LIN SHW FCX NEM APD ECL NUE",
    "Utilities": "NEE SO DUK AEP SRE",
    "Real Estate": "PLD AMT EQIX WELL SPG",
}


def _norm(sym: str) -> str:
    return str(sym).strip().upper().replace(".", "-")


def _fetch_index(name: str) -> dict[str, str]:
    html = requests.get(SOURCES[name], headers=UA, timeout=20).text
    for tbl in pd.read_html(io.StringIO(html)):
        cols = {str(c).lower(): c for c in tbl.columns}
        sym = next((cols[c] for c in cols if c in ("symbol", "ticker", "ticker symbol")), None)
        sec = next((cols[c] for c in cols if "sector" in c), None)
        if sym is not None and sec is not None and len(tbl) > 50:
            return {_norm(r[sym]): str(r[sec]) for _, r in tbl.iterrows() if isinstance(r[sym], str)}
    raise RuntimeError(f"No constituents table found for {name}")


def load_index(name: str, max_age_days: float = 7) -> dict[str, str]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / f"universe_{name.replace(' ', '_').replace('&', 'and')}.json"
    if f.exists() and time.time() - f.stat().st_mtime < max_age_days * 86400:
        return json.loads(f.read_text())
    try:
        data = _fetch_index(name)
        f.write_text(json.dumps(data))
        return data
    except Exception:
        if f.exists():
            return json.loads(f.read_text())
        return {t: sec for sec, ts in FALLBACK.items() for t in ts.split()}


def load_watchlist() -> dict[str, str]:
    out: dict[str, str] = {}
    if WATCHLIST_FILE.exists():
        for line in WATCHLIST_FILE.read_text().splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            parts = [p.strip() for p in line.replace("\t", ",").split(",")]
            for tok in parts[0].split():
                out[_norm(tok)] = parts[1] if len(parts) > 1 else ""
    return out


def load_universe(name: str) -> dict[str, str]:
    """Return {ticker: GICS sector}."""
    if name == "My Watchlist":
        wl = load_watchlist()
        # borrow sector names from the S&P lists when the user did not supply one
        if any(not v for v in wl.values()):
            known = {}
            for idx in ("S&P 500", "S&P 400 MidCap", "S&P 600 SmallCap"):
                f = CACHE_DIR / f"universe_{idx.replace(' ', '_').replace('&', 'and')}.json"
                if f.exists():
                    known.update(json.loads(f.read_text()))
            wl = {t: (s or known.get(t, "")) for t, s in wl.items()}
        return wl
    if name in COMPOSITES:
        out: dict[str, str] = {}
        for part in COMPOSITES[name]:
            for t, s in load_index(part).items():
                out.setdefault(t, s)
        return out
    return load_index(name)
