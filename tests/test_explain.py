"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from pps.patterns import KINDS
from pps.config import ScanSettings
from pps.demo import demo_etfs, demo_universe
from pps.explain import explain
from pps.sectors import etf_universe, leadership_table

S = ScanSettings()


def test_explain_flag_and_universes():
    px, sec = demo_universe()
    tab = leadership_table(demo_etfs(list(etf_universe(True)) + ["SPY"]), etf_universe(True), "SPY")
    rep = explain("FLGA", px["FLGA"], S, memberships={"S&P 500": False, "S&P 600 SmallCap": True}, watchlist=False,
                  sector=sec["FLGA"], last_universe="S&P 500", in_last_scan=False, universe_prices=px,
                  sector_table=tab, top_n=11)
    titles = [x.title for x in rep.sections]
    assert titles == ["Scan universes", "Stock", "Pressure point", "Bull flag", "Other bullish patterns",
                      "Candle bodies (no wicks)", "Sector & confluence"]
    uni = rep.sections[0]
    assert "S&P 600 SmallCap" in uni.verdict and uni.good
    assert any(r.startswith("Last scan") and ok is False for ok, r, _ in uni.steps)
    assert rep.flag is not None and rep.sections[3].good
    assert len(rep.sections[4].steps) == len(KINDS)
    assert rep.sections[5].good  # the synthetic flag also shows up on bodies
    assert rep.sections[6].good and "Confluence" in rep.sections[6].verdict


def test_explain_rejection_and_missing_data():
    px, sec = demo_universe()
    rep = explain("RND01", px["RND01"], S, memberships={"S&P 500": False}, watchlist=False, sector=sec["RND01"])
    assert rep.sections[2].verdict.startswith("No:") and any(ok is False for ok, _, _ in rep.sections[2].steps)
    assert "Watchlist" in rep.sections[0].verdict
    rep = explain("NOPE", None, S)
    assert rep.sections[-1].good is False


def test_explain_other_patterns():
    px, sec = demo_universe()
    rep = explain("CUPH", px["CUPH"], S, sector=sec["CUPH"])
    other = next(x for x in rep.sections if x.title == "Other bullish patterns")
    assert "cup" in rep.patterns and "Cup & Handle" in other.verdict
    assert any(ok is False and detail for ok, _, detail in other.steps)  # reasons for the ones not found
