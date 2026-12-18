"""Scope: a plan may only name companies on the watchlist, and only the selected company or one the question names."""
from __future__ import annotations

import re

from investiq.agent.state import Plan
from investiq.core.constants import WATCHLIST_TICKERS


def check_plan_scope(plan: Plan, picker_ticker: str, question: str) -> None:
    picker = picker_ticker.upper()
    for stage in plan.stages:
        for call in stage.skills:
            t = call.ticker.upper()
            if t not in WATCHLIST_TICKERS:
                raise ValueError(f"{t} is not on the watchlist; use the selected company {picker} or ask the user to clarify")
            if t != picker and not re.search(rf"\b{re.escape(t)}\b", question, re.I):
                raise ValueError(f"{t} is neither the selected company ({picker}) nor named in the question")
