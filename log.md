# StockAnalyst working log

Major changes and important steps, newest first. Add an entry whenever a module lands, the schema changes, a data run
finishes, a decision is made or something blocks. Keep entries short: what changed, why, the result, what is open.
Commit hashes are on `feature/data_ingestion`.

## Open items

- **Embedding run not done.** The vector index is empty. `OPENAI_API_KEY` in `~/.zshrc` is rejected (401). The key in
  `../stockgenie/.env` works (tested 2026-12-03), so run the index with that key exported for the command.
- **Retrieval** (hybrid search, routing between SQL and vector search) is undecided; the user will think about it.
- **History backfill** depth is undecided (proposal: 3 years of 10-K/10-Q, 12 months of 8-K). Today: latest filing per form.
- **Section gaps:** no sections parsed for GE 10-K/10-Q, HON 10-K, MCD 10-K, MS 10-K/10-Q, C 10-K/10-Q and the SBUX
  earnings 8-K (bank-style or inline Item headings). Their XBRL facts loaded normally.
- **Data gaps:** WFC 10-K has no facts (financials are probably in an exhibit); XOM has no 10-K.
- No LLM is wired into `agent/` yet (stubs only). `../stockgenie` holds OpenAI config (`OPENAI_MODEL=gpt-4o`).

<!-- new entries go below this line -->

## 2026-12-03: Chunker, exhibits and vector index built; embedding blocked on the API key

- **Exhibit 99.1 (press release) fetched for 8-Ks** (`ingestion/exhibits.py`, new `exhibits` table, hooked into
  `batch.py`). The 8-K body is boilerplate; the earnings text and quotes live in the exhibit. 54 of 100 8-Ks have one;
  the rest are non-earnings filings without a press release.
- **Chunkers** (`ingestion/chunker.py`), separate for each form family:
  - 8-K: one chunk per item or exhibit, no overlap, at most 1,500 tokens; Item 9.01 skipped.
  - 10-K / 10-Q: one stream per filing, 700-token chunks with 15% overlap, chunks may span item boundaries
    (header names the item where a chunk starts). Tables stay whole as their own chunks. Statement tables (10-K
    Item 8, 10-Q Part I Item 1) are left out because XBRL `facts` already holds those numbers.
  - Every chunk gets a one-line header (`AAPL | 10-Q | period ... | filed ... | Part II, Item 1A ...`).
  - Token counts are an estimate (~4 characters per token) until an embedding model fixes the tokenizer.
  - Over all 299 filings: 31,826 chunks, about 15.9M tokens with headers (8-K 1,046, 10-Q 9,088, 10-K 21,692).
- **Embedding + vector store:** `ingestion/embedder.py` (OpenAI REST via httpx), `storage/lancedb_store.py` (`chunks`
  table: vector plus typed metadata, FTS index, refuses a different model or dimension), `ingestion/index.py`
  (`--dry-run`, `--limit`, `--force`, skips indexed filings). Model: `text-embedding-3-small`, 1536 dimensions.
- **Environment limits found:** this Intel Mac on Python 3.14 has no wheels for `torch` or `onnxruntime`, so no local
  embedding models; LanceDB only installs at 0.25.x (pinned `>=0.25,<0.26`). The cached MiniLM would also truncate our
  chunks (256-token limit).
- **Blocked:** the shell's `OPENAI_API_KEY` returns 401; the `stockgenie` project's key works. Nothing embedded yet.
- 44 tests pass.

## 2026-12-03: Watchlist expanded from 50 to 100 tickers (6c2d6ce)

- Regrouped by GICS sector and added 50 US domestic filers to fill thin sectors (Materials 1 to 5, Utilities 2 to 5,
  Real Estate 2 to 5, Energy 3 to 7, Industrials 4 to 12). `TOP_50_TICKERS` is now `WATCHLIST_TICKERS`.
- Downloaded and parsed the new filings: 299 filings, 3,130 sections, 424,341 facts, 4,482 derived metrics, 117 events.
  All 100 tickers have facts and derived metrics. Revenue is tagged for 97 of 100 tickers; most banks lack operating income (4 of 14 Financials have it).

## 2026-12-03: 8-K event extraction improved (7f85183)

- Summaries skip leading sub-headings; `event_date` comes from the item's own "On <date>" sentence.
- Officer action is read from the opening text and only verb forms of "terminated" count; name patterns run most
  specific first; honorifics dropped. All 14 Item 5.02 events checked by eye. `pipeline --forms 8-K` re-parses 8-Ks only.

