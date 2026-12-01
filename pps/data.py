"""Daily OHLCV download (Yahoo Finance via yfinance) with an on-disk cache."""
from __future__ import annotations

import hashlib
import pickle
import time
from datetime import date, timedelta
from typing import Callable

import pandas as pd

from .config import CACHE_DIR

FIELDS = ["Open", "High", "Low", "Close", "Volume"]
ProgressCB = Callable[[int, int, str], None]


def _split(raw: pd.DataFrame, tickers: list[str]) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    if raw is None or raw.empty:
        return out
    if isinstance(raw.columns, pd.MultiIndex):
        lvl = 0 if "Close" in raw.columns.get_level_values(0) else 1
        tick_lvl = 1 - lvl
        for t in raw.columns.get_level_values(tick_lvl).unique():
            try:
                df = raw.xs(t, axis=1, level=tick_lvl)
            except KeyError:
                continue
            df = df[[c for c in FIELDS if c in df.columns]].dropna(subset=["Close"])
            if len(df) > 0:
                out[str(t)] = df
    elif len(tickers) == 1:
        df = raw[[c for c in FIELDS if c in raw.columns]].dropna(subset=["Close"])
        out[tickers[0]] = df
    for t, df in out.items():
        df.index = pd.to_datetime(df.index).tz_localize(None)
        out[t] = df.astype(float)
    return out


def download(tickers: list[str], days: int = 400, progress: ProgressCB | None = None,
             cancelled: Callable[[], bool] = lambda: False, chunk: int = 80) -> dict[str, pd.DataFrame]:
    import yfinance as yf  # imported lazily so --demo works without network

    start = (date.today() - timedelta(days=days)).isoformat()
    result: dict[str, pd.DataFrame] = {}
    tickers = list(dict.fromkeys(tickers))
    for i in range(0, len(tickers), chunk):
        if cancelled():
            break
        part = tickers[i:i + chunk]
        if progress:
            progress(i, len(tickers), f"Downloading prices {i + 1}-{i + len(part)} of {len(tickers)}…")
        for attempt in range(3):
            try:
                raw = yf.download(part, start=start, auto_adjust=True, group_by="ticker",
                                  threads=True, progress=False)
                result.update(_split(raw, part))
                break
            except Exception:
                time.sleep(2 * (attempt + 1))
        time.sleep(0.3)
    if progress:
        progress(len(tickers), len(tickers), f"Downloaded {len(result)} of {len(tickers)} symbols")
    return result


def cached_download(tickers: list[str], days: int, max_age_min: float = 30,
                    force: bool = False, **kw) -> dict[str, pd.DataFrame]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = hashlib.md5((",".join(sorted(tickers)) + str(days)).encode()).hexdigest()[:12]
    f = CACHE_DIR / f"prices_{key}.pkl"
    if not force and f.exists() and (time.time() - f.stat().st_mtime) < max_age_min * 60:
        try:
            with open(f, "rb") as fh:
                return pickle.load(fh)
        except Exception:
            pass
    data = download(tickers, days, **kw)
    if data:
        with open(f, "wb") as fh:
            pickle.dump(data, fh)
    return data
