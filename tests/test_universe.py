"""Run: python -m pytest tests"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import pytest

from pps import universe
from pps.sectors import sector_etf

PREAMBLE = ('iShares Russell 2000 ETF\n"Fund Holdings as of","Dec 03, 2026"\n"Inception Date","May 22, 2000"\n'
            '"Shares Outstanding","271,650,000.00"\n"Stock","-"\n"Bond","-"\n"Cash","-"\n"Other","-"\n\xa0\n')
HEADER = ('Ticker,Name,Sector,Asset Class,Market Value,Weight (%),Notional Value,Quantity,Price,Location,'
          'Exchange,Currency,FX Rate,Market Currency,Accrual Date\n')


def _row(t, name, sector, ac="Equity", ex="NASDAQ"):
    return (f'"{t}","{name}","{sector}","{ac}","1,000.00","0.10","1,000.00","10.00","12.34",'
            f'"United States","{ex}","USD","1.00","USD","-"\n')


def _file(extra_rows=()):
    rows = [_row(f"T{chr(65 + i // 26)}{chr(65 + i % 26)}", "X", "Industrials") for i in range(120)]
    return PREAMBLE + HEADER + "".join(rows) + "".join(extra_rows) + '\n"The content contained herein is owned..."\n'


def test_parse_ishares_holdings():
    text = _file([
        _row("GKOS", "GLAUKOS", "Health Care"),
        _row("MOG A", "MOOG INC CLASS A", "Industrials", ex="New York Stock Exchange Inc."),
        _row("FROG", "JFROG", "Communication"),
        _row("-", "NAVIGATOR GAS PLC", "Energy", ex="NO MARKET (E.G. UNLISTED)"),
        _row("P5N994", "Petrocorp Inc Escrow", "Energy", ex="Non-Nms Quotation Service (Nnqs)"),
        _row("XTSLA", "BLK CSH FND TREASURY SL AGENCY", "Cash and/or Derivatives", ac="Money Market"),
        _row("RTYZ6", "RUSSELL 2000 EMINI CME DEC 26", "Cash and/or Derivatives", ac="Futures"),
        _row("USD", "USD CASH", "Cash and/or Derivatives", ac="Cash"),
    ])
    out = universe.parse_ishares_holdings(text)
    assert out["GKOS"] == "Health Care"
    assert out["MOG-A"] == "Industrials"
    assert out["FROG"] == "Communication Services" and sector_etf(out["FROG"]) == "XLC"
    for bad in ("-", "P5N994", "XTSLA", "RTYZ6", "USD", "MOG A"):
        assert bad not in out
    assert len(out) == 123


def test_parse_rejects_wrong_file():
    with pytest.raises(RuntimeError):
        universe.parse_ishares_holdings("<!DOCTYPE html><html>not a csv</html>")
    with pytest.raises(RuntimeError):
        universe.parse_ishares_holdings(PREAMBLE + HEADER + _row("AAA", "A", "Energy"))


def test_russell_is_offered_and_never_falls_back_to_large_caps(monkeypatch, tmp_path):
    assert "Russell 2000" in universe.UNIVERSES and "Russell 2000" in universe.INDEXES
    monkeypatch.setattr(universe, "CACHE_DIR", tmp_path)

    def boom(*a, **k):
        raise ConnectionError("offline")
    monkeypatch.setattr(universe.requests, "get", boom)
    with pytest.raises(RuntimeError, match="Russell 2000"):
        universe.load_index("Russell 2000")
    # a cached copy is used when the download fails
    (tmp_path / "universe_Russell_2000.json").write_text('{"GKOS": "Health Care"}')
    assert universe.load_index("Russell 2000", max_age_days=0) == {"GKOS": "Health Care"}
