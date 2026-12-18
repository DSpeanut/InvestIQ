"""Stand-in data tools with fixed answers, so graph tests do not depend on the database."""
from langchain_core.tools import tool

from investiq.agent.config import AgentSettings
from investiq.agent.deps import Deps
from investiq.agent.skills.loader import load_skills
from investiq.agent.tools.calc import calc
from investiq.agent.tools.registry import ToolRegistry


@tool
def sql_metrics(ticker: str) -> dict:
    """Financial metrics for a company from its filings."""
    return {"ticker": ticker, "period": "FY2026", "revenue_growth_yoy": 0.12, "gross_margin": 0.46}


@tool
def market(ticker: str) -> dict:
    """Price and valuation for a company."""
    return {"ticker": ticker, "price": 150.0, "pe": 28.5, "as_of": "2026-12-18"}


@tool
def peers(ticker: str) -> dict:
    """Peer valuation in the same sector."""
    return {"ticker": ticker, "median_pe": 22.0}


def stub_registry() -> ToolRegistry:
    r = ToolRegistry()
    for t in (sql_metrics, market, peers, calc):
        r.register(t)
    return r


def make_deps(models: dict, **limits) -> Deps:
    settings = AgentSettings()
    for k, v in limits.items():
        setattr(settings.limits, k, v)
    return Deps(models=models, registry=stub_registry(), skills=load_skills(), settings=settings)
