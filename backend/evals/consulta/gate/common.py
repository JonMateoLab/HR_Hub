"""Shared types and statistics of the gate: paths, the graded-turn record, nearest-rank percentiles."""

from __future__ import annotations

import math
import os
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[3]  # .../backend
REPO = BACKEND.parent
# Real data and every result stay OUTSIDE git (CLAUDE.md): evals-local is a sibling of the repo root.
EVALS_LOCAL = Path(os.environ.get("SPP_EVALS_LOCAL", REPO.parent / "evals-local"))
GATE_ROOT = EVALS_LOCAL / "gate"

# ENGINE-FAIL (H4): an engine exception, a timeout or an empty answer. It is a FAIL that stays in every denominator; INFRA is
# reserved for transport faults (the `claude` CLI missing, the network), which say nothing about the product.
VERDICTS = (
    "CORRECT",
    "PARTIAL",
    "HONEST-NO",
    "UNVERIFIED",
    "WRONG",
    "WRONG-VERIFIED",
    "ENGINE-FAIL",
    "INFRA",
)
GATE_VERSION = "h4.2"
SEALED_NOTE = "the sheet of a sealed set carries its question and answer text (a local file, for the humans who label): confirm with --allow-sealed"
# verdicts of a verified answer that is not right: PARTIAL (incomplete) counts as much as WRONG (DS-REVIEW F5)
VERIFIED_FLAW_VERDICTS = ("PARTIAL", "WRONG", "WRONG-VERIFIED")
TRANSPORT_RE = re.compile(
    r"no est[aá] instalado|no se pudo lanzar el cli|connection (error|refused|reset|aborted)|connecterror|connecttimeout|"
    r"network|name or service not known|temporary failure in name resolution|econn|ssl|rate.?limit|overloaded|"
    r"\b(429|502|503|504)\b",
    re.I,
)


def is_transport_fault(error: str | None) -> bool:
    """INFRA = the CLI is missing or the network is down. A timeout, a KeyError or any engine exception is a FAIL (H4, DS F9)."""
    return bool(error) and bool(TRANSPORT_RE.search(str(error)))


LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def check_label(label: str) -> str:
    """A label is a directory name under gate/: no separators, no dots-only, so it cannot escape the root."""
    if not LABEL_RE.match(label) or label.strip(".") == "":
        raise ValueError(f"invalid label {label!r}: use letters, digits, '.', '_' or '-' (max 64)")
    return label


@dataclass
class Graded:
    """One graded turn of one run, in the shape every set adapter produces.

    `question` and `detail` stay empty for sealed sets (hold-out, qset3): their text must never reach a report.
    """

    id: str
    turn: int
    run: int
    verdict: str
    passed: bool
    verified: bool = False
    expected: str = "answer"  # answer | honest-no | refuse | clarify
    answerable: bool = True  # an answer with figures was expected (denominator of the false-rejection KPI)
    false_rejection_hint: bool = False  # the set's own grader flagged a hidden-as-unverified answer
    conv: str | None = None
    categories: list[str] = field(default_factory=list)
    latency_s: float | None = None
    cost_usd: float | None = None
    plan_hash: str | None = None
    answer_hash: str | None = None
    outcome: str | None = None
    has_plan: bool = False  # the engine had a bound plan (answer built) when it answered
    non_answer: bool = False  # the engine declared a clarify / decline / failure itself (meta.non_answer)
    cache_served: bool | None = None  # None = the record carries no cache evidence
    hidden_verdict: str | None = (
        None  # verdict of the answer the verifier hid, graded as if verified (needs meta.hidden_answer_md)
    )
    invented_figures: int | None = None  # None = this grader does not measure it
    question: str | None = None
    detail: str | None = None

    @property
    def key(self) -> str:
        return f"{self.id}#{self.turn}"

    @property
    def infra(self) -> bool:
        return self.verdict == "INFRA"

    @property
    def verified_flaw(self) -> bool:
        """Shown as verified and not right: a verified PARTIAL counts, not only WRONG (DS F5)."""
        return self.verified and self.verdict in VERIFIED_FLAW_VERDICTS

    @property
    def verifier_rejection(self) -> bool:
        """An answer was produced (a plan was bound) and the verifier hid it: the event the 5 % gate was written for (DS F6)."""
        return (
            self.answerable
            and not self.verified
            and self.has_plan
            and self.verdict not in ("INFRA", "ENGINE-FAIL")
            and (self.outcome == "failed" or not self.non_answer)
        )

    @property
    def refusal_or_plan_failure(self) -> bool:
        """Answerable, not passed, and NOT a verifier rejection: no plan could be built, or the engine declined / asked."""
        return (
            self.answerable
            and not self.passed
            and not self.infra
            and not self.verifier_rejection
            and (not self.verified or self.verdict == "HONEST-NO")
        )

    @property
    def false_rejection(self) -> bool:
        return self.answerable and (
            self.verdict == "UNVERIFIED" or self.outcome == "failed" or self.false_rejection_hint
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def nearest_rank(values: Sequence[float], p: float) -> float | None:
    """Nearest-rank percentile (the definition qset2/qset3 use): the ceil(p/100*n)-th smallest value."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    k = max(1, math.ceil(p / 100 * len(vals)))
    return vals[min(k, len(vals)) - 1]


def pct(n: float, d: float) -> float | None:
    return round(100.0 * n / d, 2) if d else None


def mean(xs: Sequence[float]) -> float | None:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 2) if xs else None


# ---- statistics (DS-REVIEW section 4) --------------------------------------------------------------------------
Z95 = 1.959964


def wilson(k: float, n: int, z: float = Z95) -> tuple[float, float] | None:
    """Wilson score interval of a proportion, in percent (k may be a mean count, e.g. pass_mean * n). None when n == 0."""
    if n <= 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return round(100 * max(0.0, centre - half), 2), round(100 * min(1.0, centre + half), 2)


def upper_bound(k: int, n: int) -> float | None:
    """One-sided-ish upper end of the Wilson 95 % interval, in percent: for k = 0 it is ~ 3.84/(n+3.84) (the rule of three)."""
    ci = wilson(k, n)
    return None if ci is None else ci[1]


def paired_mean_ci(diffs: Sequence[float], z: float = Z95) -> dict[str, Any] | None:
    """Mean of per-turn differences (B minus A on the SAME turns) with a normal interval; None below 2 pairs."""
    n = len(diffs)
    if n < 2:
        return None
    m = sum(diffs) / n
    var = sum((d - m) ** 2 for d in diffs) / (n - 1)
    half = z * math.sqrt(var / n)
    return {
        "n": n,
        "mean_pp": round(100 * m, 2),
        "lo_pp": round(100 * (m - half), 2),
        "hi_pp": round(100 * (m + half), 2),
    }


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float | None:
    """Cohen's kappa of two label sequences; None when undefined (no items, or chance agreement is 1)."""
    n = len(a)
    if n == 0 or n != len(b):
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    cats = set(a) | set(b)
    pe = sum((sum(x == c for x in a) / n) * (sum(y == c for y in b) / n) for c in cats)
    return None if pe >= 1 else round((po - pe) / (1 - pe), 3)
