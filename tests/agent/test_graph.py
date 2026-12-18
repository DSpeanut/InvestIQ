import json

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from investiq.agent.graph import build_graph
from tests.agent.fakes import fn_chat, tool_call
from tests.agent.stubs import make_deps


def plan_json(*stages, clarify=None):
    return json.dumps({"stages": [{"skills": [{"skill": s, "ticker": t, "sub_question": q} for s, t, q in st]} for st in stages], "clarify": clarify})


def run(deps, ticker="AAPL", question="How is Apple doing?", history=None):
    return build_graph(deps).invoke({"ticker": ticker, "question": question, "history": history or []})


def skill_fn(captured=None):
    """Plays both skill modes: react asks for sql_metrics then answers; fixed asks calc once then writes."""
    def fn(messages):
        system = messages[0].content
        if captured is not None:
            captured.append(system)
        has_tool_result = any(isinstance(m, ToolMessage) for m in messages)
        if "Use the `calc` tool" in system:
            return AIMessage("DONE") if has_tool_result else tool_call("calc", {"op": "pct_change", "values": [100, 112]})
        if "Output template" in system:                                    # company_snapshot write step
            return "- Revenue grew 12% in FY2026 [t1]\n- Price is 150.00 [t2]\n\nA solid year."
        if not has_tool_result:                                            # general_qa react loop
            return tool_call("sql_metrics", {"ticker": "AAPL"})
        return "- Gross margin was 46% in FY2026 [t1]\n\nMargins look healthy."
    return fn


def good_synth(messages):
    return "Apple grew revenue 12% in FY2026 [t1] and trades at 150.00 [t2]."


def models(router, skill=None, synth=good_synth, guardrail=None):
    m = {"router": fn_chat(lambda msgs: router), "skill": fn_chat(skill or skill_fn()), "synthesize": fn_chat(synth)}
    if guardrail:
        m["guardrail"] = fn_chat(guardrail)
    return m


def test_fixed_skill_end_to_end():
    deps = make_deps(models(plan_json([("company_snapshot", "AAPL", "Give a snapshot of Apple")])))
    out = run(deps)
    rec = out["records"][0]
    assert rec.skill == "company_snapshot" and rec.status == "ok"
    assert [t.tool for t in rec.tool_calls] == ["sql_metrics", "market", "calc"] or {t.tool for t in rec.tool_calls} == {"sql_metrics", "market", "calc"}
    assert out["answer"].startswith("Apple grew revenue 12%")
    assert out["guardrail_report"]["outcome"] == "passed" and out["retries"] == 0
    assert out["prompt_versions"]["router"].startswith("file:") and "synthesize" in out["prompt_versions"]


def test_react_skill_end_to_end():
    deps = make_deps(models(plan_json([("general_qa", "AAPL", "What is Apple's gross margin?")])))
    out = run(deps)
    rec = out["records"][0]
    assert rec.skill == "general_qa" and [t.tool for t in rec.tool_calls] == ["sql_metrics"]
    assert rec.findings == ["Gross margin was 46% in FY2026 [t1]"] and rec.conclusion == "Margins look healthy."


def test_two_skills_in_one_stage_run_in_parallel_and_both_reach_synthesize():
    seen = []
    def synth(messages):
        seen.append(messages[0].content)
        return good_synth(messages)
    plan = plan_json([("company_snapshot", "AAPL", "Snapshot of Apple"), ("general_qa", "AAPL", "Apple gross margin?")])
    out = run(make_deps(models(plan, synth=synth)))
    assert sorted(r.skill for r in out["records"]) == ["company_snapshot", "general_qa"]
    assert {r.stage for r in out["records"]} == {0}
    assert "## company_snapshot" in seen[0] and "## general_qa" in seen[0]
    assert out["stage"] == 1


def test_later_stage_sees_earlier_results_but_same_stage_does_not():
    captured = []
    plan = plan_json([("general_qa", "AAPL", "Apple gross margin?")], [("general_qa", "AAPL", "Compare it with last year")])
    out = run(make_deps(models(plan, skill=skill_fn(captured))))
    assert [r.stage for r in sorted(out["records"], key=lambda r: r.stage)] == [0, 1]
    first, second = captured[0], [c for c in captured if "Compare it" not in c and "Earlier results" in c][-1]
    assert "(none)" in first                     # stage 1 had nothing earlier
    assert any("Apple gross margin?" in c for c in captured[1:])   # stage 2 was given stage 1's record


def test_clarify_plan_ends_with_the_question():
    out = run(make_deps(models(plan_json(clarify="Which company do you mean?"))))
    assert out["answer"] == "Which company do you mean?" and not out.get("records")


