"""Pull market data into DuckDB: prices for the watchlist plus benchmark ETFs, then every per-ticker endpoint.

Run:  .venv/bin/python -m investiq.etl.market.ingest                  # 100 tickers + benchmarks, last 30 days
      .venv/bin/python -m investiq.etl.market.ingest AAPL MSFT --days 90
      .venv/bin/python -m investiq.etl.market.ingest --endpoints snapshot estimates   # only some endpoints
Idempotent: rows are upserted on their primary key, so re-running a day replaces that day. A failing endpoint is
logged to `fetch_log` and skipped; it never stops the run (except a burst of failures, which looks like rate limiting).
"""
from __future__ import annotations

import argparse
import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from investiq.core.config import ROOT, load_settings
from investiq.core.constants import SECTOR_BY_TICKER, WATCHLIST_TICKERS
from investiq.etl.market.field_map import FIELD_MAP
from investiq.etl.market.provider import BENCHMARKS, ENDPOINTS, MarketDataProvider
from investiq.core.storage.market_store import MarketStore

log = logging.getLogger("market")
MAX_CONSECUTIVE_FAILURES = 12   # about one ticker's worth of endpoints failing in a row: stop, probably rate limited


@dataclass
class MarketResult:
    rows: Counter = field(default_factory=Counter)        # table -> rows written
    failed: list[str] = field(default_factory=list)       # "TICKER endpoint: reason"
    empty: list[str] = field(default_factory=list)        # "TICKER endpoint" with nothing returned
    aborted: bool = False


def run_market(provider: MarketDataProvider, store: MarketStore, tickers: tuple[str, ...] = WATCHLIST_TICKERS,
               days: int = 30, today: date | None = None, endpoints: tuple[str, ...] = ENDPOINTS,
               benchmarks: tuple[str, ...] = BENCHMARKS, pause: float = 0.3) -> MarketResult:
    today = today or date.today()
    start = today - timedelta(days=days)
    result = MarketResult()
    ciks = store.filing_ciks()
    src = provider.name

    def write(table: str, rows: list[dict]) -> None:
        result.rows[table] += store.save(table, rows, src)

    # 1. Prices, in batches (one request per batch rather than one per ticker).
    everything = tuple(dict.fromkeys((*tickers, *benchmarks)))
    for i in range(0, len(everything), 50):
        batch = everything[i:i + 50]
        try:
            rows = provider.prices(batch, start, today)
            write("prices_daily", rows)
            store.log(None, "prices", "ok" if rows else "empty", len(rows))
            log.info("prices %d-%d of %d: %d bars", i + 1, i + len(batch), len(everything), len(rows))
        except Exception as exc:
            result.failed.append(f"prices batch {i // 50 + 1}: {exc}")
            store.log(None, "prices", "failed", error=str(exc))

    # 2. Per-ticker endpoints. Benchmarks only need a profile.
    jobs = [(t, "equity", endpoints) for t in tickers] + [(t, "benchmark", ("profile",)) for t in benchmarks]
    consecutive = 0
    for n, (ticker, kind, wanted) in enumerate(jobs, 1):
        got_profile = False
        for endpoint in wanted:
            try:
                tables = provider.fetch(endpoint, ticker, start, today)
                count = 0
                for table, rows in tables.items():
                    if table == "security_master":
                        for r in rows:
                            r.update(cik=ciks.get(ticker), gics_sector=SECTOR_BY_TICKER.get(ticker), kind=kind)
                        got_profile = got_profile or bool(rows)
                    write(table, rows)
                    count += len(rows)
                store.log(ticker, endpoint, "ok" if count else "empty", count)
                if not count:
                    result.empty.append(f"{ticker} {endpoint}")
                consecutive = 0
            except Exception as exc:
                consecutive += 1
                result.failed.append(f"{ticker} {endpoint}: {exc}")
                store.log(ticker, endpoint, "failed", error=str(exc))
                if consecutive >= MAX_CONSECUTIVE_FAILURES:
                    log.error("%d failures in a row, stopping (rate limited?)", consecutive)
                    result.aborted = True
                    return result
        if "profile" in wanted and not got_profile:      # keep a row so the ticker still joins to everything else
            write("security_master", [{"ticker": ticker, "cik": ciks.get(ticker), "gics_sector": SECTOR_BY_TICKER.get(ticker),
                                       "kind": kind}])
        log.info("[%d/%d] %s done", n, len(jobs), ticker)
        time.sleep(pause)

    store.seed_field_map(FIELD_MAP)
    return result


def main() -> None:
    from investiq.etl.market.yahoo import YahooProvider

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("tickers", nargs="*", help="Tickers (default: the 100-ticker watchlist)")
    parser.add_argument("--days", type=int, default=30, help="Window for time series: prices, actions, news (default 30)")
    parser.add_argument("--endpoints", nargs="+", choices=ENDPOINTS, default=list(ENDPOINTS))
    parser.add_argument("--no-benchmarks", action="store_true", help="Skip SPY, QQQ and the sector ETFs")
    parser.add_argument("--pause", type=float, default=0.3, help="Seconds between tickers (default 0.3)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)   # yfinance prints its own noisy errors

    settings = load_settings()
    db_path = ROOT / settings.raw.get("paths", {}).get("duckdb", "data/duckdb/stockanalyst.duckdb")
    tickers = tuple(t.upper() for t in args.tickers) or WATCHLIST_TICKERS
    with MarketStore(db_path) as store:
        result = run_market(YahooProvider(), store, tickers, args.days, endpoints=tuple(args.endpoints),
                            benchmarks=() if args.no_benchmarks else BENCHMARKS, pause=args.pause)
    print("\nRows written:")
    for table, n in sorted(result.rows.items()):
        print(f"  {table:24}{n:>8,}")
    print(f"Failed: {len(result.failed)} | Empty: {len(result.empty)}" + (" | ABORTED (rate limited?)" if result.aborted else ""))
    for line in result.failed[:20]:
        print("  FAILED", line[:160])


if __name__ == "__main__":
    main()
