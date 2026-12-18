# investIQ agent: system plan

Status: plan, nothing built yet. Date: 2026-12-18. Package location: `src/investiq/agent/`.

## 1. Decisions made

| Topic | Decision |
|---|---|
| Framework | LangGraph for the graph. `langchain-core` (plus the small provider package you choose) for chat models, tools and structured output. Router, plan executor, skill loader and guardrail checks are our own code. |
| Skills | Skill-based. Each skill is a `SKILL.md` that says whether it runs as `react` or `fixed`. Built one by one. First two: `company_snapshot` (fixed) and `general_qa` (react). |
| Router | One LLM call that reads the skill catalog (name and description only). Behaviour is controlled by `router.md`. |
| Multi-skill questions | The router returns a plan: ordered stages, several skills per stage. Skills in one stage run in parallel, stages run in order. Parallel and sequential rules are written by the owner in `router.md`. |
| Sub-questions | The router writes one sub-question per skill. The full question is not passed to every skill. Rewrite quality is tuned in `router.md`. |
| Guardrail | Rules live in `guardrail.md` (owner written). Numeric and citation checks also run as code. |
| Models | Configured by the owner, per node, in settings. No keys in code. |
| Prompt versioning | MLflow Prompt Registry. Source files stay in git. |
| Tracing | MLflow Tracing from the first skeleton, so every run is inspectable (section 9a). |
| Memory | Conversation memory and per-skill run logs in a thread. Compressed by size. Long-term user memory later. |

## 2. Main graph

```
START
  -> load_context        ticker, thread memory, data as-of date
  -> skill_router        LLM + router.md + skill catalog -> plan
  -> plan_executor       for each stage in the plan:
       stage N: one branch per skill, in parallel (LangGraph Send)
         branch = load_skill -> react_node OR fixed_flow_node (per skill.mode) -> run record
       join: evidence from all branches is appended to state
     (next stage reads earlier stages' evidence; repeat until the plan is done)
  -> synthesize          LLM merges evidence into one answer with citations
  -> guardrail           guardrail.md (LLM check) + numeric and citation checks (code)
       pass                          -> END
       fail, retries left            -> synthesize (problems fed back)
       fail, no retries left         -> safe fallback answer -> END
  -> compress_memory     after the answer is returned, only when over budget
```

Diagram image: `investiq-agent-structure.png` (also shown in the earlier plan page).

## 3. Router and plan

`router.md` contains: the routing rules, how to write sub-questions, and when to use parallel or sequential stages. The code fixes only the output format.

Plan format (structured output):

```json
{
  "stages": [
    {"skills": [
      {"skill": "company_snapshot", "ticker": "AAPL", "sub_question": "..."},
      {"skill": "general_qa",       "ticker": "MSFT", "sub_question": "..."}
    ]},
    {"skills": [
      {"skill": "general_qa", "ticker": "AAPL", "sub_question": "Compare with the stage 1 results ..."}
    ]}
  ],
  "clarify": null
}
```

- A plan with no matching skill uses the fallback (`general_qa`), or sets `clarify` with a question for the user.
- Ticker rule: the picker ticker is the default. If the question names another company, the router uses it, or asks. The scope guardrail follows the same rule.
- Limits: a maximum number of stages and of skills per plan (settings).

## 4. Skills

Each skill is a folder with `SKILL.md`:

```
---
name: company_snapshot
description: one or two sentences the router reads
mode: fixed            # fixed | react
tools: [sql_metrics, market, calc]
steps:                 # fixed mode only
  - parallel: [sql_metrics, market]
  - calc
  - write
max_steps: 6           # react mode only
---
(instructions, output template, rules for the answer)
```

First two skills:

| Skill | Mode | Tools | Notes |
|---|---|---|---|
| `company_snapshot` | fixed | sql_metrics, market, calc | Metrics, valuation, estimates, short summary. Uses data already in DuckDB. |
| `general_qa` | react | sql_metrics, market, peers, calc | Fallback for open questions. |

Later: `earnings_review`, `peer_comparison`, `event_timeline`, `sentiment_drift`, `filing_qa` (needs embeddings and the OpenAI key).

Parallel branches: each branch has its own message history and step limit. Only its final run record goes back to the shared state. One failed branch returns "failed: reason" and does not stop the stage.

## 5. Tools

LangChain tools in a registry. Each skill lists the tools it may use, and only those are given to it.

