import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from investiq.agent.memory import ThreadMemory
from investiq.agent.runner import AgentRunner, SessionBusy
from investiq.agent.service import Runtime
from investiq.agent.sessions import SessionStore
from tests.agent.fakes import fn_chat
from tests.agent.stubs import make_deps
from tests.agent.test_graph import models, plan_json, skill_fn

PLAN = plan_json([("general_qa", "AAPL", "q?")])


def synth_ok(messages):
    return "Margins look healthy [t1]."


def runtime(skill=None, **model_overrides):
    m = models(PLAN, skill=skill, synth=synth_ok)
    m.update(model_overrides)
    deps = make_deps(m)
    return Runtime(deps.settings, deps)


@pytest.fixture
def store(tmp_path):
    return SessionStore(tmp_path / "s.db")


def test_session_store_crud_and_expiry(store):
    mem = store.create("aapl")
    assert mem.ticker == "AAPL" and store.get(mem.thread_id) == mem and store.get("nope") is None
    mem.title = "Risks"
    store.save(mem)
    assert store.list()[0]["title"] == "Risks" and store.list("MSFT") == [] and store.list("aapl")[0]["turns"] == 0
    assert store.rename(mem.thread_id, "  New name ") and store.get(mem.thread_id).title == "New name"
    assert not store.rename("nope", "x")
    old = store.create("AAPL")
    with store._db() as db:
        db.execute("UPDATE sessions SET updated_at=? WHERE thread_id=?", ((datetime.now(timezone.utc) - timedelta(days=40)).isoformat(), old.thread_id))
    assert store.expire(30) == 1 and store.get(old.thread_id) is None and store.get(mem.thread_id)
    assert store.delete(mem.thread_id) and not store.delete(mem.thread_id)


def test_a_turn_is_saved_and_the_next_turn_continues_the_session(store):
    runner = AgentRunner(lambda: runtime(), store)
    first = runner.start("AAPL", "What are the risks?").wait(10)
    assert first["type"] == "answer" and first["answer"] == "Margins look healthy [t1]." and first["outcome"] == "passed"
    mem = store.get(first["thread_id"])
    assert len(mem.turns) == 1 and mem.title == "What are the risks?" and mem.results
    second = runner.start("AAPL", "Go deeper", first["thread_id"]).wait(10)
    assert second["thread_id"] == first["thread_id"] and len(store.get(first["thread_id"]).turns) == 2


def test_progress_events_come_in_order(store):
    run = AgentRunner(lambda: runtime(), store).start("AAPL", "q")
    types = [e["type"] for e in run.events()]
    assert types[0] == "start" and types[1] == "plan" and "skill_done" in types
    assert types.index("writing") < types.index("checking") < types.index("answer") and types[-1] == "answer"


def test_session_rules_unknown_id_and_wrong_company(store):
    runner = AgentRunner(lambda: runtime(), store)
    with pytest.raises(KeyError):
        runner.start("AAPL", "q", "nope")
    sid = runner.start("AAPL", "q").wait(10)["thread_id"]
    with pytest.raises(ValueError, match="start a new session for MSFT"):
        runner.start("MSFT", "q", sid)


def test_second_question_is_refused_while_the_first_runs_and_stop_works(store):
    gate = threading.Event()
    def slow_skill(messages):
        gate.wait(5)
        return skill_fn()(messages)
    runner = AgentRunner(lambda: runtime(skill=slow_skill), store)
    run = runner.start("AAPL", "q")
    with pytest.raises(SessionBusy):
        runner.start("AAPL", "again", run.thread_id)
    assert runner.cancel(run.run_id) is True
    gate.set()
    final = run.wait(10)
    assert final["type"] == "cancelled"
    mem = store.get(run.thread_id)
    assert mem.turns[-1].status == "cancelled" and mem.turns[-1].answer == "(cancelled)"
    time.sleep(0.3)
    assert runner.start("AAPL", "after stop", run.thread_id).wait(10)["type"] == "answer"     # the session is usable again
    assert runner.cancel("nope") is False


