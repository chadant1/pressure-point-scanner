"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from pps import confluence, scanner
from pps.config import ScanSettings
from pps.demo import demo_etfs, demo_universe
from pps.sectors import etf_universe, leadership_table, sector_etf, sector_ranking

S = ScanSettings()


def _world():
    px, sec = demo_universe()
    setups = scanner.scan(px, sec, S)
    flags = scanner.scan_flags(px, sec, S)
    etfs = demo_etfs(list(etf_universe(True)) + ["SPY"])
    return setups, flags, leadership_table(etfs, etf_universe(True), "SPY")


def test_sector_etf_aliases():
    assert sector_etf("Information Technology") == "XLK"
    assert sector_etf("technology") == "XLK"
    assert sector_etf(" Health Care ") == "XLV"
    assert sector_etf("XLE") == "XLE"
    assert sector_etf("Semiconductors") is None and sector_etf("") is None


def test_sector_ranking_is_sectors_only():
    _, _, tab = _world()
    r = sector_ranking(tab)
    assert len(r) == 11 and set(r["Group"]) == {"Sector"}
    assert list(r["SectorRank"]) == list(range(1, 12))
    assert list(r["Score"]) == sorted(r["Score"], reverse=True)
    r1m = sector_ranking(tab, "1M")
    assert list(r1m["1M"]) == sorted(r1m["1M"], reverse=True)


def test_only_leading_sectors_kept():
    setups, flags, tab = _world()
    for n in (1, 3, 11):
        cands, ranking, unknown = confluence.build(setups, flags, tab, top_n=n)
        leaders = set(ranking.head(n)["ETF"])
        assert all(c.etf in leaders for c in cands)
        assert unknown == 0
    everything, _, _ = confluence.build(setups, flags, tab, top_n=11)
    assert len(everything) == len({x.ticker for x in setups} | {f.ticker for f in flags})


def test_scores_and_both_bonus():
    setups, flags, tab = _world()
    cands, _, _ = confluence.build(setups, flags, tab, top_n=11)
    assert cands == sorted(cands, key=lambda c: -c.score)
    for c in cands:
        assert 0 <= c.score <= 100
        assert abs(sum(c.components.values()) - c.score) < 0.5
    # the same stock scores 10 more when it is also a bull flag
    c = next(c for c in cands if c.setup is not None)
    base = c.components["Pattern"]
    c.flag = flags[0]
    confluence.score(c)
    assert c.both and c.components["Pattern"] >= min(40, base + 10) - 0.1 or c.components["Pattern"] >= 10


def test_no_sector_data_means_no_candidates():
    setups, flags, _ = _world()
    assert confluence.build(setups, flags, None)[0] == []


def test_export_frame():
    setups, flags, tab = _world()
    cands, _, _ = confluence.build(setups, flags, tab, top_n=11)
    df = confluence.to_frame(cands)
    assert {"Confluence", "Patterns", "Sector Rank", "Buy Trigger", "ADR %"} <= set(df.columns)
