import json
from datetime import date

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from investiq.agent.deps import Deps
from investiq.agent.graph import build_graph
from investiq.agent.skills.loader import load_skills
from investiq.agent.tools.data import make_data_tools
from investiq.agent.tools.registry import default_registry
from investiq.core.storage.duckdb_store import ManifestStore
from investiq.core.storage.market_store import MarketStore
from tests.agent.fakes import fn_chat, tool_call
from tests.agent.stubs import make_deps
from tests.agent.test_graph import plan_json


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "t.duckdb"
    ManifestStore(path).con.close()
    with MarketStore(path) as m:
        m.save("security_master", [
            {"ticker": "AAPL", "name": "Apple", "sector": "Tech", "gics_sector": "Information Technology", "kind": "equity"},
            {"ticker": "MSFT", "name": "Microsoft", "sector": "Tech", "gics_sector": "Information Technology", "kind": "equity"},
            {"ticker": "JPM", "name": "JPMorgan", "sector": "Banks", "gics_sector": "Financials", "kind": "equity"},
            {"ticker": "XLK", "name": "XLK", "sector": None, "gics_sector": None, "kind": "benchmark"},
            {"ticker": "SPY", "name": "SPY", "sector": None, "gics_sector": None, "kind": "benchmark"}], "t")
        bars = lambda t, cs: [{"ticker": t, "date": date(2026, 12, 15 + i), "open": c, "high": c, "low": c, "close": c, "volume": 5} for i, c in enumerate(cs)]
        m.save("prices_daily", bars("AAPL", [100, 110]) + bars("XLK", [50, 55]) + bars("SPY", [10, 10]), "t")
        m.save("market_snapshot", [{"ticker": "AAPL", "as_of": date(2026, 12, 16), "price": 110.0, "market_cap": 3.4e12}], "t")
        m.save("valuation_snapshot", [{"ticker": "AAPL", "as_of": date(2026, 12, 16), "pe_forward": 30.0, "ps": 9.0},
                                      {"ticker": "MSFT", "as_of": date(2026, 12, 16), "pe_forward": 25.0, "ps": 11.0}], "t")
        m.con.execute("INSERT INTO derived_metrics VALUES ('AAPL','net_margin',2026,'FY',0.30,'ni / rev',['0001']),"
                      "('AAPL','net_margin',2025,'FY',0.25,'ni / rev',['0002']),('AAPL','net_margin',2026,'Q3',0.28,'ni / rev',['0003']),"
                      "('AAPL','revenue',2026,'FY',4.0e11,'revenue',['0001']),('JPM','net_income_growth_yoy',2026,'FY',0.1,'f',['0009'])")
    return path


@pytest.fixture
def tools(db):
    return {t.name: t for t in make_data_tools(lambda: db)}


def test_sql_metrics_defaults_to_latest_period_and_gives_history_and_sources(tools):
    out = tools["sql_metrics"].invoke({"ticker": "aapl"})
    assert out["period"] == "FY 2026" and out["metrics"]["net_margin"] == 0.30 and out["metrics"]["revenue"] == 4.0e11
    assert out["source_filings"] == ["0001"] and out["formulas"]["net_margin"] == "ni / rev"
    assert [h["value"] for h in out["history"]["net_margin"]] == [0.25, 0.30]          # full-year history only
    assert out["available_periods"][0] == "FY 2026"


def test_sql_metrics_other_period_and_missing_period(tools):
    q3 = tools["sql_metrics"].invoke({"ticker": "AAPL", "fiscal_year": 2026, "fiscal_period": "Q3"})
    assert q3["metrics"] == {"net_margin": 0.28}
    none = tools["sql_metrics"].invoke({"ticker": "AAPL", "fiscal_year": 2020, "fiscal_period": "FY"})
    assert "No metrics" in none["error"] and none["available_periods"]


def test_bank_without_margins_returns_what_exists(tools):
    assert set(tools["sql_metrics"].invoke({"ticker": "JPM"})["metrics"]) == {"net_income_growth_yoy"}


def test_unknown_ticker_and_missing_database_are_errors_not_exceptions(tools, tmp_path):
    assert "not in the watchlist" in tools["sql_metrics"].invoke({"ticker": "ZZZZ"})["error"]
    assert "not in the watchlist" in tools["market"].invoke({"ticker": "SPY"})["error"]       # benchmarks are not companies
    gone = {t.name: t for t in make_data_tools(lambda: tmp_path / "nope.duckdb")}
    assert "not found" in gone["market"].invoke({"ticker": "AAPL"})["error"]


def test_market_and_peers(tools):
    m = tools["market"].invoke({"ticker": "AAPL"})
    assert m["as_of"] == "2026-12-16" and m["snapshot"]["price"] == 110.0 and m["sector_etf"] == "XLK"
    assert m["returns_over_window"]["AAPL"] == pytest.approx(0.10) and m["returns_over_window"]["SPY"] == 0
    assert m["consensus"] == [] and m["snapshot"]["day_change"] == pytest.approx(0.10)
    p = tools["peers"].invoke({"ticker": "AAPL"})
    assert p["peer_median_pe_forward"] == 25.0 and p["own_pe_forward"] == 30.0 and p["peer_count"] == 1


def test_results_are_plain_json(tools):
    for name in ("sql_metrics", "market", "peers"):
        json.dumps(tools[name].invoke({"ticker": "AAPL"}), allow_nan=False)           # no NaN, numpy or datetime objects


def test_real_skills_pass_the_registry_check_with_real_tools(db):
    default_registry(lambda: db).check_skills(load_skills())


def test_both_real_skills_run_end_to_end_on_the_database(db):
    def skill(messages):
        system = messages[0].content
        has_result = any(isinstance(m, ToolMessage) for m in messages)
        if "Use the `calc` tool" in system:
            return AIMessage("DONE")
        if "Output template" in system:                                                  # company_snapshot write step
            assert "sql_metrics:" in system and "market:" in system                     # both data tools ran before the write step (their ids depend on timing)
            return "- Net margin was 30% in FY 2026 [t1]\n- Price is 110.00 [t2]\n\nSolid."
        return AIMessage("- Peers trade at 25x forward earnings [t1]\n\nCheaper than Apple at 30x.") if has_result else tool_call("peers", {"ticker": "AAPL"})
    synth = lambda m: "Apple earned a 30% net margin in FY 2026 [t1]; peers trade at 25x forward earnings [t3]."
    models = {"router": fn_chat(lambda m: plan_json([("company_snapshot", "AAPL", "Snapshot"), ("general_qa", "AAPL", "How do peers value it?")])),
              "skill": fn_chat(skill), "synthesize": fn_chat(synth)}
    deps = make_deps(models)
    deps.registry = default_registry(lambda: db)
    out = build_graph(deps).invoke({"ticker": "AAPL", "question": "Overview and peers?", "history": []})
    assert out["guardrail_report"]["outcome"] == "passed", out["guardrail_report"]
    snap = next(r for r in out["records"] if r.skill == "company_snapshot")
    assert snap.status == "ok", snap.error
    assert {t.tool for t in snap.tool_calls} == {"sql_metrics", "market"}
    assert next(r for r in out["records"] if r.skill == "general_qa").tool_calls[0].tool == "peers"
