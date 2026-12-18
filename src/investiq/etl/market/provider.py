"""The market-data provider interface. Yahoo is the only implementation today; a licensed vendor (Bloomberg B-PIPE,
FactSet, Polygon...) would implement the same two methods and the rest of the code would not change."""
from __future__ import annotations

from datetime import date
from typing import Protocol

from investiq.core.constants import SECTOR_ETFS

BENCHMARKS: tuple[str, ...] = ("SPY", "QQQ", *SECTOR_ETFS.values())   # broad market plus the sector ETFs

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