def test_a_failing_run_returns_an_error_event_and_frees_the_session(store):
    boom = fn_chat(lambda m: (_ for _ in ()).throw(RuntimeError("model down")))
    runner = AgentRunner(lambda: runtime(synthesize=boom), store)
    final = runner.start("AAPL", "q").wait(10)
    assert final["type"] == "error" and "model down" in final["message"]
    time.sleep(0.3)
    assert runner.start("AAPL", "q", final["thread_id"])


def test_compression_runs_after_the_answer_and_the_next_question_waits_for_it(store):
    rt = runtime(compress=fn_chat(lambda m: (time.sleep(0.6), json.dumps({"summary": "s", "digests": [], "instructions": []}))[1]))
    rt.settings.memory.compress_turns, rt.settings.memory.verbatim_turns = 1, 1
    runner = AgentRunner(lambda: rt, store)
    a = runner.start("AAPL", "one").wait(10)
    sid = a["thread_id"]
    runner.start("AAPL", "two", sid).wait(10)                         # second turn: two turns exist, compression is needed
    t0 = time.time()
    c = runner.start("AAPL", "three", sid)                            # arrives while turn two is still compressing: waits, not refused
    assert c.wait(10)["type"] == "answer"
    assert time.time() - t0 < 5
    time.sleep(1.0)
    assert len(store.get(sid).turns) <= 2 and store.get(sid).summary == "s"


# ---- API ------------------------------------------------------------------------------------------------------------
@pytest.fixture
def api(store, monkeypatch):
    from investiq.api import main
    monkeypatch.setattr(main, "_runner", AgentRunner(lambda: runtime(), store))
    return TestClient(main.app)


def sse(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_chat_endpoint_creates_and_continues_a_session(api):
    first = api.post("/api/chat", json={"ticker": "aapl", "question": "What are the risks?"}).json()
    assert first["answer"] == "Margins look healthy [t1]." and first["thread_id"] and first["run_id"]
    second = api.post("/api/chat", json={"ticker": "AAPL", "question": "more", "thread_id": first["thread_id"]}).json()
    assert second["thread_id"] == first["thread_id"]
    detail = api.get(f"/api/sessions/{first['thread_id']}").json()
    assert [t["question"] for t in detail["turns"]] == ["What are the risks?", "more"] and detail["title"] == "What are the risks?"


def test_stream_endpoint_sends_events(api):
    events = sse(api.post("/api/chat/stream", json={"ticker": "AAPL", "question": "q"}))
    assert [e["type"] for e in events][0] == "start" and events[-1]["type"] == "answer" and events[-1]["answer"]
    assert len({e["run_id"] for e in events}) == 1


def test_session_endpoints_and_errors(api):
    sid = api.post("/api/chat", json={"ticker": "AAPL", "question": "q"}).json()["thread_id"]
    assert [s["thread_id"] for s in api.get("/api/sessions", params={"ticker": "aapl"}).json()] == [sid]
    assert api.patch(f"/api/sessions/{sid}", json={"title": "Mine"}).status_code == 200
    assert api.get("/api/sessions").json()[0]["title"] == "Mine"
    assert api.post("/api/chat", json={"ticker": "MSFT", "question": "q", "thread_id": sid}).status_code == 400
    assert api.post("/api/chat", json={"ticker": "AAPL", "question": "q", "thread_id": "nope"}).status_code == 404
    assert api.get("/api/sessions/nope").status_code == 404 and api.delete("/api/sessions/nope").status_code == 404
    assert api.delete(f"/api/sessions/{sid}").status_code == 200 and api.get(f"/api/sessions/{sid}").status_code == 404
    assert api.post("/api/chat/nope/cancel").json() == {"cancelled": False}


def test_citation_source_endpoint(api, store):
    done = api.post("/api/chat", json={"ticker": "AAPL", "question": "q"}).json()
    r = api.get(f"/api/sessions/{done['thread_id']}/results/t1").json()
    assert r["id"] == "t1" and r["tool"] == "sql_metrics" and "revenue_growth_yoy" in r["result"]
    assert api.get(f"/api/sessions/{done['thread_id']}/results/t99").status_code == 404
    assert api.get("/api/sessions/nope/results/t1").status_code == 404
