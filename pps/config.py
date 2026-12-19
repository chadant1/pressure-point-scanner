"""User-tunable settings, persisted to ~/.pressure_point_scanner/settings.json."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, asdict, fields
from pathlib import Path

APP_NAME = "Pressure Point Scanner"
APP_VERSION = "1.10.0"
APP_DIR = Path.home() / ".pressure_point_scanner"
CACHE_DIR = APP_DIR / "cache"
SETTINGS_FILE = APP_DIR / "settings.json"
WATCHLIST_FILE = APP_DIR / "watchlist.txt"
MARKETS_FILE = APP_DIR / "markets.json"  # the markets ticked in the last session
LOG_FILE = APP_DIR / "app.log"


def resource_path(rel: str) -> Path:
    """Path to a bundled file, both from source and inside the PyInstaller build."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return base / rel


@dataclass
class ScanSettings:
    # ---- Universe / liquidity filters -------------------------------------
    min_price: float = 10.0
    min_avg_dollar_volume_m: float = 20.0  # 50-day avg $ volume, millions
    history_days: int = 400  # calendar days of daily history to download
    adr_period: int = 20  # bars used for ADR% (average daily range)
    adr_filter_on: bool = False  # header filter: only show results with ADR% in [adr_min, adr_max]
    adr_min: float = 3.0
    adr_max: float = 10.0

    # ---- 1. Initial impulse -------------------------------------------------
    min_impulse_pct: float = 20.0  # low-to-high advance into the base
    impulse_max_days: int = 60  # advance must happen within this many bars
    impulse_volume_mult: float = 1.2  # avg vol during advance vs prior 50-day avg

    # ---- 2. Ceiling / base --------------------------------------------------
    min_base_days: int = 10
    max_base_days: int = 90
    ceiling_zone_pct: float = 4.0  # highs within this % of the max define the ceiling
    min_ceiling_touches: int = 2  # number of separate tests of the ceiling

    # ---- 3. Shallowing pullbacks -------------------------------------------
    swing_pct: float = 3.0  # zig-zag reversal threshold that defines a swing
    min_contractions: int = 2
    max_first_pullback_pct: float = 40.0
    max_final_pullback_pct: float = 10.0
    contraction_slack: float = 1.15  # each pullback may be at most 115% of prior
    tight_range_days: int = 5  # bars used to measure the final coil

    # ---- 4. Volume & trend confirmation ------------------------------------
    dryup_ratio_max: float = 0.85  # final-coil volume / 50-day avg volume
    ema_period: int = 21
    weekly_break_vol_mult: float = 1.5  # weekly drop on vol > this x 10wk avg ...
    weekly_break_drop_pct: float = 5.0  # ... and down this much, closing < 21 EMA = invalid
    breakout_volume_mult: float = 1.5  # breakout day vol vs 50-day avg

    # ---- 5. Execution -------------------------------------------------------
    max_dist_to_pivot_pct: float = 8.0  # how far below the ceiling to still list
    buy_buffer_pct: float = 0.2  # trigger this % above the ceiling
    stop_buffer_pct: float = 0.3  # stop this % below final pullback low
    max_risk_pct: float = 10.0
    max_extended_pct: float = 5.0  # beyond this above the trigger = "Extended"
    account_size: float = 100_000.0
    risk_per_trade_pct: float = 1.0

    # ---- Footprint (institutional) -----------------------------------------
    insider_lookback_days: int = 90
    options_min_volume: int = 500
    options_vol_oi_ratio: float = 2.0
    options_max_dte: int = 60
    darkpool_days: int = 20
    footprint_top_n: int = 40  # deep-check only the top N setups

    # ---- Bull flags -----------------------------------------------------------
    flag_min_pole_pct: float = 15.0  # low-to-high advance of the flagpole
    flag_min_pole_bars: int = 3
    flag_max_pole_bars: int = 20
    flag_pole_volume_mult: float = 1.0  # avg vol during the pole vs prior 50-day avg
    flag_min_bars: int = 3  # length of the flag (consolidation after the pole top)
    flag_max_bars: int = 20
    flag_max_retrace_pct: float = 50.0  # flag low may give back at most this % of the pole
    flag_max_slope_pct: float = 0.3  # flag closes may rise at most this % per bar (flags drift flat/down)
    flag_volume_ratio_max: float = 0.9  # flag avg volume / pole avg volume
    flag_light_poke_keeps_flag: bool = True  # light-volume push above the flag that closes back inside = still Flagging

    # ---- Chart moving averages (display only; the scan rules don't use these) ----
    chart_ma1_show: bool = True
    chart_ma1_type: str = "EMA"
    chart_ma1_period: int = 21
    chart_ma2_show: bool = True
    chart_ma2_type: str = "SMA"
    chart_ma2_period: int = 50
    chart_ma3_show: bool = True
    chart_ma3_type: str = "SMA"
    chart_ma3_period: int = 100
    chart_ma4_show: bool = True
    chart_ma4_type: str = "SMA"
    chart_ma4_period: int = 200

    # ---- Other bullish patterns -------------------------------------------------
    pattern_max_dist_pct: float = 10.0  # list a forming pattern within this % of its trigger
    pattern_max_risk_pct: float = 15.0  # skip patterns whose stop is further than this
    pennant_max_range_pct: float = 85.0  # pause's 2nd-half range must be at most this % of its 1st half's
    pennant_volume_ratio_max: float = 1.0  # pause avg volume / flagpole avg volume (bull flags have their own)
    wedge_min_bars: int = 15
    wedge_max_bars: int = 60
    tri_min_bars: int = 15
    tri_max_bars: int = 60
    tri_flat_tol_pct: float = 1.5  # ascending-triangle tops within this % count as one level
    sym_min_bars: int = 15
    sym_max_bars: int = 60
    sym_max_width_pct: float = 65.0  # triangle width at the apex end must be at most this % of its starting width
    sym_min_prior_pct: float = 10.0  # advance required in the 40 bars before the triangle's top
    cup_min_bars: int = 30
    cup_max_bars: int = 150
    cup_min_depth_pct: float = 12.0
    cup_max_depth_pct: float = 40.0
    handle_max_bars: int = 25
    handle_max_depth_pct: float = 15.0
    ihs_max_bars: int = 120
    db_min_bars: int = 10
    db_max_bars: int = 60
    db_tol_pct: float = 4.0  # double-bottom lows within this %

    # ---- Sectors ------------------------------------------------------------
    include_industry_groups: bool = True
    benchmark: str = "SPY"
    confluence_top_sectors: int = 3  # Confluence tab: setups in the top N SPDR sectors

    @classmethod
    def load(cls) -> "ScanSettings":
        try:
            data = json.loads(SETTINGS_FILE.read_text())
            known = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in data.items() if k in known})
        except Exception:
            return cls()

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(asdict(self), indent=2))


