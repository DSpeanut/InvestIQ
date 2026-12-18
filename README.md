# StockAnalyst
Stock Analyst agent

## Run

```bash
.venv/bin/python -m stockanalyst.ingestion.batch      # download the latest 8-K, 10-Q, 10-K per ticker (needs SEC_USER_AGENT in .env)
.venv/bin/python -m stockanalyst.ingestion.pipeline   # parse into DuckDB: sections, facts, events, derived metrics
.venv/bin/python -m stockanalyst.market.ingest        # prices and market data, last 30 days (Yahoo Finance, personal use)
.venv/bin/streamlit run src/stockanalyst/dashboard/app.py   # dashboard at http://localhost:8501
```

The dashboard reads DuckDB read-only and listens on this machine only (`.streamlit/config.toml`). The chat panel calls
`dashboard/agent.py::answer`; replace its body to connect the analyst agent.
