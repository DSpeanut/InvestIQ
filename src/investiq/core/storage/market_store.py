"""DuckDB store for market data. Same file as the filings store; ingestion is the single writer."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import duckdb

SCHEMA_PATH = Path(__file__).with_name("market_schema.sql")


class MarketStore:
    def __init__(self, db_path: Path, read_only: bool = False):
        db_path = Path(db_path)
        if not read_only:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(db_path), read_only=read_only)
        if not read_only:
            self.con.execute(SCHEMA_PATH.read_text())
        self._columns: dict[str, set[str]] = {}

    def __enter__(self) -> "MarketStore":
        return self

    def __exit__(self, *exc) -> None:
        self.con.close()

    def _table_columns(self, table: str) -> set[str]:
        if table not in self._columns:
            rows = self.con.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]).fetchall()
            if not rows:
                raise ValueError(f"unknown table: {table}")
            self._columns[table] = {r[0] for r in rows}
        return self._columns[table]

    def save(self, table: str, rows: list[dict], source: str, fetched_at: datetime | None = None) -> int:
        """Upsert dict rows into `table` (INSERT OR REPLACE on the primary key). Adds source and fetched_at.

        Column names are checked against the table, so a typo fails loudly instead of dropping data."""
        if not rows:
            return 0
        fetched_at = fetched_at or datetime.now(timezone.utc).replace(tzinfo=None)
        allowed = self._table_columns(table)
        columns = list(rows[0])
        for row in rows:
            if list(row) != columns:
                raise ValueError(f"{table}: rows have different columns")
        bad = [c for c in columns if c not in allowed]
        if bad:
            raise ValueError(f"{table}: unknown columns {bad}")
        columns += ["source", "fetched_at"]
        marks = "(" + ", ".join("?" * len(columns)) + ")"
        for i in range(0, len(rows), 200):
            batch = rows[i:i + 200]
            self.con.execute(
                f"INSERT OR REPLACE INTO {table} ({', '.join(columns)}) VALUES " + ", ".join([marks] * len(batch)),
                [v for row in batch for v in (*row.values(), source, fetched_at)],
            )
        return len(rows)

    def log(self, ticker: str | None, endpoint: str, status: str, rows: int = 0, error: str | None = None) -> None:
        self.con.execute(
            "INSERT INTO fetch_log (ticker, endpoint, fetched_at, status, rows, error) VALUES (?, ?, ?, ?, ?, ?)",
            [ticker, endpoint, datetime.now(timezone.utc).replace(tzinfo=None), status, rows, (error or "")[:300] or None],
        )

    def seed_field_map(self, rows: list[tuple]) -> None:
        for row in rows:
            self.con.execute("INSERT OR REPLACE INTO field_map VALUES (?, ?, ?, ?, ?)", list(row))

    def filing_ciks(self) -> dict[str, int]:
        """ticker -> cik from the filings manifest (empty if no filings have been ingested yet)."""
        try:
            return dict(self.con.execute("SELECT DISTINCT ticker, cik FROM filings").fetchall())
        except duckdb.CatalogException:
            return {}
