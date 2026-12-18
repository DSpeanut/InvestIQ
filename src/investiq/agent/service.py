"""The agent's public entry point. The API calls `answer(ticker, question, history)` and shows the Markdown it returns.

Step 2 wires the graph. The data tools (sql_metrics, market, peers) arrive in step 3 and sessions/memory in steps 5-6, so
until the models are set in config/settings.yaml and the tools exist, `answer` returns a plain message instead of failing."""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from investiq.agent import tracing
from investiq.agent.config import AgentSettings, load_agent_settings
from investiq.agent.deps import Deps
from investiq.agent.graph import build_graph
from investiq.agent.evidence import ResultStore
from investiq.agent.llm import make_models
from investiq.agent.memory import ThreadMemory, compress
from investiq.agent.skills.loader import load_skills
from investiq.agent.tools.registry import default_registry

log = logging.getLogger(__name__)


class AgentNotReady(Exception):
    """Raised when the agent cannot run yet (models not set, tools missing). The message is safe to show the user."""


@dataclass
class Runtime:
    settings: AgentSettings
    deps: Deps
    trace_ids: dict[str, str | None] = field(default_factory=dict)


_runtime: Runtime | None = None


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        settings = load_agent_settings()
        skills, registry = load_skills(), default_registry()
        try:
            registry.check_skills(skills)
        except KeyError as e:
            raise AgentNotReady(f"The analyst agent is not ready: {e.args[0]}") from e
        try:
            models = make_models(settings)
        except ValueError as e:
            raise AgentNotReady(f"The analyst agent is not configured yet: {e}") from e
        tracing.setup_tracing(settings.mlflow)
        _runtime = Runtime(settings, Deps(models=models, registry=registry, skills=skills, settings=settings))
    return _runtime


def data_as_of() -> str:
    """The date of the newest market data, as text. Memory is reused only while this has not changed."""
    try:
        from investiq.core import queries as q
        from investiq.core.config import duckdb_path

        con = q.connect(duckdb_path())
        try:
            return str(q.data_as_of(con).get("prices") or "")[:10]
        finally:
            con.close()
    except Exception:
        return ""


def run_turn(deps: Deps, ticker: str, question: str, history: list[dict], thread_id: str,
             memory: ThreadMemory | None = None, as_of: str | None = None) -> tuple[dict, str | None]:
    """One question through the graph, traced. With `memory`, the turn sees earlier turns and runs, and is added to it afterwards."""
    ticker = ticker.upper()
    as_of = data_as_of() if as_of is None else as_of
    store = ResultStore.load(memory.results) if memory else ResultStore()
    turn_deps = Deps(models=deps.models, registry=deps.registry, skills=deps.skills, settings=deps.settings,
                     store=store, prompts=deps.prompts)
    inputs: dict = {"ticker": ticker, "question": question, "history": history, "as_of": as_of}
    if memory:
        inputs.update(history=memory.history(deps.settings.memory.verbatim_turns), summary=memory.summary_text(ticker, as_of),
                      memory_records=memory.valid_records(ticker, as_of))
    graph = build_graph(turn_deps)
    result, trace_id = tracing.traced_turn(lambda: graph.invoke(inputs), thread_id=thread_id, ticker=ticker, question=question)
    if memory:
        memory.record_turn(question, result.get("answer", ""), ticker, as_of, result.get("records", []), store)
    return result, trace_id


def compress_memory(memory: ThreadMemory, deps: Deps) -> bool:
    """Run after the answer has been returned (the sessions layer calls it in the background). Never raises."""
    model = deps.models.get("compress")
    if model is None or not memory.needs_compression(deps.settings.memory):
        return False
    try:
        return compress(memory, model, deps.prompts.get("compress").text, deps.settings.memory)
    except Exception:
        log.exception("memory compression failed")
        return False


def answer(ticker: str, question: str, history: list[dict]) -> str:
    """Contract with the chat panel: returns the reply as Markdown. `history` is earlier {"role", "content"} messages, oldest first."""
    try:
        runtime = get_runtime()
    except AgentNotReady as e:
        return f"{e}\n\nSet the models under `agent.models` in `config/settings.yaml` and make sure the data tools are installed."
    try:
        result, _ = run_turn(runtime.deps, ticker, question, history, thread_id=uuid.uuid4().hex)
    except Exception:
        log.exception("agent run failed")
        return "Something went wrong while answering. The error was logged; please try again."
    return result.get("answer") or "I could not produce an answer."
