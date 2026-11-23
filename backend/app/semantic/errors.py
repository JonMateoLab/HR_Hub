"""Guardrail errors raised at compile time (never at execution time).

Every error carries a stable ``code`` so callers (Consulta tools, API) can map it to a message.

TRACE: ADR-0024; semantic_layer.yaml rules; K-050, K-054..K-056, K-059, K-060
"""

from __future__ import annotations


class SemanticError(ValueError):
    """Request rejected by a semantic-layer guardrail."""

    code = "semantic_error"

    def __init__(self, message: str, *, code: str | None = None):
        super().__init__(message)
        if code:
            self.code = code


class UnknownDimension(SemanticError):
    code = "unknown_dimension"


class UnknownMeasure(SemanticError):
    code = "unknown_measure"


class MeasureRefused(SemanticError):
    """Non-additive / source-less measure: cannot be summed (K-054, K-055, K-056, K-062)."""

    code = "measure_refused"


class UnitMix(SemanticError):
    """k$ and k€ (or an unknown unit) in one expression (K-030, non-negotiable 4)."""

    code = "unit_mix"


class RowTypeViolation(SemanticError):
    """Measure outside its row type, or measures of different row types in one expression (K-060)."""

    code = "row_type"


class RequiresFilter(SemanticError):
    """MM-Cluster without Segment = MM-PRD (K-059)."""

    code = "requires_filter"


class BadRequest(SemanticError):
    code = "bad_request"
