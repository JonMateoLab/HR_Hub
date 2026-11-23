"""The shape every meta source returns (design 18 §5.4, §5.7): figures with the request that made them, plus the
sentences (a template id and its slots) that quote them. No formatting decisions live in the sources beyond the display
string of each figure, which is the portal's own string whenever the portal has one.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.4, §5.7; VC-01
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.diagnostico.engine import fmt_num


@dataclass(frozen=True)
class Fig:
    """One figure. `request` names the engine call behind it (hashed into `Provenance.request_hashes`); `n_rows` and
    `row_types` are the Book1 rows behind it when it comes from rows (0 / () for an engine verdict)."""

    key: str
    label: str
    value: float | None
    unit: str  # count | % | pp | k$ | k€ | text
    display: str
    request: str = ""
    n_rows: int = 0
    row_types: tuple[str, ...] = ()
    formula: str = ""


def count(key: str, label: str, n: int | float, request: str, **kw: Any) -> Fig:
    return Fig(key, label, float(n), "count", fmt_num(float(n), 0), request, **kw)


def pct(key: str, label: str, ratio: float | None, request: str, **kw: Any) -> Fig:
    """`ratio` is a fraction (0.97 = 97 %); the display is the portal's 2-decimal es-ES string."""
    if ratio is None:
        return Fig(key, label, None, "%", "n/s", request, **kw)
    return Fig(key, label, round(ratio * 100, 2), "%", f"{fmt_num(ratio * 100, 2)} %", request, **kw)


def amount(
    key: str, label: str, v: float, unit: str, request: str, *, signed: bool = False, **kw: Any
) -> Fig:
    return Fig(key, label, round(v, 2), unit, f"{fmt_num(v, 2, signed)} {unit}", request, **kw)


@dataclass(frozen=True)
class Line:
    """A sentence of the answer: `template` in `templates.es.yaml`, slots that are a `Fig` (a fact), or a `str`
    (a data label, fenced; or fixed text of the engine)."""

    template: str
    slots: dict[str, Fig | str] = field(default_factory=dict)


@dataclass(frozen=True)
class Row:
    label: str
    cells: dict[str, Fig] = field(default_factory=dict)  # column key -> figure


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    unit: str


@dataclass(frozen=True)
class MetaData:
    """What a source found. `state` is `ok` or `not_measured` (a source the load has no data for: said, never faked)."""

    source: str
    scope: str  # the perimeter in words ("todo el cierre", "Sub-CG = LS")
    headline: Line
    body: tuple[Line, ...] = ()
    columns: tuple[Column, ...] = ()
    rows: tuple[Row, ...] = ()
    rows_total: int = 0
    title: str = ""
    notes: tuple[Line, ...] = ()
    state: str = "ok"
    request: dict[str, Any] = field(default_factory=dict)
    rule: str | None = None  # the policy rule that produced a non-data answer, when it is one
    items: tuple[Any, ...] = ()  # the things listed, one per row, in row order (alerts, reconciliation sheets, owner items): «¿por qué de cuál?»
