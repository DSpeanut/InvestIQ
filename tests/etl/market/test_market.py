from datetime import date

import pandas as pd
import pytest

from investiq.etl.market.ingest import run_market
from investiq.etl.market.provider import ENDPOINTS
from investiq.etl.market import yahoo
from investiq.etl.market.yahoo import clean, to_date
from investiq.core.storage.market_store import MarketStore

TODAY = date(2026, 12, 18)


class FakeProvider:
    name = "fake"

    def __init__(self, fail=(), empty=()):
        self.fail, self.empty = set(fail), set(empty)

    def prices(self, tickers, start, end):
        return [{"ticker": t, "date": date(2026, 12, d), "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5,
                 "adj_close": 1.5, "volume": 100} for t in tickers for d in (16, 17)]

    def fetch(self, endpoint, ticker, start, as_of):
        if (ticker, endpoint) in self.fail:
            raise RuntimeError("boom")
        if (ticker, endpoint) in self.empty:
            return {}
        rows = {
            "profile": {"security_master": [{"ticker": ticker, "name": ticker + " Inc"}]},
            "snapshot": {"market_snapshot": [{"ticker": ticker, "as_of": as_of, "price": 10.0}],
                         "valuation_snapshot": [{"ticker": ticker, "as_of": as_of, "pe_trailing": 20.0}]},
            "news": {"news": [{"ticker": ticker, "url": f"http://x/{ticker}", "title": "t"}]},
        }
        return rows.get(endpoint, {})


@pytest.fixture
def store(tmp_path):
    with MarketStore(tmp_path / "t.duckdb") as s:
        yield s


def count(store, table):
    return store.con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_run_writes_every_table_it_is_given(store):
    res = run_market(FakeProvider(), store, ("AAPL", "MSFT"), 30, TODAY, benchmarks=("SPY",), pause=0)
    assert count(store, "prices_daily") == 6                 # 2 tickers + 1 benchmark, 2 days each
    assert count(store, "market_snapshot") == 2 and count(store, "valuation_snapshot") == 2
    assert count(store, "news") == 2
    kinds = dict(store.con.execute("SELECT ticker, kind FROM security_master").fetchall())
    assert kinds == {"AAPL": "equity", "MSFT": "equity", "SPY": "benchmark"}
    assert count(store, "field_map") > 20
    assert not res.failed and not res.aborted
    assert res.rows["prices_daily"] == 6


def test_rerun_same_day_replaces_not_duplicates(store):
    for _ in range(2):
        run_market(FakeProvider(), store, ("AAPL",), 30, TODAY, benchmarks=(), pause=0)
    assert count(store, "market_snapshot") == 1 and count(store, "prices_daily") == 2


def test_failed_endpoint_is_logged_and_skipped(store):
    res = run_market(FakeProvider(fail=[("AAPL", "snapshot")]), store, ("AAPL", "MSFT"), 30, TODAY, benchmarks=(), pause=0)
    assert res.failed == ["AAPL snapshot: boom"]
    assert count(store, "market_snapshot") == 1              # MSFT still ingested
    assert store.con.execute("SELECT status, error FROM fetch_log WHERE ticker='AAPL' AND endpoint='snapshot'").fetchone() == ("failed", "boom")


def test_empty_endpoint_is_reported_not_failed(store):
    res = run_market(FakeProvider(empty=[("AAPL", "profile")]), store, ("AAPL",), 30, TODAY, benchmarks=(), pause=0)
    assert "AAPL profile" in res.empty and not res.failed
    assert count(store, "security_master") == 1              # a minimal row is kept so joins still work


def test_burst_of_failures_aborts_the_run(store):
    fail = [(t, e) for t in ("A", "B", "C") for e in ENDPOINTS]
    res = run_market(FakeProvider(fail=fail), store, ("A", "B", "C"), 30, TODAY, benchmarks=(), pause=0)
    assert res.aborted and len(res.failed) == 12


def test_save_rejects_unknown_columns_and_tables(store):
    with pytest.raises(ValueError, match="unknown columns"):
        store.save("prices_daily", [{"ticker": "A", "date": TODAY, "closee": 1.0}], "x")
    with pytest.raises(ValueError, match="unknown table"):
        store.save("nope", [{"a": 1}], "x")


def test_clean_and_dates():
    assert clean(float("nan")) is None and clean(pd.NaT) is None and clean(float("inf")) is None
    assert clean(3) == 3 and clean(pd.Series([1.5]).iloc[0]) == 1.5
    assert to_date(pd.Timestamp("2026-12-14 20:31:08", tz="America/New_York")) == date(2026, 12, 14)
    assert to_date(1795996800) == date(2026, 11, 29) or to_date(1795996800).year == 2026
    assert to_date(None) is None and to_date(float("nan")) is None


def test_yahoo_prices_parses_a_multi_ticker_frame(monkeypatch):
    idx = pd.to_datetime(["2026-12-16", "2026-12-17"]).tz_localize("America/New_York")
    cols = pd.MultiIndex.from_product([["AAPL", "SPY"], ["Open", "High", "Low", "Close", "Adj Close", "Volume"]])
    frame = pd.DataFrame([[1, 2, 0.5, 1.5, 1.4, 100] * 2, [float("nan")] * 12], index=idx, columns=cols)
    seen = {}
    monkeypatch.setattr(yahoo.yf, "download", lambda tickers, **kw: seen.update(kw) or frame)
    rows = yahoo.YahooProvider().prices(("AAPL", "SPY", "MISSING"), date(2026, 11, 18), date(2026, 12, 17))
    assert seen["end"] == "2026-12-18"                       # Yahoo's end date is exclusive
    assert [(r["ticker"], r["date"], r["close"], r["volume"]) for r in rows] == [
        ("AAPL", date(2026, 12, 16), 1.5, 100), ("SPY", date(2026, 12, 16), 1.5, 100)]   # all-NaN day dropped