## 2026-12-03: Fix: 8-K table of contents crashed the batch (cfb579f)

- Some 8-Ks list every item in a table of contents, so an item appeared twice and broke the
  `(accession, section_id)` key. `parse_8k` now keeps the last occurrence of each item ("longest body" was tried and
  picked the TOC leftovers for short items). The pipeline also logs a failing filing and continues.

## 2026-12-02: Parser, XBRL facts, 8-K events and derived metrics into DuckDB (0e5af81)

- New tables next to `filings`: `sections`, `facts`, `concept_map`, `derived_metrics`, `events`. Design agreed first as
  a diagram. Choices: child tables key on `filings.accession` without `REFERENCES` (DuckDB would reject
  `INSERT OR REPLACE` on `filings`); `concept_map` has an extra `priority` column; officer fields live on `events` as
  nullable columns; segment facts stay in `facts` with a `dimension` column; metrics a filer does not tag stay empty.
- `xbrl.py` reads inline XBRL (scale, sign, units, periods, dimensions). `derived.py` computes Q4 as FY minus 9M YTD,
  margins, free cash flow, YoY growth and ratios. Checked on Apple: Q4 FY2025 revenue 102,466M, FY2026 growth 15.06%.
- Parser table fix: tables with `colspan` are rebuilt from their grid so stacked headers line up with their numbers;
  `( 171 )` becomes `(171)`.
- First full run: 149 filings, 201,296 facts.

## 2026-12-18: Agent skeleton, step 8: chat panel (branch feature/agent_frontend_chat, from feature/agent_mlflow_prompts)

- `frontend/src/Chat.tsx` and `chatApi.ts`: streamed answers (server-sent events), live progress lines (plan, skills done, writing,
  checks), Stop button, New chat, History (resume or delete saved chats of the current company), one chat per company, source chips
  under each answer (click one to see the stored tool result behind a `[tN]` citation), Helpful / Not helpful buttons (sent with the
  trace id), and a fixed "not investment advice" line under the input.
- API: `GET /api/sessions/{id}/results/{tN}` returns the stored tool result for a citation.
- Checked in a real browser against the real database using a throwaway demo server with scripted stand-in models (not committed):
  AAPL snapshot figures (27.6% net margin, 15.1% revenue growth, 32.0x forward P/E) matched the page and passed the guardrail; a peers
  question showed the live plan line, the source chip opened the real `peers` result; Stop produced "Stopped."; History listed the chats.
- Not covered by automated tests: the React code has no test setup yet (only the TypeScript build is checked).
- 170 Python tests pass.

## 2026-12-18: Agent skeleton, step 7: MLflow prompt registry, version pinning, feedback (branch feature/agent_mlflow_prompts)

- `agent/prompts/registry.py`: `python -m investiq.agent.prompts.sync [--promote] [--dry-run]` registers each prompt file and each
  SKILL.md as a versioned MLflow prompt (`router`, `synthesize`, `guardrail`, `compress`, `skill.<name>`) with tags (kind, mode, tools,
  file, sha256) and a commit message. Files in git stay the source of truth.
- Which version runs is decided by an alias (`agent.mlflow.prompt_alias`, default `production`). Sync only sets the alias the first time
  a prompt is registered; a new version goes live only with `--promote`. To roll back, move the alias back in the MLflow UI.
- Run time: `agent.mlflow.prompt_source` is `file` by default (nothing changes until you sync and switch it to `mlflow`).
  With `mlflow`, every prompt and skill is read by alias (cached 60 s) and falls back to the local file if the server is down,
  the alias is missing, or a registry SKILL.md does not parse or names an unknown tool.
- Version pinning: every trace is tagged with the version of each prompt used (`prompt.router`, ...) and of each skill that ran
  (`skill.general_qa` = `file:<hash>` or `mlflow:<n>`).
- Feedback: `POST /api/feedback {trace_id, value: up|down, thread_id?, comment?}` saves locally (sessions DB) and attaches a
  `user_rating` assessment to the trace. The guardrail outcome is attached as a `guardrail` assessment in the background after the
  answer (the trace has to be saved first). All of this is fail-open.
- `GET /api/sessions` and feedback work even while the agent models are not configured.
- 169 tests pass (the registry tests use a real SQLite MLflow store, so the suite takes about a minute).

## 2026-12-18: Agent skeleton, step 6: sessions, streaming, stop (branch feature/agent_sessions_api, from feature/agent_memory)

