"""Reads SKILL.md files: a YAML header (name, description, mode, tools, steps, max_steps) then the instructions."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator

SKILLS_DIR = Path(__file__).parent
WRITE = "write"   # the step where the model writes the answer from the gathered data


class Skill(BaseModel):
    name: str
    description: str
    mode: Literal["react", "fixed"]
    tools: list[str] = Field(default_factory=list)
    steps: list[Any] = Field(default_factory=list)   # fixed mode: "tool" | "write" | {"parallel": [tools]}
    max_steps: int = 6                               # react mode
    body: str = ""                                   # instructions and output template
    version: str = ""                                # "file:<hash>" for the local file, "mlflow:<n>" for a registry version

    @model_validator(mode="after")
    def _check(self):
        if self.mode == "fixed":
            if not self.steps:
                raise ValueError(f"skill '{self.name}': fixed mode needs steps")
            for tool in self.step_tools():
                if tool not in self.tools:
                    raise ValueError(f"skill '{self.name}': step uses tool '{tool}' that is not in its tools list")
            if self.steps[-1] != WRITE:
                raise ValueError(f"skill '{self.name}': the last step must be '{WRITE}'")
        elif self.steps:
            raise ValueError(f"skill '{self.name}': steps are for fixed mode only")
        return self

    def step_tools(self) -> list[str]:
        out: list[str] = []
        for step in self.steps:
            if step == WRITE:
                continue
            if isinstance(step, str):
                out.append(step)
            elif isinstance(step, dict) and set(step) == {"parallel"} and isinstance(step["parallel"], list):
                out.extend(step["parallel"])
            else:
                raise ValueError(f"skill '{self.name}': bad step {step!r}")
        return out


def parse_skill(text: str, expected_name: str | None = None, version: str | None = None) -> Skill:
    if not text.startswith("---"):
        raise ValueError("SKILL.md must start with a --- header")
    _, header, body = text.split("---", 2)
    try:
        meta = yaml.safe_load(header) or {}
    except yaml.YAMLError as e:   # most often an unquoted ":" inside the description
        raise ValueError(f"SKILL.md header is not valid YAML (quote any text containing a colon): {e}") from e
    skill = Skill(**meta, body=body.strip(), version=version or f"file:{hashlib.sha256(text.encode()).hexdigest()[:10]}")
    if expected_name and skill.name != expected_name:
        raise ValueError(f"skill name '{skill.name}' does not match its folder '{expected_name}'")
    return skill


def load_skills(directory: Path = SKILLS_DIR) -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    for path in sorted(directory.glob("*/SKILL.md")):
        skills[path.parent.name] = parse_skill(path.read_text(), expected_name=path.parent.name)
    return skills


def catalog_text(skills: dict[str, Skill]) -> str:
    """What the router sees: name and description only (never the instructions)."""
    return "\n".join(f"- {s.name} [{s.mode}]: {s.description}" for s in skills.values())
