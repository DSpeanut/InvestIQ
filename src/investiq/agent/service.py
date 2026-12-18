"""The chat panel's connection to the analyst agent. The agent is built separately: replace the body of `answer`.

Contract: `answer(ticker, question, history)` returns the reply as Markdown. `history` is the list of earlier
{"role": "user" | "assistant", "content": str} messages, oldest first."""
from __future__ import annotations


def answer(ticker: str, question: str, history: list[dict]) -> str:
    return (f"The analyst agent isn't connected yet, so I can't answer questions about **{ticker}** for now.\n\n"
            "When it is, replies will come from the filings and market data shown on this page.")
