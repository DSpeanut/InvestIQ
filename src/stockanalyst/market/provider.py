"""The market-data provider interface. Yahoo is the only implementation today; a licensed vendor (Bloomberg B-PIPE,
FactSet, Polygon...) would implement the same two methods and the rest of the code would not change."""
from __future__ import annotations

from datetime import date
from typing import Protocol

from stockanalyst.constants import WATCHLIST_BY_SECTOR

# Sector SPDR ETFs, one per GICS sector in our watchlist, plus broad-market benchmarks.
SECTOR_ETFS: dict[str, str] = {
    "Information Technology": "XLK", "Communication Services": "XLC", "Consumer Discretionary": "XLY",
    "Financials": "XLF", "Health Care": "XLV", "Consumer Staples": "XLP", "Energy": "XLE", "Industrials": "XLI",
    "Utilities": "XLU", "Real Estate": "XLRE", "Materials": "XLB",
}
BENCHMARKS: tuple[str, ...] = ("SPY", "QQQ", *SECTOR_ETFS.values())
assert set(SECTOR_ETFS) == set(WATCHLIST_BY_SECTOR)

# Per-ticker endpoints. Each returns {table_name: [row dicts]}; one call can feed several tables.
ENDPOINTS: tuple[str, ...] = (
    "profile", "actions", "snapshot", "estimates", "earnings_history", "calendar", "ratings",
    "analyst_actions", "price_targets", "holders", "insiders", "news",
)


class MarketDataProvider(Protocol):
    name: str

    def prices(self, tickers: tuple[str, ...], start: date, end: date) -> list[dict]:
        """Daily bars, one dict per (ticker, date): ticker, date, open, high, low, close, adj_close, volume."""

    def fetch(self, endpoint: str, ticker: str, start: date, as_of: date) -> dict[str, list[dict]]:
        """One endpoint for one ticker. `start` bounds time-series (actions, news...); snapshots are keyed by `as_of`.
        Raise on failure; return empty lists when the source has nothing."""
