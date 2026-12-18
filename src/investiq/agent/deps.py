"""Everything the graph nodes need, passed in once so tests can swap models, tools and prompts."""
from __future__ import annotations

from dataclasses import dataclass, field

from langchain_core.language_models.chat_models import BaseChatModel

from investiq.agent.config import AgentSettings
from investiq.agent.evidence import ResultStore
from investiq.agent.prompts.loader import FilePrompts, PromptSource
from investiq.agent.skills.loader import Skill
from investiq.agent.tools.registry import ToolRegistry


@dataclass
class Deps:
    models: dict[str, BaseChatModel]            # router, skill, synthesize (required); guardrail, compress (optional)
    registry: ToolRegistry
    skills: dict[str, Skill]
    settings: AgentSettings
    store: ResultStore = field(default_factory=ResultStore)
    prompts: PromptSource = field(default_factory=FilePrompts)
