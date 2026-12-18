"""A scripted chat model for tests: replays the messages you give it, and accepts bind_tools like a real model."""
from __future__ import annotations

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage


class ScriptedChat(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):  # the scripted replies decide whether tools are called
        return self


def scripted(*replies: str | AIMessage) -> ScriptedChat:
    msgs = [AIMessage(content=r) if isinstance(r, str) else r for r in replies]
    return ScriptedChat(messages=iter(msgs))


def tool_call(name: str, args: dict, call_id: str = "call_1") -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])
