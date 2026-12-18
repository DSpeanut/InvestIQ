"""Read-only queries behind the dashboard. Plain functions: connection in, DataFrame or dict out. No Streamlit here,
so they are easy to test. Market tables are snapshots keyed by as_of; every query uses the latest one."""
from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from stockanalyst.market.provider import SECTOR_ETFS

PERIOD_ORDER = {"FY": 5, "Q4": 4, "Q3": 3, "Q2": 2, "Q1": 1}


def connect(db_path: Path | str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(db_path), read_only=True)


def _one(con, sql: str, params: list | None = None) -> dict:
    cur = con.execute(sql, params or [])
    row = cur.fetchone()
    return dict(zip([d[0] for d in cur.description], row)) if row else {}


def _df(con, sql: str, params: list | None = None) -> pd.DataFrame:
    return con.execute(sql, params or []).df()


# ---- picker ----------------------------------------------------------------------------------------------------
def tickers(con) -> pd.DataFrame:
    return _df(con, "SELECT ticker, name, sector, gics_sector FROM security_master WHERE kind = 'equity' ORDER BY ticker")


def periods(con, ticker: str) -> list[tuple[int, str]]:
    rows = con.execute("SELECT DISTINCT fiscal_year, fiscal_period FROM derived_metrics WHERE ticker = ?", [ticker]).fetchall()
    return sorted(rows, key=lambda r: (r[0], PERIOD_ORDER.get(r[1], 0)), reverse=True)


def data_as_of(con) -> dict:
    return _one(con, "SELECT (SELECT max(date) FROM prices_daily) AS prices, (SELECT max(as_of) FROM market_snapshot) AS snapshot")


# ---- fundamentals (EDGAR) ---------------------------------------------------------------------------------------
def metrics(con, ticker: str, fy: int, fp: str) -> dict[str, float]:
    rows = con.execute("SELECT metric_key, value FROM derived_metrics WHERE ticker=? AND fiscal_year=? AND fiscal_period=?",
                       [ticker, fy, fp]).fetchall()
    return dict(rows)


def metric_history(con, ticker: str, metric_key: str) -> pd.DataFrame:
    return _df(con, "SELECT fiscal_year, fiscal_period, value FROM derived_metrics WHERE ticker=? AND metric_key=? "
                    "ORDER BY fiscal_year, fiscal_period", [ticker, metric_key])


def events(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT e.event_date AS date, e.item_code AS item, e.category, e.summary, e.officer_name AS officer,
                              e.officer_action AS action, f.filing_date, f.url
                       FROM events e JOIN filings f USING (accession) WHERE f.ticker = ?
                       ORDER BY coalesce(e.event_date, f.filing_date) DESC""", [ticker])


def filings(con, ticker: str) -> pd.DataFrame:
    return _df(con, "SELECT form, filing_date, report_date, url FROM filings WHERE ticker=? ORDER BY filing_date DESC", [ticker])


def ten_q_count(con, ticker: str) -> int:
    return con.execute("SELECT count(*) FROM filings WHERE ticker=? AND form='10-Q'", [ticker]).fetchone()[0]


# ---- market data (Yahoo) ---------------------------------------------------------------------------------------
def snapshot(con, ticker: str) -> dict:
    """Latest price, size, valuation, short interest, target and next earnings date in one dict."""
    out: dict = {}
    for table, cols in (
        ("market_snapshot", "price, prev_close, market_cap, shares_out, beta, high_52w, low_52w, avg_volume, dividend_yield, as_of"),
        ("valuation_snapshot", "pe_trailing, pe_forward, ps, pb, ev, ev_ebitda, peg"),
        ("short_interest", "short_pct_float, short_ratio"),
        ("price_targets", "mean AS target_mean, median AS target_median, high AS target_high, low AS target_low"),
        ("earnings_calendar", "next_earnings_date, is_estimate"),
    ):
        out.update(_one(con, f"SELECT {cols} FROM {table} WHERE ticker=? ORDER BY as_of DESC LIMIT 1", [ticker]))
    bars = con.execute("SELECT close FROM prices_daily WHERE ticker=? ORDER BY date DESC LIMIT 2", [ticker]).fetchall()
    out["day_change"] = (bars[0][0] / bars[1][0] - 1) if len(bars) == 2 and bars[1][0] else None
    return out


def sector_etf(con, ticker: str) -> str | None:
    row = con.execute("SELECT gics_sector FROM security_master WHERE ticker=?", [ticker]).fetchone()
    return SECTOR_ETFS.get(row[0]) if row else None


def rebased_prices(con, ticker: str) -> pd.DataFrame:
    """Close of the stock, its sector ETF and SPY, each rebased to 100 on the first common day. Long format."""
    names = [t for t in (ticker, sector_etf(con, ticker), "SPY") if t]
    df = _df(con, f"SELECT ticker, date, close FROM prices_daily WHERE ticker IN ({','.join('?' * len(names))}) ORDER BY date", names)
    if df.empty:
        return df
    wide = df.pivot(index="date", columns="ticker", values="close").dropna()
    return (wide / wide.iloc[0] * 100).reset_index().melt(id_vars="date", var_name="ticker", value_name="indexed")


def period_returns(con, ticker: str) -> dict[str, float | None]:
    """Return over the ingested window for the stock, its sector ETF and SPY."""
    out = {}
    for t in (ticker, sector_etf(con, ticker), "SPY"):
        if t:
            bars = con.execute("SELECT close FROM prices_daily WHERE ticker=? ORDER BY date", [t]).fetchall()
            out[t] = (bars[-1][0] / bars[0][0] - 1) if len(bars) > 1 and bars[0][0] else None
    return out


def consensus(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT period, metric, mean, low, high, analysts, year_ago, growth FROM consensus_estimates
                       WHERE ticker=? AND as_of=(SELECT max(as_of) FROM consensus_estimates WHERE ticker=?)
                       ORDER BY CASE period WHEN '0q' THEN 1 WHEN '+1q' THEN 2 WHEN '0y' THEN 3 ELSE 4 END, metric""",
               [ticker, ticker])


