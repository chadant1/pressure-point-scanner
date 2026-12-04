"""Small, dependency-free technical helpers (numpy / pandas)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(values: np.ndarray, period: int) -> np.ndarray:
    return pd.Series(values).ewm(span=period, adjust=False).mean().to_numpy()


def sma(values: np.ndarray, period: int) -> np.ndarray:
    return pd.Series(values).rolling(period, min_periods=1).mean().to_numpy()


def wma(values: np.ndarray, period: int) -> np.ndarray:
    """Linearly weighted moving average (newest bar weighted most); NaN until ``period`` bars exist."""
    v = np.asarray(values, float)
    out = np.full(len(v), np.nan)
    if period < 1 or len(v) < period:
        return out
    w = np.arange(1, period + 1, dtype=float)
    out[period - 1:] = np.convolve(v, w[::-1], mode="valid") / w.sum()
    return out


def hma(values: np.ndarray, period: int) -> np.ndarray:
    """Hull moving average: WMA(2*WMA(n/2) - WMA(n), sqrt(n)); smooth but quick to turn."""
    half, root = max(1, period // 2), max(1, int(round(np.sqrt(period))))
    raw = 2 * wma(values, half) - wma(values, period)
    out = np.full(len(raw), np.nan)
    ok = np.flatnonzero(~np.isnan(raw))
    if len(ok):
        out[ok[0]:] = wma(raw[ok[0]:], root)
    return out


MA_TYPES = ("SMA", "EMA", "WMA", "HMA")
MA_NAMES = {"SMA": "Simple", "EMA": "Exponential", "WMA": "Weighted", "HMA": "Hull"}


def moving_average(values: np.ndarray, kind: str, period: int) -> np.ndarray:
    """SMA / EMA / WMA / HMA, NaN until there are ``period`` bars (so a 200-day line isn't drawn from day 1)."""
    v = np.asarray(values, float)
    period = max(1, int(period))
    kind = (kind or "SMA").upper()
    if kind == "EMA":
        out = pd.Series(v).ewm(span=period, adjust=False).mean().to_numpy().copy()
        out[: period - 1] = np.nan
        return out
    if kind == "WMA":
        return wma(v, period)
    if kind == "HMA":
        return hma(v, period)
    return pd.Series(v).rolling(period, min_periods=period).mean().to_numpy()


def zigzag(high: np.ndarray, low: np.ndarray, pct: float) -> list[tuple[int, float, str]]:
    """Percent-reversal zig-zag on highs/lows.

    Returns alternating pivots ``(index, price, 'H'|'L')``. The final pivot is
    the still-forming extreme (not yet confirmed by a reversal).
    """
    n = len(high)
    if n == 0:
        return []
    th = pct / 100.0
    pivots: list[tuple[int, float, str]] = []
    trend = 0
    hi, hi_i, lo, lo_i = high[0], 0, low[0], 0
    for i in range(1, n):
        if trend == 0:
            if high[i] > hi:
                hi, hi_i = high[i], i
            if low[i] < lo:
                lo, lo_i = low[i], i
            if hi >= lo * (1 + th):
                if lo_i < hi_i:
                    pivots.append((lo_i, lo, "L"))
                    trend = 1
                else:
                    pivots.append((hi_i, hi, "H"))
                    trend = -1
                    lo, lo_i = low[i], i
        elif trend == 1:  # tracking a rising leg -> looking for the high
            if high[i] >= hi:
                hi, hi_i = high[i], i
            elif low[i] <= hi * (1 - th):
                pivots.append((hi_i, hi, "H"))
                trend = -1
                lo, lo_i = low[i], i
        else:  # tracking a falling leg -> looking for the low
            if low[i] <= lo:
                lo, lo_i = low[i], i
            elif high[i] >= lo * (1 + th):
                pivots.append((lo_i, lo, "L"))
                trend = 1
                hi, hi_i = high[i], i
    if trend == 1:
        pivots.append((hi_i, hi, "H"))
    elif trend == -1:
        pivots.append((lo_i, lo, "L"))
    return pivots


def adr_pct(high: np.ndarray, low: np.ndarray, period: int = 20) -> float:
    """Average Daily Range %: mean of (High / Low) over the last ``period`` bars, minus 1, in percent.

    A stock with ADR% 5 typically moves about 5% from low to high in a day.
    """
    h = np.asarray(high, float)[-period:]
    lo = np.asarray(low, float)[-period:]
    ok = (lo > 0) & np.isfinite(h) & np.isfinite(lo)
    if ok.sum() == 0:
        return float("nan")
    return float((np.mean(h[ok] / lo[ok]) - 1) * 100)


def weighted_rs_return(close: np.ndarray) -> float:
    """IBD-style weighted 12-month performance (40% last quarter)."""
    n = len(close)
    if n < 64:
        return float("nan")

    def ret(k):
        k = min(k, n - 1)
        return close[-1] / close[-1 - k] - 1

    return 0.4 * ret(63) + 0.2 * ret(126) + 0.2 * ret(189) + 0.2 * ret(252)
