"""Yahoo Finance (yfinance) implementation of the provider. Unofficial and for personal use: Yahoo's terms do not
allow professional or commercial use. Each method turns yfinance's pandas output into plain dict rows."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import yfinance as yf


def clean(value):
    """NaN / NaT / numpy scalars -> None / plain Python."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item") and not isinstance(value, (pd.Timestamp, datetime)):
        value = value.item()
    return None if isinstance(value, float) and math.isinf(value) else value


def to_date(value) -> date | None:
    value = clean(value)
    if value is None:
        return None
    if isinstance(value, (int, float)):          # epoch seconds (Yahoo's info dates)
        return datetime.fromtimestamp(value, tz=timezone.utc).date()
    if isinstance(value, str):
        return pd.Timestamp(value).date()
    return value.date() if isinstance(value, (pd.Timestamp, datetime)) else value


def _num(value, scale: float = 1.0):
    value = clean(value)
    return None if value is None else value * scale


def _frame_rows(frame, columns: dict[str, str]) -> list[dict]:
    """DataFrame indexed by period -> list of {'period': idx, **renamed columns}."""
    if frame is None or getattr(frame, "empty", True):
        return []
    return [{"period": str(idx), **{new: clean(row.get(old)) for old, new in columns.items()}}
            for idx, row in frame.iterrows()]


