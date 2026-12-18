"""Shared shapes: the router's plan, a skill run's record, and the graph state.

A RunRecord is what one skill run leaves behind in the thread: only important actions and findings, never the
full message loop. Raw tool results are stored elsewhere by id (`result_id`)."""
from __future__ import annotations

from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field, model_validator


class SkillCall(BaseModel):
    skill: str
    ticker: str
    sub_question: str = Field(min_length=1)


class Stage(BaseModel):
    """Skills in one stage run in parallel; stages run in order."""
    skills: list[SkillCall] = Field(min_length=1)


class Plan(BaseModel):
    stages: list[Stage] = Field(default_factory=list)
    clarify: str | None = None   # a question for the user when the request cannot be planned

    @model_validator(mode="after")
    def _stages_or_clarify(self):
        if bool(self.stages) == bool(self.clarify):
            raise ValueError("a plan has either stages or a clarify question, not both and not neither")
        return self

    def check_limits(self, max_stages: int, max_skills_per_stage: int, known_skills: set[str]) -> None:
        if len(self.stages) > max_stages:
            raise ValueError(f"plan has {len(self.stages)} stages, limit is {max_stages}")
        for i, stage in enumerate(self.stages, 1):
            if len(stage.skills) > max_skills_per_stage:
                raise ValueError(f"stage {i} has {len(stage.skills)} skills, limit is {max_skills_per_stage}")
            for call in stage.skills:
                if call.skill not in known_skills:
                    raise ValueError(f"stage {i}: unknown skill '{call.skill}'")


class ToolLog(BaseModel):
    tool: str
    args: str            # short form of the arguments
    result_id: str       # key of the stored full result
    summary: str         # short form of the result


class RunRecord(BaseModel):
    run_id: str
    skill: str
    skill_version: str
    ticker: str
    sub_question: str
    stage: int
    turn: int = 0                      # which turn of the thread produced it (set when the turn is remembered)
    status: Literal["ok", "failed", "cancelled"] = "ok"
    tool_calls: list[ToolLog] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)   # key findings and why decisions were made
    conclusion: str = ""
    error: str = ""

    def digest(self) -> str:
        """One line for the router and for compressed memory."""
        head = f"{self.skill} ({self.ticker}): {self.sub_question}"
        return f"{head} -> {self.status}" if self.status != "ok" else f"{head} -> {self.conclusion[:120]}"


RESET = "__reset__"


def merge_records(left: list, right: list) -> list:
    """Parallel branches append their records. A turn clears the list by returning [RESET] (used by the memory step)."""
    if right and right[0] == RESET:
        return []
    return (left or []) + right


def merge_dicts(left: dict, right: dict) -> dict:
    return {**(left or {}), **right}


class AgentState(TypedDict, total=False):
    ticker: str
    question: str
    history: list[dict]
    memory_records: list                                # run records from earlier turns (step 5)
    summary: str                                        # rolling summary of older turns
    as_of: str                                          # data as-of date
    plan: Plan
    stage: int                                          # index of the stage being run
    records: Annotated[list, merge_records]             # parallel branches append here
    prompt_versions: Annotated[dict, merge_dicts]       # prompt name -> "source:version" used in this turn
    draft: str
    citations: list[str]
    guardrail_report: dict
    retries: int
    answer: str
