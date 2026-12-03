"""Walk-forward backtest of the scanner's patterns.

    python scripts/backtest.py                      # S&P 500, signals over the last 12 months
    python scripts/backtest.py --universe "S&P 1500 (500+400+600)" --months 12 --workers 4
    python scripts/backtest.py --demo               # synthetic data, no network

Writes trades.csv, summary.json and report.md to --out (default: backtest_results/).
See pps/backtest.py for the exact trade rules.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pps import backtest, data  # noqa: E402
from pps.config import ScanSettings  # noqa: E402
from pps.sectors import SECTOR_ETFS  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--universe", default="S&P 500")
    ap.add_argument("--months", type=int, default=12, help="signal window: the last N months")
    ap.add_argument("--order-days", type=int, default=5)
    ap.add_argument("--max-hold", type=int, default=20)
    ap.add_argument("--top-n", type=int, default=3)
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    ap.add_argument("--limit", type=int, default=0, help="only the first N stocks (for a quick test)")
    ap.add_argument("--out", default="backtest_results")
    ap.add_argument("--demo", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    s = ScanSettings()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    if a.demo:
        from pps.demo import demo_etfs, demo_universe
        prices, sectors = demo_universe()
        etf = demo_etfs(list(SECTOR_ETFS) + ["SPY"])
        uname = "Demo data"
    else:
        from pps.universe import load_universe
        sectors = load_universe(a.universe)
        tickers = sorted(sectors)[: a.limit or None]
        sectors = {t: sectors[t] for t in tickers}
        print(f"Downloading {len(tickers)} stocks…", flush=True)
        prices = data.download(tickers, days=int(a.months * 31 + 560))
        prices = {t: df for t, df in prices.items() if len(df) > 300}
        etf = data.download(list(SECTOR_ETFS) + ["SPY"], days=int(a.months * 31 + 560))
        uname = a.universe
    last = max(df.index.max() for df in prices.values())
    start = (last - timedelta(days=int(a.months * 30.44))).date()
    end = last.date()
    trades = backtest.run(prices, sectors, etf, s, start, end, order_days=a.order_days, max_hold=a.max_hold,
                          top_n=a.top_n, workers=a.workers, progress=lambda m: print(m, flush=True))
    meta = {"universe": uname, "start": str(start), "end": str(end), "data_end": str(last.date()),
            "stocks": len(prices), "order_days": a.order_days, "max_hold": a.max_hold, "top_n": a.top_n,
            "run_date": str(date.today()), "seconds": round(time.time() - t0)}
    spy = etf.get("SPY") if etf else None
    if spy is not None and len(spy):
        w = spy["Close"].loc[str(start):str(end)]
        meta["spy_return"] = float((w.iloc[-1] / w.iloc[0] - 1) * 100)
    trades.to_csv(out / "trades.csv", index=False)
    summ = backtest.summarize(trades) if len(trades) else {}
    (out / "summary.json").write_text(json.dumps({"meta": meta, **summ}, indent=1, default=str))
    md = backtest.report_md(trades, summ, meta) if len(trades) else "No trades."
    (out / "report.md").write_text(md)
    print(md)
    print(f"\nDone in {meta['seconds']}s → {out}/")


if __name__ == "__main__":
    main()
