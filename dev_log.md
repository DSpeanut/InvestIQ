# Development log: investIQ

What I built, in the order I did it, and why. The point of this file is the thinking: the options I looked at, what I chose, and how I checked it worked.

**How I worked.** I built this with an AI coding assistant (Claude Code). I set the goals, designed the product and the agent architecture, chose between options, and reviewed and tested what was produced. Where the assistant proposed options, I say so, and I note which ideas were mine.

`log.md` is the day-by-day technical record. This file is the story and the decisions.

---

## 1. Data foundation: SEC filings

- **Goal:** a research tool for a 100-company watchlist across the GICS sectors built on primary-source data, not on a model's memory.
- Built an EDGAR pipeline: download the latest 10-K, 10-Q and 8-K for each company, parse the filing sections, extract XBRL facts, and store everything in DuckDB.
- **Decision: do the numbers from structured data, not from the LLM.** Figures come from XBRL facts and are turned into derived metrics (margins, growth, free cash flow, debt/equity) by fixed formulas. Reason: a model doing arithmetic on text is the main way an analyst tool produces wrong numbers.
- Added 8-K event extraction (item code, category, officer changes) so corporate events are queryable.
- **Decision: embeddings later.** Chunking and a LanceDB vector store are built, but I did not embed with OpenAI yet because I had no key. I chose to carry on with SQL-based analysis first rather than block on it.
- Re-ran ingestion from scratch after clearing the data, to check the pipeline is repeatable. Result: 299 filings, about 425k XBRL facts, 4,563 derived metrics.
- Kept a compliant SEC User-Agent in a git-ignored `.env`, with rate limiting, as SEC policy requires.
- Found parse gaps (10 filings with no sections, one with no facts) and wrote them down as open items rather than hiding them.

## 2. Querying and the first UI

- Asked how to query the data quantitatively. **Decision:** SQL on DuckDB is the quantitative layer; I looked at sample derived metrics and tables before building on them.
- **My design for the dashboard** (drawn as a mockup before any code): a company picker, headline metrics on top, analysis below, a chatbot on the right, and a sentiment-drift panel next to the metrics that compares the latest 10-Q with the previous one.
- Built a first version in Streamlit to prove the data and layout quickly.

## 3. Market data: mimic a Bloomberg/FactSet feed

- Asked what Yahoo Finance adds beyond EDGAR, and whether an investment desk would actually need it.
- **My decision:** I have no Bloomberg or FactSet licence, so I would **mimic their behaviour** with Yahoo Finance as the source behind a provider interface, so it can be swapped for a licensed feed later.
- Designed 16 tables (prices, valuation, consensus and revisions, ratings, holders, insider trades, news and more) plus a fetch log and a field map to Bloomberg-style mnemonics. Snapshot tables are keyed by company and date and use upserts, so re-runs are safe.
- Added a circuit breaker (stop after 12 consecutive endpoint failures) so a Yahoo outage cannot burn through the run.
- Ingested the last 30 days. Checked it: snapshot price within 0.12% of the last close, and a P/E outlier traced to a real data point (TSLA), not a bug.
- Noted the licence limit in the docs: Yahoo's terms allow personal use only, so this is a stand-in, not a production feed.
- Handled data quirks I found: Yahoo's dividend yield is a percent, share counts cover one share class for some companies (so I use market cap), and banks lack revenue and margin tags.

## 4. The investIQ dashboard

- **Decision: FastAPI + React/Vite instead of staying on Streamlit.** I asked whether it was FastAPI-based, then chose React and Vite because I wanted a better visual result. Chose a dark theme. Options I weighed: stay on Streamlit (fast, limited design), or an API plus a React front end (more work, much better control).
- Named the product **investIQ**.
- Security: bound the servers to localhost only, after finding Streamlit listens on all interfaces by default. I verified the LAN address was unreachable.
- Tested in a real browser (screenshots) for a normal company and for a bank, and fixed what I saw: clipped tables, timestamps in dates, label wording, a ratings chart in the wrong month order.

## 5. Git workflow and a decision under constraints

- Pushed the work as a feature branch and asked for a pull request. The GitHub CLI was not installed and the login did not complete.
- **Decision:** rather than stall, merge locally into `develop` after checking for conflicts and running the tests (63 passing), and accept that there is no PR record. I noted that trade-off.

## 6. Restructure and rename

