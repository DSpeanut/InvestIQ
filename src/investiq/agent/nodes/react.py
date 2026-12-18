"""react_node: the model decides which tools to call, in a loop with a step limit. Keeps its own message history."""
from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from investiq.agent.deps import Deps
from investiq.agent.nodes.common import format_prior, new_run_id, split_findings, text_of
from investiq.agent.skills.loader import Skill
from investiq.agent.state import RunRecord, SkillCall
from investiq.agent.tools.execute import run_tool
import json


def run_react(skill: Skill, call: SkillCall, deps: Deps, prior: list[RunRecord], stage: int) -> RunRecord:
    lim = deps.settings.limits
    tools = {t.name: t for t in deps.registry.for_skill(skill)}
    model = deps.models["skill"]
    bound = model.bind_tools(list(tools.values()))
    system = (f"{skill.body}\n\nCompany: {call.ticker}\nEarlier results you may reuse (fetch again only if you need more detail):\n"
              f"{format_prior(prior)}")
    messages = [SystemMessage(system), HumanMessage(call.sub_question)]
    logs, final = [], ""
    for _ in range(min(skill.max_steps, lim.max_react_steps)):
        ai = bound.invoke(messages)
        messages.append(ai)
        if not ai.tool_calls:
            final = text_of(ai)
            break
        for tc in ai.tool_calls:
            tool = tools.get(tc["name"])
            if tool is None:
                result, log = {"error": f"unknown tool {tc['name']}"}, None
            else:
                result, log = run_tool(tool, tc["args"], deps.store, lim.tool_timeout_s)
                logs.append(log)
            messages.append(ToolMessage(json.dumps(result, default=str)[:6000], tool_call_id=tc["id"]))
    else:  # step limit reached: ask for the answer from what it has
        messages.append(HumanMessage("Step limit reached. Give your final answer now, using only what you have gathered."))
        final = text_of(model.invoke(messages))
    findings, conclusion = split_findings(final)
    return RunRecord(run_id=new_run_id(), skill=skill.name, skill_version=skill.version, ticker=call.ticker,
                     sub_question=call.sub_question, stage=stage, tool_calls=logs, findings=findings, conclusion=conclusion)
