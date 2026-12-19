# Pressure Point Scanner

A desktop app for Windows, macOS and Linux. It scans US stocks for **pressure points**: price zones where pent-up supply has been absorbed by persistent institutional buying. The same scan also finds **bull flags**, so you can see how often the two patterns line up. It ranks **sector leadership** over 1D, 1W, 2W, 3W, 1M and 2M, and a **Confluence** tab keeps only the setups that sit in the leading sectors.

> Educational tool, not investment advice. It uses free public data, which may be delayed or incomplete.

![Pressure Points tab](docs/pressure_points.png)
![Sector Leaders tab](docs/sector_leaders.png)

---

## Install (Windows)

1. Open the **[latest release](../../releases/latest)**.
2. Download **`PressurePointScanner-Setup.exe`** and run it. It installs to your user folder, so no admin rights are needed. It adds a Start-menu shortcut (a desktop shortcut is optional) and a second shortcut that opens the app with demo data.
   Prefer no installer? Download **`PressurePointScanner-Portable.zip`**, unzip it anywhere, and double-click `PressurePointScanner.exe`.
3. The app isn't code-signed, so Windows SmartScreen may show "Windows protected your PC". Click **More info → Run anyway**.
4. The first time the app opens, it asks **who is using it**. Enter your own name and email: the SEC requires them for the insider-buying (Form 4) check. They are sent only to sec.gov and saved only on this computer, so a copy you pass to someone else never carries your details. You can choose **Skip for now** and add them later under **Settings → SEC identity**.

No Python is needed. Every push to `main` rebuilds the app on GitHub Actions and replaces the *latest* release.

To update, download and run the newest `PressurePointScanner-Setup.exe`. It installs over the old version, and your settings and watchlist are kept.

