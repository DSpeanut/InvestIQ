"""Tool registry. Skills list tool names; the registry hands each skill only those tools."""
from __future__ import annotations

from langchain_core.tools import BaseTool

from investiq.agent.skills.loader import Skill


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> BaseTool:
        if tool.name in self._tools:
            raise ValueError(f"tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool
        return tool

    def names(self) -> list[str]:
        return sorted(self._tools)

    def get(self, names: list[str]) -> list[BaseTool]:
        missing = [n for n in names if n not in self._tools]
        if missing:
            raise KeyError(f"unknown tools: {missing}; registered: {self.names()}")
        return [self._tools[n] for n in names]

    def for_skill(self, skill: Skill) -> list[BaseTool]:
        return self.get(skill.tools)

    def check_skills(self, skills: dict[str, Skill]) -> None:
        """Fail early, at startup, if any skill names a tool that does not exist."""
        for skill in skills.values():
            self.get(skill.tools)


def default_registry(db_path=None) -> ToolRegistry:
    from investiq.agent.tools.calc import calc
    from investiq.agent.tools.data import make_data_tools

    registry = ToolRegistry()
    registry.register(calc)
    for tool in (make_data_tools(db_path) if db_path else make_data_tools()):
        registry.register(tool)
    return registry
