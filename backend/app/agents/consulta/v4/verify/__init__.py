"""Verifier v3 (design 18 §8): VC-01…VC-13, verdict/outcome, the single retry, the honest fallback, the KPI."""

from app.agents.consulta.v4.verify.checks import (
    CHECKS,
    HARD,
    Finding,
    VerifyInput,
    run_checks,
    status_by_check,
)
from app.agents.consulta.v4.verify.kpi import FalseRejectionCounter, record_verdict, verdict_trace
from app.agents.consulta.v4.verify.verdict import (
    Alternative,
    Fallback,
    RetryDecision,
    Verdict,
    refused_verdict,
    unavailable_verdict,
    verify,
    with_annotations,
)

__all__ = [
    "CHECKS", "HARD", "Alternative", "Fallback", "FalseRejectionCounter", "Finding", "RetryDecision", "Verdict",
    "VerifyInput", "record_verdict", "refused_verdict", "run_checks", "status_by_check", "unavailable_verdict",
    "verdict_trace", "verify", "with_annotations",
]  # fmt: skip
