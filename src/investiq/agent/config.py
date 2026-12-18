"""Agent settings: the `agent:` section of config/settings.yaml, with safe defaults. Models are left blank until the owner sets them."""
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from investiq.core.config import ROOT

NODES = ("router", "skill", "synthesize", "guardrail", "compress")


class Limits(BaseModel):
    max_stages: int = 3
    max_skills_per_stage: int = 3
    max_react_steps: int = 6
    max_guardrail_retries: int = 1
    tool_timeout_s: int = 20
    concurrency: int = 3


class MemorySettings(BaseModel):
    verbatim_turns: int = 3
    compress_tokens: int = 6000
    compress_turns: int = 8


class MlflowSettings(BaseModel):
    tracking_uri: str = "sqlite:///data/mlflow/mlflow.db"
    experiment: str = "investiq-agent"
    tracing: bool = True
    prompt_alias: str = "production"
    prompt_source: str = "file"      # "file" (default) or "mlflow": where prompts and SKILL.md files are read from at run time
    prompt_cache_s: int = 60


class SessionSettings(BaseModel):
    retention_days: int = 30
    busy_wait_s: int = 30   # how long a new question waits while the previous turn is still compressing memory


class AgentSettings(BaseModel):
    models: dict[str, str] = Field(default_factory=lambda: {n: "" for n in NODES})
    limits: Limits = Limits()
    memory: MemorySettings = MemorySettings()
    mlflow: MlflowSettings = MlflowSettings()
    sessions: SessionSettings = SessionSettings()

    def model_for(self, node: str) -> str:
        """The configured 'provider:model' for a node. Raises a clear error if the owner has not set it yet."""
        name = self.models.get(node, "")
        if not name:
            raise ValueError(f"No model set for node '{node}': fill agent.models.{node} in config/settings.yaml")
        return name


def load_agent_settings(path: Path | None = None) -> AgentSettings:
    raw = yaml.safe_load((path or ROOT / "config" / "settings.yaml").read_text()) or {}
    return AgentSettings(**(raw.get("agent") or {}))
