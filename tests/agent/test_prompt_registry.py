import mlflow
import pytest
from fastapi.testclient import TestClient

from investiq.agent import feedback, tracing
from investiq.agent.config import MlflowSettings
from investiq.agent.prompts.loader import FilePrompts
from investiq.agent.prompts.registry import MlflowPrompts, Source, local_sources, resolve_skills, sync
from investiq.agent.service import run_turn
from investiq.agent.sessions import SessionStore
from investiq.agent.skills.loader import load_skills
from tests.agent.stubs import make_deps
from tests.agent.test_graph import models, plan_json

SETTINGS = MlflowSettings(tracking_uri="sqlite:///reg.db", experiment="test-registry", prompt_source="mlflow", prompt_cache_s=0)


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setattr(tracing, "ROOT", tmp_path)
    yield SETTINGS
    tracing._enabled = False


def table(rows):
    return {r["name"]: r for r in rows}


def test_first_sync_registers_everything_and_sets_the_live_alias(reg):
    rows = table(sync(reg))
    assert set(rows) == {"router", "synthesize", "guardrail", "compress", "skill.company_snapshot", "skill.general_qa"}
    assert all(r["action"] == "registered" and r["version"] == 1 and r["live"] == 1 for r in rows.values())
    again = table(sync(reg))
    assert all(r["action"] == "unchanged" and r["live"] == 1 for r in again.values())


def test_a_changed_file_gets_a_new_version_that_is_not_live_until_promoted(reg):
    sync(reg)
    changed = [Source("router", "New router text", {"kind": "prompt"}, "prompts/router.md")]
    assert sync(reg, dry_run=True, sources=changed)[0]["action"] == "would_register"
    assert mlflow.genai.load_prompt("prompts:/router@latest").version == 1            # dry run wrote nothing
    row = sync(reg, sources=changed)[0]
    assert row["action"] == "registered" and row["version"] == 2 and row["live"] == 1   # registered, not live
    assert MlflowPrompts(reg).get("router").version == "1"
    row = sync(reg, promote=True, sources=changed)[0]
    assert row["action"] == "unchanged" and row["live"] == 2                            # promote moves the alias
    p = MlflowPrompts(reg).get("router")
    assert (p.text, p.version, p.source) == ("New router text", "2", "mlflow")


def test_registered_versions_carry_tags_and_a_commit_message(reg):
    sync(reg)
    v = mlflow.genai.load_prompt("prompts:/skill.company_snapshot@production")
    assert v.tags["mode"] == "fixed" and v.tags["kind"] == "skill" and "sql_metrics" in v.tags["tools"]
    assert v.commit_message.startswith("synced from skills/company_snapshot/SKILL.md")


def test_the_file_is_used_when_the_registry_has_nothing_or_is_down(reg, monkeypatch, caplog):
    tracing.configure(reg)
    p = MlflowPrompts(reg).get("router")                           # nothing registered yet
    assert p.source == "file" and p.text == FilePrompts().get("router").text
    sync(reg)
    assert MlflowPrompts(reg).get("router").source == "mlflow"
    monkeypatch.setattr("mlflow.genai.load_prompt", lambda *a, **k: (_ for _ in ()).throw(ConnectionError("server down")))
    assert MlflowPrompts(reg).get("router").source == "file"


def test_registry_skill_version_is_used_and_bad_ones_fall_back(reg):
    sync(reg)
    local = load_skills()
    tools = {"sql_metrics", "market", "peers", "calc"}
    assert resolve_skills(FilePrompts(), local) is local                          # file mode: nothing to do
    live = resolve_skills(MlflowPrompts(reg), local, tools)
    assert live["general_qa"].version == "mlflow:1" and live["general_qa"].body == local["general_qa"].body
    edited = local["general_qa"]
    text = (edited.body + "\nAlways mention the as-of date.")
    header = f'---\nname: general_qa\ndescription: "Edited."\nmode: react\ntools: [sql_metrics]\nmax_steps: 4\n---\n{text}\n'
    sync(reg, promote=True, sources=[Source("skill.general_qa", header, {"kind": "skill"}, "x")])
    new = resolve_skills(MlflowPrompts(reg), local, tools)["general_qa"]
    assert new.version == "mlflow:2" and new.max_steps == 4 and "as-of date" in new.body
    for bad in ("not a skill file", header.replace("tools: [sql_metrics]", "tools: [no_such_tool]")):
        sync(reg, promote=True, sources=[Source("skill.general_qa", bad, {"kind": "skill"}, "x")])
        assert resolve_skills(MlflowPrompts(reg), local, tools)["general_qa"].version.startswith("file:")


