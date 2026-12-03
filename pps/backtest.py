"""Walk-forward backtest of the scanner's patterns.

No look-ahead: on each trading day the detectors only see data up to that day's close.

Strategies
    pp_wick / pp_body      pressure point (stage Coiled or Forming), normal candles / candle bodies
    flag_wick / flag_body  bull flag (stage Flagging), normal candles / candle bodies
    baseline               any stock: buy-stop above the 20-day high, stop under the 10-day low
                           (a plain breakout, for comparison)

Trade rules (identical for every strategy)
    * A signal at day d's close places a buy-stop at the pattern's trigger, good for the next
      ``order_days`` sessions. Each new signal while waiting refreshes the trigger and stop.
    * Fill: the first later bar whose high reaches the trigger, at max(trigger, open).
    * Stop: the pattern's stop. Exit at min(stop, open) when a low reaches it.
    * Exits are measured in R (R = entry - stop) under four exit plans:
        1R / 2R / 3R  - a target at +1R / +2R / +3R, else the stop, else the close after ``max_hold`` days
        hold          - no target: the stop, else the close after ``max_hold`` days
      If a bar touches both the stop and the target the stop is assumed first, and the fill bar
      counts as stopped if its low reaches the stop (both conservative).
    * One open trade per stock per strategy; no costs or slippage.
    * Win = R > 0.
Everything is the low-side estimate where the daily bars can't say what happened first.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

import pandas as pd

from .bodies import to_bodies
from .config import ScanSettings
from .flag import detect_flag
from .indicators import weighted_rs_return
from .pattern import detect
from .scoring import score
from .sectors import etf_universe, leadership_table, sector_etf, sector_ranking

STRATEGIES = ["pp_wick", "pp_body", "flag_wick", "flag_body", "baseline"]
NAMES = {"pp_wick": "Pressure point", "pp_body": "Pressure point (bodies)", "flag_wick": "Bull flag",
         "flag_body": "Bull flag (bodies)", "baseline": "Baseline: 20-day-high breakout"}
EXIT_PLANS = {"1R": 1.0, "2R": 2.0, "3R": 3.0, "hold": None}


@dataclass
class Trade:
    ticker: str
    strategy: str
    signal_date: str
    fill_date: str
    entry: float
    stop: float
    risk_pct: float
    stage: str
    score: float
    lead_sector: bool | None  # sector in the top N on the signal day (None = sector unknown)
    with_other: bool  # pp signals: also a bull flag that day; flag signals: also a pressure point
    gap_fill: bool
    r: dict = field(default_factory=dict)  # exit plan -> R multiple
    days: dict = field(default_factory=dict)  # exit plan -> bars held
    exit_reason: dict = field(default_factory=dict)  # exit plan -> stop | target | time | open
    mfe_r: float = 0.0  # best high reached within max_hold, in R


def exit_path(o, h, lo, c, f: int, entry: float, stop: float, target_r: float | None, max_hold: int):
    """(R, bars held, reason) for a trade filled on bar f."""
    risk = entry - stop
    last = min(len(c) - 1, f + max_hold)
    tgt = entry + target_r * risk if target_r else None
    for j in range(f, last + 1):
        if lo[j] <= stop:
            px = stop if j == f else min(stop, o[j])
            return (px - entry) / risk, j - f, "stop"
        if tgt is not None and h[j] >= tgt:
            px = tgt if j == f else max(tgt, o[j])
            return (px - entry) / risk, j - f, "target"
    reason = "time" if last == f + max_hold else "open"
    return (c[last] - entry) / risk, last - f, reason


def _mfe(h, lo, f, entry, stop, max_hold) -> float:
    risk = entry - stop
    best = entry
    for j in range(f, min(len(h) - 1, f + max_hold) + 1):
        if lo[j] <= stop and j > f:
            break
        best = max(best, h[j])
    return (best - entry) / risk


def simulate_ticker(args) -> list[dict]:
    """All strategies for one stock. ``args`` is a tuple so it can go through a process pool."""
    (ticker, df, sector, s, start_i, end_i, rs_by_day, lead_by_day, order_days, max_hold) = args
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if len(df) < 120:
        return []
    bd = to_bodies(df)
    o, h, lo, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    idx = df.index
    etf = sector_etf(sector)
    pos = {d: i for i, d in enumerate(idx)}
    days = [d for d in idx if start_i <= d <= end_i]

    busy = {k: -1 for k in STRATEGIES}  # bar index until which a trade is open
    pending: dict[str, dict] = {}
    trades: list[Trade] = []

    for d in days:
        i = pos[d]
        # 1) intraday: fill pending buy-stops
        for k, od in list(pending.items()):
            if i > od["expires"]:
                del pending[k]
                continue
            if i <= busy[k] or h[i] < od["trigger"]:
                continue
            entry = max(od["trigger"], o[i])
            if entry <= od["stop"]:
                del pending[k]
                continue
            t = Trade(ticker, k, od["date"], str(d.date()), round(entry, 4), round(od["stop"], 4),
                      round((entry - od["stop"]) / entry * 100, 3), od["stage"], od["score"], od["lead"],
                      od["with_other"], bool(o[i] > od["trigger"]))
            for plan, tr in EXIT_PLANS.items():
                r, held, why = exit_path(o, h, lo, c, i, entry, od["stop"], tr, max_hold)
                t.r[plan], t.days[plan], t.exit_reason[plan] = round(float(r), 4), int(held), why
            t.mfe_r = round(float(_mfe(h, lo, i, entry, od["stop"], max_hold)), 3)
            trades.append(t)
            busy[k] = i + max(t.days.values())
            del pending[k]

        # 2) at the close: detect patterns with data up to today
        w, b = df.iloc[: i + 1], bd.iloc[: i + 1]
        rs = float(rs_by_day.get(d, {}).get(ticker, 0.0))
        lead = None if etf is None or d not in lead_by_day else etf in lead_by_day[d]
        sig = {}
        for k, frame in (("pp_wick", w), ("pp_body", b)):
            st, _ = detect(frame, s, ticker)
            if st and st.stage in ("Coiled", "Forming"):
                st.rs_rating = rs
                score(st, s)
                sig[k] = (st.buy_trigger, st.stop, st.stage, st.psi)
        for k, frame in (("flag_wick", w), ("flag_body", b)):
            f = detect_flag(frame, s, ticker)
            if f and f.stage == "Flagging":
                sig[k] = (f.buy_trigger, f.stop, f.stage, f.score)
        # baseline: buy-stop above the 20-day high, stop under the 10-day low, risk 2-10%
        hi20, lo10 = h[max(0, i - 19): i + 1].max(), lo[max(0, i - 9): i + 1].min()
        trig = hi20 * 1.002
        risk = (trig - lo10 * 0.997) / trig * 100
        if c[i] >= hi20 * 0.97 and 2 <= risk <= 10:
            sig["baseline"] = (trig, lo10 * 0.997, "Near high", float("nan"))
        for k, (trig, stop, stage, sc) in sig.items():
            if i <= busy[k]:
                continue
            other = ("flag_wick" in sig) if k.startswith("pp") else ("pp_wick" in sig) if k.startswith("flag") else False
            pending[k] = dict(trigger=float(trig), stop=float(stop), stage=stage, score=float(sc),
                              expires=i + order_days, date=str(d.date()), lead=lead, with_other=other)
    return [asdict(t) for t in trades]


def rs_table(prices: dict[str, pd.DataFrame], days: list) -> dict:
    """{day: {ticker: 1-99 RS rating}} using the scanner's weighted return, cross-sectionally per day."""
    closes = pd.DataFrame({t: df["Close"] for t, df in prices.items()}).sort_index()
    out = {}
    for d in days:
        if d not in closes.index:
            continue
        sub = closes.loc[:d]
        perf = {t: weighted_rs_return(sub[t].dropna().to_numpy(float)) for t in sub.columns}
        sr = pd.Series(perf).dropna()
        if len(sr) > 10:
            out[d] = (sr.rank(pct=True) * 98 + 1).round().to_dict()
    return out


