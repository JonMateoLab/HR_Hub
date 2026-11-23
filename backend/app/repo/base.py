"""FinancialsRepository: the only way the engine/UI obtain data (non-negotiable 7).

TRACE: TDS §1, §3; CLAUDE.md no-negociable 7
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

import pandas as pd

from app.semantic.request import AggregateRequest


@runtime_checkable
class FinancialsRepository(Protocol):
    def list_loads(self) -> list[str]: ...

    def current_load_id(self) -> str | None: ...

    def get_manifest(self, load_id: str | None = None) -> dict[str, Any]: ...

    def get_dq(self, load_id: str | None = None) -> dict[str, Any]: ...

    def get_fact(self, load_id: str | None = None) -> pd.DataFrame: ...

    def save_load(self, load: Any) -> str: ...

    def get_meta(self, load_id: str | None = None) -> dict[str, Any]: ...

    def set_meta(self, load_id: str, meta: dict[str, Any]) -> None: ...

    def aggregate(self, request: AggregateRequest | dict[str, Any]) -> list[dict[str, Any]]:
        """Sums per group (flat dicts + ``_units``/``_n_rows``/``_first_row``). Contract: app/semantic/request.py.
        Raises app.semantic.errors.SemanticError subclasses on guardrail violations."""
        ...

    def rows(
        self, request: AggregateRequest | dict[str, Any], page: int = 0, page_size: int = 100
    ) -> dict[str, Any]:
        """Book1 rows behind a request (drill). ``page_size`` is capped at MAX_PAGE_SIZE."""
        ...
