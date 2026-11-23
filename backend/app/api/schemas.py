"""Pydantic mirror of frontend/src/lib/types.ts (the binding contract).

Field names, units ('k$' | 'k€' | 'ratio' | 'pp'; ratio and pp as fractions) and optionality follow
types.ts exactly; contract tests validate every response against these models.
`FiltersResponse` is the only addition (option lists for the FilterBar, see GET /api/filters).

TRACE: REQ FR-06..FR-12 (TDS §8); frontend/src/lib/types.ts
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_serializer, model_validator

from app.agents.diagnostico.models import Alert, Contributor, GapSplit, Reclass, Severity, ThresholdInfo, Unit
from app.agents.diagnostico.rootcause import GroupedAlerts
from app.api.inbox_schemas import (  # noqa: F401  (re-export, ADR-0033)
    InboxAck,
    InboxItem,
    InboxPreferences,
    InboxPreferencesUpdate,
    InboxResponse,
    PerimeterOption,
)

__all__ = [
    "InboxAck",
    "InboxItem",
    "InboxPreferences",
    "InboxPreferencesUpdate",
    "InboxResponse",
    "PerimeterOption",
    "Alert",
    "AlertsResponse",
    "AskRequest",
    "AskResponse",
    "ClarifyOption",
    "FeedbackRequest",
    "FeedbackResponse",
    "ConversationDetail",
    "ConversationRename",
    "ConversationSummary",
    "MeResponse",
    "TurnOut",
    "Contributor",
    "DQIssue",
    "DQLink",
    "DQDimensionRow",
    "DQReason",
    "DQVerdict",
    "ReconciliationCause",
    "ReconciliationDifference",
    "DQReport",
    "DQSummary",
    "Delta",
    "DrillResponse",
    "FiltersResponse",
    "GapSplit",
    "Reclass",
    "KpiCard",
    "KpiValue",
    "LensPage",
    "LensResponse",
    "Section",
    "SECTION_DATA",
    "Load",
    "MissingRevRow",
    "MissingRevUpdate",
    "ReconciliationReport",
    "ReconciliationSheet",
    "Severity",
    "ThresholdInfo",
    "Unit",
    "ViewNode",
    "ViewSummary",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DQSummary(Strict):
    issues: int
    by_type: dict[str, int] | None = None


class Load(Strict):
    id: str
    period: str
    rows_by_source: dict[str, int]
    sha256: str
    dq_summary: DQSummary
    synthetic: bool = False  # SPP_DEMO_SYNTHETIC=1: the load is invented demo data, the portal says so


class DQImpact(Strict):
    sales: float | None = None
    revenue: float | None = None
    plan: float | None = None
    unit: Unit | None = None


class DQLink(Strict):
    label: str
    href: str  # Explorer drill (/explore/<view>?path=) or /missing-rev, /reconciliation


class DQDimensionRow(Strict):
    """One dimension of the deduplicated unmapped-plan card ("0" bucket seen through that grouping)."""

    dimension: str
    bucket: str  # business label of the "0" bucket
    rows: int
    sales: float | None = None
    revenue: float | None = None
    plan: float | None = None
    link: str | None = None


class DQIssue(Strict):
    type: str
    title: str
    detail: str
    impact: DQImpact | None = None
    count: int | None = None
    severity: Literal["bloqueo", "aviso", "info"] | None = None
    dimensions: list[DQDimensionRow] | None = None
    links: list[DQLink] | None = None


class DQReason(Strict):
    severity: Literal["bloqueo", "aviso"]
    text: str
    link: str | None = None


class DQVerdict(Strict):
    """Distribution verdict from deterministic rules (api/quality.py::verdict)."""

    ready: bool
    label: str  # "Listo para distribuir" | "N bloqueos · M avisos"
    blockers: int
    warnings: int
    reasons: list[DQReason]


class DQReport(Strict):
    load_id: str
    period: str
    issues: list[DQIssue]
    verdict: DQVerdict | None = None


class KpiValue(Strict):
    """`ratio` / `pp` values are FRACTIONS (0.02 = 2 % / 2 pp): the UI multiplies by 100 (F-05).
    Optional flags are omitted from the JSON when unset (payload size)."""

    value: float | None
    unit: Unit
    significant: bool | None = None  # False = GILC not significant (|GILC| > 10 or PY base < 50 k€), F-02
    base_py: float | None = None  # prior-year base (k€) behind a GILC
    note: str | None = None  # why value is null ("Sin plan de BD")
    unit_assumed: bool | None = None  # unit not confirmed (A-005)
    variant: Literal["standard", "operations"] | None = None  # B/(W) Plan variant (ADR-0003), F-04

    @model_serializer(mode="wrap")
    def _drop_unset_flags(self, handler: Any) -> dict[str, Any]:
        data = handler(self)
        for k in ("significant", "base_py", "note", "unit_assumed", "variant"):
            if data.get(k) is None:
                data.pop(k, None)
        return data


class Delta(Strict):
    abs: float | None
    pct: float | None
    unit: Unit | None = None
    variant: Literal["standard", "operations"] | None = None  # F-04
    split: GapSplit | None = None  # F-01: total = performance + small accounts
    significant: bool | None = None  # F-02 (vs LFY GILC)
    base_py: float | None = None  # k€


class KpiCard(Strict):
    kpi: str
    value: float | None
    unit: Unit
    vs_plan: Delta | None
    vs_lfy: Delta | None
    severity: Severity


class ViewNode(Strict):
    path: str
    label: str
    level: int
    kpis: dict[str, KpiValue]
    children: list[ViewNode] = Field(default_factory=list)
    reclassified: Reclass | None = None  # F-06: differs from the PRD by a manual relabel

    @model_serializer(mode="wrap")
    def _drop_unset_flags(self, handler: Any) -> dict[str, Any]:
        data = handler(self)
        if data.get("reclassified") is None:
            data.pop("reclassified", None)
        return data


class ViewSummary(Strict):
    id: str
    label: str


class AlertsResponse(Strict):
    alerts: list[Alert]
    thresholds: list[ThresholdInfo] | None = None
    # g20 #3: the same list grouped by root cause (additive; `alerts` stays the flat list)
    grouped: GroupedAlerts | None = None


class DrillResponse(Strict):
    children: list[ViewNode]
    book1_rows: list[dict[str, str | float | None]]
    page: int
    page_size: int
    total: int
    formula: str


class MissingRevRow(Strict):
    contract: str
    client: str
    missing_revenue: float | None
    missing_cci: float | None
    recoverable: bool | None  # legacy view of `recoverability` (parcial -> null)
    date: str | None  # fecha prevista de facturación (ISO)
    comment: str | None
    # B6: perimeter of the row (from Book1) + tracking state/history of the last edit
    service_group: str | None = None
    sub_ind: str | None = None
    sub_cg: str | None = None
    segmento: str | None = None  # Segment Classification-NEW
    mm_cluster: str | None = None  # only inside Segment = MM-PRD (K-059)
    responsable: str | None = (
        None  # block code (NS, JMP...) from the Sub-Ind -> block mapping; names pending (D6)
    )
    responsable_label: str | None = (
        None  # "NS · María P." from Usuarios y bloques (ADR-0036); the code if unassigned
    )
    recoverability: str | None = None  # "si" | "no" | "parcial" | null = sin revisar
    estado: str = "sin_revisar"  # sin_revisar | recuperable | parcial | no_recuperable
    updated_by: str | None = None
    updated_at: str | None = None


class MissingRevUpdate(Strict):
    contract: str
    recoverable: bool | None = None  # legacy; ignored when `recoverability` is sent
    recoverability: str | None = None  # "si" | "no" | "parcial"; validated in Spanish by the router
    date: str | None = None
    comment: str | None = None


class ReconciliationDifference(Strict):
    path: str
    column: str
    expected: float | None
    actual: float | None
    cause: str
    view: str | None = None
    kpi: str | None = None
    unit: str | None = None
    delta: float | None = None  # engine - PRD
    cause_key: str | None = None
    cause_label: str | None = None
    explained: bool | None = None
    link: str | None = None  # Explorer drill of the row


class ReconciliationCause(Strict):
    key: str
    label: str
    explanation: str
    explained: bool
    count: int
    abs_delta: dict[str, float]  # per unit (k$ / k€ never mixed): sum of |delta| of the amount cells
    net_delta: dict[str, float]  # signed sum (a pure reclassification nets to ~0)


class ReconciliationSheet(Strict):
    sheet: str
    cells_compared: int
    cells_matching: int
    match_pct: float | None
    differences: list[ReconciliationDifference]
    meets_target: bool | None = None
    explained: int = 0
    unexplained: int = 0
    verdict: Literal["ok", "explicado", "sin_explicar"] = "ok"
    verdict_text: str = ""
    match_pct_explained: float | None = None  # fraction: matching + explained differences
    causes: list[ReconciliationCause] = []


class ReconciliationReport(Strict):
    sheets: list[ReconciliationSheet]
    target: float = 0.98
    all_explained: bool | None = None
    root_cause: str | None = None


class FiltersResponse(Strict):
    """GET /api/filters: option lists per global filter key (FR-12). Not in types.ts before T2."""

    country: list[str]
    dimension: list[str]
    group: list[str]
    period: list[str]
    gbucket: list[str]


class LensFilterOption(Strict):
    value: str  # raw Book1 label, what goes in the URL
    label: str  # business words ("0" -> Pequeñas cuentas (sin cliente))


class LensFilter(Strict):
    """GET /api/lenses/{lens}/filters item: one lens-specific filter and its real options (ADR-0028).
    kind: perimeter = restricts the lens to a subtree of its view; data = row filter that recomputes the data."""

    key: str
    label: str
    kind: Literal["perimeter", "data"]
    options: list[LensFilterOption]


CONTEXT_MAX_BYTES = 2048


class AskRequest(Strict):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    context: dict[str, Any] | None = None
    # id of a `clarify_options` entry of the previous v3 answer: runs the stored plan without the LLM (design 18 §12.3)
    choice: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("La pregunta está vacía")
        return v

    @field_validator("context")
    @classmethod
    def _context_small(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        """The portal context is a lens id and little else; it is persisted, so it has a hard size cap (L2)."""
        if v is not None and len(json.dumps(v, ensure_ascii=False, default=str).encode()) > CONTEXT_MAX_BYTES:
            raise ValueError(f"El contexto supera {CONTEXT_MAX_BYTES} bytes")
        return v


class ContextItem(Strict):
    """One thing a follow-up carries: a label and dimension values, never a figure (UX S0)."""

    key: str  # stable; what `context.drop` sends back
    label: str  # «Sub-CG = PORTUGAL»
    kind: Literal["perimeter", "measure", "group_by", "period", "condition"]
    droppable: bool = False
    was: str | None = None  # on a `changed` item: the label it replaced


class ContextUsed(Strict):
    """What the engine actually used from the previous turn(s), built deterministically (design 20 §4.1)."""

    inherited: list[ContextItem] = []
    changed: list[ContextItem] = []
    dropped: list[ContextItem] = []
    fresh: bool = False  # a new question: nothing was inherited
    from_turn: int | None = None  # v3: the turn whose focus this one continues
    note: str | None = (
        None  # «Empiezo sin el contexto de la respuesta anterior (otro motor).» / «Sin contexto anterior…»
    )


class NextStep(Strict):
    """S6 chip: `label` is what is shown, `question` what is sent. Never contains a figure."""

    id: str
    label: str
    question: str


class Alternative(Strict):
    """S7: the other reading of an ambiguity note, re-asked with one click."""

    label: str
    question: str


class CorrectionReplaced(Strict):
    label: str
    was: str | None = None


class Correction(Strict):
    """S8: what a «no, por país» replaced and what it kept (labels only; from `context_used`)."""

    replaced: list[CorrectionReplaced]
    kept: list[str] = []


class ClarifyOption(Strict):
    id: str
    label: str


FeedbackReason = Literal[
    "cifra_erronea", "no_responde", "incompleta", "deberia_preguntar", "no_deberia_preguntar", "lenta", "otro"
]


class FeedbackRequest(Strict):
    """👍/👎 for one turn (design 18 §11.3). A reason only makes sense with 👎."""

    rating: Literal["up", "down"]
    reason: FeedbackReason | None = None
    comment: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _reason_only_down(self) -> FeedbackRequest:
        if self.reason is not None and self.rating != "down":
            raise ValueError("El motivo solo se admite con 👎")
        return self


class FeedbackResponse(Strict):
    turn_id: str
    rating: Literal["up", "down"]
    reason: FeedbackReason | None = None
    comment: str | None = None
    trace_id: str | None = None
    created_at: str


class UnverifiedInfo(Strict):
    """Why a v1/v2 answer was hidden: a CLOSED category + its fixed Spanish text (never the verifier's text)."""

    reason_code: Literal[
        "followup_lost", "figure_check", "period_mismatch", "table_incomplete",
        "metric_mismatch", "perimeter_mismatch", "other",
    ]  # fmt: skip
    reason_text: str


class AskResponse(Strict):
    conversation_id: str
    turn_id: str
    answer_md: str
    charts: list[dict]
    tool_calls: list[dict]
    verified: bool
    components: list[dict] = []
    # Consulta v3 (design 18 §12.3). Optional and OMITTED (response_model_exclude_none) when v2/v1 answered.
    engine: Literal["v3"] | None = None  # which version answered; only sent by v3
    plan_hash: str | None = None
    outcome: str | None = None
    understood: str | None = None  # "He entendido: ..."
    assumptions: list[str] | None = None
    clarify_options: list[ClarifyOption] | None = None  # fallback / clarification options, one click each
    trace_id: str | None = None
    unverified: UnverifiedInfo | None = (
        None  # v1/v2 hidden answer (outcome "unverified"); v1/v2 `outcome` is also "clarify"
    )
    context_used: ContextUsed | None = None  # follow-ups only (UX S0); omitted otherwise
    next_steps: list[NextStep] | None = None  # S6: chips after a verified answer
    alternatives: list[Alternative] | None = None  # S7: other reading of the ambiguity note
    correction: Correction | None = None  # S8: «Corregido: …»
    pin_formats: list[str] | None = None  # Mi panel (ADR-0042): component types that can be pinned; None = not pinnable


class MeResponse(Strict):
    user: str
    source: Literal["local", "easy-auth"]
    role: Literal["admin", "viewer"] = "viewer"  # admin = may open /config and change thresholds (ADR-0027)
    display_name: str | None = None  # name from the user store (ADR-0036), else the provider's, else None
    blocks: list[str] = []  # Responsable blocks this user manages (ADR-0036)


class ConversationSummary(Strict):
    id: str
    title: str
    created_at: str
    updated_at: str
    turns: int
    load_id: str | None
    deleted_at: str | None = None  # only set in the trash listing


class TurnOut(Strict):
    id: str
    seq: int
    question: str
    answer_md: str | None
    charts: list[dict]
    tool_calls: list[dict]
    verified: bool
    error: str | None
    created_at: str
    components: list[dict] = []
    # Consulta v3 (design 18 §12.3): what a reloaded conversation re-shows. None for v1/v2 turns.
    outcome: str | None = None
    understood: str | None = None
    assumptions: list[str] | None = None
    clarify_options: list[ClarifyOption] | None = None
    trace_id: str | None = None
    engine: Literal["v3"] | None = None  # "v3" only for turns v3 answered; None for v1/v2
    unverified: UnverifiedInfo | None = None  # v1/v2 hidden answer, re-shown on reload
    context_used: ContextUsed | None = None
    next_steps: list[NextStep] | None = None
    alternatives: list[Alternative] | None = None
    correction: Correction | None = None
    pin_formats: list[str] | None = None  # Mi panel (ADR-0042): component types «Añadir a mi panel» may keep; None = not pinnable


class ConversationDetail(Strict):
    id: str
    title: str
    created_at: str
    updated_at: str
    load_id: str | None
    context: dict[str, Any]
    turns: list[TurnOut]


class ConversationRename(Strict):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("El título está vacío")
        return v.strip()


from app.api.lens_models import (  # noqa: E402,F401  lens section contract (ADR-0026), re-exported here
    SECTION_DATA,
    SECTION_KINDS,
    Layout,
    Provenance,
    Section,
    SectionKind,
    V,
)


class LensResponse(BaseModel):
    """Previous lens contract (types.ts LensResponse). `extra="allow"`: a LensPage payload still validates."""

    model_config = ConfigDict(extra="allow")

    cards: list[KpiCard]
    view: ViewNode
    alerts: list[Alert]
    thresholds: list[ThresholdInfo] | None = None
    provisional: bool = True  # F-07: thresholds are provisional until business validates them (D5)
    reclassified_nodes: int = 0  # F-06: nodes of this lens affected by the PRD relabel


class LensPage(LensResponse):
    """GET /api/lenses/{lens}: one page per persona lens (ADR-0026, docs/design/16-LENS-DESIGNS.md).

    The inherited fields keep the previous contract (backward compatible); `layout/title/question/sections`
    are the new page, `block/blocks` the Responsable selector."""

    model_config = ConfigDict(extra="forbid")

    layout: Layout | None = None
    title: str | None = None
    question: str | None = None
    sections: list[Section] = Field(default_factory=list)
    block: str | None = None  # responsable: the selected block (NS|JMP|AM|JC|BP|AG|MO)
    blocks: list[str] | None = None  # responsable: selectable blocks
    lens_filters: dict[str, str] = Field(
        default_factory=dict
    )  # lens-specific filters applied (block included)


# ---------------------------------------------------------------- /api/config (ADR-0027)
class ConfigChange(Strict):
    """One proposed field change. alert: enabled|revisar|alerta|min_abs|min_abs_note|levels; signal: c0, c1...;
    param: value. Values in engine units (fractions for ratio/pp, k$ as is): the UI converts."""

    scope: Literal["alert", "signal", "param"]
    target: str
    field: str
    value: Any = None


class ConfigPreviewRequest(Strict):
    changes: list[ConfigChange]


class ConfigSaveRequest(ConfigPreviewRequest):
    reason: str


class ConfigValidateRequest(Strict):
    by: str  # who in the business validates (name)
    note: str


class ConfigRevertRequest(Strict):
    scope: Literal["alert", "signal", "param"]
    target: str
    version: int | None = None  # None = restore the YAML defaults
    reason: str


ViewNode.model_rebuild()

from app.api.close_draft_schemas import (  # noqa: E402,F401  (re-export, ADR-0032)
    CloseDraftResponse,
    DraftFact,
    DraftPlaceholder,
    DraftSection,
    ProseStatus,
)
from app.api.users_schemas import (  # noqa: E402,F401  (re-export, ADR-0036)
    ActiveBody,
    BlockOut,
    BlocksResponse,
    HistoryOut,
    Manager,
    ParallelOut,
    PerimeterBody,
    UserCreate,
    UserOut,
    UserUpdate,
)