class YahooProvider:
    name = "yfinance"

    def __init__(self) -> None:
        self._info_cache: tuple[str, dict] | None = None

    def _info(self, ticker: str) -> dict:
        if not self._info_cache or self._info_cache[0] != ticker:
            self._info_cache = (ticker, yf.Ticker(ticker).info or {})
        return self._info_cache[1]

    # ---- prices -----------------------------------------------------------------------------------------------
    def prices(self, tickers: tuple[str, ...], start: date, end: date) -> list[dict]:
        frame = yf.download(list(tickers), start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                            auto_adjust=False, group_by="ticker", progress=False, threads=True)
        rows: list[dict] = []
        if frame is None or frame.empty:
            return rows
        present = set(frame.columns.get_level_values(0))
        for ticker in tickers:
            if ticker not in present:
                continue
            bars = frame[ticker].dropna(subset=["Close"])
            for idx, bar in bars.iterrows():
                rows.append({
                    "ticker": ticker, "date": to_date(idx), "open": clean(bar.get("Open")),
                    "high": clean(bar.get("High")), "low": clean(bar.get("Low")), "close": clean(bar.get("Close")),
                    "adj_close": clean(bar.get("Adj Close")),
                    "volume": None if clean(bar.get("Volume")) is None else int(bar["Volume"]),
                })
        return rows

    # ---- per-ticker endpoints ---------------------------------------------------------------------------------
    def fetch(self, endpoint: str, ticker: str, start: date, as_of: date) -> dict[str, list[dict]]:
        return getattr(self, f"_{endpoint}")(ticker, start, as_of)

    def _profile(self, ticker, start, as_of):
        i = self._info(ticker)
        return {"security_master": [{
            "ticker": ticker, "name": i.get("longName") or i.get("shortName"),
            "exchange": i.get("fullExchangeName") or i.get("exchange"), "currency": i.get("currency"),
            "country": i.get("country"), "sector": i.get("sector"), "industry": i.get("industry"),
        }]} if i else {}

    def _actions(self, ticker, start, as_of):
        t = yf.Ticker(ticker)
        rows = []
        for series, kind in ((t.dividends, "dividend"), (t.splits, "split")):
            for idx, value in series.items():
                if to_date(idx) >= start and clean(value) is not None:
                    rows.append({"ticker": ticker, "date": to_date(idx), "action_type": kind, "value": float(value)})
        return {"corporate_actions": rows}

    def _snapshot(self, ticker, start, as_of):
        i = self._info(ticker)
        if not i:
            return {}
        g = i.get
        return {
            "market_snapshot": [{
                "ticker": ticker, "as_of": as_of, "price": _num(g("currentPrice") or g("regularMarketPrice")),
                "prev_close": _num(g("previousClose")), "market_cap": _num(g("marketCap")),
                "shares_out": _num(g("sharesOutstanding") or g("impliedSharesOutstanding")),
                "float_shares": _num(g("floatShares")), "beta": _num(g("beta")),
                "high_52w": _num(g("fiftyTwoWeekHigh")), "low_52w": _num(g("fiftyTwoWeekLow")),
                "avg_volume": _num(g("averageVolume")),
                "dividend_yield": _num(g("dividendYield"), 0.01),    # Yahoo gives percent (0.33 = 0.33%)
            }],
            "valuation_snapshot": [{
                "ticker": ticker, "as_of": as_of, "pe_trailing": _num(g("trailingPE")), "pe_forward": _num(g("forwardPE")),
                "ps": _num(g("priceToSalesTrailing12Months")), "pb": _num(g("priceToBook")),
                "ev": _num(g("enterpriseValue")), "ev_ebitda": _num(g("enterpriseToEbitda")),
                "ev_revenue": _num(g("enterpriseToRevenue")), "peg": _num(g("trailingPegRatio") or g("pegRatio")),
            }],
            "short_interest": [{
                "ticker": ticker, "as_of": as_of, "shares_short": _num(g("sharesShort")),
                "short_ratio": _num(g("shortRatio")), "short_pct_float": _num(g("shortPercentOfFloat")),
                "reported_date": to_date(g("dateShortInterest")),
            }],
        }

    def _estimates(self, ticker, start, as_of):
        t = yf.Ticker(ticker)
        consensus = []
        for metric, frame, year_ago in (("eps", t.earnings_estimate, "yearAgoEps"),
                                        ("revenue", t.revenue_estimate, "yearAgoRevenue")):
            for r in _frame_rows(frame, {"avg": "mean", "low": "low", "high": "high", "numberOfAnalysts": "analysts",
                                         year_ago: "year_ago", "growth": "growth"}):
                consensus.append({"ticker": ticker, "as_of": as_of, "metric": metric, **r})
        trend = {r["period"]: r for r in _frame_rows(t.eps_trend, {
            "current": "eps_now", "7daysAgo": "eps_7d", "30daysAgo": "eps_30d", "60daysAgo": "eps_60d",
            "90daysAgo": "eps_90d"})}
        revs = {r["period"]: r for r in _frame_rows(t.eps_revisions, {
            "upLast7days": "up_7d", "upLast30days": "up_30d", "downLast7Days": "down_7d", "downLast30days": "down_30d"})}
        revisions = [{"ticker": ticker, "as_of": as_of, **trend.get(p, {}), **revs.get(p, {}), "period": p}
                     for p in sorted(set(trend) | set(revs))]
        for r in consensus:
            if r["analysts"] is not None:
                r["analysts"] = int(r["analysts"])
        for r in revisions:
            for k in ("up_7d", "up_30d", "down_7d", "down_30d"):
                if r.get(k) is not None:
                    r[k] = int(r[k])
            for k in ("eps_now", "eps_7d", "eps_30d", "eps_60d", "eps_90d", "up_7d", "up_30d", "down_7d", "down_30d"):
                r.setdefault(k, None)
        return {"consensus_estimates": consensus, "estimate_revisions": revisions}

    def _earnings_history(self, ticker, start, as_of):
        frame = yf.Ticker(ticker).earnings_history
        if frame is None or frame.empty:
            return {}
        return {"earnings_history": [{
            "ticker": ticker, "quarter_end": to_date(idx), "eps_actual": clean(r.get("epsActual")),
            "eps_estimate": clean(r.get("epsEstimate")), "eps_diff": clean(r.get("epsDifference")),
            "surprise_pct": clean(r.get("surprisePercent"))} for idx, r in frame.iterrows()]}

    def _calendar(self, ticker, start, as_of):
        c = yf.Ticker(ticker).calendar or {}
        if not c:
            return {}
        dates = c.get("Earnings Date") or []
        return {"earnings_calendar": [{
            "ticker": ticker, "as_of": as_of, "next_earnings_date": to_date(dates[0]) if dates else None,
            "is_estimate": c.get("Is Earnings Date Estimate"), "eps_avg": _num(c.get("Earnings Average")),
            "eps_low": _num(c.get("Earnings Low")), "eps_high": _num(c.get("Earnings High")),
            "revenue_avg": _num(c.get("Revenue Average")), "revenue_low": _num(c.get("Revenue Low")),
            "revenue_high": _num(c.get("Revenue High")), "ex_dividend_date": to_date(c.get("Ex-Dividend Date")),
            "dividend_date": to_date(c.get("Dividend Date"))}]}

    def _ratings(self, ticker, start, as_of):
        frame = yf.Ticker(ticker).recommendations
        if frame is None or frame.empty:
            return {}
        return {"analyst_ratings": [{
            "ticker": ticker, "as_of": as_of, "period": str(r["period"]),
            "strong_buy": _int(r.get("strongBuy")), "buy": _int(r.get("buy")), "hold": _int(r.get("hold")),
            "sell": _int(r.get("sell")), "strong_sell": _int(r.get("strongSell"))} for _, r in frame.iterrows()]}

    def _analyst_actions(self, ticker, start, as_of):
        frame = yf.Ticker(ticker).upgrades_downgrades
        if frame is None or frame.empty:
            return {}
        rows = []
        for idx, r in frame.iterrows():
            when = pd.Timestamp(idx).to_pydatetime().replace(tzinfo=None)
            if when.date() < start or not r.get("Firm"):
                continue
            rows.append({"ticker": ticker, "grade_date": when, "firm": r["Firm"], "action": clean(r.get("Action")),
                         "from_grade": clean(r.get("FromGrade")) or None, "to_grade": clean(r.get("ToGrade")) or None,
                         "price_target_action": clean(r.get("priceTargetAction")),
                         "price_target": clean(r.get("currentPriceTarget")) or None,   # 0 means "none given"
                         "prior_price_target": clean(r.get("priorPriceTarget")) or None})
        return {"analyst_actions": rows}

    def _price_targets(self, ticker, start, as_of):
        p = yf.Ticker(ticker).analyst_price_targets or {}
        if not p:
            return {}
        return {"price_targets": [{"ticker": ticker, "as_of": as_of, "current_price": _num(p.get("current")),
                                   "mean": _num(p.get("mean")), "median": _num(p.get("median")),
                                   "high": _num(p.get("high")), "low": _num(p.get("low"))}]}

    def _holders(self, ticker, start, as_of):
        frame = yf.Ticker(ticker).institutional_holders
        if frame is None or frame.empty:
            return {}
        return {"holders_institutional": [{
            "ticker": ticker, "as_of": as_of, "holder": r["Holder"], "date_reported": to_date(r.get("Date Reported")),
            "shares": clean(r.get("Shares")), "pct_held": clean(r.get("pctHeld")), "value": clean(r.get("Value")),
            "pct_change": clean(r.get("pctChange"))} for _, r in frame.drop_duplicates("Holder").iterrows()]}

    def _insiders(self, ticker, start, as_of):
        frame = yf.Ticker(ticker).insider_transactions
        if frame is None or frame.empty:
            return {}
        rows = []
        for _, r in frame.iterrows():
            when, shares = to_date(r.get("Start Date")), clean(r.get("Shares"))
            if when is None or when < start or shares is None or not r.get("Insider"):
                continue
            rows.append({"ticker": ticker, "start_date": when, "insider": r["Insider"],
                         "position": clean(r.get("Position")), "transaction": clean(r.get("Transaction")) or "",
                         "shares": float(shares), "value": clean(r.get("Value")), "ownership": clean(r.get("Ownership")),
                         "text": clean(r.get("Text")) or ""})
        return {"insider_transactions": list({(r["ticker"], r["start_date"], r["insider"], r["transaction"],
                                               r["shares"], r["text"]): r for r in rows}.values())}

    def _news(self, ticker, start, as_of):
        rows = []
        for item in yf.Ticker(ticker).news or []:
            c = item.get("content") or {}
            url = (c.get("canonicalUrl") or c.get("clickThroughUrl") or {}).get("url")
            published = pd.Timestamp(c["pubDate"]).tz_localize(None).to_pydatetime() if c.get("pubDate") else None
            if not url or (published and published.date() < start):
                continue
            rows.append({"ticker": ticker, "url": url, "published": published, "title": c.get("title"),
                         "publisher": (c.get("provider") or {}).get("displayName")})
        return {"news": list({r["url"]: r for r in rows}.values())}


def _int(value):
    value = clean(value)
    return None if value is None else int(value)
