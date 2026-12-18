"""synthesize: one model call that writes the answer from all the evidence. On a retry it also gets the guardrail's problems."""
from __future__ import annotations

import json

from langchain_core.messages import HumanMessage, SystemMessage

from investiq.agent.deps import Deps
from investiq.agent.nodes.common import text_of
from investiq.agent.state import AgentState, RunRecord

RESULT_CHARS = 8000


def format_evidence(records: list[RunRecord], deps: Deps) -> str:
    blocks = []
    for r in records:
        head = f"## {r.skill} for {r.ticker} (stage {r.stage + 1}): {r.sub_question}"
        if r.status != "ok":
            blocks.append(f"{head}\nSTATUS: {r.status}. {r.error}")
            continue
        results = []
        for log in r.tool_calls:
            item = deps.store.get(log.result_id)
            if item:
                results.append(f"[{log.result_id}] {log.tool}({log.args}): {json.dumps(item['result'], default=str)[:RESULT_CHARS]}")
        blocks.append("\n".join([head, "Findings:", *[f"- {f}" for f in r.findings], f"Conclusion: {r.conclusion}", "Tool results:", *results]))
    return "\n\n".join(blocks) or "(no evidence)"


def make_synthesize(deps: Deps):
    def synthesize(state: AgentState) -> dict:
        prompt = deps.prompts.get("synthesize")
        convo = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in state.get("history", [])[-2 * deps.settings.memory.verbatim_turns:])
        context = f"\n\n# Conversation so far\n{state.get('summary') or '(no summary)'}\n{convo}" if (state.get("summary") or convo) else ""
        system = f"{prompt.text}{context}\n\n# Evidence\n{format_evidence(state.get('records', []), deps)}"
        messages = [SystemMessage(system), HumanMessage(state["question"])]
        problems = state.get("guardrail_report", {}).get("problems")
        if problems:
            messages.append(HumanMessage("Your previous draft was rejected. Fix these problems and write the answer again:\n"
                                         + "\n".join(f"- {p}" for p in problems)))
        return {"draft": text_of(deps.models["synthesize"].invoke(messages)),
                "prompt_versions": {"synthesize": f"{prompt.source}:{prompt.version}"}}

    return synthesize
