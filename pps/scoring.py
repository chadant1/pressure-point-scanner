"""P.S.I. (Pressure Score Index) gauge: 0-100 composite of the setup's quality.

    Impulse strength ............ 15
    Structure (tightening) ...... 25
    Volume behaviour ............ 20
    Proximity to trigger ........ 10
    Trend / EMA support ......... 10
    Relative strength ........... 10
    Institutional footprint ..... 10   (only after a Deep Check)
"""
from __future__ import annotations

import numpy as np

from .config import ScanSettings
from .pattern import Setup

MAX_POINTS = {
    "Impulse": 15, "Structure": 25, "Volume": 20, "Proximity": 10,
    "Trend": 10, "Rel. Strength": 10, "Footprint": 10,
}


def _c(x: float) -> float:
    return float(np.clip(x, 0.0, 1.0))


def score(st: Setup, s: ScanSettings) -> float:
    d = [c.depth_pct for c in st.contractions]
    comp = {}
    comp["Impulse"] = 10 * _c(st.impulse_pct / 60) + 5 * _c((st.impulse_vol_ratio - 1) / 1.0)

    mono = np.mean([b < a for a, b in zip(d, d[1:])]) if len(d) > 1 else 0
    tight = _c((s.max_final_pullback_pct - d[-1]) / max(1e-6, s.max_final_pullback_pct - 1))
    ratio = _c((d[0] / max(d[-1], 0.5) - 1) / 3)
    comp["Structure"] = 5 * _c(len(d) / 4) + 8 * mono + 8 * tight + 4 * ratio

    comp["Volume"] = (10 * _c((1.0 - st.dryup_ratio) / 0.6)
                      + 5 * st.contraction_vol_trend
                      + 5 * _c((st.updown_vol_ratio - 0.8) / 0.8))

    if st.stage in ("Breakout", "Extended", "Failed"):
        prox = 1.0 if st.stage == "Breakout" else (0.4 if st.stage == "Extended" else 0.0)
    else:
        prox = _c(1 - st.dist_to_trigger_pct / max(s.max_dist_to_pivot_pct, 1e-6))
    comp["Proximity"] = 10 * prox

    comp["Trend"] = 4 * st.above_ema + 3 * st.ema_rising + 1.5 * st.above_sma50 + 1.5 * st.sma50_rising
    comp["Rel. Strength"] = 10 * _c(st.rs_rating / 100)
    comp["Footprint"] = footprint_points(st.footprint)

    st.components = {k: round(float(v), 1) for k, v in comp.items()}
    st.psi = round(float(sum(comp.values())), 1)
    return st.psi


def footprint_points(fp: dict) -> float:
    if not fp:
        return 0.0
    pts = 0.0
    if fp.get("insider_buys", 0) > 0:
        pts += 4 if fp.get("insider_buy_value", 0) >= 250_000 else 3
    if fp.get("unusual_calls", 0) > 0:
        pts += 2
        if fp.get("call_put_ratio", 0) >= 2:
            pts += 1
    dp = fp.get("offex_short_ratio")
    if dp is not None and dp == dp:  # not NaN
        if dp >= 0.50:
            pts += 3
        elif dp >= 0.45:
            pts += 1.5
    return min(10.0, pts)