- Asked what a typical layout looks like for frontend, backend, agent and ETL together, then chose to restructure **after** the merge so the move was a clean, reviewable change.
- **Decision: rename the package to `investiq`** and split it into `core`, `etl`, `agent` and `api`. **Kept the database file name** unchanged so no data moved.
- Rule I wanted enforced, not just documented: `etl` is the only writer; `agent` and `api` only read; `core` imports nothing. Added a test that fails if an import breaks it. It caught two real violations (shared records and a sector map), which I fixed by moving them into `core`.

## 7. Agent: design before code

I designed the agent architecture first and reviewed diagrams before any implementation.

- **My architecture:** a skill-based agent on LangGraph with two kinds of execution node, **react** (the model picks tools in a loop) and **fixed flow** (the skill defines the steps). Each skill file says which mode it uses, and supplies its own instructions and tools. After execution the answer is synthesised and passed through a guardrail.
- **Framework choice:** I asked whether LangChain/LangGraph was the only option. We compared Pydantic AI, vendor SDKs, LlamaIndex, DSPy and multi-agent frameworks. **Chose LangGraph plus the small LangChain pieces** (model interface, tools) because it matches the graph I drew, supports parallel branches, and keeps model choice configurable per node.
- **Router:** options were keyword rules first, or one LLM call over a skill catalogue. **I chose the catalogue.** I also decided the router should plan a sequence or parallel set of skills, not just pick one.
- **My decision on controllability:** keep router behaviour in a file (`router.md`), including how sub-questions are rewritten and when to run in parallel versus in sequence, so I can tune it without changing code.
- **Guardrail:** options were block-and-retry versus warn. I decided the rules live in a written instruction file I control, and the assistant added code checks that always run (numbers must match tool output, citations must exist).
- **Models:** I will configure them myself, one per node, so none are hard-coded.
- **MLflow:** I asked for skill files to be version-controlled in MLflow, and added tracing as a second requirement.
- Asked what was missing from the design. That led to sessions, prompt-injection handling, timeouts and budgets, streaming progress, caching, and evals. I picked which of these go into the first version and which wait.

## 8. Memory design

- Asked how follow-up questions work across skills when parallel branches do not share context.
- **Decision:** share by logging only important actions and findings per skill run, not full reasoning, to avoid context explosion. Compress by size (about 6k tokens) or turn count (8), keep the last 3 turns verbatim, and never drop the company, the data date, my formatting instructions, or figures that later answers depend on.
- Rule for reuse: earlier results are only reused for the same company and the same data date; otherwise they are fetched again, so stale numbers cannot leak into an answer.
- Wrote this up as `src/investiq/agent/agent_system_plan.md` and committed it before building.

## 9. Building the agent in steps

My instruction was to build skeletons, one important step per branch, pushed each time, so I can debug afterwards. Starting with one skill of each type to prove the whole path.

- **Step 1:** plan schema, skill loader and validator, tool registry, an exact-arithmetic tool, and a scripted fake model for tests.
- **Step 2:** the graph. Validated router output with one retry and a safe fallback; parallel skill branches; a failed branch no longer stops the others; guardrail with retry; MLflow tracing that never breaks an answer.
- **Steps 3 and 4:** real data tools on the database. The agent could not import from the API layer, so I moved the shared read-only queries into `core`. The tools run fixed queries only; the model never writes SQL.
- **Step 5:** thread memory and compression, with the failure rule that compression errors leave memory unchanged.
- **Step 6:** saved sessions, background runs, streamed progress, a Stop button, one run at a time per session.
- **Step 7:** MLflow prompt registry with aliases. New versions do not go live without an explicit promote, and the app falls back to the local file if the registry is down. Every trace records the versions used. Feedback attaches to traces.
- **Step 8:** the chat panel in the dashboard, with sources that open the stored tool result behind each figure.
- Checked it in a real browser against the real database using scripted stand-in models: the answer's figures matched the dashboard and passed the number check; Stop, History and source chips worked.

## 10. Testing and verification habits

- 170 automated tests, including the layering rule, parallel branches, retries, cancellation, memory compression, and a real MLflow store.
- Repeated the timing-sensitive tests several times to check for flakiness.
- Numbers in answers are checked in code against tool results, not trusted to the model.
- Where tests found a design mistake (for example a layering violation, or an annotation done on the answer path), I changed the design rather than the test.

## 11. Known gaps and next steps

- The agent needs real models and keys, plus my router and guardrail rules (the current prompts are placeholders).
- Embeddings (filing search) wait on an OpenAI key; the filing question-answering skill depends on them.
- Sentiment drift panel is a placeholder until earlier 10-Qs are loaded and scored.
- Bank-specific metrics, the 10 unparsed filings, and an evals set are still open.
- No React tests yet, and a cancelled run is traced as an error.
- Yahoo data is a personal-use stand-in for a licensed feed.
