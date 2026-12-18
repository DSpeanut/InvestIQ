"""fixed_flow_node: the skill's steps run in the written order. Data tools are called directly with the ticker; a tool that
needs other arguments (calc) runs as a short model-assisted step limited to that one tool; `write` fills the template."""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage

from investiq.agent.deps import Deps
from investiq.agent.nodes.common import format_prior, new_run_id, split_findings, text_of
from investiq.agent.skills.loader import WRITE, Skill
from investiq.agent.state import RunRecord, SkillCall, ToolLog
from investiq.agent.tools.execute import run_tool

DIRECT_ARGS = {"ticker", "as_of"}
ASSISTED_CALLS = 3


def _is_direct(tool) -> bool:
    """A tool is called directly (no model) when everything it REQUIRES is the ticker or as-of date; optional extras are fine."""
    schema = tool.args_schema.model_json_schema() if hasattr(tool.args_schema, "model_json_schema") else {"required": list(tool.args)}
    return set(schema.get("required", [])) <= DIRECT_ARGS


def _assisted(tool, gathered: dict, call: SkillCall, deps: Deps, logs: list[ToolLog]) -> None:
    bound = deps.models["skill"].bind_tools([tool])
    messages = [SystemMessage(f"Use the `{tool.name}` tool to compute any derived figures the write-up will need from the data below. "
                              f"Reply DONE when finished.\n\nData:\n{_render(gathered)}"), HumanMessage(call.sub_question)]
    for _ in range(ASSISTED_CALLS):
        ai = bound.invoke(messages)
        messages.append(ai)
        if not ai.tool_calls:
            return
        for tc in ai.tool_calls:
            result, log = run_tool(tool, tc["args"], deps.store, deps.settings.limits.tool_timeout_s)
            logs.append(log)
            gathered.setdefault(f"{tool.name}_results", []).append({"id": log.result_id, "result": result})
            messages.append(ToolMessage(json.dumps(result, default=str)[:8000], tool_call_id=tc["id"]))


def _render(gathered: dict) -> str:
    return "\n".join(f"[{item['id']}] {name}: {json.dumps(item['result'], default=str)[:8000]}"
                     for name, items in gathered.items() for item in (items if isinstance(items, list) else [items]))


def run_fixed(skill: Skill, call: SkillCall, deps: Deps, prior: list[RunRecord], stage: int) -> RunRecord:
    lim = deps.settings.limits
    tools = {t.name: t for t in deps.registry.for_skill(skill)}
    gathered: dict[str, list] = {}
    logs: list[ToolLog] = []

    def direct(name: str):
        result, log = run_tool(tools[name], {"ticker": call.ticker}, deps.store, lim.tool_timeout_s)
        return name, result, log

    for step in skill.steps:
        if step == WRITE:
            break
        names = step["parallel"] if isinstance(step, dict) else [step]
        direct_names = [n for n in names if _is_direct(tools[n])]
        with ThreadPoolExecutor(max_workers=max(1, min(len(direct_names), lim.concurrency))) as pool:
            for name, result, log in pool.map(direct, direct_names):
                logs.append(log)
                gathered.setdefault(name, []).append({"id": log.result_id, "result": result})
        for name in names:
            if name not in direct_names:
                _assisted(tools[name], gathered, call, deps, logs)

    system = (f"{skill.body}\n\nCompany: {call.ticker}\nData gathered (cite by the id in brackets):\n{_render(gathered)}\n\n"
              f"Earlier results from other skills:\n{format_prior(prior)}")
    final = text_of(deps.models["skill"].invoke([SystemMessage(system), HumanMessage(call.sub_question)]))
    findings, conclusion = split_findings(final)
    return RunRecord(run_id=new_run_id(), skill=skill.name, skill_version=skill.version, ticker=call.ticker,
                     sub_question=call.sub_question, stage=stage, tool_calls=logs, findings=findings, conclusion=final if not findings else conclusion)
