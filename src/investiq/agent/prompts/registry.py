"""MLflow Prompt Registry: versioned prompts and SKILL.md files.

The files in git stay the source of truth. `sync` registers a new registry version when a file changed. Which version runs is
chosen by an alias (default `production`): `sync` only moves the alias on the first registration or with --promote, so a new
version never goes live by accident. At run time, `MlflowPrompts` reads by alias and falls back to the local file."""
from __future__ import annotations

import argparse
import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from investiq.agent.config import MlflowSettings
from investiq.agent.prompts.loader import PROMPTS_DIR, FilePrompts, Prompt, PromptSource
from investiq.agent.skills.loader import SKILLS_DIR, Skill, parse_skill

log = logging.getLogger(__name__)
PROMPT_FILES = ("router", "synthesize", "guardrail", "compress")


@dataclass(frozen=True)
class Source:
    name: str
    text: str
    tags: dict[str, str]
    file: str


def local_sources(prompts_dir: Path = PROMPTS_DIR, skills_dir: Path = SKILLS_DIR) -> list[Source]:
    out = [Source(n, (prompts_dir / f"{n}.md").read_text(), {"kind": "prompt"}, f"prompts/{n}.md") for n in PROMPT_FILES]
    for path in sorted(skills_dir.glob("*/SKILL.md")):
        text = path.read_text()
        skill = parse_skill(text, expected_name=path.parent.name)
        out.append(Source(f"skill.{skill.name}", text, {"kind": "skill", "mode": skill.mode, "tools": ",".join(skill.tools)},
                          f"skills/{skill.name}/SKILL.md"))
    return out


def _load(uri: str):
    from mlflow import genai
    try:
        return genai.load_prompt(uri, link_to_model=False)
    except Exception:
        return None


def sync(settings: MlflowSettings, promote: bool = False, dry_run: bool = False, sources: list[Source] | None = None) -> list[dict]:
    """Register changed files as new prompt versions. Returns one row per prompt: name, action, version, alias_version."""
    from mlflow import genai

    from investiq.agent import tracing

    if not tracing.configure(settings):
        raise RuntimeError("MLflow is not reachable with the configured tracking_uri")
    rows = []
    for src in sources or local_sources():
        latest = _load(f"prompts:/{src.name}@latest")
        live = _load(f"prompts:/{src.name}@{settings.prompt_alias}")
        sha = hashlib.sha256(src.text.encode()).hexdigest()[:10]
        if latest is not None and latest.template == src.text:
            version, action = latest.version, "unchanged"
        elif dry_run:
            version, action = (latest.version + 1 if latest else 1), "would_register"
        else:
            created = genai.register_prompt(name=src.name, template=src.text, commit_message=f"synced from {src.file} (sha256 {sha})",
                                            tags={**src.tags, "file": src.file, "sha256": sha})
            version, action = created.version, "registered"
        if not dry_run and (live is None or (promote and (live.version != version))):
            genai.set_prompt_alias(src.name, alias=settings.prompt_alias, version=version)
            live = _load(f"prompts:/{src.name}@{settings.prompt_alias}")
        rows.append({"name": src.name, "action": action, "version": version, "live": live.version if live else None})
    return rows


class MlflowPrompts:
    """Reads each prompt by alias from the registry; any problem (server down, alias missing, odd template) uses the local file."""

    def __init__(self, settings: MlflowSettings, fallback: PromptSource | None = None):
        self.settings, self.fallback = settings, fallback or FilePrompts()
        self._warned: set[str] = set()

    def get(self, name: str) -> Prompt:
        try:
            from mlflow import genai

            v = genai.load_prompt(f"prompts:/{name}@{self.settings.prompt_alias}", link_to_model=False,
                                  cache_ttl_seconds=self.settings.prompt_cache_s)
            if not isinstance(v.template, str):
                raise ValueError("not a text prompt")
            return Prompt(name, v.template, str(v.version), "mlflow")
        except Exception as e:
            if name not in self._warned:
                self._warned.add(name)
                log.warning("prompt %s: using the local file (%s)", name, str(e)[:100])
            return self.fallback.get(name)


def resolve_skills(prompts: PromptSource, local: dict[str, Skill], known_tools: set[str] | None = None) -> dict[str, Skill]:
    """Skills as they should run now: the registry version when there is one that parses and only uses known tools, else the file."""
    if isinstance(prompts, FilePrompts):
        return local
    out = {}
    for name, fallback in local.items():
        p = prompts.get(f"skill.{name}")
        skill = fallback
        if p.source == "mlflow":
            try:
                candidate = parse_skill(p.text, expected_name=name, version=f"mlflow:{p.version}")
                if known_tools is not None and set(candidate.tools) - known_tools:
                    raise ValueError(f"unknown tools {sorted(set(candidate.tools) - known_tools)}")
                skill = candidate
            except Exception as e:
                log.warning("skill %s: registry version %s is unusable, using the file (%s)", name, p.version, e)
        out[name] = skill
    return out


def main() -> None:
    from investiq.agent.config import load_agent_settings

    ap = argparse.ArgumentParser(description="Register changed prompt and SKILL.md files in the MLflow Prompt Registry.")
    ap.add_argument("--promote", action="store_true", help="point the live alias at the version just synced (otherwise only new prompts go live)")
    ap.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    args = ap.parse_args()
    settings = load_agent_settings().mlflow
    for r in sync(settings, promote=args.promote, dry_run=args.dry_run):
        print(f"{r['name']:<28} {r['action']:<15} v{r['version']:<3} live: v{r['live']}")


if __name__ == "__main__":
    main()