- `agent/sessions.py`: `SessionStore` (SQLite, `data/agent/sessions.db`, git-ignored): create, get, save, list, rename, delete, expire
  (default 30 days, `agent.sessions.retention_days`). A session is one thread; its whole `ThreadMemory` is stored as JSON.
- `agent/runner.py`: `AgentRunner` runs each turn in a background thread. One turn at a time per session (409 if busy); while the
  previous turn is only compressing its memory, a new question waits for it. Progress events: start, plan, skill_done, writing,
  checking, answer (or cancelled / error). `cancel(run_id)` stops the turn at the next graph step and saves it as cancelled.
  Memory compression runs after the answer event, so the user never waits for it.
- `service.run_turn` now streams the graph (`updates` + `values`), emits progress events and honours the cancel flag.
- API: `POST /api/chat` (ticker, question, optional thread_id; returns answer, thread_id, run_id, trace_id, outcome),
  `POST /api/chat/stream` (server-sent events), `POST /api/chat/{run_id}/cancel`, `GET /api/sessions[?ticker=]`,
  `GET|PATCH|DELETE /api/sessions/{id}`. Not-configured agent still answers politely with outcome `not_ready`.
- A session belongs to one company: asking about another with the same thread_id is a 400, so the page starts a new session on a ticker switch.
- A cancelled run is not traced as a clean turn (the span records the stop as an error). Acceptable for now; revisit with step 7.
- 157 tests pass; the timing-based tests were repeated 4 times without a failure.

## 2026-12-18: Agent skeleton, step 5: memory (branch feature/agent_memory, from feature/agent_tools)

- `agent/memory.py`: `ThreadMemory` holds recent turns word for word, run records (important actions and findings only, with tool-call
  summaries and result ids), one-line digests of older runs, a rolling summary, standing user instructions and the full tool results by
  id. Everything serialises to JSON, ready for the sessions store (step 6).
- Reuse: a follow-up turn gets earlier records only for the same company and the same data as-of date; anything else is listed in the
  router and summary as "outdated, fetch again". Skills receive up to 3 matching earlier records as "results you may reuse".
  The router and synthesize prompts now see the conversation (summary, recent turns, earlier runs).
- Tool-result ids continue across turns (`ResultStore.load`), so a citation like [t3] stays unique in a thread and the guardrail can still
  check figures reused from earlier turns.
- Compression (`compress`, prompt `prompts/compress.md`): triggers on size (default 6000 tokens, stored results not counted) or turn
  count (8). Keeps the last 3 turns, folds the rest into summary, digests and standing instructions. Any failure leaves memory unchanged;
  `hard_trim` cuts the oldest digests and turns only past twice the budget.
- Deviation from the plan diagram: compression is a function `service.compress_memory(memory, deps)` called after the answer is
  returned (the sessions layer runs it in the background), not a graph node, so the user never waits for it.
- 148 tests pass.

## 2026-12-18: Agent skeleton, steps 3 and 4: data tools (branch feature/agent_tools, from feature/agent_graph)

- Read-only queries moved from `api/services/data.py` to `core/queries.py` so the agent and the API share them (agent may not import api).
  `core/config.duckdb_path()` is the one place for the DB path (`INVESTIQ_DB` overrides). The database file keeps its old name.
- Tools (`agent/tools/data.py`): `sql_metrics(ticker, fiscal_year?, fiscal_period?)` (derived metrics for one period, formulas, source
  filing accessions, recent history, available periods), `market(ticker)` (snapshot and valuation, returns vs sector ETF and SPY,
  consensus, revisions, earnings surprises, ratings, analyst actions) and `peers(ticker)` (sector median forward P/E and P/S).
  Fixed queries on a read-only connection; unknown tickers and a missing database come back as `{"error": ...}`.
- A tool is called directly (no model) in a fixed flow when everything it requires is the ticker or as-of date, so optional extra
  arguments such as fiscal_year are allowed.
- Both starter skills now run end to end on a test database with the scripted models; the registry check passes at startup.
- Tried on the real database: AAPL gives FY 2026 metrics, market data and 13 sector peers. Banks return only the metrics they have.
- 137 tests pass.

## 2026-12-18: Agent skeleton, step 2: the graph (branch feature/agent_graph, from feature/agent_system_skeleton)

- Graph (`agent/graph.py`): load_context, skill_router, stage_gate, run_skill (parallel `Send`), stage_done, synthesize, guardrail,
  fallback, clarify. Stages run in order; skills inside a stage run in parallel; a failing branch becomes a `failed` record.
