"""Data access protocol of the analysis pipeline.

`aggregate(request)` is the same request shape as the upcoming `FinancialsRepository.aggregate()` (ADR-0024):
when the SQLite repository lands, a thin adapter over it replaces `EngineDataAccess` (agents/consulta/v2/adapter.py)
and nothing else changes. Everything the pipeline knows about data goes through this protocol.

TRACE: REQ FR-11 (TDS §7); non-negotiable 7; ADR-0024, ADR-0025
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from app.analysis.contracts import AggregateRequest, AggregateResult, Filters


class DataError(ValueError):
    """Reported by the data layer for an unknown dimension / value / metric (never an LLM-visible traceback)."""


@runtime_checkable
class DataAccess(Protocol):
    @property
    def load_id(self) -> str: ...

    @property
    def period_label(self) -> str: ...  # "Sep FY27"

    def period_tokens(self) -> set[str]:  # folded tokens that name the loaded period ("sep", "fy27", "q1"...)
        ...

    def periods_available(self) -> int: ...

    def canonical_filters(self, filters: Filters) -> Filters:
        """Validate dimension names and values (client aliases resolved); raises DataError with a hint."""
        ...

    def aggregate(self, req: AggregateRequest) -> AggregateResult: ...

    def alerts(
        self, lens: str | None, level: str | None, block: str | None = None, filters: Filters | None = None
    ) -> dict[str, Any]: ...

    def data_quality(self) -> dict[str, Any]: ...

    def explain(self, metric: str) -> dict[str, Any]: ...
