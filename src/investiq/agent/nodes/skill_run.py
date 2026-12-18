"""run_skill: one branch of a stage. A failing branch becomes a failed record; it never stops the other branches."""
from __future__ import annotations

from investiq.agent.deps import Deps
from investiq.agent.nodes.common import new_run_id
from investiq.agent.nodes.fixed import run_fixed
from investiq.agent.nodes.react import run_react
from investiq.agent.state import RunRecord


def make_run_skill(deps: Deps):
    def run_skill(payload: dict) -> dict:
        call, stage, prior = payload["call"], payload["stage"], payload["prior"]
        skill = deps.skills.get(call.skill)
        try:
            if skill is None:
                raise KeyError(f"unknown skill {call.skill}")
            run = run_react if skill.mode == "react" else run_fixed
            record = run(skill, call, deps, prior, stage)
        except Exception as e:
            record = RunRecord(run_id=new_run_id(), skill=call.skill, skill_version=skill.version if skill else "",
                               ticker=call.ticker, sub_question=call.sub_question, stage=stage, status="failed",
                               error=f"{type(e).__name__}: {e}")
        return {"records": [record]}

    return run_skill
