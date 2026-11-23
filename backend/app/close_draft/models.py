"""Typed contract of the close draft: sections, facts (every figure quoted) and placeholders (never invented).

TRACE: REQ FR-15; K-075; ADR-0032
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

FactUnit = Literal["k$", "%", "bps", "ratio"]
PlaceholderKind = Literal["external", "cause"]


class DraftFact(BaseModel):
    """A figure quoted in the prose. `display` = engine precision; `short` = how the prose writes it."""

    id: str
    label: str
    metric: str
    scope: str  # "Total" | "Sub-CG=LS" ...
    value: float | None  # display-scaled: k$ as is, % and bps already x100 / x10000
    unit: FactUnit
    display: str  # "68.491,32 k$" / "30,57 %" / "−203 bps" / "0,45"
    short: str  # "68,5 M$" / "30,6 %" / "−203 bps" / "0,45"
    section: str


class DraftPlaceholder(BaseModel):
    """Visible gap: data that is not in the Book1 extract (`external`) or a business cause only the controller knows (`cause`)."""

    id: str
    kind: PlaceholderKind
    text: str  # literal inline text: "[requiere dato externo: ...]" / "[causa: completar]"
    hint: str  # what has to be filled in, with its context
    section: str


class DraftSection(BaseModel):
    id: str
    title: str
    paragraphs: list[str] = Field(default_factory=list)
    components: list[dict[str, Any]] = Field(default_factory=list)  # Consulta component shapes (table | kpi)


class ProseStatus(BaseModel):
    requested: bool = False
    applied: bool = False
    status: Literal["off", "verified", "partial", "unavailable", "rejected"] = "off"
    message: str = ""
    sections: dict[str, str] = Field(default_factory=dict)  # section id -> "prosa" | "determinista: <motivo>"


class CloseDraft(BaseModel):
    load_id: str
    period: str
    unit_note: str
    sections: list[DraftSection]
    placeholders: list[DraftPlaceholder]
    facts: list[DraftFact]
    prose: ProseStatus = Field(default_factory=ProseStatus)
