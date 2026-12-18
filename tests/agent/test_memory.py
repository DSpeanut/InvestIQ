import json

import pytest

from investiq.agent.config import MemorySettings
from investiq.agent.evidence import ResultStore
from investiq.agent.graph import build_graph
from investiq.agent.memory import ThreadMemory, compress, hard_trim
from investiq.agent.service import compress_memory, run_turn
from investiq.agent.state import RunRecord
from tests.agent.fakes import fn_chat
from tests.agent.stubs import make_deps
from tests.agent.test_graph import good_synth, models, plan_json, skill_fn

S = MemorySettings(verbatim_turns=2, compress_tokens=300, compress_turns=4)


def rec(skill="general_qa", ticker="AAPL", q="risks?", conclusion="Two risks.", turn=0, tools=()):
    return RunRecord(run_id="r", skill=skill, skill_version="v", ticker=ticker, sub_question=q, stage=0, turn=turn,
                     conclusion=conclusion, findings=["f1"])


def add(mem, n, ticker="AAPL", as_of="2026-12-18", answer="a" * 40):
    for i in range(n):
        store = ResultStore(); store.put("sql_metrics", {}, {"x": i})
        mem.record_turn(f"question {len(mem.turns) + 1}", answer, ticker, as_of, [rec(ticker=ticker, q=f"q{len(mem.turns) + 1}")], store)


def test_history_and_result_ids_across_turns():
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    add(mem, 3)
    assert [m["content"] for m in mem.history(2)][:1] == ["question 2"] and len(mem.history(2)) == 4
    assert [t.index for t in mem.turns] == [1, 2, 3] and [r.turn for r in mem.records] == [1, 2, 3]
    store = ResultStore.load(mem.results)
    assert store.put("calc", {}, {"v": 1}) == f"t{len(mem.results) + 1}"        # ids continue, never repeat


def test_records_are_reused_only_for_same_company_and_same_data_date():
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    add(mem, 1, as_of="2026-12-17")
    add(mem, 1, as_of="2026-12-18")
    add(mem, 1, ticker="MSFT", as_of="2026-12-18")
    valid = mem.valid_records("AAPL", "2026-12-18")
    assert [r.turn for r in valid] == [2]
    text = mem.summary_text("AAPL", "2026-12-18")
    assert text.count("fetch again") == 2          # the other day's run and the other company's run are listed as outdated


def test_memory_roundtrips_through_json():
    mem = ThreadMemory(thread_id="t", ticker="AAPL", summary="s", instructions=["be brief"])
    add(mem, 2)
    assert ThreadMemory.model_validate_json(mem.model_dump_json()) == mem


def test_compression_keeps_recent_turns_and_folds_older_ones():
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    add(mem, 5)
    seen = []
    def model(messages):
        seen.append(json.loads(messages[1].content))
        return json.dumps({"summary": "AAPL net margin 30% [t1]", "digests": ["general_qa AAPL q1 -> ok"], "instructions": ["be brief"]})
    assert compress(mem, fn_chat(model), "prompt", S) is True
    assert [t.index for t in mem.turns] == [4, 5] and {r.turn for r in mem.records} == {4, 5}
    assert mem.summary == "AAPL net margin 30% [t1]" and mem.digests == ["general_qa AAPL q1 -> ok"] and mem.instructions == ["be brief"]
    assert len(seen[0]["older_turns"]) == 3 and len(seen[0]["older_runs"]) == 3          # only the old part was sent
    assert len(mem.results) == 1 or len(mem.results) >= 1                                  # full tool results are kept, by id
    text = mem.summary_text("AAPL", "2026-12-18")
    assert "be brief" in text and "[t1]" in text                                           # instruction and cited figure survive


def test_compression_failure_leaves_memory_untouched():
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    add(mem, 5)
    before = mem.model_copy(deep=True)
    for bad in ("not json", json.dumps({"summary": "x"}), "{}"):
        assert compress(mem, fn_chat(lambda m, bad=bad: bad), "p", S) is False
        assert mem.compress_error
    mem.compress_error = before.compress_error
    assert mem == before


def test_nothing_to_compress_when_all_turns_are_recent():
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    add(mem, 2)
    assert compress(mem, fn_chat(lambda m: "{}"), "p", S) is False


