"""Citation check: every [tN] marker must point at a stored tool result, and an answer with figures must cite something."""
from __future__ import annotations

import re

from investiq.agent.guardrails.numeric import figures

MARKER = re.compile(r"\[(t\d+)\]")


def check_citations(answer: str, known_ids: set[str]) -> list[str]:
    problems = []
    cited = MARKER.findall(answer)
    for rid in sorted(set(cited) - known_ids):
        problems.append(f"citation [{rid}] does not match any tool result")
    if not cited and figures(answer):
        problems.append("the answer states figures but cites no tool result")
    return problems
