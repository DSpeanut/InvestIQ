"""Runs one tool call safely: time limit, errors returned as data, result stored by id."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from typing import Any

from langchain_core.tools import BaseTool

from investiq.agent.evidence import ResultStore, short
from investiq.agent.state import ToolLog

_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="tool")


def run_tool(tool: BaseTool, args: dict[str, Any], store: ResultStore, timeout_s: float) -> tuple[Any, ToolLog]:
    future = _POOL.submit(tool.invoke, args)
    try:
        result = future.result(timeout=timeout_s)
    except FutureTimeout:
        result = {"error": f"{tool.name} timed out after {timeout_s}s"}
    except Exception as e:  # a failing tool is information for the model, not a crash
        result = {"error": f"{type(e).__name__}: {e}"}
    rid = store.put(tool.name, args, result)
    return result, ToolLog(tool=tool.name, args=short(args, 100), result_id=rid, summary=short(result, 120))
