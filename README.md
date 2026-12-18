# investIQ

SEC filings and market data, an analyst agent and a dashboard. Python package: `investiq`. How and why it was built, decision by decision: [dev_log.md](dev_log.md).
Stock Analyst agent

![investIQ dashboard with the analyst chat panel on the right](docs/images/dashboard-with-chat.jpg)

*The dashboard (AAPL, real ingested data) with the chat panel. The chat answer in this capture came from scripted stand-in models, not a real LLM,
so it shows the layout and the data flow rather than answer quality.*

![Chat panel: an answer with a source chip opened to show the stored tool result](docs/images/chat-sources.jpg)

*Each answer lists its sources. Clicking one shows the stored tool result behind the figure (here, the `peers` result).*

## Run

```bash
.venv/bin/python -m investiq.etl.sec.batch      # download the latest 8-K, 10-Q, 10-K per ticker (needs SEC_USER_AGENT in .env)
.venv/bin/python -m investiq.etl.sec.pipeline   # parse into DuckDB: sections, facts, events, derived metrics
.venv/bin/python -m investiq.etl.market.ingest        # prices and market data, last 30 days (Yahoo Finance, personal use)
.venv/bin/uvicorn investiq.api.main:app --port 8000   # investIQ at http://localhost:8000 (API + built React page)
```

Frontend (React + Vite + Tailwind + ECharts, dark theme) lives in `frontend/`. After changing it: `cd frontend && npm install && npm run build`.
For live editing run the API as above, then `cd frontend && npm run dev` and open http://localhost:5173 (it proxies `/api`).

Both UIs read DuckDB read-only and listen on this machine only. The chat panel calls
`dashboard/agent.py::answer` (through `POST /api/chat`); replace its body to connect the analyst agent.

## Layout

```
src/investiq/
  core/      config, constants, storage (DuckDB, LanceDB, schemas); imports nothing from the other layers
  etl/       the only writer: sec/ (EDGAR download, parse, chunk), embed/ (embeddings, index), market/ (Yahoo provider)
  agent/     the analyst: service.answer(ticker, question, history) is its one public function (tools, prompts, memory go here)
  api/       FastAPI backend: main.py (routes) and services/ (read-only queries, quick read, formatting)
frontend/    React app, talks to the API only
tests/       mirrors src/
```

Rule: `etl` writes to the databases; `agent` and `api` only read; `api` calls `agent`; `core` imports from no one.
The DuckDB file keeps its old name, `data/duckdb/stockanalyst.duckdb`.

## The analyst agent (chat panel)

Plan and design: `src/investiq/agent/agent_system_plan.md`. Until you set the models, the chat panel answers with a short "not configured" message.

1. Pick a model for each node in `config/settings.yaml` under `agent.models` (`"provider:model"`, for example `anthropic:<model id>`), install the
   provider package (for example `uv pip install langchain-anthropic`) and put its API key in `.env`.
2. Optional, versioned prompts: `.venv/bin/python -m investiq.agent.prompts.sync` registers `prompts/*.md` and every `SKILL.md` in the MLflow
   registry (`--dry-run` to preview, `--promote` to make a new version live). Then set `agent.mlflow.prompt_source: mlflow`.
3. Start the API as above. Traces: `.venv/bin/mlflow ui --backend-store-uri sqlite:///data/mlflow/mlflow.db`.

Add a skill: create `src/investiq/agent/skills/<name>/SKILL.md` (header: name, description, mode `fixed` or `react`, tools, steps or max_steps),
then run the prompt sync. Quote any description that contains a colon.
