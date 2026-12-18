"""Feedback and checks attached to a trace. Everything is fail-open: MLflow being down never loses the answer or the rating
(ratings are also saved in the local session database)."""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def _log(trace_id: str, name: str, value, source_type: str, source_id: str, rationale: str | None = None) -> bool:
    try:
        import mlflow
        from mlflow.entities import AssessmentSource

        mlflow.flush_trace_async_logging()   # the trace is exported in the background; it must exist before it can be annotated
        mlflow.log_feedback(trace_id=trace_id, name=name, value=value, rationale=rationale or None,
                            source=AssessmentSource(source_type=source_type, source_id=source_id))
        return True
    except Exception as e:
        log.warning("could not attach %s to trace %s: %s", name, trace_id, e)
        return False


def record_guardrail(trace_id: str | None, report: dict) -> bool:
    if not trace_id or not report.get("outcome"):
        return False
    return _log(trace_id, "guardrail", report["outcome"], "CODE", "guardrail", "; ".join(report.get("problems", [])))


def record_user_rating(trace_id: str, value: str, comment: str | None = None) -> bool:
    return _log(trace_id, "user_rating", value == "up", "HUMAN", "investiq-user", comment)
