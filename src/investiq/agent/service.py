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
from investiq.agent.llm import make_models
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


def run_turn(deps: Deps, ticker: str, question: str, history: list[dict], thread_id: str) -> tuple[dict, str | None]:
    """One question through the graph, traced. Each turn gets its own evidence store."""
    from investiq.agent.evidence import ResultStore

    turn_deps = Deps(models=deps.models, registry=deps.registry, skills=deps.skills, settings=deps.settings,
                     store=ResultStore(), prompts=deps.prompts)
    graph = build_graph(turn_deps)
    return tracing.traced_turn(
        lambda: graph.invoke({"ticker": ticker, "question": question, "history": history}),
        thread_id=thread_id, ticker=ticker, question=question,
    )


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