- `sql_metrics`: derived and XBRL metrics. Fixed, parameterised queries on a read-only connection. No free-form SQL from the model.
- `market`: price, valuation, consensus, ratings, holders, news (from the market tables).
- `peers`: peer valuation from the same sector.
- `calc`: ratios and deltas, so the model does no arithmetic.
- `retrieve_filings`: later, after the embeddings are done.

Tool results get an id and are stored. Results are cached within a run and a session. Every tool has a time limit.

## 6. Memory

Layer 1, conversation: the last 3 turns word for word, plus a rolling summary of older ones.
Layer 2, run logs: after each skill run, one compact record:
- the sub-question, skill name and skill version
- tool calls as one line each (tool, key arguments, short result)
- key findings and the reason behind each decision
- the final conclusion
- ids of the stored tool results

Not stored in context: raw tool output (kept by id, fetched when needed), full react message loops, drafts.

Use on the next turn:
- The router sees the list of run records and the summary, so follow-ups become standalone sub-questions.
- A new branch starts fresh but receives the prior records that match its skill, ticker and topic.
- Records are reused only for the same ticker and the same data as-of date. Otherwise the data is fetched again.

Compression (`compress.md`, small model, runs after the answer):
- Trigger: memory over about 6k tokens, or 8 turns, whichever comes first. Both are settings.
- Keep the last 3 turns verbatim. Fold older turns into the summary. Shrink older run records to one-line digests. Target about 1.5k tokens.
- Never drop: the current ticker and as-of date, instructions the user gave in chat, figures that later answers use (kept with their tool-result ids).
- On failure, memory stays as it is and the next turn retries. A hard size cap cuts the oldest digests last.
- Test: ask follow-ups after compression and compare with the uncompressed run.

Layer 3, long-term user memory (preferences, favourite peers): after the first end-to-end version. Stored locally, readable and editable by the user.

## 7. Sessions

- A session is one chat thread with a `thread_id`, created by "new chat" or by switching the ticker in the picker.
- State is saved in SQLite through a LangGraph checkpointer, so a session survives a restart and can be reopened.
- Lifecycle: list, resume, rename, delete, expire old sessions after a set time.
- One run at a time per session. A second question waits or is rejected.
- Stop button cancels the graph. The partial run is marked cancelled in the log.
- API:
  - `POST /api/chat` with `ticker`, `question`, `thread_id`; streams progress and the answer; returns the run id.
  - `GET /api/sessions`, `GET /api/sessions/{id}`, `DELETE /api/sessions/{id}`.
  - `POST /api/chat/{run_id}/cancel`.
  - `POST /api/feedback` (thumbs up or down for a run id).

## 8. Guardrail

- `guardrail.md` (owner written, versioned in MLflow) holds the rules, for example no buy or sell advice, scope, and how to treat figures.
- Code checks, always on:
  - every figure in the answer matches a stored tool result
  - every cited filing section or source exists
  - scope: the selected or named company and the data on hand only
- On failure: retry synthesize with the problems listed, up to a set number of retries, then the safe fallback answer that says what could not be verified.
- The disclaimer line ("not investment advice") is fixed text shown by the UI, not generated by the model.
- Prompt injection: text from filings, news and analyst notes is untrusted data. Skills and prompts treat it as content only. Tools are read-only.

## 9. Prompts and MLflow

Files kept in git and registered as versioned prompts by a sync command:

| File | Registry name |
|---|---|
| `prompts/router.md` | `router` |
| `skills/<name>/SKILL.md` | `skill.<name>` |
| `prompts/synthesize.md` | `synthesize` |
| `prompts/guardrail.md` | `guardrail` |
| `prompts/compress.md` | `compress` |

- The runtime loads each prompt by alias (for example `production`) and falls back to the local file if MLflow is not reachable. The run records which source it used.
- Each run records the version of every prompt it used.
- Tracing is described in section 9a.
- To check before building: the current MLflow prompt-registry and tracing APIs and their storage requirements (a SQLite backend is likely needed).

## 9a. Tracing (MLflow)

One trace per question. Everything the agent does appears as spans under it, so a bad answer can be opened and followed step by step.

```
trace: chat turn (thread_id, ticker, question)
  load_context
  skill_router            prompt version, input, plan returned
  plan_executor
    stage 1
      branch: company_snapshot    skill version, sub-question
        tool spans                tool, arguments, result id, time
        LLM spans                 model, tokens, latency
      branch: general_qa          (parallel, its own spans)
    stage 2 ...
  synthesize              prompt version, evidence ids used
  guardrail               rules version, numeric and citation results, retry count
  compress_memory         only when it ran
```