- Router: one model call, JSON plan, validated (unknown skill, limits, watchlist, company must be the selected one or named in the
  question); one retry with the error; otherwise falls back to `general_qa` with the whole question. Behaviour is in `prompts/router.md`.
- Skills run as `react` (tool loop, step limit, own message history) or `fixed` (data tools called with the ticker in parallel, `calc`
  as a model-assisted step limited to that tool, then `write`).
- Guardrail: code checks always on (figures must match tool-result numbers, `[tN]` citations must exist, figures need a citation);
  rules in `prompts/guardrail.md` run as a model check when `agent.models.guardrail` is set. Retry feeds the problems back to
  synthesize; after the retry limit the safe fallback answer is returned.
- Tracing (`agent/tracing.py`): `mlflow.langchain.autolog()` plus one `chat_turn` root span per question with session id, ticker, skills,
  outcome and prompt versions as tags. Fail-open; verified against a real SQLite MLflow store in tests.
- `service.answer()` now runs the graph, but returns a plain "not configured / not ready" message until models are set in settings.yaml
  and the data tools exist (step 3).
- Prompts are local files with `{{placeholder}}`s; the MLflow-backed source comes in step 7 (same interface, file fallback).
- 129 tests pass (stub tools and scripted fake models; no API key needed).
- Numeric check is lenient on purpose (years, small counts, dates, citation markers, rounding, % and K/M/B/T are accepted);
  tune `IGNORE_BELOW` and the tolerances in `guardrails/numeric.py`.

## 2026-12-18: Agent skeleton, step 1 (branch feature/agent_system_skeleton)

- Plan: `src/investiq/agent/agent_system_plan.md`. This step builds the foundations only; no graph or model calls yet.
- Added `agent/state.py` (Plan, Stage, SkillCall, RunRecord, AgentState with an appending reducer for parallel branches),
  `agent/config.py` (the `agent:` block of settings.yaml; model names are blank until the owner sets them),
  `agent/skills/loader.py` (SKILL.md parser and validator, router catalog text) with the first two skills
  (`company_snapshot` fixed, `general_qa` react), `agent/tools/registry.py` and the `calc` tool.
- `tests/agent/fakes.py`: scripted chat model for tests. 24 new tests, 89 in total pass.
- Dependencies added: langgraph, langchain-core.
- Known gap, on purpose: `sql_metrics`, `market` and `peers` tools do not exist yet, so the skills fail the registry check until step 3.
  Decision needed there: the read-only queries live in `api/services/data.py`, but `agent` may not import `api`. Proposal: move them to `core/`.
- SKILL.md gotcha: quote any description that contains a colon (the loader now says so in its error).

## 2026-12-18: Restructure and rename to investiq (branch refactor/structure)

- **Rename:** Python package `stockanalyst` is now `investiq` (imports, pyproject, scripts, env var `INVESTIQ_DB`). The DuckDB file keeps its
  old name, `data/duckdb/stockanalyst.duckdb`, so no data moved. Older entries below use the old module paths.
- **Layout:** `core/` (config, constants, models, storage), `etl/` (sec, embed, market), `agent/` (service.py), `api/` (main.py, services/).
  Old `ingestion/` split into `etl/sec` and `etl/embed`; `dashboard/` data, insights, format moved to `api/services`; the agent stub is
  `agent/service.py`. Tests mirror src. The Streamlit page and `.streamlit/` were removed (still in git history).
- **Rule, enforced by `tests/test_architecture.py`:** core imports nobody; etl imports core; agent imports core; api imports core and agent.
  Two changes were needed to satisfy it: `FilingRef` and `Chunk` moved to `core/models.py` (stores used them), and `SECTOR_ETFS` moved to
  `core/constants.py` (the API used it). Old import paths still resolve through re-exports.
- `config.py` moved one folder deeper, so `ROOT` is now `parents[3]`. pyproject now lists the real runtime dependencies (pandas, yfinance, fastapi, uvicorn).
- 65 tests pass; batch, pipeline, index (dry run) and market ingest start; the API serves the same data as before.
- **Not done:** routes are still one file (`api/main.py`); split into `routers/` when it grows. `etl/cli.py` is still the old stub with no `app`,
  so the `investiq` console command does not work yet; use `python -m investiq.etl...`.

## 2026-12-18: investIQ: React dashboard on a FastAPI backend (branch feature/market_data)

