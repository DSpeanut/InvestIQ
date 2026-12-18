"""Records shared between the ETL (which makes them) and the stores (which save them). No logic beyond properties."""
from __future__ import annotations

from dataclasses import dataclass

ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/{doc}"


@dataclass(frozen=True)
class FilingRef:
    ticker: str
    cik: int
    accession: str  # with dashes, e.g. 0000320193-24-000123
    form: str
    filing_date: str
    report_date: str
    primary_document: str
    items: str  # 8-K item codes, e.g. "2.02,9.01"; empty otherwise

    @property
    def url(self) -> str:
        return ARCHIVE_URL.format(
            cik=self.cik, acc_nodash=self.accession.replace("-", ""), doc=self.primary_document
        )


@dataclass(frozen=True)
class Chunk:
    chunk_id: str                # "{accession}:{index:04d}"
    accession: str
    ticker: str
    sector: str | None
    form: str
    filed: str
    period: str
    section_id: str              # section the chunk starts in: "II-1A", "5.02", "EX-99.1"
    section_ids: tuple[str, ...]  # every section it touches (more than one when it spans an item boundary)
    item_code: str
    title: str
    index: int                   # position within the filing
    header: str
    text: str
    token_count: int
    has_table: bool = False

    @property
    def embed_text(self) -> str:
        return f"{self.header}\n{self.text}"
