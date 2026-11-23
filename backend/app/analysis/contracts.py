"""Typed contracts of the Consulta v2 pipeline: Plan -> AggregateRequest -> Evidence -> Findings -> Components.

Every step of the pipeline consumes and produces one of these models, so each step is testable alone and
logged by (name, inputs hash, outputs hash, ms). Values in `Fact` are DISPLAY-scaled (ratio x100 -> %, pp x100)
exactly like `catalog.value_obj`, so the writer never scales anything and the verifier can match them.

`AggregateRequest` / `AggregateResult` mirror the planned `FinancialsRepository.aggregate()` shape (ADR-0024):
metrics + filters + group_by + order + limit in, grouped rows + totals out, raw engine units (ratio/pp = fraction).

TRACE: REQ FR-11, FR-13 (TDS §7); ADR-0006, ADR-0024, ADR-0025
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Intent = Literal[
    "valor",
    "comparacion",
    "ranking_desviacion",
    "puente_desviacion",
    "composicion",
    "detalle",
    "alertas",
    "calidad",
    "definicion",
    "acciones",
    "causas",
    "sin_fuente",
    "fuera_de_alcance",
]
INTENTS: tuple[str, ...] = Intent.__args__  # type: ignore[attr-defined]
DATA_INTENTS = frozenset(
    {"valor", "comparacion", "ranking_desviacion", "puente_desviacion", "composicion", "detalle", "causas"}
)

Filters = dict[str, "str | list[str]"]
Component = dict[str, Any]  # same shapes as v1 (tools.py): chart | table | kpi | alert_list


def stable_hash(obj: Any, n: int = 16) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:n]


# ---------------------------------------------------------------- 1. Plan (planner output)
class Perimeter(BaseModel):
    lens: str | None = None  # portal lens id (only used by `alertas`)
    # Responsable block (NS, JMP, AM, JC, BP, AG, MO) or "Fuera de portfolio" (cuentas paralelas): the planner names
    # it, the validator resolves it to its Sub-Ind set in `filters` (config/lenses.yaml, like the portal lenses).
    block: str | None = None
    filters: Filters = Field(default_factory=dict)
    # «sin pequeñas cuentas» asked on turn 1: `filters` carries every Sub-CG except the small-accounts bucket «0» (the
    # engine has no negative filter), and this flag lets the answer, the footer and the verifier say it in words.
    excludes_small: bool = False


class Condition(BaseModel):
    """A row filter stated in the question («B2B por debajo de 0,5», «por debajo del plan de Sales»): the engine
    computes the set that meets it (the answer must name / count them all), never the LLM. `value` is in ENGINE units
    (ratio = fraction, pp = fraction, k$ = k$), exactly like AggregateRow.values."""

    metric: str
    op: Literal["<", "<=", ">", ">=", "=="] = "<"  # «==» = a cero (|valor| < 0,005)
    value: float = 0.0
    count: bool = False  # «¿cuántos…?»: the answer leads with the count


class Plan(BaseModel):
    intent: Intent
    metrics: list[str] = Field(default_factory=list)
    perimeter: Perimeter = Field(default_factory=Perimeter)
    group_by: list[str] | None = None
    n: int | None = Field(default=None, ge=1, le=50)
    period: str | None = None  # None / "actual" = the loaded close; anything else -> sin_fuente
    follow_up_of: str | None = None  # the earlier question this one refines, if any
    topic: str | None = None  # sin_fuente: the missing topic (pipeline, talento...)
    order: Literal["asc", "desc", "abs"] | None = None  # abs = biggest move in either direction (|value|)
    level: str | None = None  # alertas: alert level filter
    severity: Literal["ALERTA", "REVISAR"] | None = (
        None  # alertas: only this severity («solo las de severidad ALERTA»)
    )
    alert_family: Literal["missing", "revenue", "sales", "margin"] | None = (
        None  # alertas: only the rules of this metric family (R6 P6)
    )
    condition: Condition | None = None  # ranking: keep only the groups that meet it (count / list them all)
    derive: Literal["backlog_meses", "backlog_trimestres"] | None = (
        None  # valor: derived figure computed by the analyzer
    )
    # comparacion of two NAMED perimeters («NS frente a JMP», «Consumer o Pharma»): each side is aggregated alone with
    # the same metrics (a block is a Sub-Ind set, two blocks cannot be one group_by). Round 3, qset P3.
    versus: list[Perimeter] | None = None

    @field_validator("group_by", mode="before")
    @classmethod
    def _gb(cls, v: Any) -> Any:
        if v is None or v == "" or v == []:
            return None
        return [v] if isinstance(v, str) else v

    @field_validator("metrics", mode="before")
    @classmethod
    def _metrics(cls, v: Any) -> Any:
        return [] if v is None else ([v] if isinstance(v, str) else v)


# ---------------------------------------------------------------- 2. Data (request / result)
class AggregateRequest(BaseModel):
    metrics: list[str]
    filters: Filters = Field(default_factory=dict)
    group_by: list[str] = Field(default_factory=list)
    order_by: str | None = None  # metric name
    order: Literal["asc", "desc"] = "desc"
    limit: int | None = None
    aux: list[str] = Field(
        default_factory=list
    )  # helper measures (bases for materiality), never shown as columns

    def hash(self) -> str:
        return stable_hash(self.model_dump(exclude=None if self.aux else {"aux"}))


class AggregateRow(BaseModel):
    group: dict[str, str | None]  # dimension -> raw label (None = blank; "0" = small-accounts bucket)
    values: dict[str, float | None]  # metric -> raw engine value (ratio / pp = fractions)


class AggregateResult(BaseModel):
    request: AggregateRequest
    request_hash: str
    load_id: str
    period: str
    units: dict[str, str]  # metric -> engine unit (k$ | k€ | ratio | pp | count)
    total: dict[str, float | None]
    rows: list[AggregateRow] = Field(default_factory=list)
    rows_total: int = 0  # number of groups before `limit`
    row_count: int = 0  # Book1 rows aggregated


# ---------------------------------------------------------------- 3. Evidence
class Provenance(BaseModel):
    load_id: str
    request_hash: str


class Fact(BaseModel):
    id: str
    label: str  # business words, fenced (untrusted data)
    path: str  # "Revenue | Sub-CG=LS" / "Revenue | by Sub-CG | LS"
    metric: str
    value: float | None  # display-scaled
    unit: str  # k$ | k€ | % | pp | count | text
    display: str  # the ONLY way the writer may quote the figure
    provenance: Provenance


class Evidence(BaseModel):
    facts: list[Fact] = Field(default_factory=list)
    requests: list[dict[str, Any]] = Field(default_factory=list)  # [{request_hash, request}]
    periods: int = 1  # distinct periods available (trend needs > 1)

    def by_id(self) -> dict[str, Fact]:
        return {f.id: f for f in self.facts}


# ---------------------------------------------------------------- 4. Findings (analyzer output)
FindingKind = Literal[
    "gap_decomposition",
    "driver",
    "client_driver",
    "ranking",
    "comparison",
    "composition",
    "significance",
    "reclassification",
    "alert_summary",
    "data_quality",
    "reconciliation",
    "definition",
    "value",
    "trend",
    "inconsistency",
    "actions",
    "causes",
    "condition",
]


class Finding(BaseModel):
    id: str
    kind: FindingKind
    facts: list[str]  # fact ids
    text_hint: str  # engine-written Spanish sentence; every figure is a fact display
    data: dict[str, Any] = Field(
        default_factory=dict
    )  # structured payload for the Visualizer (not for the writer)


class ComponentChoice(BaseModel):
    """Visualizer decision: which component, and why (the writer is told the reason, never decides)."""

    id: str
    type: str
    kind: str | None = None
    title: str
    reason: str
    rule: str  # visual_policy.yaml rule id