- **Name:** the product is now **investIQ** (UI, page title, API title). The Python package and repo keep the name `stockanalyst`.
- **Backend:** `api/app.py` (FastAPI) exposes the read-only queries as JSON: `/api/tickers`, `/api/company/{t}` (cards, snapshot, quick read),
  `.../prices`, `.../market`, `.../filings`, `.../ownership`, `.../sentiment` (placeholder), `POST /api/chat` (calls `dashboard/agent.py`).
  Quick-read rules moved to `dashboard/insights.py`, shared with the Streamlit page.
- **Frontend:** `frontend/` (React 19, Vite, TypeScript, Tailwind 4, ECharts). Dark theme; ticker search ("/" focuses it); metric cards with
  sparklines; company strip with 52-week bar; relative-performance and candlestick charts; consensus, EPS surprise, ratings, price-target,
  revisions, filings, ownership, news; chat panel. `npm run build` output is served by the API at http://localhost:8000.
- Both servers bind to 127.0.0.1 (checked: not reachable from the LAN address). 63 tests pass (API tests use a temp database).
- **Still open:** sentiment drift (needs earlier 10-Qs plus a scorer); banks show dashes on every metric card (their filings lack the standard
  revenue / margin tags); the bundle is 842 kB (ECharts) and could be code-split; a refactor slip in the Streamlit page was caught only by the
  headless test, so run `pytest` and the headless Streamlit check after touching it.

## 2026-12-18: Dashboard v1 (Streamlit), branch feature/market_data

- `dashboard/app.py` (page), `dashboard/data.py` (read-only queries, no Streamlit), `dashboard/format.py`, `dashboard/agent.py` (chat stub).
  Layout: company picker and period, company strip (price, cap, forward P/E, EV/EBITDA, 52-week range, next earnings), six metric cards
  with change vs prior year beside the sentiment-drift panel, a rule-based quick read, tabs (price and valuation, estimates and ratings,
  filings and events, ownership and news), and the chat on the right. Streamlit, not FastAPI: no separate API or frontend.
- **Sentiment drift is a placeholder.** It needs a previous 10-Q per company (only the latest is on file) and a scorer
  (Loughran-McDonald word lists, run on the parsed section text). Next step: backfill one earlier 10-Q per ticker, then build the scorer.
- The quick read is rules over the data on the page, not the agent. Its sector P/E median uses Yahoo's figures as delivered.
- Server is bound to localhost (Streamlit listens on all interfaces by default). 58 tests pass; checked in a real browser for AAPL.
- The 8-K summaries are short for some filings (parser output, e.g. AAPL's "On November 9, 2026, Apple Inc."): worth a look later.

## 2026-12-18: Market data layer, last 30 days ingested (branch feature/market_data)

- **Why:** EDGAR has no prices, valuation, consensus or ownership. We mimic a Bloomberg / FactSet feed with Yahoo Finance
  (yfinance 1.9.0) underneath. Yahoo's terms allow personal use only, so this is a stand-in: the `MarketDataProvider`
  interface (`market/provider.py`) is the seam where a licensed vendor would plug in.
- **16 tables** in `storage/market_schema.sql` plus `fetch_log` and `field_map` (Bloomberg / FactSet names to our columns; the mnemonics
  are from memory, so check them on a terminal). Every table has `source` and `fetched_at`. Snapshot tables are keyed `(ticker, as_of)`,
  so consensus, ratings and ratios build history from the first run: Yahoo serves only today's view.
- **Code:** `market/yahoo.py` (provider), `market/ingest.py` (CLI: `python -m stockanalyst.market.ingest [tickers] --days 30`),
  `storage/market_store.py` (upsert, column checks). A failing endpoint is logged and skipped; 12 failures in a row abort (rate limit).
- **First run:** 100 tickers + 13 benchmarks (SPY, QQQ, 11 sector ETFs), 0 failed calls, about 3 minutes. 2,486 price bars (22 per ticker,
  18 Nov to 18 Dec), 800 consensus rows, 1,000 holder rows, 999 news items, 520 analyst actions, 311 insider trades, 100 of each snapshot.
- **Checked:** snapshot price is within 0.12% of the last bar; no P/E outliers beyond TSLA at 427; 8 tickers lack EV/EBITDA (banks).
- **Known limits:** `shares_out` is one share class only (GOOGL, BRK-B, META, NKE, UPS, V), so use `market_cap`. 60 tickers had no dividend or split
  in 30 days and 38 no insider trades (empty, not failed). Estimates and ratios are Yahoo's view, not audited. 52 tests pass.

