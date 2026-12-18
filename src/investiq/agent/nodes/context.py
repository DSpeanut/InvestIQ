"""load_context: normalise the input and set the per-turn defaults."""
from __future__ import annotations

from investiq.agent.state import RESET, AgentState


def load_context(state: AgentState) -> dict:
    return {
        "ticker": state["ticker"].strip().upper(),
        "stage": 0,
        "retries": 0,
        "plan": None,
        "draft": "",
        "answer": "",
        "guardrail_report": {},
        "records": [RESET],   # a new turn starts with no records (earlier turns live in memory, step 5)
    }
