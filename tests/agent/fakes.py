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


from typing import Any, Callable

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class FnChat(BaseChatModel):
    """A fake model whose reply is computed from the messages it receives: good for parallel branches, where order is not fixed."""
    fn: Any

    @property
    def _llm_type(self) -> str:
        return "fn-chat"

    def _generate(self, messages: list[BaseMessage], stop=None, run_manager=None, **kwargs) -> ChatResult:
        reply = self.fn(messages)
        if isinstance(reply, str):
            reply = AIMessage(content=reply)
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def bind_tools(self, tools, **kwargs):
        return self


def fn_chat(fn: Callable[[list[BaseMessage]], Any]) -> FnChat:
    return FnChat(fn=fn)