- **Automatic capture:** `mlflow.langchain.autolog()` records LangGraph and LangChain calls (model calls, tool calls, tokens). Our own code (router, plan executor, skill loader, guardrail checks) gets explicit spans with `@mlflow.trace`.
- **Attributes on every trace:** `thread_id`, ticker, data as-of date, selected skills and their modes, versions of every prompt used and where each came from (MLflow or local file), total tokens, estimated cost, outcome (passed, retried, fallback, cancelled).
- **Sessions:** traces of one thread are grouped by `thread_id`, so a whole conversation can be replayed in order.
- **Run id:** the id the API returns for a question is the trace id. Thumbs up or down from `POST /api/feedback` is attached to that trace as feedback, and guardrail results are attached as assessments.
- **Evals:** later eval runs read these traces and score routing, numeric accuracy and citations.
- **Never breaks an answer:** if the MLflow server is unreachable, tracing is skipped and the answer still returns. A warning is logged.
- **Data stays local:** the tracking store is on this machine (SQLite and a local artifact folder, git-ignored). Traces hold prompts and tool results, so they are not shared. Tracing can be switched off in settings.
- **Viewing:** `mlflow ui` for now. Showing a "view trace" link in the chat panel can come later.

## 10. Configuration

`config/settings.yaml` gets an `agent` section (owner fills in):
- model per node: router, skill nodes, synthesize, guardrail, compress
- limits: max stages, skills per plan, react steps, retries, tool timeout, token and cost cap per question, concurrency cap
- memory: verbatim turns, compress token threshold, compress turn threshold
- MLflow tracking URI, experiment name (`investiq-agent`), prompt aliases, tracing on or off

Secrets in `.env` only (already git-ignored).

## 11. Folder layout

```
src/investiq/agent/
  agent_system_plan.md   this file
  service.py             answer(...) and stream(...): the public entry points
  graph.py               builds the LangGraph
  state.py               AgentState, Plan, RunRecord, evidence reducer
  memory.py              thread memory, run logs, compression
  sessions.py            session store (SQLite checkpointer) and lifecycle
  tracing.py             MLflow setup, autolog, span helpers, fail-open wrapper
  nodes/                 context, router, plan_executor, load_skill, react, fixed, synthesize, guardrail, compress
  skills/                company_snapshot/SKILL.md, general_qa/SKILL.md, loader.py
  tools/                 registry.py, sql_metrics.py, market.py, peers.py, calc.py
  guardrails/            numeric.py, citations.py, scope.py
  prompts/               router.md, synthesize.md, guardrail.md, compress.md, sync.py
tests/agent/             mirrors the above; uses a fake LLM
evals/                   golden questions (later)
```

Dependency rule stays: `agent` imports `core` only; `api` calls `agent`. The architecture test must pass.

## 12. First version scope

In: sessions, the main graph with router, plan executor and parallel branches, the two skills, tools (sql_metrics, market, peers, calc), memory layers 1 and 2 with compression, guardrail (rules plus code checks), MLflow prompt sync and tracing, streaming progress, timeouts, retries and budgets, prompt-version pinning, citation display format, tests with a fake LLM.

Out for now: long-term user memory, `filing_qa` and embeddings, evals set, feedback analytics, other skills.

## 13. Build order

1. State, plan schema, skill loader, tool registry, fake LLM and tests.
2. Graph skeleton: context, router, plan executor with parallel branches, synthesize, guardrail, with the fake LLM. MLflow tracing is added here (`tracing.py`, spans, trace attributes), so every later step is already traced.
3. `company_snapshot` (fixed) end to end on real data.
4. `general_qa` (react) end to end.
5. Memory and run logs, then compression.
6. Sessions and the API routes, streaming.
7. MLflow prompt sync and prompt-version pinning (tracing already in place from step 2); feedback attached to traces.
8. Wire the chat panel in the frontend.
9. Real models and keys (configured by the owner), then the first end-to-end run and review.

## 14. Open items

- Models and keys per node (owner).
- Content of `router.md` parallel and sequential instructions and `guardrail.md` rules (owner).
- Exact MLflow version behaviour for prompts.
- Whether a thread is ever allowed to span two tickers (current plan: switching the picker starts a new thread).
- Retention period for old sessions.
