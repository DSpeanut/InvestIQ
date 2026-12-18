"""Thread memory: the conversation, a compact log of each skill run, and compression when it grows.

What is kept in context: recent turns word for word, a rolling summary of older turns, run records (important actions and
findings only) and one-line digests of older runs. Full tool results are stored by id and are NOT part of the context; skills fetch
one when they need the detail, and the guardrail uses them to check numbers.

Records are reused only for the same ticker and the same data as-of date; otherwise they are listed as outdated digests."""
from __future__ import annotations

import logging

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from investiq.agent.config import MemorySettings
from investiq.agent.evidence import ResultStore
from investiq.agent.nodes.common import parse_json, text_of
from investiq.agent.state import RunRecord

log = logging.getLogger(__name__)
ANSWER_CHARS_IN_PROMPT = 600
MAX_REUSED_RECORDS = 3


def estimate_tokens(text: str) -> int:
    return -(-len(text) // 4)


class Turn(BaseModel):
    index: int
    question: str
    answer: str
    ticker: str
    as_of: str = ""
    skills: list[str] = Field(default_factory=list)
    status: str = "ok"          # ok | cancelled


class ThreadMemory(BaseModel):
    thread_id: str
    ticker: str
    title: str = ""
    summary: str = ""
    instructions: list[str] = Field(default_factory=list)   # standing instructions from the user
    turns: list[Turn] = Field(default_factory=list)         # recent turns, word for word
    records: list[RunRecord] = Field(default_factory=list)  # run records of the recent turns
    digests: list[str] = Field(default_factory=list)        # one line per older run
    results: dict[str, dict] = Field(default_factory=dict)  # full tool results by id (not in context)
    compress_error: str = ""

    # ---- what the next turn gets -------------------------------------------------------------------------------
    def history(self, verbatim_turns: int) -> list[dict]:
        out: list[dict] = []
        for t in self.turns[-verbatim_turns:]:
            out += [{"role": "user", "content": t.question}, {"role": "assistant", "content": t.answer}]
        return out

    def valid_records(self, ticker: str, as_of: str) -> list[RunRecord]:
        """Full records that may be reused: same company and the data has not changed since."""
        by_turn = {t.index: t.as_of for t in self.turns}
        return [r for r in self.records if r.ticker == ticker and r.status == "ok" and by_turn.get(r.turn, "") == as_of]

    def summary_text(self, ticker: str, as_of: str) -> str:
        valid = {id(r) for r in self.valid_records(ticker, as_of)}
        stale = [f"{r.digest()} (older data or another company: fetch again if needed)" for r in self.records if id(r) not in valid]
        parts = [self.summary] if self.summary else []
        if self.instructions:
            parts.append("Standing instructions from the user: " + "; ".join(self.instructions))
        if self.digests or stale:
            parts.append("Earlier skill runs: " + " | ".join(self.digests + stale))
        return "\n".join(parts)

    # ---- after a turn ---------------------------------------------------------------------------------------------
    def record_turn(self, question: str, answer: str, ticker: str, as_of: str, records: list[RunRecord], store: ResultStore,
                    status: str = "ok") -> None:
        index = (self.turns[-1].index + 1) if self.turns else 1
        self.turns.append(Turn(index=index, question=question, answer=answer, ticker=ticker, as_of=as_of,
                               skills=sorted({r.skill for r in records}), status=status))
        if not self.title:
            self.title = question.strip()[:60]
        self.records += [r.model_copy(update={"turn": index}) for r in records]
        self.results = store.dump()
        self.ticker = ticker

    def tokens(self) -> int:
        """Size of what goes into the context. Stored tool results are not counted."""
        text = " ".join([self.summary, *self.instructions, *self.digests,
                         *[f"{t.question} {t.answer}" for t in self.turns],
                         *[r.model_dump_json(exclude={"tool_calls"}) + " ".join(l.summary for l in r.tool_calls) for r in self.records]])
        return estimate_tokens(text)

    def needs_compression(self, s: MemorySettings) -> bool:
        return self.tokens() > s.compress_tokens or len(self.turns) > s.compress_turns


def compress(memory: ThreadMemory, model, prompt_text: str, s: MemorySettings) -> bool:
    """Fold everything older than the last `verbatim_turns` turns into the summary and digests. Returns True if it changed.
    On any failure the memory is left exactly as it was, and `hard_trim` is the last resort for runaway growth."""
    keep = memory.turns[-s.verbatim_turns:]
    old_turns = memory.turns[: len(memory.turns) - len(keep)]
    if not old_turns:
        return False
    first_kept = keep[0].index
    old_records = [r for r in memory.records if r.turn < first_kept]
    payload = {
        "current_summary": memory.summary, "standing_instructions": memory.instructions, "older_digests": memory.digests,
        "older_turns": [{"question": t.question, "answer": t.answer[:ANSWER_CHARS_IN_PROMPT], "ticker": t.ticker, "as_of": t.as_of} for t in old_turns],
        "older_runs": [{"digest": r.digest(), "findings": r.findings, "result_ids": [l.result_id for l in r.tool_calls]} for r in old_records],
    }
    import json

    try:
        data = parse_json(text_of(model.invoke([SystemMessage(prompt_text), HumanMessage(json.dumps(payload, ensure_ascii=False))])))
        summary, digests, instructions = str(data["summary"]), [str(d) for d in data["digests"]], [str(i) for i in data.get("instructions", [])]
    except Exception as e:
        memory.compress_error = f"{type(e).__name__}: {e}"
        log.warning("memory compression failed, keeping memory as it is: %s", e)
        hard_trim(memory, s)
        return False
    memory.summary, memory.digests = summary, digests
    memory.instructions = list(dict.fromkeys(memory.instructions + instructions))
    memory.turns, memory.records, memory.compress_error = keep, [r for r in memory.records if r.turn >= first_kept], ""
    return True


def hard_trim(memory: ThreadMemory, s: MemorySettings) -> None:
    """Last resort when compression keeps failing: past twice the budget, drop the oldest digests, then the oldest turns' records."""
    limit = 2 * s.compress_tokens
    while memory.tokens() > limit and memory.digests:
        memory.digests.pop(0)
    while memory.tokens() > limit and len(memory.turns) > s.verbatim_turns:
        oldest = memory.turns.pop(0).index
        memory.records = [r for r in memory.records if r.turn != oldest]
