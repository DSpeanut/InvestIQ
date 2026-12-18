"""The two ways to end without a normal answer: ask the user to clarify, or the safe fallback."""
from __future__ import annotations

from investiq.agent.state import AgentState


def clarify(state: AgentState) -> dict:
    return {"answer": state["plan"].clarify}


def fallback(state: AgentState) -> dict:
    problems = state.get("guardrail_report", {}).get("problems", [])
    ok = [r for r in state.get("records", []) if r.status == "ok" and r.conclusion]
    lines = ["I could not verify a complete answer, so I am not giving one as final.", ""]
    if problems:
        lines += ["**What could not be verified:**", *[f"- {p}" for p in problems], ""]
    if ok:
        lines += ["**What the gathered data does show:**", *[f"- {r.skill} ({r.ticker}): {r.conclusion[:300]}" for r in ok]]
    return {"answer": "\n".join(lines).strip()}
