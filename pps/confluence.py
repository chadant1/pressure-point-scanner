"""Confluence: pressure points and bull flags inside the leading sectors.

Each candidate is a stock from the last scan that is a pressure point, a bull
flag or both, and whose GICS sector's SPDR ETF ranks among the top N sectors
on the Sector Leaders ranking. It gets a 0-100 confluence score:

    Pattern ............. 40   best of PSI / flag score (30) + 10 if it is both
    Sector strength ..... 30   the sector's leadership score
    Relative strength ... 15   the stock's RS rating
    Sector momentum ..... 15   sector rotating up (7.5) + sector ETF above its 21 EMA (7.5)
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .flag import Flag
from .pattern import Setup
from .sectors import sector_etf, sector_ranking

MAX_POINTS = {"Pattern": 40, "Sector strength": 30, "Rel. strength": 15, "Sector momentum": 15}
ACTIONABLE_PP = ("Coiled", "Breakout")
ACTIONABLE_FLAG = ("Flagging", "Breakout")


@dataclass
class Candidate:
    ticker: str
    sector: str
    etf: str
    sector_name: str
    sector_rank: int
    sector_score: float
    rotation: float
    sector_above_ema: bool
    setup: Setup | None = None
    flag: Flag | None = None
    rs_rating: float = 0.0
    adr_pct: float = float("nan")
    components: dict = field(default_factory=dict)
    score: float = 0.0

    @property
    def both(self) -> bool:
        return self.setup is not None and self.flag is not None

    @property
    def patterns(self) -> str:
        return "PP + Flag" if self.both else ("Pressure Pt" if self.setup else "Bull Flag")

    @property
    def actionable(self) -> bool:
        return bool((self.setup and self.setup.stage in ACTIONABLE_PP)
                    or (self.flag and self.flag.stage in ACTIONABLE_FLAG))

    @property
    def primary(self):
        """The pattern whose trade levels to show: an actionable pressure point, else an actionable flag."""
        if self.setup and (self.setup.stage in ACTIONABLE_PP or not self.flag):
            return self.setup
        if self.flag and (self.flag.stage in ACTIONABLE_FLAG or not self.setup):
            return self.flag
        return self.setup or self.flag


def _c(x: float) -> float:
    return float(np.clip(x, 0.0, 1.0))


def score(c: Candidate) -> float:
    pat = max(c.setup.psi if c.setup else 0.0, c.flag.score if c.flag else 0.0)
    comp = {
        "Pattern": 30 * _c(pat / 100) + (10 if c.both else 0),
        "Sector strength": 30 * _c(c.sector_score / 100),
        "Rel. strength": 15 * _c(c.rs_rating / 99),
        "Sector momentum": 7.5 * (c.rotation > 0) + 7.5 * c.sector_above_ema,
    }
    c.components = {k: round(float(v), 1) for k, v in comp.items()}
    c.score = round(float(sum(comp.values())), 1)
    return c.score


def build(setups: list[Setup], flags: list[Flag], sector_table: pd.DataFrame | None,
          top_n: int = 3, rank_by: str = "Score") -> tuple[list[Candidate], pd.DataFrame, int]:
    """Return (candidates sorted best first, the sector ranking, number of patterns with an unknown sector)."""
    ranking = sector_ranking(sector_table, rank_by)
    if ranking.empty:
        return [], ranking, 0
    leaders = {r.ETF: r for r in ranking.head(max(1, top_n)).itertuples()}
    pp = {x.ticker: x for x in setups}
    fl = {f.ticker: f for f in flags}
    out, unknown = [], 0
    for t in list(dict.fromkeys([*pp, *fl])):
        s, f = pp.get(t), fl.get(t)
        sector = (s or f).sector
        etf = sector_etf(sector)
        if etf is None:
            unknown += 1
            continue
        r = leaders.get(etf)
        if r is None:
            continue
        c = Candidate(ticker=t, sector=sector, etf=etf, sector_name=r.Name, sector_rank=int(r.SectorRank),
                      sector_score=float(r.Score), rotation=float(r.Rotation),
                      sector_above_ema=bool(r.Above21EMA), setup=s, flag=f,
                      rs_rating=(s or f).rs_rating, adr_pct=(s or f).adr_pct)
        score(c)
        out.append(c)
    out.sort(key=lambda c: (-c.score, c.sector_rank))
    return out, ranking, unknown


def to_frame(cands: list[Candidate]) -> pd.DataFrame:
    rows = []
    for c in cands:
        p = c.primary
        rows.append({
            "Ticker": c.ticker, "Confluence": c.score, "Patterns": c.patterns,
            "Sector": c.sector, "Sector ETF": c.etf, "Sector Rank": c.sector_rank,
            "Sector Score": c.sector_score, "Sector Rotation": c.rotation,
            "Pressure Point": f"{c.setup.stage} (PSI {c.setup.psi:.0f})" if c.setup else "",
            "Bull Flag": f"{c.flag.stage} (score {c.flag.score:.0f})" if c.flag else "",
            "ADR %": round(c.adr_pct, 2) if c.adr_pct == c.adr_pct else "", "RS": c.rs_rating,
            "Price": round(p.price, 2), "Buy Trigger": round(p.buy_trigger, 2), "Stop": round(p.stop, 2),
            "Risk %": round(p.risk_pct, 2), "Levels From": "Pressure point" if p is c.setup else "Bull flag",
        })
    return pd.DataFrame(rows)
