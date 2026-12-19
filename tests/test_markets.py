"""Run: python -m pytest tests"""
import os, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest

from pps import universe


@pytest.fixture
def fake_markets(monkeypatch):
    data = {"S&P 500": {"AAA": "Energy", "BBB": "Financials", "CCC": ""},
            "Russell 2000": {"BBB": "Industrials", "CCC": "Materials", "DDD": "Utilities"},
            "Nasdaq-100": {"EEE": "Information Technology"}}
    monkeypatch.setattr(universe, "load_universe", lambda name: dict(data[name]))
    return data


def test_union_lists_each_stock_once(fake_markets):
    got = universe.load_universes(["S&P 500", "Russell 2000", "Nasdaq-100"])
    assert set(got) == {"AAA", "BBB", "CCC", "DDD", "EEE"}


def test_first_sector_wins_but_blanks_are_filled(fake_markets):
    got = universe.load_universes(["S&P 500", "Russell 2000"])
    assert got["BBB"] == "Financials"  # first market's sector kept
    assert got["CCC"] == "Materials"  # blank in the first market, filled from the second


def test_single_market_is_unchanged_and_empty_selection_is_empty(fake_markets):
    assert universe.load_universes(["Nasdaq-100"]) == fake_markets["Nasdaq-100"]
    assert universe.load_universes([]) == {}


def test_label():
    assert universe.universe_label([]) == ""
    assert universe.universe_label(["S&P 500"]) == "S&P 500"
    assert universe.universe_label(["S&P 500", "Russell 2000"]) == "S&P 500 + Russell 2000"
    assert universe.universe_label(["a", "b", "c", "d"]) == "4 markets"


def test_saved_markets_round_trip_and_fall_back(tmp_path, monkeypatch):
    monkeypatch.setattr(universe, "MARKETS_FILE", tmp_path / "markets.json")
    assert universe.load_saved_markets() == universe.DEFAULT_MARKETS  # nothing saved yet
    universe.save_markets(["Russell 2000", "S&P 500"])
    assert universe.load_saved_markets() == ["S&P 500", "Russell 2000"]  # in menu order
    (tmp_path / "markets.json").write_text('["Gone Index"]')
    assert universe.load_saved_markets() == universe.DEFAULT_MARKETS  # unknown names ignored
    (tmp_path / "markets.json").write_text("not json")
    assert universe.load_saved_markets() == universe.DEFAULT_MARKETS


def test_market_picker_ticks_combinations_and_notifies():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from pps.ui.market_picker import MarketPicker

    p = MarketPicker(universe.MARKET_CHOICES, ["S&P 500"])
    seen = []
    p.changed.connect(seen.append)
    assert p.markets() == ["S&P 500"] and p.text() == "S&&P 500"  # & is doubled so Qt shows it literally
    p._boxes["Russell 2000"].setChecked(True)  # what a click on the checkbox does
    assert p.markets() == ["S&P 500", "Russell 2000"] and seen[-1] == p.markets()
    assert p.label() == "S&P 500 + Russell 2000"
    p.set_markets(["Nasdaq-100", "S&P 600 SmallCap"])  # a preset or a mirrored tab
    assert p.markets() == ["S&P 600 SmallCap", "Nasdaq-100"] and len(seen) == 2
    p.set_markets(["S&P 600 SmallCap", "Nasdaq-100"])  # unchanged: no signal
    assert len(seen) == 2
    p.set_markets(["S&P 500"], notify=False)  # mirroring another tab must not echo back
    assert len(seen) == 2 and p.markets() == ["S&P 500"]
    p.set_markets([])
    assert p.markets() == [] and p.text() == "Choose markets…"
    p.set_markets(["No Such Market"])
    assert p.markets() == []
    p.set_markets(p.items())
    assert len(p.markets()) == len(universe.MARKET_CHOICES)
