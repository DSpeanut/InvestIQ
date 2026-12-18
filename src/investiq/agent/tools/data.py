"""Read-only data tools over the DuckDB file: sql_metrics, market, peers.

Each call opens the database read-only and closes it again. Fixed queries only: the model never writes SQL.
Every result carries the period or as-of date, so answers can state them."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import pandas as pd
from langchain_core.tools import BaseTool, StructuredTool

from investiq.core import queries as q
from investiq.core.config import duckdb_path

CARD_METRICS = ("revenue_growth_yoy", "gross_margin", "operating_margin", "net_margin", "free_cash_flow", "debt_to_equity")
HISTORY_POINTS = 5


def jsonable(obj):
    """numpy, pandas, dates and NaN -> plain JSON values."""
    text = pd.Series([obj], dtype=object).to_json(orient="values", date_format="iso", date_unit="s")
    return json.loads(text.replace("T00:00:00", ""))[0]


def records(df: pd.DataFrame, limit: int | None = None) -> list[dict]:
    text = (df.head(limit) if limit else df).to_json(orient="records", date_format="iso", date_unit="s")
    return json.loads(text.replace("T00:00:00", ""))


def make_data_tools(db_path: Callable[[], Path] = duckdb_path) -> list[BaseTool]:
    def open_db(ticker: str):
        path = db_path()
        if not Path(path).exists():
            return None, {"error": "The database was not found. The ingestion has not been run."}
        con = q.connect(path)
        if not con.execute("SELECT 1 FROM security_master WHERE ticker=? AND kind='equity'", [ticker.upper()]).fetchone():
            con.close()
            return None, {"error": f"{ticker.upper()} is not in the watchlist data."}
        return con, None

    def sql_metrics(ticker: str, fiscal_year: int | None = None, fiscal_period: str | None = None) -> dict:
        """Financial metrics from the company's SEC filings (10-K and 10-Q), for ONE fiscal period, plus the recent history of
        the headline metrics. Defaults to the latest period. fiscal_period is FY, Q1, Q2, Q3 or Q4. Values are fractions
        (0.15 means 15%) except free_cash_flow and the other money items, which are US dollars, and debt_to_equity, a multiple.
        Metric keys include revenue, net_income, gross_margin, operating_margin, net_margin, revenue_growth_yoy,
        eps_diluted_growth_yoy, free_cash_flow, operating_cash_flow, capex, debt_to_equity, current_ratio, roe.
        Banks and some others lack revenue and margin metrics; then they are simply absent."""
        ticker = ticker.upper()
        con, err = open_db(ticker)
        if err:
            return err
        try:
            available = q.periods(con, ticker)
            if not available:
                return {"ticker": ticker, "error": "No financial metrics have been computed for this company."}
            fy, fp = (fiscal_year, fiscal_period) if fiscal_year and fiscal_period else available[0]
            rows = con.execute("SELECT metric_key, value, formula, source_accessions FROM derived_metrics "
                               "WHERE ticker=? AND fiscal_year=? AND fiscal_period=? ORDER BY metric_key", [ticker, fy, fp]).fetchall()
            if not rows:
                return {"ticker": ticker, "error": f"No metrics for {fp} {fy}.", "available_periods": [f"{p} {y}" for y, p in available[:8]]}
            history = {}
            for key in CARD_METRICS:
                h = q.metric_history(con, ticker, key)
                if not h.empty:
                    h = h[h["fiscal_period"] == fp].tail(HISTORY_POINTS) if fp == "FY" else h.tail(HISTORY_POINTS)
                    history[key] = [{"period": f"{r.fiscal_period} {r.fiscal_year}", "value": r.value} for r in h.itertuples()]
            return jsonable({
                "ticker": ticker, "period": f"{fp} {fy}", "fiscal_year": fy, "fiscal_period": fp,
                "metrics": {k: v for k, v, _, _ in rows}, "formulas": {k: f for k, _, f, _ in rows},
                "source_filings": sorted({a for _, _, _, accs in rows for a in (accs or [])}),
                "history": history, "available_periods": [f"{p} {y}" for y, p in available[:8]],
            })
        finally:
            con.close()

    def market(ticker: str) -> dict:
        """Market data for one company from Yahoo Finance (a stand-in for a licensed feed): latest price and valuation
        (market_cap, pe_trailing, pe_forward, ps, pb, ev_ebitda, dividend_yield, beta, 52-week range, short interest, analyst
        price target), return over the ingested window versus its sector ETF and SPY (fractions), consensus estimates and
        recent revisions, the last quarters' earnings surprises, analyst rating counts and the latest analyst actions.
        Everything is as of the date in `as_of`. Valuation ratios and prices are not from filings."""
        ticker = ticker.upper()
        con, err = open_db(ticker)
        if err:
            return err
        try:
            snap = q.snapshot(con, ticker)
            return jsonable({
                "ticker": ticker, "as_of": snap.get("as_of"), "data_window_ends": q.data_as_of(con).get("prices"),
                "snapshot": snap, "sector_etf": q.sector_etf(con, ticker), "returns_over_window": q.period_returns(con, ticker),
                "consensus": records(q.consensus(con, ticker), 10), "revisions": records(q.revisions(con, ticker)),
                "earnings_history": records(q.earnings_history(con, ticker).tail(4)),
                "ratings": records(q.ratings(con, ticker), 4), "analyst_actions": records(q.analyst_actions(con, ticker), 5),
            })
        finally:
            con.close()

    def peers(ticker: str) -> dict:
        """Valuation of the company against the median of the other companies in its GICS sector (forward P/E and price/sales),
        from the latest market snapshot."""
        ticker = ticker.upper()
        con, err = open_db(ticker)
        if err:
            return err
        try:
            own = q.snapshot(con, ticker)
            sector = con.execute("SELECT gics_sector FROM security_master WHERE ticker=?", [ticker]).fetchone()[0]
            med = q.peer_valuation(con, ticker)
            return jsonable({
                "ticker": ticker, "sector": sector, "as_of": own.get("as_of"), "peer_count": med.get("n"),
                "peer_median_pe_forward": med.get("pe_forward"), "peer_median_ps": med.get("ps"),
                "own_pe_forward": own.get("pe_forward"), "own_ps": own.get("ps"),
            })
        finally:
            con.close()

    return [StructuredTool.from_function(fn, name=fn.__name__) for fn in (sql_metrics, market, peers)]
