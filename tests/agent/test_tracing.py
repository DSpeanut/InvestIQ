import mlflow
import pytest

from investiq.agent import tracing
from investiq.agent.config import MlflowSettings
from investiq.agent.service import run_turn
from tests.agent.test_graph import models, plan_json
from tests.agent.stubs import make_deps


@pytest.fixture
def mlflow_on(tmp_path, monkeypatch):
    monkeypatch.setattr(tracing, "ROOT", tmp_path)
    assert tracing.setup_tracing(MlflowSettings(tracking_uri="sqlite:///mlflow.db", experiment="test-agent"))
    yield
    tracing._enabled = False


def test_one_trace_per_turn_with_attributes_and_node_spans(mlflow_on):
    deps = make_deps(models(plan_json([("company_snapshot", "AAPL", "Snapshot of Apple"), ("general_qa", "AAPL", "Gross margin?")])))
    result, trace_id = run_turn(deps, "AAPL", "How is Apple doing?", [], thread_id="thread-1")
    assert result["answer"] and trace_id
    mlflow.flush_trace_async_logging()
    trace = mlflow.get_trace(trace_id)
    tags = trace.info.tags
    assert tags["ticker"] == "AAPL" and tags["skills"] == "company_snapshot,general_qa" and tags["outcome"] == "passed"
    assert tags["prompt.router"].startswith("file:")
    names = {s.name for s in trace.data.spans}
    assert "chat_turn" in names and {"skill_router", "synthesize", "guardrail"} <= names
    assert "run_skill" in names
    assert (trace.info.trace_metadata or {}).get("mlflow.trace.session") == "thread-1"


def test_tracing_off_still_answers(monkeypatch):
    tracing._enabled = False
    deps = make_deps(models(plan_json([("general_qa", "AAPL", "q?")])))
    result, trace_id = run_turn(deps, "AAPL", "q?", [], thread_id="t")
    assert result["answer"] and trace_id is None


def test_setup_failure_is_not_fatal(monkeypatch):
    monkeypatch.setattr("mlflow.set_experiment", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("server down")))
    assert tracing.setup_tracing(MlflowSettings(tracking_uri="sqlite:///x.db")) is False


def test_tracing_error_does_not_run_the_graph_twice(mlflow_on, monkeypatch):
    runs = []
    def fn():
        runs.append(1)
        return {"answer": "ok", "guardrail_report": {}}
    monkeypatch.setattr(tracing, "_annotate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("annotate failed")))
    result, _ = tracing.traced_turn(fn, thread_id="t", ticker="AAPL", question="q")
    assert result["answer"] == "ok" and len(runs) == 1
