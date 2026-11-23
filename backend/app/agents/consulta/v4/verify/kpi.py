"""False-rejection KPI (design 18 §8.5, SLO S-5 <= 5 %) and the verdict's entry in the trace.

`false_rejection = (failed + unverified) / turns whose expected behaviour is "answer"`. `failed` = outcome `failed`;
`unverified` = a non-answer (clarify / honest_no / refused) where an answer was expected: a hidden useful answer is a
false rejection too. `unavailable` is infrastructure, counted apart and out of the rate. The production proxy is
`failed / questions` (+ the "no respondió a lo que pregunté" feedback, §11.3).

The counter writes to the trace through `trace.py`'s own API (`TraceBuilder`, `VerdictTrace`), which it does not change.

TRACE: design 18 §8.5, §11.1; SLO S-5
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.agents.consulta.v4.trace import Trace, TraceBuilder, VerdictTrace
from app.agents.consulta.v4.verify.verdict import Verdict

ANSWERED = frozenset({"verified", "verified_with_assumption"})
NON_ANSWER = frozenset({"clarify", "honest_no", "refused"})
TARGET = 0.05


@dataclass
class FalseRejectionCounter:
    answer_turns: int = 0  # turns whose expected behaviour is "answer"
    failed: int = 0
    unverified: int = 0
    unavailable: int = 0
    questions: int = 0  # every turn seen (production proxy denominator)
    failed_any: int = 0  # failed turns of any expected behaviour (production proxy numerator)

    def add(self, outcome: str | None, expected: str = "answer") -> None:
        self.questions += 1
        if outcome == "failed":
            self.failed_any += 1
        if expected != "answer":
            return
        self.answer_turns += 1
        if outcome == "failed":
            self.failed += 1
        elif outcome in NON_ANSWER:
            self.unverified += 1
        elif outcome == "unavailable":
            self.unavailable += 1

    @property
    def false_rejection(self) -> float | None:
        return (self.failed + self.unverified) / self.answer_turns if self.answer_turns else None

    @property
    def production_proxy(self) -> float | None:
        return self.failed_any / self.questions if self.questions else None

    def within_target(self) -> bool:
        r = self.false_rejection
        return r is not None and r <= TARGET

    def summary(self) -> dict[str, float | int | None]:
        return {
            "answer_turns": self.answer_turns, "failed": self.failed, "unverified": self.unverified,
            "unavailable": self.unavailable, "false_rejection": self.false_rejection,
            "production_proxy": self.production_proxy, "target": TARGET,
        }  # fmt: skip

    @classmethod
    def from_traces(
        cls, traces: Iterable[Trace], expected: Mapping[str, str] | None = None
    ) -> FalseRejectionCounter:
        """`expected`: trace_id -> expected behaviour ("answer" by default, the gate passes the set's labels)."""
        c = cls()
        for t in traces:
            c.add(t.verdict.outcome, (expected or {}).get(t.trace_id, "answer"))
        return c


def verdict_trace(verdict: Verdict) -> VerdictTrace:
    return VerdictTrace(
        outcome=verdict.outcome, checks=dict(verdict.checks), retry=verdict.retry is not None, bug=verdict.bug
    )


def record_verdict(tb: TraceBuilder, verdict: Verdict, retried: bool | None = None) -> VerdictTrace:
    """Write the verdict into the trace under construction (`retried` overrides: the final verdict after a retry has
    no RetryDecision of its own but the turn did retry)."""
    vt = verdict_trace(verdict)
    if retried is not None:
        vt = vt.model_copy(update={"retry": retried})
    tb.trace.verdict = vt
    return vt