def leaders_table(etf_prices: dict[str, pd.DataFrame], days: list, top_n: int, benchmark: str = "SPY") -> dict:
    """{day: set of the top-N SPDR sector ETFs by composite leadership score, using data up to that day}."""
    out = {}
    etfs = etf_universe(False)
    for d in days:
        sub = {t: df.loc[:d] for t, df in etf_prices.items()}
        try:
            tab = leadership_table(sub, etfs, benchmark)
            out[d] = set(sector_ranking(tab).head(top_n)["ETF"])
        except Exception:
            pass
    return out


def run(prices: dict[str, pd.DataFrame], sectors: dict[str, str], etf_prices: dict[str, pd.DataFrame] | None,
        s: ScanSettings, start: date, end: date, *, order_days: int = 5, max_hold: int = 20, top_n: int = 3,
        workers: int = 1, progress=print) -> pd.DataFrame:
    start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
    all_days = sorted({d for df in prices.values() for d in df.index if start_ts <= d <= end_ts})
    progress(f"{len(prices)} stocks, {len(all_days)} trading days {all_days[0].date()} → {all_days[-1].date()}")
    rs = rs_table(prices, all_days)
    progress("RS ratings done")
    leads = leaders_table(etf_prices, all_days, top_n) if etf_prices else {}
    progress(f"Sector leadership done ({len(leads)} days)")
    jobs = [(t, df, sectors.get(t, ""), s, start_ts, end_ts,
             {d: {t: v.get(t, 0.0)} for d, v in rs.items()}, leads, order_days, max_hold)
            for t, df in prices.items()]
    rows: list[dict] = []
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(workers) as ex:
            for n, res in enumerate(ex.map(simulate_ticker, jobs, chunksize=4), 1):
                rows += res
                if n % 25 == 0:
                    progress(f"  {n}/{len(jobs)} stocks simulated, {len(rows)} trades")
    else:
        for n, j in enumerate(jobs, 1):
            rows += simulate_ticker(j)
            if n % 25 == 0:
                progress(f"  {n}/{len(jobs)} stocks simulated, {len(rows)} trades")
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    for plan in EXIT_PLANS:
        df[f"r_{plan}"] = df["r"].map(lambda x, p=plan: x[p])
        df[f"days_{plan}"] = df["days"].map(lambda x, p=plan: x[p])
        df[f"exit_{plan}"] = df["exit_reason"].map(lambda x, p=plan: x[p])
    return df.drop(columns=["r", "days", "exit_reason"])


