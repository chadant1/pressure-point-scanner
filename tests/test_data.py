import sys, pathlib, io
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pandas as pd, numpy as np
from pps.config import ScanSettings
from pps import data, sectors, scanner, footprint
from pps.demo import demo_universe, demo_etfs, random_stock


def test_split_both_layouts():
    a, b = random_stock(1), random_stock(2)
    by_ticker = pd.concat({"AAA": a, "BBB": b}, axis=1)              # (Ticker, Price)
    by_price = by_ticker.swaplevel(0, 1, axis=1).sort_index(axis=1)   # (Price, Ticker)
    for raw in (by_ticker, by_price):
        out = data._split(raw, ["AAA", "BBB"])
        assert set(out) == {"AAA", "BBB"} and list(out["AAA"].columns) == data.FIELDS
        assert np.allclose(out["BBB"]["Close"].values, b["Close"].values)


def test_sector_table():
    etfs = sectors.etf_universe(True)
    px = demo_etfs(list(etfs) + ["SPY"])
    tab = sectors.leadership_table(px, etfs, "SPY")
    assert len(tab) == len(etfs)
    for lab in sectors.TIMEFRAMES:
        assert tab[f"rank_{lab}"].min() == 1
    assert tab["Score"].is_monotonic_decreasing
    lines = sectors.relative_strength_lines(px, ["XLK", "SMH"], "SPY")
    assert abs(lines["XLK"].iloc[0] - 100) < 1e-9


def test_scan_demo():
    px, sec = demo_universe()
    res = scanner.scan(px, sec, ScanSettings())
    found = {r.ticker for r in res}
    assert {"DMOA", "DMOB", "DMOC"} <= found, found
    df = scanner.setups_to_frame(res)
    assert len(df) == len(res)


def test_finra_metrics():
    txt = "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market\n" + "\n".join(
        f"2026112{d}|BRK.B|600|0|1000|B,Q,N" for d in range(5)) + "\n"
    df = pd.read_csv(io.StringIO(txt), sep="|", dtype=str)
    fr = pd.DataFrame({"date": pd.to_datetime(df["Date"]), "sym": df["Symbol"].map(footprint._sym),
                       "short": pd.to_numeric(df["ShortVolume"]), "total": pd.to_numeric(df["TotalVolume"])})
    m = footprint.offexchange_metrics(fr, "BRK-B", None)
    assert abs(m["offex_short_ratio"] - 0.6) < 1e-9


FORM4 = b"""<?xml version="1.0"?><ownershipDocument>
<reportingOwner><reportingOwnerId><rptOwnerName>DOE JANE</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>1</isOfficer><officerTitle>CEO</officerTitle></reportingOwnerRelationship></reportingOwner>
<nonDerivativeTable>
<nonDerivativeTransaction><transactionDate><value>2026-11-20</value></transactionDate>
<transactionCoding><transactionFormType>4</transactionFormType><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>10000</value></transactionShares><transactionPricePerShare><value>50.5</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts></nonDerivativeTransaction>
<nonDerivativeTransaction><transactionDate><value>2026-11-21</value></transactionDate>
<transactionCoding><transactionFormType>4</transactionFormType><transactionCode>S</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>500</value></transactionShares><transactionPricePerShare><value>51</value></transactionPricePerShare></transactionAmounts></nonDerivativeTransaction>
</nonDerivativeTable></ownershipDocument>"""


def test_form4_parse():
    from datetime import date
    c = footprint.SecClient("test test@example.com")
    c._cik = {"ABC": 123}
    today = date.today().isoformat()

    class R:
        def __init__(self, content=None, js=None): self.content, self._js = content, js
        def json(self): return self._js
    calls = []
    def fake_get(url):
        calls.append(url)
        if "submissions" in url:
            return R(js={"filings": {"recent": {"form": ["4", "8-K"], "filingDate": [today, today],
                    "accessionNumber": ["0001-26-000001", "x"], "primaryDocument": ["xslF345X05/form4.xml", "y"]}}})
        return R(content=FORM4)
    c._get = fake_get
    buys = c.insider_buys("ABC")
    assert len(buys) == 1 and buys[0]["value"] == 505000 and buys[0]["title"] == "CEO"
    assert calls[1].endswith("/123/000126000001/form4.xml")


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("PASS", n)