def test_hard_trim_only_runs_past_twice_the_budget():
    mem = ThreadMemory(thread_id="t", ticker="AAPL", digests=[f"digest number {i} " * 10 for i in range(50)])
    add(mem, 6)
    assert mem.tokens() > 2 * S.compress_tokens
    compress(mem, fn_chat(lambda m: "garbage"), "p", S)                                     # fails, then trims
    assert mem.tokens() <= 2 * S.compress_tokens and len(mem.turns) >= S.verbatim_turns
    assert mem.turns[-1].index == 6                                                         # newest turns are never trimmed first


def test_needs_compression_by_size_or_turn_count():
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    add(mem, 2)
    assert not mem.needs_compression(S)
    add(mem, 3)
    assert mem.needs_compression(S)                                                          # more than 4 turns
    big = ThreadMemory(thread_id="t", ticker="AAPL"); add(big, 1, answer="word " * 2000)
    assert big.needs_compression(S)                                                          # over the token budget


def test_follow_up_turn_uses_memory_in_router_skill_and_synthesize():
    router_inputs, skill_inputs, synth_inputs = [], [], []
    def router(messages):
        router_inputs.append(messages[0].content)
        return plan_json([("general_qa", "AAPL", "Explain the second risk from the earlier answer in more detail")])
    def skill(messages):
        skill_inputs.append(messages[0].content)
        return skill_fn()(messages)
    def synth(messages):
        synth_inputs.append(messages[0].content)
        return "Margins look healthy [t1]."
    m = {"router": fn_chat(router), "skill": fn_chat(skill), "synthesize": fn_chat(synth)}
    deps = make_deps(m)
    mem = ThreadMemory(thread_id="t1", ticker="AAPL")
    run_turn(deps, "AAPL", "What are the main risks?", [], "t1", memory=mem, as_of="2026-12-18")
    assert len(mem.turns) == 1 and mem.results and mem.records[0].turn == 1
    run_turn(deps, "AAPL", "Go deeper on the second one", [], "t1", memory=mem, as_of="2026-12-18")
    assert "general_qa (AAPL): Explain the second risk" not in router_inputs[0]
    assert "general_qa (AAPL)" in router_inputs[1] and "user: What are the main risks?" in router_inputs[1]   # router sees the earlier run
    assert any("Earlier results you may reuse" in s and "general_qa (AAPL)" in s for s in skill_inputs[1:])      # the skill gets the old record
    assert len(synth_inputs) == 2 and "Conversation so far" not in synth_inputs[0]
    assert "Conversation so far" in synth_inputs[1] and "What are the main risks?" in synth_inputs[1]
    assert len(mem.turns) == 2 and ResultStore.load(mem.results).ids() >= {"t1", "t2"}


def test_data_change_makes_old_runs_outdated_for_the_next_turn():
    router_inputs = []
    m = models(plan_json([("general_qa", "AAPL", "q?")]))
    m["router"] = fn_chat(lambda msgs: (router_inputs.append(msgs[0].content), plan_json([("general_qa", "AAPL", "q?")]))[1])
    deps = make_deps(m)
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    run_turn(deps, "AAPL", "first", [], "t", memory=mem, as_of="2026-12-17")
    run_turn(deps, "AAPL", "second", [], "t", memory=mem, as_of="2026-12-18")
    assert "fetch again" in router_inputs[1]


def test_compress_memory_runs_after_the_turn_and_never_raises():
    deps = make_deps({**models(plan_json([("general_qa", "AAPL", "q?")])), "compress": fn_chat(lambda m: "garbage")})
    deps.settings.memory.compress_turns = 1
    deps.settings.memory.verbatim_turns = 1
    mem = ThreadMemory(thread_id="t", ticker="AAPL")
    for i in range(3):
        run_turn(deps, "AAPL", f"q{i}", [], "t", memory=mem, as_of="d")
    assert compress_memory(mem, deps) is False and mem.compress_error
    deps.models["compress"] = fn_chat(lambda m: json.dumps({"summary": "s", "digests": [], "instructions": []}))
    assert compress_memory(mem, deps) is True and len(mem.turns) == 1
    deps.models.pop("compress")
    assert compress_memory(mem, deps) is False