# ---------------------------------------------------------------------------------------------
def stats(t: pd.DataFrame, plan: str = "2R") -> dict:
    r = t[f"r_{plan}"].astype(float)
    if not len(r):
        return {"trades": 0}
    wins, losses = r[r > 0], r[r <= 0]
    pf = wins.sum() / -losses.sum() if losses.sum() < 0 else float("inf")
    se = float(r.std(ddof=1) / len(r) ** 0.5) if len(r) > 1 else float("nan")
    return {"trades": int(len(r)), "win_rate": float((r > 0).mean() * 100), "avg_r": float(r.mean()),
            "avg_r_lo": float(r.mean() - 1.96 * se), "avg_r_hi": float(r.mean() + 1.96 * se),
            "median_r": float(r.median()), "avg_win_r": float(wins.mean()) if len(wins) else 0.0,
            "avg_loss_r": float(losses.mean()) if len(losses) else 0.0, "profit_factor": float(pf),
            "total_r": float(r.sum()), "avg_days": float(t[f"days_{plan}"].mean()),
            "avg_risk_pct": float(t["risk_pct"].mean())}


def summarize(trades: pd.DataFrame) -> dict:
    out: dict = {"by_strategy": {}, "breakdowns": {}}
    for k in STRATEGIES:
        t = trades[trades["strategy"] == k]
        out["by_strategy"][k] = {plan: stats(t, plan) for plan in EXIT_PLANS}
    br = out["breakdowns"]
    for k in ("pp_wick", "pp_body", "flag_wick", "flag_body", "baseline"):
        t = trades[trades["strategy"] == k]
        if t.empty:
            continue
        b = br[k] = {}
        b["leading sector"] = stats(t[t["lead_sector"] == True])  # noqa: E712
        b["other sectors"] = stats(t[t["lead_sector"] == False])  # noqa: E712
        if k == "baseline":
            continue
        b["also the other pattern"] = stats(t[t["with_other"]])
        b["only this pattern"] = stats(t[~t["with_other"]])
        hi = t["score"] >= 70
        b["score >= 70"] = stats(t[hi])
        b["score < 70"] = stats(t[~hi])
        for stg in sorted(t["stage"].unique()):
            b[f"stage {stg}"] = stats(t[t["stage"] == stg])
        b["filled on a gap up"] = stats(t[t["gap_fill"]])
    return out


def report_md(trades: pd.DataFrame, summary: dict, meta: dict) -> str:
    def row(name, st):
        if not st.get("trades"):
            return f"| {name} | 0 | | | | | | |"
        pf = "∞" if st["profit_factor"] == float("inf") else f"{st['profit_factor']:.2f}"
        ci = "" if st["avg_r_lo"] != st["avg_r_lo"] else f"{st['avg_r_lo']:+.2f} to {st['avg_r_hi']:+.2f}"
        return (f"| {name} | {st['trades']} | {st['win_rate']:.1f}% | {st['avg_r']:+.2f}R | {ci} | {pf} | "
                f"{st['avg_risk_pct']:.1f}% | {st['avg_days']:.1f} |")
    head = ("| | Trades | Win rate | Avg R / trade | 95% range of avg R | Profit factor | Avg stop | Avg days |\n"
            "|---|---|---|---|---|---|---|---|")
    lines = [f"# Backtest: {meta.get('universe')} · signals {meta.get('start')} → {meta.get('end')}", "",
             f"{meta.get('stocks')} stocks · data through {meta.get('data_end')} · order good for "
             f"{meta.get('order_days')} days · max hold {meta.get('max_hold')} days · no costs · "
             f"SPY over the window: {meta.get('spy_return', float('nan')):+.1f}%", ""]
    for plan in EXIT_PLANS:
        lines += [f"## Exit plan: {plan if plan != 'hold' else 'stop or ' + str(meta.get('max_hold')) + '-day time exit'}",
                  "", head]
        for k in STRATEGIES:
            lines.append(row(NAMES[k], summary["by_strategy"][k][plan]))
        lines.append("")
    lines += ["## Breakdowns (2R target)", ""]
    for k, b in summary["breakdowns"].items():
        lines += [f"### {NAMES[k]}", "", head]
        for name, st in b.items():
            lines.append(row(name, st))
        lines.append("")
    return "\n".join(lines)
