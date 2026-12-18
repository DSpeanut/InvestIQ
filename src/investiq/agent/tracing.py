"""MLflow tracing, fail-open: if MLflow is missing, misconfigured or switched off, the agent still answers.

One trace per chat turn. LangGraph and LangChain calls (nodes, models, tools) are captured by mlflow.langchain.autolog();
the turn itself is wrapped in one root span so it carries the thread id, ticker, plan, prompt versions and outcome."""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Callable

from investiq.agent.config import MlflowSettings
from investiq.core.config import ROOT

log = logging.getLogger(__name__)
_enabled = False


def _resolve_uri(uri: str) -> str:
    """A relative sqlite path in settings is relative to the project root, not to wherever the server was started."""
    if uri.startswith("sqlite:///") and not uri.startswith("sqlite:////"):
        path = ROOT / uri.removeprefix("sqlite:///")
        path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{path}"
    return uri


def configure(settings: MlflowSettings) -> bool:
    """Point MLflow at the configured store and experiment (used by tracing and by the prompt registry). False if it cannot."""
    try:
        os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
        import mlflow

        mlflow.set_tracking_uri(_resolve_uri(settings.tracking_uri))
        mlflow.set_experiment(settings.experiment)
        return True
    except Exception as e:
        log.warning("MLflow is not available: %s", e)
        return False


def setup_tracing(settings: MlflowSettings) -> bool:
    global _enabled
    _enabled = False
    if not settings.tracing:
        return False
    try:
        import mlflow

        if not configure(settings):
            return False
        mlflow.langchain.autolog()
        _enabled = True
    except Exception as e:  # tracing must never break an answer
        log.warning("MLflow tracing is off: %s", e)
    return _enabled


def enabled() -> bool:
    return _enabled


def traced_turn(fn: Callable[[], dict], *, thread_id: str, ticker: str, question: str,
                extra_tags: dict[str, str] | None = None) -> tuple[dict, str | None]:
    """Run `fn()` (which invokes the graph) inside one root span. Returns (result, trace_id).
    A tracing problem never changes the answer and never runs the graph twice; an error inside the graph still raises."""
    if not _enabled:
        return fn(), None
    seen: dict[str, Any] = {}

    def body() -> dict:
        seen["started"] = True
        seen["result"] = result = fn()
        _annotate(result, thread_id, ticker, extra_tags or {})
        return {"answer": result.get("answer"), "outcome": result.get("guardrail_report", {}).get("outcome")}

    try:
        import mlflow
        from mlflow.entities import SpanType

        mlflow.trace(body, name="chat_turn", span_type=SpanType.CHAIN)()
        return seen["result"], mlflow.get_last_active_trace_id()
    except Exception as e:
        if "result" in seen:                 # the graph finished; only the tracing step failed
            log.warning("tracing failed after the answer was ready: %s", e)
            return seen["result"], None
        if seen.get("started"):              # the graph itself failed: not a tracing problem
            raise
        log.warning("tracing failed before the run, answering without it: %s", e)
        return fn(), None


def _annotate(result: dict, thread_id: str, ticker: str, extra: dict[str, str]) -> None:
    try:
        import mlflow

        plan = result.get("plan")
        skills = sorted({c.skill for st in plan.stages for c in st.skills}) if plan else []
        report = result.get("guardrail_report", {})
        tags = {
            "ticker": ticker, "skills": ",".join(skills), "outcome": str(report.get("outcome", "clarify" if plan and plan.clarify else "")),
            "retries": str(result.get("retries", 0)),
            **{f"prompt.{k}": v for k, v in result.get("prompt_versions", {}).items()},
            **{f"skill.{r.skill}": r.skill_version for r in result.get("records", [])}, **extra,
        }
        mlflow.update_current_trace(tags=tags, session_id=thread_id)
    except Exception as e:
        log.warning("could not annotate trace: %s", e)
