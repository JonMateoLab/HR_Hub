"""Adapter: (StepResult, OutputDoc) -> the per-step view the verifier reads (`verify/_contract.py` `StepResultP`).

The verifier was built against Protocols, not against this package, so the executor's `StepResult` and the
constructor's `OutputDoc` are joined here into the shape it documents: `facts`, `data` (identity keys per output),
`rows` with raw engine `values` keyed by measure id and `flags`, `totals`, counts, `excluded` and the ordering key.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.consulta.v4.answer.doc import Fact, OutputDoc
from app.agents.consulta.v4.execute.model import ExecResult, StepResult


@dataclass(frozen=True)
class RowView:
    label: str
    values: dict[str, float | None]
    flags: dict[str, str]


@dataclass(frozen=True)
class ExcludedView:
    reason: str
    n: int


@dataclass(frozen=True)
class StepView:
    id: str
    output: str
    facts: tuple[Fact, ...]
    data: dict[str, Any]
    rows: tuple[RowView, ...]
    totals: dict[str, float | None]
    rows_total: int
    matched_total: int | None
    universe_total: int | None
    excluded: tuple[ExcludedView, ...]
    order_key: str | None
    order_dir: str | None
    no_source_rule: str | None = None


@dataclass(frozen=True)
class ExecView:
    load_id: str
    steps: tuple[StepView, ...] = field(default_factory=tuple)


def _rows(res: StepResult) -> bool:
    """A `conteo` of Book1 rows: its `matched_total` is a count of rows with an amount, not members to list."""
    return res.output == "conteo" and res.compiled.step.population == "rows"


def step_view(res: StepResult, od: OutputDoc) -> StepView:
    rows = tuple(
        RowView(
            r.label, {k: c.value for k, c in r.cells.items()}, {k: "n/s" for k, c in r.cells.items() if c.ns}
        )
        for r in res.rows
    )
    return StepView(
        id=res.step_id,
        output=res.output,
        facts=od.facts,
        data=dict(od.data),
        rows=rows,
        totals={k: c.value for k, c in res.total.items()},
        rows_total=res.rows_total
        or len((od.data.get("table") or {}).get("rows", ())),  # comparar: measures are the rows
        matched_total=res.matched_total if res.output in ("ranking", "conteo") and not _rows(res) else None,
        universe_total=res.universe_total if res.output in ("ranking", "conteo") else None,
        excluded=tuple(ExcludedView(e.kind, e.count) for e in res.exclusions),
        order_key=res.order_id if res.order_id not in ("label", "first_appearance") else None,
        order_dir=res.order_dir if res.order_id not in (None, "label", "first_appearance") else None,
    )


def exec_view(ex: ExecResult, docs: dict[str, OutputDoc]) -> ExecView:
    return ExecView(ex.load_id, tuple(step_view(ex.steps[sid], od) for sid, od in docs.items()))
