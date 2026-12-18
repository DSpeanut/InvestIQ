"""skill_router: one LLM call that turns the question into a plan. Behaviour lives in prompts/router.md; the output format is fixed here."""
from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import ValidationError

from investiq.agent.deps import Deps
from investiq.agent.guardrails.scope import check_plan_scope
from investiq.agent.nodes.common import format_prior, parse_json, text_of
from investiq.agent.prompts.loader import render
from investiq.agent.skills.loader import catalog_text
from investiq.agent.state import AgentState, Plan, SkillCall, Stage

OUTPUT_FORMAT = """
## Output format (fixed)
Reply with JSON only, no other text:
{"stages": [{"skills": [{"skill": "<name>", "ticker": "<TICKER>", "sub_question": "<standalone question>"}]}], "clarify": null}
or, to ask the user: {"stages": [], "clarify": "<short question>"}
"""


def format_history(history: list[dict], turns: int) -> str:
    recent = history[-2 * turns:] if turns else []
    return "\n".join(f"  {m['role']}: {m['content'][:400]}" for m in recent) or "  (none)"


def parse_plan(text: str) -> Plan:
    return Plan.model_validate(parse_json(text))


def fallback_plan(state: AgentState) -> Plan:
    """If the router cannot produce a valid plan twice, answer the whole question with general_qa."""
    return Plan(stages=[Stage(skills=[SkillCall(skill="general_qa", ticker=state["ticker"], sub_question=state["question"])])])


def make_router(deps: Deps):
    lim = deps.settings.limits

    def skill_router(state: AgentState) -> dict:
        prompt = deps.prompts.get("router")
        system = render(
            prompt.text,
            catalog=catalog_text(deps.skills), ticker=state["ticker"], summary=state.get("summary") or "(none)",
            runs=format_prior(state.get("memory_records", [])),
            history=format_history(state.get("history", []), deps.settings.memory.verbatim_turns),
            max_stages=lim.max_stages, max_skills=lim.max_skills_per_stage,
        ) + OUTPUT_FORMAT
        messages = [SystemMessage(system), HumanMessage(state["question"])]
        versions = {"router": f"{prompt.source}:{prompt.version}"}
        for _ in range(2):
            reply = text_of(deps.models["router"].invoke(messages))
            try:
                plan = parse_plan(reply)
                if plan.stages:
                    plan.check_limits(lim.max_stages, lim.max_skills_per_stage, set(deps.skills))
                    check_plan_scope(plan, state["ticker"], state["question"])
                return {"plan": plan, "prompt_versions": versions}
            except (ValueError, ValidationError) as e:
                messages += [AIMessage(reply), HumanMessage(f"That plan is not valid: {e}. Reply with corrected JSON only.")]
        return {"plan": fallback_plan(state), "prompt_versions": {**versions, "router_fallback": "used"}}

    return skill_router