def revisions(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT period, eps_now, eps_7d, eps_30d, eps_60d, eps_90d, up_30d, down_30d FROM estimate_revisions
                       WHERE ticker=? AND as_of=(SELECT max(as_of) FROM estimate_revisions WHERE ticker=?)
                       ORDER BY CASE period WHEN '0q' THEN 1 WHEN '+1q' THEN 2 WHEN '0y' THEN 3 ELSE 4 END""", [ticker, ticker])


def earnings_history(con, ticker: str) -> pd.DataFrame:
    return _df(con, "SELECT quarter_end, eps_actual, eps_estimate, surprise_pct FROM earnings_history WHERE ticker=? ORDER BY quarter_end",
               [ticker])


def ratings(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT period, strong_buy, buy, hold, sell, strong_sell FROM analyst_ratings
                       WHERE ticker=? AND as_of=(SELECT max(as_of) FROM analyst_ratings WHERE ticker=?)
                       ORDER BY period DESC""", [ticker, ticker])


def analyst_actions(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT grade_date AS date, firm, action, from_grade, to_grade, price_target, prior_price_target
                       FROM analyst_actions WHERE ticker=? ORDER BY grade_date DESC LIMIT 15""", [ticker])


def holders(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT holder, shares, pct_held, value, pct_change, date_reported FROM holders_institutional
                       WHERE ticker=? AND as_of=(SELECT max(as_of) FROM holders_institutional WHERE ticker=?)
                       ORDER BY shares DESC""", [ticker, ticker])


def insiders(con, ticker: str) -> pd.DataFrame:
    return _df(con, """SELECT start_date AS date, insider, position, transaction, shares, value, text
                       FROM insider_transactions WHERE ticker=? ORDER BY start_date DESC""", [ticker])


def news(con, ticker: str) -> pd.DataFrame:
    return _df(con, "SELECT published, title, publisher, url FROM news WHERE ticker=? ORDER BY published DESC LIMIT 10", [ticker])


def peer_valuation(con, ticker: str) -> dict:
    """Median forward P/E and P/S of the other tickers in the same GICS sector, latest snapshot."""
    return _one(con, """
        SELECT median(v.pe_forward) AS pe_forward, median(v.ps) AS ps, count(*) AS n
        FROM valuation_snapshot v JOIN security_master s USING (ticker)
        WHERE s.gics_sector = (SELECT gics_sector FROM security_master WHERE ticker = ?) AND v.ticker <> ?
          AND v.as_of = (SELECT max(as_of) FROM valuation_snapshot)""", [ticker, ticker])


def ohlc(con, ticker: str) -> pd.DataFrame:
    return _df(con, "SELECT date, open, high, low, close, volume FROM prices_daily WHERE ticker=? ORDER BY date", [ticker])
