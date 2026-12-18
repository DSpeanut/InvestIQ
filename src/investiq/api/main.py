"""JSON API for the React dashboard. Thin: every endpoint is a read-only query from dashboard/data.py.

Run:  .venv/bin/uvicorn investiq.api.main:app --port 8000        (binds to this Mac only unless you pass --host)
If frontend/dist exists (npm run build), the same server serves the page at http://localhost:8000."""
from __future__ import annotations

import json
import os
from pathlib import Path

import duckdb
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from investiq.core.config import ROOT
from investiq.agent import service as agent
from investiq.api.services import data, insights

DB_PATH = Path(os.environ.get("INVESTIQ_DB") or ROOT / "data" / "duckdb" / "stockanalyst.duckdb")
app = FastAPI(title="investIQ API", docs_url="/api/docs", openapi_url="/api/openapi.json")

# (key, label, kind, higher_is_better). kind decides how the number is shown and how the change is measured.
CARDS = [("revenue_growth_yoy", "Revenue growth", "pct", True), ("gross_margin", "Gross margin", "pct", True),
         ("operating_margin", "Operating margin", "pct", True), ("net_margin", "Net margin", "pct", True),
         ("free_cash_flow", "Free cash flow", "money", True), ("debt_to_equity", "Debt / equity", "mult", False)]


def get_con():
    if not DB_PATH.exists():
        raise HTTPException(503, "Database not found. Run the ingestion first.")
    con = data.connect(DB_PATH)
    try:
        yield con
    finally:
        con.close()


def rows(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> JSON-safe records (NaN/NaT -> null, dates -> ISO strings)."""
    return json.loads(df.to_json(orient="records", date_format="iso", date_unit="s"))


def clean(obj):
    """dict/list/scalar from the data layer -> JSON-safe (numpy and NaN handled)."""
    return json.loads(pd.Series([obj], dtype=object).to_json(orient="values", date_format="iso"))[0]


def known(con, ticker: str) -> str:
    ticker = ticker.upper()
    if not con.execute("SELECT 1 FROM security_master WHERE ticker=? AND kind='equity'", [ticker]).fetchone():
        raise HTTPException(404, f"Unknown ticker {ticker}")
    return ticker


@app.get("/api/tickers")
def tickers(con=Depends(get_con)):
    return rows(data.tickers(con))


@app.get("/api/company/{ticker}")
def company(ticker: str, fy: int | None = None, fp: str | None = None, con=Depends(get_con)):
    ticker = known(con, ticker)
    info = data.tickers(con).set_index("ticker").loc[ticker]
    periods = data.periods(con, ticker)
    period = (fy, fp) if fy is not None and fp else (periods[0] if periods else None)
    cards = []
    if period:
        now, before = data.metrics(con, ticker, *period), data.metrics(con, ticker, period[0] - 1, period[1])
        for key, label, kind, up_is_good in CARDS:
            v, p = now.get(key), before.get(key)
            change = None if v is None or p is None else (v - p if kind != "money" else (v / p - 1 if p else None))
            history = data.metric_history(con, ticker, key)
            history = history[history.fiscal_period != "FY"].tail(8)
            cards.append({"key": key, "label": label, "kind": kind, "value": v, "prior": p, "change": change,
                          "up_is_good": up_is_good,
                          "history": [{"label": f"{r.fiscal_period} FY{r.fiscal_year}", "value": r.value} for r in history.itertuples()]})
    return clean({
        "ticker": ticker, "name": info["name"], "sector": info["sector"], "etf": data.sector_etf(con, ticker),
        "periods": [{"fy": a, "fp": b} for a, b in periods], "period": {"fy": period[0], "fp": period[1]} if period else None,
        "snapshot": data.snapshot(con, ticker), "cards": cards, "returns": data.period_returns(con, ticker),
        "quick_read": insights.quick_read(con, ticker), "as_of": data.data_as_of(con),
    })


@app.get("/api/company/{ticker}/prices")
def prices(ticker: str, con=Depends(get_con)):
    ticker = known(con, ticker)
    return {"bars": rows(data.ohlc(con, ticker)), "rebased": rows(data.rebased_prices(con, ticker)), "etf": data.sector_etf(con, ticker)}


@app.get("/api/company/{ticker}/market")
def market(ticker: str, con=Depends(get_con)):
    ticker = known(con, ticker)
    return {"consensus": rows(data.consensus(con, ticker)), "revisions": rows(data.revisions(con, ticker)),
            "earnings": rows(data.earnings_history(con, ticker)), "ratings": rows(data.ratings(con, ticker)),
            "actions": rows(data.analyst_actions(con, ticker))}


@app.get("/api/company/{ticker}/filings")
def filings(ticker: str, con=Depends(get_con)):
    ticker = known(con, ticker)
    return {"events": rows(data.events(con, ticker)), "filings": rows(data.filings(con, ticker))}


@app.get("/api/company/{ticker}/ownership")
def ownership(ticker: str, con=Depends(get_con)):
    ticker = known(con, ticker)
    return {"holders": rows(data.holders(con, ticker)), "insiders": rows(data.insiders(con, ticker)), "news": rows(data.news(con, ticker))}


@app.get("/api/company/{ticker}/sentiment")
def sentiment(ticker: str, con=Depends(get_con)):
    """Placeholder until earlier 10-Qs are loaded and scored."""
    ticker = known(con, ticker)
    n = data.ten_q_count(con, ticker)
    return {"available": False, "ten_q_count": n, "reason": f"Needs two 10-Qs on file; {ticker} has {n}."}


class ChatIn(BaseModel):
    ticker: str
    question: str
    history: list[dict] = []


@app.post("/api/chat")
def chat(body: ChatIn):
    return {"answer": agent.answer(body.ticker.upper(), body.question[:2000], body.history[-20:])}


FRONTEND = ROOT / "frontend" / "dist"
if FRONTEND.exists():                                  # one server for everything after `npm run build`
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