# Human-readable labels + grouping for the Settings tab.
SETTING_GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    ("Universe & liquidity", [
        ("min_price", "Minimum price ($)"),
        ("min_avg_dollar_volume_m", "Min 50-day avg $ volume (millions)"),
        ("history_days", "History to download (calendar days)"),
        ("adr_period", "ADR% period (bars)"),
    ]),
    ("Initial impulse", [
        ("min_impulse_pct", "Minimum prior advance (%)"),
        ("impulse_max_days", "Advance must occur within (bars)"),
        ("impulse_volume_mult", "Advance volume vs 50-day avg (x)"),
    ]),
    ("Ceiling / base", [
        ("min_base_days", "Minimum base length (bars)"),
        ("max_base_days", "Maximum base length (bars)"),
        ("ceiling_zone_pct", "Ceiling zone width (%)"),
        ("min_ceiling_touches", "Minimum ceiling tests"),
    ]),
    ("Shallowing pullbacks", [
        ("swing_pct", "Swing reversal threshold (%)"),
        ("min_contractions", "Minimum contractions"),
        ("max_first_pullback_pct", "Max first pullback (%)"),
        ("max_final_pullback_pct", "Max final pullback (%)"),
        ("contraction_slack", "Allowed growth between pullbacks (x)"),
        ("tight_range_days", "Final coil window (bars)"),
    ]),
    ("Volume & trend", [
        ("dryup_ratio_max", "Max coil volume / 50-day avg"),
        ("ema_period", "Trend EMA period"),
        ("weekly_break_vol_mult", "Invalidating weekly volume (x 10wk avg)"),
        ("weekly_break_drop_pct", "Invalidating weekly drop (%)"),
        ("breakout_volume_mult", "Breakout volume (x 50-day avg)"),
    ]),
    ("Execution & risk", [
        ("max_dist_to_pivot_pct", "List if within (%) of ceiling"),
        ("buy_buffer_pct", "Buy trigger above ceiling (%)"),
        ("stop_buffer_pct", "Stop below final low (%)"),
        ("max_risk_pct", "Maximum stop distance (%)"),
        ("max_extended_pct", "Extended beyond trigger (%)"),
        ("account_size", "Account size ($)"),
        ("risk_per_trade_pct", "Risk per trade (% of account)"),
    ]),
    ("Institutional footprint", [
        ("insider_lookback_days", "Insider buying lookback (days)"),
        ("options_min_volume", "Unusual option: min contracts"),
        ("options_vol_oi_ratio", "Unusual option: volume / open interest"),
        ("options_max_dte", "Unusual option: max days to expiry"),
        ("darkpool_days", "Off-exchange lookback (trading days)"),
        ("footprint_top_n", "Deep-check top N setups"),
    ]),
    ("Bull flags", [
        ("flag_min_pole_pct", "Minimum flagpole advance (%)"),
        ("flag_min_pole_bars", "Flagpole: minimum bars"),
        ("flag_max_pole_bars", "Flagpole: maximum bars"),
        ("flag_pole_volume_mult", "Flagpole volume vs 50-day avg (x)"),
        ("flag_min_bars", "Flag: minimum bars"),
        ("flag_max_bars", "Flag: maximum bars"),
        ("flag_max_retrace_pct", "Flag: max retracement of pole (%)"),
        ("flag_max_slope_pct", "Flag: max upward drift (% per bar)"),
        ("flag_volume_ratio_max", "Flag volume / pole volume (max)"),
        ("flag_light_poke_keeps_flag", "Light-volume push above the flag keeps it Flagging"),
    ]),
    ("Chart moving averages", [
        ("chart_ma1_show", "Line 1 (orange): show"),
        ("chart_ma1_type", "Line 1: type"),
        ("chart_ma1_period", "Line 1: length (days)"),
        ("chart_ma2_show", "Line 2 (purple): show"),
        ("chart_ma2_type", "Line 2: type"),
        ("chart_ma2_period", "Line 2: length (days)"),
        ("chart_ma3_show", "Line 3 (teal): show"),
        ("chart_ma3_type", "Line 3: type"),
        ("chart_ma3_period", "Line 3: length (days)"),
        ("chart_ma4_show", "Line 4 (pink): show"),
        ("chart_ma4_type", "Line 4: type"),
        ("chart_ma4_period", "Line 4: length (days)"),
    ]),
    ("Other bullish patterns", [
        ("pattern_max_dist_pct", "List forming patterns within (% of trigger)"),
        ("pattern_max_risk_pct", "Maximum stop distance (%)"),
        ("pennant_max_range_pct", "Pennant: max range left vs. start of pause (%)"),
        ("pennant_volume_ratio_max", "Pennant: pause volume / pole volume (max)"),
        ("wedge_min_bars", "Falling wedge: minimum bars"),
        ("wedge_max_bars", "Falling wedge: maximum bars"),
        ("tri_min_bars", "Ascending triangle: minimum bars"),
        ("tri_max_bars", "Ascending triangle: maximum bars"),
        ("tri_flat_tol_pct", "Ascending triangle: flat-top tolerance (%)"),
        ("sym_min_bars", "Symmetrical triangle: minimum bars"),
        ("sym_max_bars", "Symmetrical triangle: maximum bars"),
        ("sym_max_width_pct", "Symmetrical triangle: max width left vs. start (%)"),
        ("sym_min_prior_pct", "Symmetrical triangle: prior advance (%)"),
        ("cup_min_bars", "Cup: minimum bars"),
        ("cup_max_bars", "Cup: maximum bars"),
        ("cup_min_depth_pct", "Cup: minimum depth (%)"),
        ("cup_max_depth_pct", "Cup: maximum depth (%)"),
        ("handle_max_bars", "Handle: maximum bars"),
        ("handle_max_depth_pct", "Handle: maximum depth (%)"),
        ("ihs_max_bars", "Inverse H&S: maximum bars"),
        ("db_min_bars", "Double bottom: minimum bars between lows"),
        ("db_max_bars", "Double bottom: maximum bars between lows"),
        ("db_tol_pct", "Double bottom: lows within (%)"),
    ]),
    ("Sectors", [
        ("include_industry_groups", "Include industry-group ETFs"),
        ("benchmark", "Benchmark ETF"),
        ("confluence_top_sectors", "Confluence: leading sectors to include"),
    ]),
]


