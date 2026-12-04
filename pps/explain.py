"""Explain a ticker: which universes hold it and which scan rules it passes or fails."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import confluence
from .config import ScanSettings
from .flag import Flag, detect_flag
from .bodies import to_bodies
from .indicators import adr_pct, weighted_rs_return
from .pattern import Setup, detect
from .scoring import score
from .sectors import SECTOR_ETFS, sector_etf, sector_ranking

Step = tuple  # (passed: bool | None, rule: str, detail: str); None = information only


@dataclass
class Section:
    title: str
    verdict: str
    good: bool | None  # True = green, False = red, None = neutral
    steps: list[Step] = field(default_factory=list)


@dataclass
class Report:
    ticker: str
    sections: list[Section] = field(default_factory=list)
    setup: Setup | None = None
    flag: Flag | None = None
    patterns: dict = field(default_factory=dict)
    df: pd.DataFrame | None = None


def _rs(df: pd.DataFrame, universe: dict[str, pd.DataFrame], ticker: str) -> float | None:
    """1-99 RS of ``df`` against the scanned universe (None without a universe to compare to)."""
    perf = {t: weighted_rs_return(d["Close"].to_numpy(float)) for t, d in universe.items() if t != ticker and len(d)}
    s = pd.Series(perf).dropna()
    mine = weighted_rs_return(df["Close"].to_numpy(float))
    if len(s) < 20 or mine != mine:
        return None
    return float(round((s < mine).mean() * 98 + 1))


def explain(ticker: str, df: pd.DataFrame | None, s: ScanSettings, *,
            memberships: dict[str, bool] | None = None, watchlist: bool | None = None,
            sector: str = "", last_universe: str = "", in_last_scan: bool | None = None,
            universe_prices: dict[str, pd.DataFrame] | None = None,
            sector_table: pd.DataFrame | None = None, top_n: int = 3) -> Report:
    t = ticker.upper().strip()
    rep = Report(t, df=df)

    # ---- universes -----------------------------------------------------------
    uni = Section("Scan universes", "", None)
    if memberships is not None:
        for name, inside in memberships.items():
            uni.steps.append((inside, name, "in the list" if inside else "not in the list"))
    if watchlist is not None:
        uni.steps.append((watchlist, "My Watchlist", "on your watchlist" if watchlist else "not on your watchlist"))
    if last_universe and in_last_scan is not None:
        uni.steps.append((in_last_scan, f"Last scan ({last_universe})",
                          "included" if in_last_scan else "not included: the scan never looked at it"))
    held = [n for n, v in (memberships or {}).items() if v] + (["My Watchlist"] if watchlist else [])
    uni.verdict = ("Scanned in: " + ", ".join(held)) if held else (
        "Not in any scan universe: add it to My Watchlist" if memberships is not None else "")
    uni.good = bool(held) if memberships is not None else None
    rep.sections.append(uni)

    if df is None or len(df) == 0:
        rep.sections.append(Section("Price data", "No price data for this symbol", False))
        return rep
    df = df.dropna(subset=["Open", "High", "Low", "Close"])

    # ---- the stock -------------------------------------------------------------
    c, v = df["Close"].to_numpy(float), df["Volume"].to_numpy(float)
    adr = adr_pct(df["High"].to_numpy(float), df["Low"].to_numpy(float), s.adr_period)
    rs = _rs(df, universe_prices or {}, t)
    etf = sector_etf(sector)
    st = Section("Stock", f"{c[-1]:.2f} on {df.index[-1]:%b %d}", None)
    st.steps.append((None, "ADR%", f"{adr:.1f}% (average daily range, {s.adr_period} bars)"))
    st.steps.append((None, "Dollar volume", f"${np.mean(c[-50:] * v[-50:]) / 1e6:.0f}M a day (50-day average)"))
    st.steps.append((None, "Relative strength", f"RS {rs:.0f} vs the last scanned universe" if rs is not None
                     else "run a scan first to rate it against a universe"))
    st.steps.append((None, "Sector", f"{sector} ({etf})" if etf else (sector or "unknown")))
    rep.sections.append(st)

    # ---- pressure point --------------------------------------------------------
    tr: list = []
    setup, why = detect(df, s, t, tr)
    if setup:
        setup.sector, setup.rs_rating, setup.adr_pct = sector, rs or 0.0, adr
        score(setup, s)
        sec = Section("Pressure point", f"Yes: {setup.stage}, PSI {setup.psi:.0f}", True, tr)
    else:
        sec = Section("Pressure point", f"No: {why}", False, tr)
    rep.setup = setup
    rep.sections.append(sec)

    # ---- bull flag -------------------------------------------------------------
    tr = []
    flag = detect_flag(df, s, t, tr)
    if flag:
        flag.sector, flag.rs_rating, flag.adr_pct = sector, rs or 0.0, adr
        fsec = Section("Bull flag", f"Yes: {flag.stage}, score {flag.score:.0f}", flag.stage != "Failed", tr)
    else:
        last = next((x for x in reversed(tr) if x[0] is False), None)
        fsec = Section("Bull flag", f"No: {last[1].lower()} rule" if last else "No", False, tr)
    rep.flag = flag
    rep.sections.append(fsec)

    # ---- other bullish patterns ------------------------------------------------
    from .patterns import KINDS, detect_all
    reasons: dict = {}
    others = detect_all(df, s, t, reasons)
    osec = Section("Other bullish patterns", "", None)
    for kind, name in KINDS.items():
        p = others.get(kind)
        if p:
            osec.steps.append((True, name, f"{p.stage}, score {p.score:.0f} · buy {p.buy_trigger:.2f} · "
                                            f"stop {p.stop:.2f} (−{p.risk_pct:.1f}%) · target {p.target:.2f}"))
        else:
            osec.steps.append((False, name, reasons.get(kind, "not found")))
    osec.verdict = ("Found: " + ", ".join(KINDS[k] for k in others)) if others else "None found"
    osec.good = bool(others)
    rep.patterns = others
    rep.sections.append(osec)

    # ---- the same rules on candle bodies --------------------------------------
    bd = to_bodies(df)
    bsec = Section("Candle bodies (no wicks)", "", None)
    found = []
    tr = []
    bset, bwhy = detect(bd, s, t, tr)
    if bset:
        score(bset, s)
        found.append("pressure point")
        bsec.steps.append((True, "Pressure point", f"{bset.stage}, PSI {bset.psi:.0f} · buy {bset.buy_trigger:.2f} · "
                                                   f"stop {bset.stop:.2f} (−{bset.risk_pct:.1f}%)"))
    else:
        last = next((x for x in reversed(tr) if x[0] is False), None)
        bsec.steps.append((False, "Pressure point", f"{last[1]}: {last[2]}" if last else bwhy))
    tr = []
    bfl = detect_flag(bd, s, t, tr)
    if bfl:
        found.append("bull flag")
        bsec.steps.append((bfl.stage != "Failed", "Bull flag", f"{bfl.stage}, score {bfl.score:.0f} · buy "
                                                               f"{bfl.buy_trigger:.2f} · stop {bfl.stop:.2f} "
                                                               f"(−{bfl.risk_pct:.1f}%)"))
    else:
        last = next((x for x in reversed(tr) if x[0] is False), None)
        bsec.steps.append((False, "Bull flag", f"{last[1]}: {last[2]}" if last else "not found"))
    bsec.verdict = ("Found on bodies: " + " and ".join(found)) if found else "No pattern on bodies"
    bsec.good = bool(found)
    rep.sections.append(bsec)

    # ---- sector & confluence ---------------------------------------------------
    ranking = sector_ranking(sector_table)
    cs = Section("Sector & confluence", "", None)
    if ranking.empty:
        cs.verdict = "Load Sector Leaders (or Find Confluence) to rank its sector"
    elif not etf:
        cs.verdict = "Sector unknown, so it can't be matched to a sector ETF"
        cs.good = False
    else:
        row = ranking[ranking["ETF"] == etf].iloc[0]
        rank = int(row["SectorRank"])
        lead = bool(rank <= top_n)
        cs.steps.append((lead, "Leading sector", f"{etf} ({SECTOR_ETFS.get(etf, '')}) ranks #{rank} of {len(ranking)} "
                                                 f"(score {row['Score']:.0f}); Confluence uses the top {top_n}"))
        cs.steps.append((bool(row["Rotation"] > 0), "Sector rotating up", f"{row['Rotation']:+.1f}"))
        cs.steps.append((bool(row["Above21EMA"]), "Sector ETF above its 21 EMA", "yes" if row["Above21EMA"] else "no"))
        has = bool(setup or flag)
        cs.steps.append((has, "Has a pattern", "pressure point / bull flag found" if has else "no pattern found"))
        if lead and has:
            cands, _, _ = confluence.build([setup] if setup else [], [flag] if flag else [], sector_table, top_n)
            cand = cands[0] if cands else None
            cs.verdict = f"On the Confluence tab: score {cand.score:.0f}" if cand else "On the Confluence tab"
            if cand and not cand.actionable:
                cs.verdict += " (not actionable, so hidden by “Actionable only”)"
            cs.good = True
        else:
            cs.verdict = "Not on the Confluence tab: " + ("sector is outside the top "
                                                          f"{top_n}" if not lead else "no pattern")
            cs.good = False
    rep.sections.append(cs)
    return rep
