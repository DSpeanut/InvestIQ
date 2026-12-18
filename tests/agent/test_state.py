import typing

import pytest
from pydantic import ValidationError

from investiq.agent.state import RESET, AgentState, Plan, RunRecord, SkillCall, Stage, merge_records


def call(skill="general_qa", ticker="AAPL", q="what are the risks?"):
    return SkillCall(skill=skill, ticker=ticker, sub_question=q)


def test_plan_needs_stages_or_clarify_not_both():
    Plan(stages=[Stage(skills=[call()])])
    Plan(clarify="Which company do you mean?")
    with pytest.raises(ValidationError):
        Plan()
    with pytest.raises(ValidationError):
        Plan(stages=[Stage(skills=[call()])], clarify="?")


def test_plan_rejects_empty_stage_and_empty_subquestion():
    with pytest.raises(ValidationError):
        Stage(skills=[])
    with pytest.raises(ValidationError):
        call(q="")


def test_plan_limits_and_unknown_skill():
    two = Plan(stages=[Stage(skills=[call(), call("company_snapshot")])])
    two.check_limits(3, 3, {"general_qa", "company_snapshot"})
    with pytest.raises(ValueError, match="limit is 1"):
        two.check_limits(3, 1, {"general_qa", "company_snapshot"})
    with pytest.raises(ValueError, match="unknown skill"):
        two.check_limits(3, 3, {"general_qa"})
    many = Plan(stages=[Stage(skills=[call()])] * 4)
    with pytest.raises(ValueError, match="limit is 3"):
        many.check_limits(3, 3, {"general_qa"})


def test_run_record_digest():
    ok = RunRecord(run_id="r1", skill="general_qa", skill_version="abc", ticker="AAPL", sub_question="risks?", stage=1, conclusion="Two main risks.")
    assert ok.digest() == "general_qa (AAPL): risks? -> Two main risks."
    bad = ok.model_copy(update={"status": "failed", "error": "timeout"})
    assert bad.digest().endswith("-> failed")


def test_records_reducer_appends_parallel_branches_and_resets_per_turn():
    meta = typing.get_type_hints(AgentState, include_extras=True)["records"].__metadata__
    assert meta == (merge_records,)
    assert merge_records([1], [2, 3]) == [1, 2, 3] and merge_records(None, [1]) == [1]
    assert merge_records([1, 2], [RESET]) == []
