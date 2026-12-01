"""Run: python -m pytest tests  (or python tests/test_pattern.py)"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from pps.config import ScanSettings
from pps.demo import pressure_point, random_stock
from pps.pattern import detect
from pps.scoring import score

S = ScanSettings()


def test_classic_coil_detected():
    for seed in range(5):
        st, why = detect(pressure_point(seed=seed, depths=(15, 8, 3)), S, "T")
        assert st is not None, why
        assert st.stage in ("Coiled", "Forming")
        d = [c.depth_pct for c in st.contractions]
        assert d[0] > d[-1] and d[-1] <= S.max_final_pullback_pct
        assert st.stop < st.price < st.buy_trigger * 1.01
        assert st.risk_pct <= S.max_risk_pct


def test_breakout_detected():
    for seed in range(5):
        st, why = detect(pressure_point(seed=seed, depths=(12, 6, 2.5), ceiling=45, breakout=True), S, "T")
        assert st is not None, why
        assert st.stage in ("Breakout", "Extended")
        assert st.breakout_vol_ratio and st.breakout_vol_ratio > 1.5


def test_widening_pullbacks_rejected_or_reset():
    for seed in range(5):
        st, _ = detect(pressure_point(seed=seed, depths=(5, 15, 25)), S, "T")
        assert st is None


def test_long_past_breakout_not_listed():
    for seed in range(5):
        st, _ = detect(pressure_point(seed=seed, depths=(15, 8, 3), extra_bars=10), S, "T")
        assert st is None


def test_random_walks_rarely_match():
    hits = sum(detect(random_stock(seed=i, drift=0.001), S, "R")[0] is not None for i in range(300))
    assert hits <= 6


def test_score_range():
    st, _ = detect(pressure_point(seed=1), S, "T")
    st.rs_rating = 90
    p = score(st, S)
    assert 50 <= p <= 100 and st.components["Footprint"] == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("PASS", name)
