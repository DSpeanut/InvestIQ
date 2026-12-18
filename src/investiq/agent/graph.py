"""The main graph. See agent_system_plan.md, section 2."""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from investiq.agent.deps import Deps
from investiq.agent.nodes.common import format_prior  # noqa: F401  (re-exported for callers)
from investiq.agent.nodes.context import load_context
from investiq.agent.nodes.finalize import clarify, fallback
from investiq.agent.nodes.guardrail import make_guardrail, route_after_guardrail
from investiq.agent.nodes.router import make_router
from investiq.agent.nodes.skill_run import make_run_skill
from investiq.agent.nodes.synthesize import make_synthesize
from investiq.agent.state import AgentState

MAX_REUSED_RECORDS = 3


def after_router(state: AgentState) -> str:
    return "clarify" if state["plan"].clarify else "stage_gate"


def fan_out(state: AgentState):
    """Start every skill of the current stage in parallel, or move on to synthesize when all stages are done."""
    plan, stage = state["plan"], state["stage"]
    if stage >= len(plan.stages):
        return "synthesize"
    earlier = [r for r in state.get("records", []) if r.stage < stage]
    return [Send("run_skill", {"call": call, "stage": stage, "prior": earlier + remembered_for(call, state)}) for call in plan.stages[stage].skills]


def remembered_for(call, state: AgentState) -> list:
    """Records from earlier turns that match this skill call: same company, the same skill first, newest first, a few only."""
    same = [r for r in state.get("memory_records", []) if r.ticker == call.ticker]
    ranked = sorted(same, key=lambda r: (r.skill != call.skill, -r.turn))
    return ranked[:MAX_REUSED_RECORDS]


def stage_done(state: AgentState) -> dict:
    return {"stage": state["stage"] + 1}


def build_graph(deps: Deps, checkpointer=None):
    g = StateGraph(AgentState)
    g.add_node("load_context", load_context)
    g.add_node("skill_router", make_router(deps))
    g.add_node("clarify", clarify)
    g.add_node("stage_gate", lambda state: {})
    g.add_node("run_skill", make_run_skill(deps))
    g.add_node("stage_done", stage_done)
    g.add_node("synthesize", make_synthesize(deps))
    g.add_node("guardrail", make_guardrail(deps))
    g.add_node("fallback", fallback)

    g.add_edge(START, "load_context")
    g.add_edge("load_context", "skill_router")
    g.add_conditional_edges("skill_router", after_router, ["clarify", "stage_gate"])
    g.add_edge("clarify", END)
    g.add_conditional_edges("stage_gate", fan_out, ["run_skill", "synthesize"])
    g.add_edge("run_skill", "stage_done")
    g.add_edge("stage_done", "stage_gate")
    g.add_edge("synthesize", "guardrail")
    g.add_conditional_edges("guardrail", route_after_guardrail, {"end": END, "synthesize": "synthesize", "fallback": "fallback"})
    g.add_edge("fallback", END)
    return g.compile(checkpointer=checkpointer)
