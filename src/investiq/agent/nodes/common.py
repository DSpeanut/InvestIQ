"""Small helpers shared by the nodes."""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from investiq.agent.state import RunRecord


def text_of(message: Any) -> str:
    """The text of a model reply, whether the provider returns a string or a list of content blocks."""
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)


def parse_json(text: str) -> Any:
    """Parse a JSON object from a model reply, tolerating code fences and a sentence before or after it."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("reply contains no JSON object")
        return json.loads(text[start : end + 1])


def new_run_id() -> str:
    return uuid.uuid4().hex[:8]


def split_findings(text: str) -> tuple[list[str], str]:
    """Bullet lines become findings; the last paragraph is the conclusion."""
    findings = [re.sub(r"^[-*\u2022]\s+", "", ln).strip() for ln in text.splitlines() if re.match(r"^\s*[-*\u2022]\s+", ln)]
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    conclusion = next((p for p in reversed(paragraphs) if not re.match(r"^\s*[-*\u2022]\s+", p)), paragraphs[-1] if paragraphs else "")
    return findings[:12], conclusion


def format_prior(prior: list[RunRecord]) -> str:
    if not prior:
        return "(none)"
    return "\n".join(f"- {r.digest()}" + "".join(f"\n    * {f}" for f in r.findings[:5]) for r in prior)
