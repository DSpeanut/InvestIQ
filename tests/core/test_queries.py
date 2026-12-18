from datetime import date

import pytest

from investiq.api.services import format as fmt
from investiq.core import queries as data
from investiq.core.storage.duckdb_store import ManifestStore
from investiq.core.storage.market_store import MarketStore


@pytest.fixture
def con(tmp_path):
    path = tmp_path / "t.duckdb"
    ManifestStore(path).con.close()                      # creates the filings tables
    with MarketStore(path) as m:
        m.save("security_master", [{"ticker": "AAA", "name": "Aaa Inc", "gics_sector": "Financials", "kind": "equity"},
                                   {"ticker": "XLF", "name": "XLF", "gics_sector": None, "kind": "benchmark"},
                                   {"ticker": "SPY", "name": "SPY", "gics_sector": None, "kind": "benchmark"}], "t")
        bars = lambda t, closes: [{"ticker": t, "date": date(2026, 12, 15 + i), "close": c} for i, c in enumerate(closes)]
        m.save("prices_daily", bars("AAA", [100, 110, 121]) + bars("XLF", [50, 50, 55]) + bars("SPY", [10, 10, 10]), "t")
        m.save("market_snapshot", [{"ticker": "AAA", "as_of": date(2026, 12, 17), "price": 121.0}], "t")
        m.save("market_snapshot", [{"ticker": "AAA", "as_of": date(2026, 12, 16), "price": 999.0}], "t")   # older: ignored
        m.con.execute("INSERT INTO derived_metrics VALUES ('AAA','net_margin',2025,'Q4',0.2,'f',[]),"
                      "('AAA','net_margin',2026,'FY',0.3,'f',[]),('AAA','net_margin',2026,'Q3',0.25,'f',[]),"
                      "('AAA','net_margin',2026,'Q4',0.28,'f',[])")
    c = data.connect(path)
    yield c
    c.close()


def test_periods_newest_first_with_full_year_ahead_of_quarters(con):
    assert data.periods(con, "AAA") == [(2026, "FY"), (2026, "Q4"), (2026, "Q3"), (2025, "Q4")]


def test_metrics_for_one_period(con):
    assert data.metrics(con, "AAA", 2026, "FY") == {"net_margin": 0.3}
    assert data.metrics(con, "AAA", 2024, "FY") == {}


def test_snapshot_uses_latest_as_of_and_day_change(con):
    s = data.snapshot(con, "AAA")
    assert s["price"] == 121.0 and s["day_change"] == pytest.approx(0.10)


def test_rebased_prices_start_at_100_for_stock_sector_etf_and_spy(con):
    df = data.rebased_prices(con, "AAA")
    first = df[df.date == df.date.min()]
    assert set(first.ticker) == {"AAA", "XLF", "SPY"} and (first.indexed == 100).all()
    assert df[(df.ticker == "AAA") & (df.date == df.date.max())].indexed.iloc[0] == pytest.approx(121)
    assert data.period_returns(con, "AAA")["XLF"] == pytest.approx(0.10)


def test_empty_tables_give_empty_results_not_errors(con):
    assert data.consensus(con, "AAA").empty and data.news(con, "AAA").empty and data.events(con, "AAA").empty
    assert data.ten_q_count(con, "AAA") == 0 and data.peer_valuation(con, "AAA")["n"] == 0


def test_formatting_handles_missing_values():
    assert fmt.money(136_056_000_000) == "$136.1B" and fmt.money(None) == fmt.DASH and fmt.money(float("nan")) == fmt.DASH
    assert fmt.pct(0.151) == "15.1%" and fmt.pct(0.0285, 2, signed=True) == "+2.85%" and fmt.pp(0.012) == "+1.2 pp"
    assert fmt.mult(32.04) == "32.0x" and fmt.price(338.18) == "$338.18" and fmt.count(None) == fmt.DASH
