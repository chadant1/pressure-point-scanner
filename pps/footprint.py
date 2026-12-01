"""Institutional footprint checks (free data sources).

* **Insider buying** - SEC EDGAR Form 4 filings, open-market purchases (code "P").
* **Unusual options activity** - Yahoo option chains: contracts trading at a
  multiple of open interest. This is an end-of-day proxy; true sweep/block
  detection needs a paid real-time feed (plug one in via ``OptionsFlowProvider``).
* **Off-exchange ("dark pool") activity** - FINRA Reg SHO daily files. A high
  off-exchange short-volume ratio (>= ~50%) is the same signal SqueezeMetrics'
  DIX is built on: market makers shorting to fill institutional buy orders.
"""
from __future__ import annotations

import io
import json
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import requests

from .config import CACHE_DIR, ScanSettings
from .identity import sec_user_agent


# ---------------------------------------------------------------------------
# SEC EDGAR - Form 4
# ---------------------------------------------------------------------------
class SecClient:
    def __init__(self, user_agent: str):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"})
        self._last = 0.0
        self._cik: dict[str, int] | None = None

    def _get(self, url: str) -> requests.Response:
        wait = 0.12 - (time.time() - self._last)  # SEC fair-access: <= 10 req/s
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()
        r = self.s.get(url, timeout=20)
        r.raise_for_status()
        return r

    def cik_map(self) -> dict[str, int]:
        if self._cik is None:
            f = CACHE_DIR / "sec_company_tickers.json"
            if f.exists() and time.time() - f.stat().st_mtime < 7 * 86400:
                raw = json.loads(f.read_text())
            else:
                raw = self._get("https://www.sec.gov/files/company_tickers.json").json()
                CACHE_DIR.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(raw))
            self._cik = {v["ticker"].upper().replace(".", "-"): int(v["cik_str"]) for v in raw.values()}
        return self._cik

    def insider_buys(self, ticker: str, lookback_days: int = 90, max_filings: int = 25) -> list[dict]:
        cik = self.cik_map().get(ticker.upper())
        if not cik:
            return []
        sub = self._get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json").json()
        rec = sub.get("filings", {}).get("recent", {})
        cutoff = date.today() - timedelta(days=lookback_days)
        buys: list[dict] = []
        seen = 0
        for form, fdate, acc, doc in zip(rec.get("form", []), rec.get("filingDate", []),
                                         rec.get("accessionNumber", []), rec.get("primaryDocument", [])):
            if form != "4":
                continue
            if datetime.strptime(fdate, "%Y-%m-%d").date() < cutoff:
                break  # filings are newest-first
            seen += 1
            if seen > max_filings:
                break
            xml_name = doc.split("/")[-1]  # strip the xslF345X0x/ rendering prefix
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{xml_name}"
            try:
                root = ET.fromstring(self._get(url).content)
            except Exception:
                continue
            owner = root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName", "") or ""
            title = root.findtext(".//reportingOwner/reportingOwnerRelationship/officerTitle", "") or ""
            if not title and root.findtext(".//reportingOwnerRelationship/isDirector", "") in ("1", "true"):
                title = "Director"
            for tx in root.iter("nonDerivativeTransaction"):
                if (tx.findtext("./transactionCoding/transactionCode") or "").strip() != "P":
                    continue
                try:
                    sh = float(tx.findtext("./transactionAmounts/transactionShares/value") or 0)
                    px = float(tx.findtext("./transactionAmounts/transactionPricePerShare/value") or 0)
                except ValueError:
                    continue
                buys.append({"date": tx.findtext("./transactionDate/value") or fdate, "owner": owner.title(),
                             "title": title, "shares": sh, "price": px, "value": sh * px})
        return buys


# ---------------------------------------------------------------------------
# Options activity
# ---------------------------------------------------------------------------
class OptionsFlowProvider:
    """Interface - subclass to plug in a paid flow feed (sweeps, blocks)."""

    def scan(self, ticker: str, s: ScanSettings) -> dict:
        raise NotImplementedError


class YahooOptionsProvider(OptionsFlowProvider):
    def scan(self, ticker: str, s: ScanSettings) -> dict:
        import yfinance as yf
        tk = yf.Ticker(ticker)
        exps = []
        for e in tk.options or []:
            dte = (datetime.strptime(e, "%Y-%m-%d").date() - date.today()).days
            if 0 <= dte <= s.options_max_dte:
                exps.append(e)
        call_v = put_v = 0.0
        unusual = []
        for e in exps[:6]:
            ch = tk.option_chain(e)
            for kind, df in (("C", ch.calls), ("P", ch.puts)):
                if df is None or df.empty:
                    continue
                v = df["volume"].fillna(0)
                oi = df["openInterest"].fillna(0)
                if kind == "C":
                    call_v += v.sum()
                else:
                    put_v += v.sum()
                m = (v >= s.options_min_volume) & (v >= s.options_vol_oi_ratio * oi.clip(lower=1))
                for _, r in df[m].iterrows():
                    unusual.append({"type": kind, "exp": e, "strike": float(r["strike"]),
                                    "volume": int(r["volume"]), "oi": int(r["openInterest"] or 0),
                                    "premium": float(r["volume"] * (r["lastPrice"] or 0) * 100)})
        unusual.sort(key=lambda x: -x["premium"])
        return {
            "call_volume": int(call_v), "put_volume": int(put_v),
            "call_put_ratio": float(call_v / put_v) if put_v else (float("inf") if call_v else 0.0),
            "unusual_calls": sum(1 for u in unusual if u["type"] == "C"),
            "unusual_puts": sum(1 for u in unusual if u["type"] == "P"),
            "unusual_call_premium": sum(u["premium"] for u in unusual if u["type"] == "C"),
            "unusual_top": unusual[:6],
        }