### Build it yourself (optional)
On Windows with Python 3.10+ installed, double-click **`Build_EXE.bat`**. It produces `dist\PressurePointScanner\PressurePointScanner.exe`, and the installer too if [Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed.

### Run from source (macOS / Linux / developers)

```
pip install -r requirements.txt
python app.py          # add --demo to explore with synthetic data offline
```

On Windows, `run_windows.bat` does the same thing in a private Python environment. On macOS or Linux, use `bash run_mac.command` or `bash run_mac_linux.sh`.

---

## The tabs

### Pressure Points
Open the **Markets** list, tick any combination of S&P 500, S&P 400 MidCap, S&P 600 SmallCap, Nasdaq-100, **Russell 2000** and your own watchlist, and click **Scan for Pressure Points**. A stock that is in more than one market is scanned once. The list has one-click presets (S&P 1500, S&P 500 + Nasdaq-100), **Select all** and **Clear**, and your choice is remembered next time; every tab shows the same selection. The Russell 2000 is about 1,950 stocks, so its first scan downloads for a minute or two; with the default price ($10) and liquidity ($20M a day) filters, roughly a third of them get scanned. Downloaded prices are cached for 30 minutes; tick **Force refresh** to ignore the cache.

| Column | Meaning |
|---|---|
| Stage | **Coiled**: tight, within 3% of the trigger, volume dried up · **Forming**: valid structure, not ready yet · **Breakout**: cleared the trigger in the last few sessions · **Extended**: more than 5% past the trigger · **Failed**: fell back into the base |
| PSI | Pressure Score Index, 0–100 (see below) |
| Trigger / Stop / Risk | Buy-stop just above the ceiling, stop just under the final pullback low, and the distance between them |
| Pullbacks | Depth of each retreat from the ceiling, left to right (e.g. `15% → 8.2% → 3.0%`) |
| Dry-up | Volume in the final coil ÷ 50-day average volume |
| ADR% | Average Daily Range %: the average of (High ÷ Low − 1) over the last 20 bars. The trade plan also shows the stop distance in ADRs |
| Flag | The stock is also in a bull flag (Flagging, Breakout or Failed) |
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

### Bull Flags
The same scan (either tab's Scan button) looks for bull flags in the chosen markets:

* **Flagpole**: a fast advance, by default at least 15% in 3–20 bars, on at least average volume.
* **Flag**: 3–20 bars that drift sideways or down, give back no more than 50% of the pole, and trade on lighter volume than the pole (≤ 0.9×).
* **Plan**: trigger just above the flag high, stop just under the flag low, and a measured-move target of trigger + pole height.

A push above the flag on light volume (below the breakout-volume setting, 1.5× by default) that closes back inside the flag is treated as a **false breakout**: the stock stays **Flagging**, the flag widens to include the push, the trigger moves above the push's high, and the chart marks the push. A breakout on strong volume that closes back inside, or any close below the flag low, is **Failed**. Turn this off with **Settings → Bull flags → Light-volume push above the flag keeps it Flagging**.

The strip at the top compares the two patterns: how many flags are also pressure points, how many pressure points are flagging, **Overlap vs chance** (share of pressure points that are flagging ÷ share of all scanned stocks that are flagging; 1.0x means no relationship), and median ADR% for flags, pressure points and the whole universe. The **Pressure Pt** column shows the stage and PSI when a flag is also a pressure point, and **Only pressure points too** filters to the overlap. Every threshold is under **Settings → Bull flags**.

### Sector Leaders
Click **Refresh Sector Leadership** to load:

* The 11 SPDR sector ETFs, plus 24 optional industry-group ETFs (semis, software, biotech, regional banks, homebuilders, uranium, gold miners and others).
* Returns over **1D, 1W, 2W, 3W, 1M and 2M**, either absolute or relative to SPY, as a heat map.
* The top 3 groups for each timeframe.
* **Score**: a weighted average rank across all six timeframes.
* **Rotation**: whether a group's short-term rank is improving or fading against its 2-month rank.
* **Setups**: how many pressure points the last scan found in each sector.
* A top-15 ranking chart, and relative-strength lines vs SPY. Ctrl/⌘-click rows to compare them.

### Confluence
Click **Find Confluence** to run the stock scan and the sector ranking together. The tab keeps only the pressure points and bull flags whose GICS sector is in the **top N** of the 11 SPDR sectors (default 3; rank by the composite score or by any single timeframe). Cards across the top show each leading sector's score, rotation and how many setups it holds.

Each stock gets a **confluence score** (0–100):

| Part | Points |
|---|---|
| Pattern | 40: the better of PSI and flag score (30), plus 10 if it is both a pressure point and a bull flag |
| Sector strength | 30: the sector's leadership score |
| Relative strength | 15: the stock's RS rating |
| Sector momentum | 15: sector rotating up (7.5) and sector ETF above its 21 EMA (7.5) |

Click a row for the chart (switch between the pressure-point and bull-flag view when it is both), the score breakdown, a checklist, and trade levels taken from the actionable pattern (pressure point first). **Show** filters to actionable setups or to stocks in both patterns. Industry-group ETFs aren't used here, because stocks are matched by GICS sector; watchlist tickers need a sector after the comma (`NVDA, Information Technology`).

### More bullish patterns
Seven more tabs sit next to Bull Flags, all filled by the same scan:

| Tab | Pattern | Buy trigger | Target |
|---|---|---|---|
| Bull Pennants | A flagpole, then a short pause whose highs fall and lows hold or rise, narrowing to a point | above the upper line | pole height added on |
| Bull Wedges | A falling wedge: two falling, converging lines, the upper one steeper, each touched 2+ times | above the upper line | the wedge's top |
| Asc. Triangles | A flat ceiling tested 2+ times with rising swing lows | above the ceiling | triangle height added on |
| Sym. Triangles | After a 10%+ advance, falling highs and rising lows squeezing toward a point, each line touched 2+ times, width down to 65% or less, price in the upper part. No flagpole needed; up to 60 bars | above the upper line | triangle height added on |
| Cup & Handle | A rounded cup (12–40% deep) between similar rims after a 20%+ advance, then a 2–15% handle | above the handle | cup depth added on |
| Inv. Head & Shoulders | Three lows after a 15%+ decline, the middle one 5%+ deeper, under a neckline | above the neckline | head-to-neckline height added on |
| Double Bottoms | Two lows within 4% after a 15%+ decline, with a 12%+ rally between | above the middle peak | pattern height added on |

Each tab lists stocks still **Forming** within 10% of the trigger, or that closed above it in the last 3 sessions and are holding (**Breakout**), with trigger, stop (under the pattern's last support), target, a 0–100 score, ADR% and an **Also** column showing other patterns the same stock is in. Click a row for the chart with the pattern's lines and key points drawn on. The Explain window lists all seven with the reason each one wasn't found. Thresholds are under **Settings → Other bullish patterns**.

These shapes are partly in the eye of the beholder. The rules aim for clear cases; on random price data they still match about 2–5% of the time, so treat a hit as a candidate to look at, not a signal on its own. They're not in the backtest yet.

### Candle Bodies
Every scan also runs the pressure-point and bull-flag rules a second time on **candle bodies**: each candle's high becomes the top of its open-close body and its low the bottom, so wicks are ignored. On bodies:

* ceilings, flag highs and triggers sit where bodies stalled, not where a wick spiked;
* a breakout needs a body (a close, or a gap open) above the trigger, not just a wick;
* stops go under the lowest body. That's often tighter, but bodies also smooth out small dips, so a tiny final pullback that only shows in the wicks can leave the wick stop closer.

The tab lists every pattern as found on **Both**, **Bodies only** or **Wicks only**, with the body and wick triggers, stops and risk side by side. Click a row for the chart (levels from bodies or wicks, and an option to draw the candles without wicks) and, for a pattern missing on one side, the rule that stopped it there. Cards across the top compare the counts, how many wick breakouts a body confirms, how often the body stop is tighter, and how much of a typical candle is body. ADR% still uses the full candle. The Explain window has a candle-bodies section too.

### ADR% filter
Tick **ADR%** in the header and set a range (for example 3% to 10%) to show only stocks that typically move that much in a day. It filters every results table at once (Pressure Points, Bull Flags, the seven pattern tabs, Candle Bodies, Confluence) and CSV exports follow it. It only hides rows; the scan doesn't change. Stocks with unknown ADR% are hidden while it's on. The range is remembered.

### Chart moving averages
Charts show four moving averages, named in a legend beside the ticker: by default the 21-day exponential (orange), 50-day simple (purple), 100-day simple (teal) and 200-day simple (pink). Under **Settings → Chart moving averages** each line can be hidden or changed to Simple, Exponential, Weighted or Hull with any length; open charts redraw when you save. A line starts only once there's enough history. These lines are display only: the scan rules keep using the **Trend EMA period** setting and the 50- and 200-day simple averages.

### Explain a ticker
Type a symbol in the **Explain a ticker** box at the top right and press Enter. A window shows:

* which index lists and whether your watchlist hold it, and whether the last scan included it;
* price, dollar volume, ADR%, RS and sector;
* every pressure-point rule and every bull-flag rule in order, with ✓ for each one it passes, ✗ for the first one that stops it, and the actual numbers next to the threshold;
* where its sector ranks and whether it would make the Confluence tab;
* its chart, with the pattern drawn on if one was found.

Symbols outside the last scan are downloaded on the spot.

### Settings
Every threshold in the model can be changed here. You can also change your SEC identity and edit your watchlist (one ticker per line, with an optional `, Sector`). Settings, the cache and a log file (`app.log`) are stored in `%USERPROFILE%\.pressure_point_scanner\` (`~/.pressure_point_scanner/` on macOS/Linux).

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
| Russell 2000 constituents and sectors | iShares Russell 2000 ETF (IWM) holdings file | Cached for 7 days; listed equities only, class shares in Yahoo form (MOG-A). If it can't be downloaded and there's no cached copy, the scan stops with a message instead of substituting other stocks |
| Form 4 insider transactions | SEC EDGAR | Uses the name and email you enter on first launch; requests are throttled under 10/s |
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
app.py                 entry point (--demo offline data, --selftest build check)
build_app.py           PyInstaller build (used by Build_EXE.bat and CI)
installer/             Inno Setup script for PressurePointScanner-Setup.exe
.github/workflows/     Windows build + "latest" release on every push
assets/                app icon (tools/make_icon.py regenerates it)
pps/identity.py        SEC name/email (first-launch prompt)
pps/pattern.py         pressure-point detector
pps/flag.py            bull-flag detector
pps/patterns.py        pennant, falling wedge, ascending triangle, cup & handle, inverse H&S, double bottom
pps/scoring.py         P.S.I. gauge
pps/scanner.py         RS ranking + scan orchestration
pps/footprint.py       SEC Form 4, options activity, FINRA off-exchange
pps/sectors.py         sector / industry ETF leadership
pps/confluence.py      setups in the leading sectors + confluence score
pps/explain.py         rule-by-rule explanation for one ticker
pps/bodies.py          candle-body (no-wick) scan + comparison
pps/data.py            price download + cache
pps/universe.py        index constituents + watchlist
pps/ui/                PySide6 desktop interface
```
