# Pressure Point Scanner

A desktop app for Windows, macOS and Linux. It scans US stocks for **pressure points**: price zones where pent-up supply has been absorbed by persistent institutional buying. It also ranks **sector leadership** over 1D, 1W, 2W, 3W, 1M and 2M.

> Educational tool, not investment advice. It uses free public data, which may be delayed or incomplete.

![Pressure Points tab](docs/pressure_points.png)
![Sector Leaders tab](docs/sector_leaders.png)

---

## Quick start

1. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/). On Windows, tick *"Add Python to PATH"* during setup.
2. Unzip this folder anywhere.
3. Launch the app:
   * **Windows:** double-click `run_windows.bat`
   * **macOS:** open Terminal in this folder and run `bash run_mac.command`. To make it double-clickable, run `chmod +x run_mac.command` once, then right-click it and choose **Open** the first time.
   * **Linux:** `bash run_mac_linux.sh`

   The first launch creates a private Python environment and installs the dependencies, which takes 1–2 minutes. Later launches start right away.
4. Open **Settings**, enter your name and email in **SEC EDGAR User-Agent**, and click **Save**. The SEC requires this for Form 4 lookups.

To try the interface with synthetic data and no internet connection, run it in demo mode:

```
python app.py --demo
```

### Optional: build a standalone app

```
pip install pyinstaller
python build_app.py
```

The build lands in `dist/PressurePointScanner/` (a `.app` on macOS). Build on the operating system you plan to run it on.

---

## The tabs

### Pressure Points
Pick a universe and click **Scan for Pressure Points**. The universes are S&P 500, S&P 400 MidCap, S&P 600 SmallCap, Nasdaq-100, S&P 1500, or your own watchlist. Downloaded prices are cached for 30 minutes; tick **Force refresh** to ignore the cache.

| Column | Meaning |
|---|---|
| Stage | **Coiled**: tight, within 3% of the trigger, volume dried up · **Forming**: valid structure, not ready yet · **Breakout**: cleared the trigger in the last few sessions · **Extended**: more than 5% past the trigger · **Failed**: fell back into the base |
| PSI | Pressure Score Index, 0–100 (see below) |
| Trigger / Stop / Risk | Buy-stop just above the ceiling, stop just under the final pullback low, and the distance between them |
| Pullbacks | Depth of each retreat from the ceiling, left to right (e.g. `15% → 8.2% → 3.0%`) |
| Dry-up | Volume in the final coil ÷ 50-day average volume |
| RS | Relative-strength rating from 1 to 99 within the scanned universe |

Click a row to see:

* **The chart**, with the impulse leg, shaded base, ceiling, each pullback and its depth, buy and stop lines, the 21 EMA and 50 SMA, and volume with the coil highlighted.
* **The P.S.I. gauge**, with its component breakdown.
* **The trade plan**: trigger, stop, position size from your account size and risk %, and targets at 2R, 3R and 5R.

**Deep Check (Footprint)** adds institutional-footprint data to the selected rows, or to the top N setups if nothing is selected:

* **Insider buying**: open-market purchases (transaction code `P`) from SEC Form 4 filings in the lookback window.
* **Unusual options**: contracts trading at least 2× their open interest and at least 500 contracts, taken from Yahoo option chains. This is an end-of-day stand-in for sweeps. Real sweep and block data needs a paid feed (see *Extending*).
* **Dark-pool proxy**: FINRA's daily off-exchange short-volume ratio. A reading of 50% or more suggests market makers are shorting to fill large buy orders, the same idea behind the DIX index.

**Export CSV** saves the current filtered list.

### Sector Leaders
Click **Refresh Sector Leadership** to load:

* The 11 SPDR sector ETFs, plus 24 optional industry-group ETFs (semis, software, biotech, regional banks, homebuilders, uranium, gold miners and others).
* Returns over **1D, 1W, 2W, 3W, 1M and 2M**, either absolute or relative to SPY, as a heat map.
* The top 3 groups for each timeframe.
* **Score**: a weighted average rank across all six timeframes.
* **Rotation**: whether a group's short-term rank is improving or fading against its 2-month rank.
* **Setups**: how many pressure points the last scan found in each sector.
* A top-15 ranking chart, and relative-strength lines vs SPY. Ctrl/⌘-click rows to compare them.

### Settings
Every threshold in the model can be changed here, and you can edit your watchlist (one ticker per line, with an optional `, Sector`). Settings and the cache are stored in `~/.pressure_point_scanner/`.

---

## How detection works (`pps/pattern.py`)

1. **Impulse.** The lowest low in the 60 bars before the base must sit at least 20% below the base's first high. Volume during that advance must average at least 1.2× the prior 50-day average.
2. **Ceiling.** Within the last 90 bars, the base starts at the first bar whose high reaches the supply zone (within 4% of the highest high). The zone must be tested at least twice. If the last few bars already pushed above the earlier ceiling, the base is treated as broken out, not coiling.
3. **Shallowing pullbacks.** A 3% zig-zag marks the swings. A lower-high/lower-low wiggle that never got back to the ceiling is merged into the pullback it belongs to, so lows always rise. Rules:
   * at least 2 contractions;
   * each pullback no more than 1.15× the one before it;
   * the final pullback is the shallowest, no more than 10%, and at most 75% of the first;
   * the first pullback is no deeper than 40%.

   If a later test of the ceiling is the deepest pullback, the count starts again from that point.
4. **Confirmation.** Volume in the coil should be at most 0.85× the 50-day average. Price should hold the 21 EMA. A weekly drop of 5% or more, on at least 1.5× the 10-week average volume, that closes below the 21 EMA **invalidates** the base.
5. **Execution.** The trigger is the ceiling + 0.2%. The stop is the final low − 0.3%, and the stop distance must be no more than 10%. A breakout counts as confirmed when the breakout bar's volume is at least 1.5× average.

**P.S.I. points:** Impulse 15 · Structure 25 · Volume 20 · Proximity 10 · Trend 10 · RS 10 · Footprint 10. Footprint points are added only after a Deep Check.

---

## Data sources

| Data | Source | Notes |
|---|---|---|
| Daily OHLCV, option chains | Yahoo Finance via `yfinance` | Free; can be rate-limited on very large scans |
| Index constituents and GICS sectors | Wikipedia lists | Cached for 7 days; a built-in list is used if Wikipedia can't be reached |
| Form 4 insider transactions | SEC EDGAR | Needs a User-Agent with your email; requests are throttled under 10/s |
| Off-exchange short volume | FINRA Reg SHO daily files | Posted by 6 pm ET each trading day |

## Extending

* **Paid options flow (real sweeps and blocks):** subclass `OptionsFlowProvider` in `pps/footprint.py`, return the same dictionary keys, and pass it to `deep_check(..., options_provider=YourProvider())`.
* **Other data vendors:** replace `pps/data.py:download`. It must return `{ticker: DataFrame[Open, High, Low, Close, Volume]}`.

## Tests

```
python -m pytest tests
```

The tests check the detector against synthetic coils, breakouts, widening bases and random walks. They also cover the data parsers, using mocked SEC and FINRA responses.

## Project layout

```
app.py                 entry point (--demo for offline synthetic data)
pps/pattern.py         pressure-point detector
pps/scoring.py         P.S.I. gauge
pps/scanner.py         RS ranking + scan orchestration
pps/footprint.py       SEC Form 4, options activity, FINRA off-exchange
pps/sectors.py         sector / industry ETF leadership
pps/data.py            price download + cache
pps/universe.py        index constituents + watchlist
pps/ui/                PySide6 desktop interface
```