def test_turn_uses_registry_prompts_and_pins_every_version_on_the_trace(reg):
    sync(reg)
    sync(reg, promote=True, sources=[Source("synthesize", FilePrompts().get("synthesize").text + "\nBe brief.", {"kind": "prompt"}, "x")])
    assert tracing.setup_tracing(reg)
    deps = make_deps(models(plan_json([("general_qa", "AAPL", "q?")]), synth=lambda m: "Margins look healthy [t1]."))
    deps.prompts = MlflowPrompts(reg)
    result, trace_id = run_turn(deps, "AAPL", "q", [], "t-1", as_of="d")
    mlflow.flush_trace_async_logging()
    tags = mlflow.get_trace(trace_id).info.tags
    assert tags["prompt.router"] == "mlflow:1" and tags["prompt.synthesize"] == "mlflow:2" and tags["skill.general_qa"] == "mlflow:1"
    assert result["prompt_versions"]["synthesize"] == "mlflow:2"


def test_guardrail_result_is_attached_to_the_trace_as_an_assessment(reg):
    assert tracing.setup_tracing(reg)
    deps = make_deps(models(plan_json([("general_qa", "AAPL", "q?")]), synth=lambda m: "Margins look healthy [t1]."))
    result, trace_id = run_turn(deps, "AAPL", "q", [], "t-2", as_of="d")
    feedback.record_guardrail(trace_id, result["guardrail_report"])
    found = {a.name: a.feedback.value for a in mlflow.get_trace(trace_id).info.assessments}
    assert found["guardrail"] == "passed"


# ---- feedback -------------------------------------------------------------------------------------------------------
@pytest.fixture
def api(tmp_path, monkeypatch):
    from investiq.api import main
    store = SessionStore(tmp_path / "s.db")
    monkeypatch.setattr(main, "_runner", None)
    monkeypatch.setattr(main, "_sessions", store)
    return TestClient(main.app), store


def test_feedback_is_saved_locally_and_attached_to_the_trace(reg, api):
    client, store = api
    assert tracing.setup_tracing(reg)
    deps = make_deps(models(plan_json([("general_qa", "AAPL", "q?")]), synth=lambda m: "Margins look healthy [t1]."))
    _, trace_id = run_turn(deps, "AAPL", "q", [], "t-3", as_of="d")
    mlflow.flush_trace_async_logging()
    r = client.post("/api/feedback", json={"trace_id": trace_id, "value": "down", "thread_id": "t-3", "comment": "too vague"}).json()
    assert r == {"saved": True, "mlflow": True}
    assert store.feedback("t-3")[0]["value"] == "down" and store.feedback()[0]["comment"] == "too vague"
    ratings = [a for a in mlflow.get_trace(trace_id).info.assessments if a.name == "user_rating"]
    assert ratings[0].feedback.value is False and ratings[0].rationale == "too vague"


def test_feedback_still_saves_when_mlflow_fails_and_rejects_bad_values(api, monkeypatch):
    client, store = api
    monkeypatch.setattr("mlflow.log_feedback", lambda **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert client.post("/api/feedback", json={"trace_id": "tr-x", "value": "up"}).json() == {"saved": True, "mlflow": False}
    assert store.feedback()[0]["value"] == "up"
    assert client.post("/api/feedback", json={"trace_id": "tr-x", "value": "maybe"}).status_code == 422


def test_sessions_list_works_without_a_configured_agent(api):
    client, store = api
    sid = store.create("AAPL").thread_id
    assert [s["thread_id"] for s in client.get("/api/sessions").json()] == [sid]


def test_local_sources_cover_every_prompt_and_skill():
    names = [s.name for s in local_sources()]
    assert names == ["router", "synthesize", "guardrail", "compress", "skill.company_snapshot", "skill.general_qa"]


def test_runner_attaches_the_guardrail_result_after_the_answer(reg, tmp_path):
    from investiq.agent.runner import AgentRunner
    from investiq.agent.service import Runtime
    assert tracing.setup_tracing(reg)
    deps = make_deps(models(plan_json([("general_qa", "AAPL", "q?")]), synth=lambda m: "Margins look healthy [t1]."))
    runner = AgentRunner(lambda: Runtime(deps.settings, deps), SessionStore(tmp_path / "r.db"))
    final = runner.start("AAPL", "q").wait(30)
    import time
    names = set()
    for _ in range(100):
        trace = mlflow.get_trace(final["trace_id"])           # the background step saves the trace first, then annotates it
        names = {a.name for a in trace.info.assessments} if trace else set()
        if "guardrail" in names:
            break
        time.sleep(0.2)
    assert "guardrail" in names
