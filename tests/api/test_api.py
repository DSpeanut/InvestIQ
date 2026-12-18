from datetime import date

import pytest
from fastapi.testclient import TestClient

from investiq.core.storage.duckdb_store import ManifestStore
from investiq.core.storage.market_store import MarketStore


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "t.duckdb"
    ManifestStore(path).con.close()
    with MarketStore(path) as m:
        m.save("security_master", [
            {"ticker": "AAA", "name": "Aaa Inc", "sector": "Tech", "gics_sector": "Information Technology", "kind": "equity"},
            {"ticker": "XLK", "name": "XLK", "sector": None, "gics_sector": None, "kind": "benchmark"},
            {"ticker": "SPY", "name": "SPY", "sector": None, "gics_sector": None, "kind": "benchmark"}], "t")
        bars = lambda t, cs: [{"ticker": t, "date": date(2026, 12, 15 + i), "open": c, "high": c, "low": c, "close": c, "volume": 5} for i, c in enumerate(cs)]
        m.save("prices_daily", bars("AAA", [100, 110]) + bars("XLK", [50, 55]) + bars("SPY", [10, 10]), "t")
        m.save("market_snapshot", [{"ticker": "AAA", "as_of": date(2026, 12, 16), "price": 110.0, "market_cap": float("nan")}], "t")
        m.con.execute("INSERT INTO derived_metrics VALUES ('AAA','net_margin',2026,'FY',0.30,'f',[]),('AAA','net_margin',2025,'FY',0.25,'f',[]),"
                      "('AAA','net_margin',2026,'Q3',0.28,'f',[])")
    monkeypatch.setattr("investiq.api.main.DB_PATH", path)
    from investiq.api.main import app
    return TestClient(app)


def test_tickers_and_company_overview(client):
    assert client.get("/api/tickers").json()[0]["ticker"] == "AAA"
    body = client.get("/api/company/aaa").json()                         # lower case is accepted
    assert body["period"] == {"fy": 2026, "fp": "FY"} and body["etf"] == "XLK"
    card = next(c for c in body["cards"] if c["key"] == "net_margin")
    assert card["value"] == 0.30 and card["change"] == pytest.approx(0.05)
    assert [h["label"] for h in card["history"]] == ["Q3 FY2026"]       # quarterly points only, for the sparkline
    assert body["snapshot"]["market_cap"] is None                        # NaN becomes null, not invalid JSON
    assert next(c for c in body["cards"] if c["key"] == "gross_margin")["value"] is None


def test_choosing_a_period(client):
    body = client.get("/api/company/AAA", params={"fy": 2026, "fp": "Q3"}).json()
    assert body["period"] == {"fy": 2026, "fp": "Q3"}


def test_prices_and_empty_sections(client):
    p = client.get("/api/company/AAA/prices").json()
    assert len(p["bars"]) == 2 and p["bars"][0]["date"].startswith("2026-12-15")
    assert {r["ticker"] for r in p["rebased"]} == {"AAA", "XLK", "SPY"}
    for path in ("market", "filings", "ownership"):
        assert client.get(f"/api/company/AAA/{path}").status_code == 200
    assert client.get("/api/company/AAA/sentiment").json()["available"] is False


def test_unknown_ticker_and_benchmarks_are_404(client):
    assert client.get("/api/company/ZZZZ").status_code == 404
    assert client.get("/api/company/SPY").status_code == 404


def test_chat_passes_the_question_to_the_agent(client, monkeypatch):
    seen = {}
    monkeypatch.setattr("investiq.api.main.agent.answer", lambda t, q, h: seen.update(t=t, q=q, h=h) or "reply")
    r = client.post("/api/chat", json={"ticker": "aaa", "question": "hi", "history": [{"role": "user", "content": "x"}]}).json()
    assert r["answer"] == "reply" and seen == {"t": "AAA", "q": "hi", "h": [{"role": "user", "content": "x"}]}


def test_chat_answers_politely_when_the_agent_is_not_configured(client):
    r = client.post("/api/chat", json={"ticker": "aaa", "question": "hi"})
    assert r.status_code == 200 and "agent is not" in r.json()["answer"].lower()
