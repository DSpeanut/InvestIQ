"""Prompt files: router.md, synthesize.md, guardrail.md, compress.md. Placeholders look like {{name}}.
Step 7 adds an MLflow-backed source with the same interface; the local file is always the fallback."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

PROMPTS_DIR = Path(__file__).parent


@dataclass(frozen=True)
class Prompt:
    name: str
    text: str
    version: str   # short hash for local files; the registry version when loaded from MLflow
    source: str    # "file" | "mlflow"


class PromptSource(Protocol):
    def get(self, name: str) -> Prompt: ...


class FilePrompts:
    def __init__(self, directory: Path = PROMPTS_DIR):
        self.directory = directory

    def get(self, name: str) -> Prompt:
        text = (self.directory / f"{name}.md").read_text()
        return Prompt(name, text, hashlib.sha256(text.encode()).hexdigest()[:10], "file")


def render(text: str, **values: object) -> str:
    """Replace {{name}} placeholders; an unknown placeholder is an error so typos in a prompt do not pass silently."""
    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            raise KeyError(f"prompt placeholder {{{{{key}}}}} has no value")
        return str(values[key])
    return re.sub(r"\{\{(\w+)\}\}", sub, text)
