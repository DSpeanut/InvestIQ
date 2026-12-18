"""Number formatting for the dashboard. Missing values show as an en dash, never as 'nan' or 'None'."""
from __future__ import annotations

DASH = "–"


def _missing(x) -> bool:
    return x is None or x != x   # None or NaN


def money(x, digits: int = 1) -> str:
    if _missing(x):
        return DASH
    sign, x = ("-" if x < 0 else ""), abs(x)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if x >= limit:
            return f"{sign}${x / limit:,.{digits}f}{suffix}"
    return f"{sign}${x:,.0f}"


def price(x) -> str:
    return DASH if _missing(x) else f"${x:,.2f}"


def pct(x, digits: int = 1, signed: bool = False) -> str:
    if _missing(x):
        return DASH
    return f"{x * 100:+.{digits}f}%" if signed else f"{x * 100:.{digits}f}%"


def pp(x, digits: int = 1) -> str:
    """Percentage-point change from a fraction difference: 0.012 -> '+1.2 pp'."""
    return DASH if _missing(x) else f"{x * 100:+.{digits}f} pp"


def mult(x, digits: int = 1) -> str:
    return DASH if _missing(x) else f"{x:,.{digits}f}x"


def num(x, digits: int = 2) -> str:
    return DASH if _missing(x) else f"{x:,.{digits}f}"


def count(x) -> str:
    return DASH if _missing(x) else f"{x:,.0f}"