def test_router_retries_after_invalid_json_then_succeeds():
    calls = []
    def router(messages):
        calls.append(len(messages))
        return "not json at all" if len(calls) == 1 else plan_json([("general_qa", "AAPL", "q?")])
    m = models("x"); m["router"] = fn_chat(router)
    out = run(make_deps(m))
    assert len(calls) == 2 and out["records"][0].skill == "general_qa"
    assert "router_fallback" not in out["prompt_versions"]


def test_router_failing_twice_falls_back_to_general_qa_with_the_whole_question():
    out = run(make_deps(models("garbage")), question="Tell me about risks")
    assert out["records"][0].skill == "general_qa" and out["records"][0].sub_question == "Tell me about risks"
    assert out["prompt_versions"]["router_fallback"] == "used"


@pytest.mark.parametrize("bad_plan", [
    plan_json([("nope", "AAPL", "q")]),                                  # unknown skill
    plan_json([("general_qa", "MSFT", "q")]),                            # company not in the question
    plan_json([("general_qa", "ZZZZ", "q")]),                            # not on the watchlist
    plan_json(*[[("general_qa", "AAPL", "q")]] * 4),                     # too many stages
])
def test_invalid_plans_are_rejected_and_fall_back(bad_plan):
    out = run(make_deps(models(bad_plan)))
    assert out["prompt_versions"].get("router_fallback") == "used"


def test_plan_may_name_another_company_when_the_question_does():
    plan = plan_json([("general_qa", "MSFT", "Microsoft gross margin?")])
    out = run(make_deps(models(plan)), question="And what about MSFT?")
    assert out["records"][0].ticker == "MSFT" and "router_fallback" not in out["prompt_versions"]


def test_failing_branch_does_not_stop_the_others():
    def skill(messages):
        if "Apple gross margin?" in messages[-1].content:
            raise RuntimeError("model down")
        return skill_fn()(messages)
    plan = plan_json([("general_qa", "AAPL", "Apple gross margin?"), ("company_snapshot", "AAPL", "Snapshot")])
    out = run(make_deps(models(plan, skill=skill)))
    by_skill = {r.skill: r for r in out["records"]}
    assert by_skill["general_qa"].status == "failed" and "model down" in by_skill["general_qa"].error
    assert by_skill["company_snapshot"].status == "ok" and out["answer"]


def test_react_step_limit_forces_a_final_answer():
    def skill(messages):
        if "Step limit reached" in str(messages[-1].content):
            return "Gave up searching.\n\nPartial answer."
        return tool_call("sql_metrics", {"ticker": "AAPL"})
    plan = plan_json([("general_qa", "AAPL", "q?")])
    out = run(make_deps(models(plan, skill=skill)))
    assert len(out["records"][0].tool_calls) == 6 and out["records"][0].conclusion == "Partial answer."


def test_guardrail_retry_then_pass():
    drafts = []
    def synth(messages):
        drafts.append(messages)
        rejected = any("rejected" in str(m.content) for m in messages)
        return good_synth(messages) if rejected else "Apple grew revenue 99% in FY2026 [t1]."
    out = run(make_deps(models(plan_json([("company_snapshot", "AAPL", "Snapshot")]), synth=synth)))
    assert len(drafts) == 2 and out["retries"] == 1 and out["guardrail_report"]["outcome"] == "passed"
    assert out["answer"].startswith("Apple grew revenue 12%")


def test_guardrail_exhausted_gives_the_safe_fallback_answer():
    out = run(make_deps(models(plan_json([("company_snapshot", "AAPL", "Snapshot")]), synth=lambda m: "Revenue grew 99% [t1]")))
    assert out["guardrail_report"]["outcome"] == "fallback"
    assert "could not verify" in out["answer"] and "99%" in out["answer"] and "What the gathered data does show" in out["answer"]


def test_model_guardrail_can_reject_and_bad_replies_do_not_break_the_run():
    plan = plan_json([("company_snapshot", "AAPL", "Snapshot")])
    reject = lambda m: json.dumps({"pass": False, "problems": ["gives advice"]})
    out = run(make_deps(models(plan, guardrail=reject)))
    assert out["guardrail_report"]["outcome"] == "fallback" and "gives advice" in out["answer"]
    out = run(make_deps(models(plan, guardrail=lambda m: "no idea")))
    assert out["guardrail_report"]["llm_check"] == "unparsed" and out["guardrail_report"]["outcome"] == "passed"
    out = run(make_deps(models(plan, guardrail=lambda m: json.dumps({"pass": True, "problems": []}))))
    assert out["guardrail_report"]["llm_check"] == "passed"
