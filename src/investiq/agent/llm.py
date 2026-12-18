"""Builds a chat model from a "provider:model" string in settings. The owner sets the names and API keys (env vars)."""
from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from investiq.agent.config import AgentSettings


def make_model(spec: str) -> BaseChatModel:
    try:
        from langchain.chat_models import init_chat_model
    except ImportError as e:  # pragma: no cover
        raise RuntimeError("install `langchain` and the provider package for your model, e.g. langchain-anthropic") from e
    return init_chat_model(spec)


def make_models(settings: AgentSettings, required: tuple[str, ...] = ("router", "skill", "synthesize")) -> dict[str, BaseChatModel]:
    """Every node in `required` must have a model; guardrail and compress are optional (code checks still run without them)."""
    models = {node: make_model(settings.model_for(node)) for node in required}
    for node in ("guardrail", "compress"):
        if settings.models.get(node):
            models[node] = make_model(settings.models[node])
    return models
