# investIQ

SEC-filings and market-data analyst (internal package name: `stockanalyst`).
Stock Analyst agent

## Run

```bash
.venv/bin/python -m stockanalyst.ingestion.batch      # download the latest 8-K, 10-Q, 10-K per ticker (needs SEC_USER_AGENT in .env)
.venv/bin/python -m stockanalyst.ingestion.pipeline   # parse into DuckDB: sections, facts, events, derived metrics
.venv/bin/python -m stockanalyst.market.ingest        # prices and market data, last 30 days (Yahoo Finance, personal use)
.venv/bin/uvicorn stockanalyst.api.app:app --port 8000   # investIQ at http://localhost:8000 (API + built React page)
```

Frontend (React + Vite + Tailwind + ECharts, dark theme) lives in `frontend/`. After changing it: `cd frontend && npm install && npm run build`.
For live editing run the API as above, then `cd frontend && npm run dev` and open http://localhost:5173 (it proxies `/api`).
The first Streamlit dashboard (`streamlit run src/stockanalyst/dashboard/app.py`) still works and will be retired.

Both UIs read DuckDB read-only and listen on this machine only. The chat panel calls
`dashboard/agent.py::answer` (through `POST /api/chat`); replace its body to connect the analyst agent.
