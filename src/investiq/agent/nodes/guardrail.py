"""guardrail: code checks (numbers, citations) always run; the rules in guardrail.md run as a model check when a guardrail model is set."""
from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage

from investiq.agent.deps import Deps
from investiq.agent.guardrails.citations import check_citations
from investiq.agent.guardrails.numeric import unsupported_figures
from investiq.agent.nodes.common import parse_json, text_of
from investiq.agent.nodes.synthesize import format_evidence
from investiq.agent.state import AgentState


def run_checks(draft: str, deps: Deps) -> list[str]:
    problems = [f"figure {f} is not in any tool result" for f in unsupported_figures(draft, deps.store.numbers())]
    return problems + check_citations(draft, deps.store.ids())


def make_guardrail(deps: Deps):
    max_retries = deps.settings.limits.max_guardrail_retries

    def guardrail(state: AgentState) -> dict:
        draft = state["draft"]
        problems = run_checks(draft, deps)
        report: dict = {"code_checks": "failed" if problems else "passed"}
        versions = {}
        model = deps.models.get("guardrail")
        if model is not None:
            prompt = deps.prompts.get("guardrail")
            versions["guardrail"] = f"{prompt.source}:{prompt.version}"
            user = (f"Question: {state['question']}\n\nPlan: {state['plan'].model_dump_json() if state.get('plan') else ''}\n\n"
                    f"Draft answer:\n{draft}\n\nEvidence:\n{format_evidence(state.get('records', []), deps)}")
            try:
                verdict = parse_json(text_of(model.invoke([SystemMessage(prompt.text), HumanMessage(user)])))
                llm_problems = [str(p) for p in verdict.get("problems", [])] if not verdict.get("pass", True) else []
                report["llm_check"] = "failed" if llm_problems else "passed"
                problems += llm_problems
            except ValueError:
                report["llm_check"] = "unparsed"   # the code checks still decide
        else:
            report["llm_check"] = "skipped"
        report["problems"] = problems
        retries = state.get("retries", 0)
        if not problems:
            report["outcome"] = "passed"
            return {"answer": draft, "guardrail_report": report, "prompt_versions": versions}
        report["outcome"] = "retry" if retries < max_retries else "fallback"
        return {"guardrail_report": report, "retries": retries + 1, "prompt_versions": versions}

    return guardrail


def route_after_guardrail(state: AgentState) -> str:
    outcome = state["guardrail_report"]["outcome"]
    return {"passed": "end", "retry": "synthesize", "fallback": "fallback"}[outcome]
