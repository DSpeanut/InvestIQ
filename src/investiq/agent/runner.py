"""Runs chat turns in the background so the API can stream progress, stop a run, and answer before memory is compressed.

One turn at a time per session: a second question while a turn is running is refused (SessionBusy); while the previous turn is
only compressing its memory afterwards, the new question waits for it."""
from __future__ import annotations

import logging
import queue
import threading
import uuid
from typing import Callable, Iterator

from investiq.agent import feedback
from investiq.agent.service import Runtime, TurnCancelled, compress_memory, run_turn
from investiq.agent.sessions import SessionStore

log = logging.getLogger(__name__)
_END = object()


class SessionBusy(Exception):
    pass


class Run:
    def __init__(self, thread_id: str, ticker: str, question: str):
        self.run_id = uuid.uuid4().hex[:12]
        self.thread_id, self.ticker, self.question = thread_id, ticker, question
        self.cancel = threading.Event()
        self.final: dict | None = None
        self._events: queue.Queue = queue.Queue()
        self._done = threading.Event()

    def emit(self, event: dict) -> None:
        self._events.put({**event, "run_id": self.run_id, "thread_id": self.thread_id})

    def finish(self, event: dict) -> None:
        self.final = {**event, "run_id": self.run_id, "thread_id": self.thread_id}
        self._events.put(self.final)
        self._events.put(_END)
        self._done.set()

    def events(self) -> Iterator[dict]:
        while (item := self._events.get()) is not _END:
            yield item

    def wait(self, timeout: float | None = None) -> dict:
        if not self._done.wait(timeout):
            raise TimeoutError("the run did not finish in time")
        return self.final or {}


class AgentRunner:
    def __init__(self, runtime: Callable[[], Runtime], sessions: SessionStore):
        retention = runtime().settings.sessions.retention_days   # raises AgentNotReady first, before any session is touched
        self._runtime, self.sessions = runtime, sessions
        self._locks: dict[str, threading.Lock] = {}
        self._phase: dict[str, str] = {}
        self._runs: dict[str, Run] = {}
        self._guard = threading.Lock()
        sessions.expire(retention)

    def _lock(self, thread_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(thread_id, threading.Lock())

    def start(self, ticker: str, question: str, thread_id: str | None = None) -> Run:
        runtime = self._runtime()
        ticker = ticker.upper()
        if thread_id:
            memory = self.sessions.get(thread_id)
            if memory is None:
                raise KeyError(f"unknown session {thread_id}")
            if memory.ticker != ticker:
                raise ValueError(f"this session is about {memory.ticker}; start a new session for {ticker}")
        else:
            memory = self.sessions.create(ticker)
        lock = self._lock(memory.thread_id)
        if not lock.acquire(blocking=False):
            if self._phase.get(memory.thread_id) != "compressing" or not lock.acquire(timeout=runtime.settings.sessions.busy_wait_s):
                raise SessionBusy("the previous question in this session is still running")
            memory = self.sessions.get(memory.thread_id) or memory      # compression may have changed it
        self._phase[memory.thread_id] = "running"
        run = Run(memory.thread_id, ticker, question)
        self._runs[run.run_id] = run
        threading.Thread(target=self._work, args=(run, memory, runtime, lock), daemon=True, name=f"run-{run.run_id}").start()
        return run

    def cancel(self, run_id: str) -> bool:
        run = self._runs.get(run_id)
        if run is None or run._done.is_set():
            return False
        run.cancel.set()
        return True

    def _work(self, run: Run, memory, runtime: Runtime, lock: threading.Lock) -> None:
        try:
            run.emit({"type": "start"})
            try:
                result, trace_id = run_turn(runtime.deps, run.ticker, run.question, [], run.thread_id, memory=memory,
                                            on_event=run.emit, cancel=run.cancel)
                self.sessions.save(memory)
                after_answer = lambda: feedback.record_guardrail(trace_id, result.get("guardrail_report", {}))
                run.finish({"type": "answer", "answer": result.get("answer") or "I could not produce an answer.",
                            "trace_id": trace_id, "outcome": result.get("guardrail_report", {}).get("outcome", "clarify")})
            except TurnCancelled:
                after_answer = lambda: None
                self.sessions.save(memory)
                run.finish({"type": "cancelled", "answer": "Stopped."})
            except Exception as e:
                after_answer = lambda: None
                log.exception("agent run failed")
                run.finish({"type": "error", "answer": "Something went wrong while answering. The error was logged; please try again.",
                            "message": f"{type(e).__name__}: {e}"})
            self._phase[run.thread_id] = "compressing"           # the answer is already delivered; tidy up in the background
            try:
                after_answer()                                   # attach the guardrail result to the trace (needs the trace saved first)
            except Exception:
                log.exception("could not annotate the trace")
            try:
                if compress_memory(memory, runtime.deps):
                    self.sessions.save(memory)
            except Exception:
                log.exception("memory compression failed")
        finally:
            self._phase[run.thread_id] = "idle"
            lock.release()
            self._runs.pop(run.run_id, None)
