"""Stores full tool results by short id (t1, t2, ...) so run records stay small and the guardrail can check numbers."""
from __future__ import annotations

import json
import threading
from typing import Any


class ResultStore:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def put(self, tool: str, args: dict, result: Any) -> str:
        with self._lock:
            rid = f"t{max((int(k[1:]) for k in self._items), default=0) + 1}"
            self._items[rid] = {"tool": tool, "args": args, "result": result}
            return rid

    def dump(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return dict(self._items)

    @classmethod
    def load(cls, items: dict[str, dict[str, Any]]) -> "ResultStore":
        """Rebuild a store from saved results; new ids continue after the highest saved one, so ids never repeat in a thread."""
        store = cls()
        store._items = dict(items)
        return store

    def get(self, rid: str) -> dict[str, Any] | None:
        return self._items.get(rid)

    def ids(self) -> set[str]:
        return set(self._items)

    def all(self) -> dict[str, dict[str, Any]]:
        return dict(self._items)

    def numbers(self) -> list[float]:
        """Every number appearing in any stored result, for the numeric guardrail."""
        out: list[float] = []
        for item in self._items.values():
            _collect(item["result"], out)
        return out


def _collect(value: Any, out: list[float]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        out.append(float(value))
    elif isinstance(value, dict):
        for v in value.values():
            _collect(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _collect(v, out)
    elif isinstance(value, str):
        pass


def short(value: Any, limit: int = 160) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 1] + "…"