# ---------------------------------------------------------------------------
# FINRA off-exchange short volume
# ---------------------------------------------------------------------------
FINRA_URL = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol{d}.txt"


def _sym(s: str) -> str:
    return str(s).upper().replace(".", "").replace("-", "").replace(" ", "").replace("/", "")


def load_finra(days: int = 20, progress=None) -> pd.DataFrame:
    """Return long frame [date, sym, short, total] for the last ``days`` trading days."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    frames = []
    d = date.today()
    tries = 0
    while len(frames) < days and tries < days * 2 + 10:
        tries += 1
        if d.weekday() < 5:
            ds = d.strftime("%Y%m%d")
            f = CACHE_DIR / f"finra_{ds}.txt"
            text = None
            if f.exists() and d < date.today():
                text = f.read_text()
            else:
                try:
                    r = requests.get(FINRA_URL.format(d=ds), timeout=20)
                    if r.status_code == 200 and "|" in r.text[:200]:
                        text = r.text
                        if d < date.today():
                            f.write_text(text)
                except Exception:
                    text = None
            if text:
                df = pd.read_csv(io.StringIO(text), sep="|", dtype=str)
                df = df[pd.to_numeric(df["ShortVolume"], errors="coerce").notna()]
                frames.append(pd.DataFrame({
                    "date": pd.to_datetime(df["Date"], format="%Y%m%d"),
                    "sym": df["Symbol"].map(_sym),
                    "short": pd.to_numeric(df["ShortVolume"]),
                    "total": pd.to_numeric(df["TotalVolume"]),
                }))
                if progress:
                    progress(len(frames), days, f"FINRA off-exchange file {ds}")
        d -= timedelta(days=1)
    if not frames:
        return pd.DataFrame(columns=["date", "sym", "short", "total"])
    return pd.concat(frames, ignore_index=True)


def offexchange_metrics(finra: pd.DataFrame, ticker: str, prices: pd.DataFrame | None) -> dict:
    if finra is None or finra.empty:
        return {}
    g = finra[finra["sym"] == _sym(ticker)].sort_values("date")
    if g.empty:
        return {}
    last5 = g.tail(5)
    out = {
        "offex_short_ratio": float(last5["short"].sum() / max(last5["total"].sum(), 1)),
        "offex_short_ratio_20": float(g["short"].sum() / max(g["total"].sum(), 1)),
    }
    if prices is not None and not prices.empty:
        cons = prices["Volume"].reindex(last5["date"].values).sum()
        if cons and cons > 0:
            out["offex_share"] = float(last5["total"].sum() / cons)
    return out


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------
def deep_check(tickers: list[str], prices: dict[str, pd.DataFrame], s: ScanSettings,
               progress=None, cancelled=lambda: False,
               options_provider: OptionsFlowProvider | None = None) -> dict[str, dict]:
    results: dict[str, dict] = {t: {"checked": True, "errors": []} for t in tickers}
    total = len(tickers) * 2 + 1
    step = 0

    if progress:
        progress(step, total, "Loading FINRA off-exchange volume…")
    try:
        finra = load_finra(s.darkpool_days)
    except Exception as ex:
        finra = None
        for t in tickers:
            results[t]["errors"].append(f"FINRA: {ex}")
    step += 1
    ua = sec_user_agent()
    sec = SecClient(ua) if ua else None
    opt = options_provider or YahooOptionsProvider()

    for t in tickers:
        if cancelled():
            break
        fp = results[t]
        if progress:
            progress(step, total, f"{t}: SEC Form 4 insider filings…")
        try:
            if sec is None:
                raise RuntimeError("add your name and email (Settings → SEC identity) to check insider buying")
            buys = sec.insider_buys(t, s.insider_lookback_days)
            fp["insider_buys"] = len(buys)
            fp["insider_buy_value"] = float(sum(b["value"] for b in buys))
            fp["insider_detail"] = buys[:8]
        except Exception as ex:
            fp["errors"].append(f"SEC: {ex}")
        step += 1
        if progress:
            progress(step, total, f"{t}: options activity…")
        try:
            fp.update(opt.scan(t, s))
        except Exception as ex:
            fp["errors"].append(f"Options: {ex}")
        step += 1
        fp.update(offexchange_metrics(finra, t, prices.get(t)))
    return results
