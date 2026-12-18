"""Numeric check: every figure in the answer must match a number in a stored tool result.

Deliberately lenient about presentation (rounding, %, K/M/B/T, thousands) and about small counts and years, strict about
anything else. Tune IGNORE_BELOW and the tolerances here."""
from __future__ import annotations

import re

NUM = re.compile(
    r"(?P<neg>-)?(?P<cur>\$)?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<suf>\s?(?:%|x\b|bn\b|billion\b|million\b|trillion\b|thousand\b|[KMBT]\b))?"
)
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "trillion": 1e12}
IGNORE_BELOW = 10   # plain whole numbers below this (counts like "3 risks") are not checked


def _strip_noise(text: str) -> str:
    text = re.sub(r"\[[^\]]*\]", " ", text)                   # citation markers [t3]
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", text)          # ISO dates
    months = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*"
    text = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{months}\b|\b{months}\s+\d{{1,2}}(?:st|nd|rd|th)?\b", " ", text)  # 18 December, Dec 18
    text = re.sub(r"\b\d+-[KQk]\b", " ", text)                  # 10-K, 10-Q, 8-K
    text = re.sub(r"\b(?:FY|CY|Q[1-4])\s?\d{0,4}\b", " ", text)  # FY2026, Q3
    text = re.sub(r"(?m)^\s*\d+[.)]\s", " ", text)               # list numbering
    return text


def figures(answer: str) -> list[dict]:
    out = []
    for m in NUM.finditer(_strip_noise(answer)):
        raw = m.group("num")
        x = float(raw.replace(",", ""))
        suf = (m.group("suf") or "").strip().lower()
        is_pct = suf == "%"
        plain_int = not suf and not m.group("cur") and "." not in raw and "," not in raw
        if plain_int and (x < IGNORE_BELOW or 1900 <= x <= 2100):
            continue
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        out.append({"text": m.group(0).strip(), "x": -x if m.group("neg") else x, "pct": is_pct, "scale": SCALE.get(suf, 1.0), "dec": decimals})
    return out


def _matches(fig: dict, n: float) -> bool:
    x, tol = fig["x"], max(0.5 * 10 ** -fig["dec"], 0.005 * abs(fig["x"]))
    if fig["pct"]:
        multipliers = (100.0, 1.0)             # 0.151 in the data is "15.1%" in the answer
    elif fig["scale"] > 1:
        multipliers = (1.0 / fig["scale"],)    # 3.4e12 in the data is "3.4T"
    elif abs(x) >= 1000:
        multipliers = (1.0, 1e-3, 1e-6, 1e-9)  # big numbers may be shown in other units
    else:
        multipliers = (1.0,)
    return any(abs(n * k - x) <= tol or abs(abs(n) * k - abs(x)) <= tol for k in multipliers)


def unsupported_figures(answer: str, tool_numbers: list[float]) -> list[str]:
    return [f["text"] for f in figures(answer) if not any(_matches(f, n) for n in tool_numbers)]
