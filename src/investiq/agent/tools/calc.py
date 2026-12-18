"""Arithmetic tool: the model never does maths itself, it calls this."""
from __future__ import annotations

from typing import Literal

from langchain_core.tools import tool


@tool
def calc(op: Literal["ratio", "pct_change", "difference", "sum", "multiply"], values: list[float]) -> dict:
    """Exact arithmetic. ratio: values[0] / values[1]. pct_change: (values[1] - values[0]) / |values[0]|, as a fraction
    (0.12 means 12%), so give the OLD value first. difference: values[0] - values[1]. sum and multiply take any count."""
    try:
        if op in ("ratio", "pct_change", "difference") and len(values) != 2:
            return {"error": f"{op} needs exactly 2 values, got {len(values)}"}
        if not values:
            return {"error": "no values given"}
        if op == "ratio":
            result = values[0] / values[1]
        elif op == "pct_change":
            result = (values[1] - values[0]) / abs(values[0])
        elif op == "difference":
            result = values[0] - values[1]
        elif op == "sum":
            result = sum(values)
        else:
            result = 1.0
            for v in values:
                result *= v
    except ZeroDivisionError:
        return {"error": "division by zero", "op": op, "values": values}
    return {"op": op, "values": values, "value": result}