# Settings shown as a drop-down: key -> (stored value, label) choices
SETTING_CHOICES = {f"chart_ma{i}_type": [("SMA", "Simple (SMA)"), ("EMA", "Exponential (EMA)"),
                                          ("WMA", "Weighted (WMA)"), ("HMA", "Hull (HMA)")] for i in range(1, 5)}


def chart_ma_lines(s: "ScanSettings") -> list[tuple[str, int]]:
    """The chart's visible moving averages as (type, period), in slot order; hidden slots are None."""
    out = []
    for i in range(1, 5):
        show = getattr(s, f"chart_ma{i}_show", False)
        kind = str(getattr(s, f"chart_ma{i}_type", "SMA")).upper()
        period = int(getattr(s, f"chart_ma{i}_period", 0) or 0)
        out.append((kind if kind in ("SMA", "EMA", "WMA", "HMA") else "SMA", period) if show and period >= 2 else None)
    return out


def adr_passes(s: "ScanSettings", adr: float) -> bool:
    """The header's ADR% filter: off = everything passes; on = ADR% within [adr_min, adr_max] (unknown ADR% hidden)."""
    if not s.adr_filter_on:
        return True
    if adr != adr:  # NaN
        return False
    lo, hi = sorted((float(s.adr_min), float(s.adr_max)))
    return lo <= adr <= hi
