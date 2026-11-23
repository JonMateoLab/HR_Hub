"""Section contract of the persona lens pages (ADR-0026, docs/design/16-LENS-DESIGNS.md).

`Section{id, kind, title, subtitle?, data, components, provenance, notes}`: `data` holds only what is own to
the section kind (one model per kind, registered in SECTION_DATA and validated on construction);
`components` reuse the Consulta component shapes (chart | table | kpi | alert_list) with V objects
`{value, unit, display}` so the frontend has ONE renderer. Everything is display-scaled like Consulta
(ratio -> "%", pp -> "pp", money stays k$/k€): the frontend never computes or rescales anything.

`V` = `{value, unit, display}`. `display` is the only string a UI may print for a figure.

TRACE: REQ FR-06 (TDS §8); ADR-0026; ADR-0018 amendment (performance perimeter vs small accounts)
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Layout = Literal["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]
SectionKind = Literal[
    "headline",
    "bridge",
    "agenda",
    "heatmap",
    "forward",
    "accounts",
    "signals_summary",
    "concentration",
    "contribution",
    "matrix",
    "industry_tree",
    "service_mix",
    "compliance",
    "segments",
    "distribution",
    "small_accounts",
    "chase_list",
    "my_clients",
    "my_alerts",
    "my_actions",
    "my_vs_total",
    "no_source",
]
SECTION_KINDS: tuple[str, ...] = SectionKind.__args__  # type: ignore[attr-defined]
Sev = Literal["ALERTA", "REVISAR", "OK"]
CellSev = Literal["ALERTA", "REVISAR", "OK", "NA"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class V(Strict):
    """A figure as Consulta shows it: ratio x100 -> '%', pp x100 -> 'pp', k$/k€ as is. value None = no figure."""

    value: float | None
    unit: str
    display: str


class Provenance(Strict):
    load_id: str
    request_hash: str


# ---------------------------------------------------------------- shared pieces
class SignalHit(Strict):
    """A deterministic account/cluster signal (config/signals.yaml). Always 'señal, no predicción', provisional."""

    id: str
    label: str
    severity: Sev
    detail: str  # engine-written, every figure is a display string
    reason: str | None = None  # why it fired: figure + threshold ("Revenue −23,7 % vs plan (umbral −5,0 %)")
    disclaimer: str = "señal, no predicción"
    status: str = "provisional"


class Column(Strict):
    key: str
    label: str
    unit: str
    detail: bool = False  # shown in the row's expandable detail instead of the fixed columns (accounts board)


# ---------------------------------------------------------------- headline
class HeadlineSplit(Strict):
    """Gap vs plan = performance + small accounts (identity, ADR-0018 amendment)."""

    total: V
    performance: V
    small_accounts: V
    performance_pct: V | None = None


class HeadlineKpi(Strict):
    key: str
    label: str
    value: V
    hero: bool = False  # at most ONE hero figure per page
    vs_plan: V | None = None
    vs_plan_pct: V | None = None
    vs_lfy: V | None = None
    vs_lfy_significant: bool | None = None
    split: HeadlineSplit | None = None
    severity: Sev = "OK"
    note: str | None = None


class SoWhat(Strict):
    """The one sentence that matters (template over engine figures, no LLM); `figures` = every figure it prints."""

    text: str
    figures: list[V]


class HeadlineData(Strict):
    scope: str  # "Total SPP PRD" | "Total Top Clients" | ... | "Total NS"
    period: str
    kpis: list[HeadlineKpi]
    so_what: SoWhat | None = None


# ---------------------------------------------------------------- cg-lead
class BridgeStep(Strict):
    label: str
    role: Literal["start", "delta", "end"]
    kind: Literal["plan", "small_accounts", "contributor", "rest", "real"]
    value: V
    drill_link: str | None = None
    agenda_rank: int | None = (
        None  # 1-3 when this Sub-CG is one of the committee topics of the agenda section
    )


class BridgeData(Strict):
    metric: str
    start: V  # Revenue Plan
    end: V  # Revenue (real)
    performance: V
    small_accounts: V
    steps: list[BridgeStep]
    identity_ok: bool  # start + sum(deltas) == end (display tolerance 0.5 k$)
    residual: V


class AgendaItem(Strict):
    rank: int
    title: str  # one line, figures are displays
    gap: V
    scope: str
    drill_link: str
    contributor: str | None = None
    contributor_gap: V | None = None
    owner: str | None = (
        None  # Responsable block code(s) owning the Sub-CG ("NS", "Fuera de portfolio · TRV"); names pending (D6)
    )


class AgendaAside(Strict):
    label: str
    text: str
    gap: V
    drill_link: str | None = None


class AgendaData(Strict):
    rule: str  # how the 3 items were chosen (deterministic)
    items: list[AgendaItem]
    aside: AgendaAside | None = None  # small accounts: reported apart, never ranked as a performer
    explained: V | None = None  # the topics + small accounts, summed (displayed precision)
    rest: V | None = (
        None  # total_gap - explained: the other Sub-CG (net), so topics + rest == total on screen
    )
    total_gap: V | None = None  # Revenue B/(W) Plan of the whole lens


class HeatmapColumn(Strict):
    key: Literal["rev_vs_plan_pct", "cci_vs_plan_pp", "b2b", "backlog_months"]
    label: str
    unit: str
    higher_is_better: bool = True


class HeatmapCell(Strict):
    value: V
    severity: CellSev
    # past the rule's % threshold but under its min_abs (k$): severity stays OK, the UI says "bajo materialidad"
    low_materiality: bool = False


class HeatmapRow(Strict):
    label: str
    path: str
    drill_link: str | None = None
    small_accounts: bool = False
    cells: dict[str, HeatmapCell]


class HeatmapData(Strict):
    columns: list[HeatmapColumn]
    rows: list[HeatmapRow]
    total: HeatmapRow | None = None
    legend: str


class ForwardRow(Strict):
    label: str
    path: str
    drill_link: str | None = None
    b2b: V
    backlog: V  # Current FY Backlog, k$
    backlog_months: V
    severity: CellSev


class ForwardData(Strict):
    basis: str  # "aprox., con el Revenue de Sep"
    rows: list[ForwardRow]
    total: ForwardRow | None = None
    b2b_label: str | None = None  # "B2B del mes (Sep)": B2B is the closing month, not LTM


# ---------------------------------------------------------------- top-clients
class AccountRow(Strict):
    label: str
    path: str
    drill_link: str | None = None
    values: dict[str, V]  # keyed by AccountsData.columns[].key
    gilc_significant: bool | None = None
    signals: list[SignalHit] = Field(default_factory=list)
    ns_notes: dict[str, str] = Field(
        default_factory=dict
    )  # column key -> why that figure is n/s, with its base
    inactive_note: str | None = None  # "sin actividad en Sep": the account has nothing at all this month


class SignalCount(Strict):
    id: str
    label: str
    rule: str
    count: int
    accounts: list[str]  # up to 8 labels, worst first


class AccountsData(Strict):
    columns: list[Column]
    rows: list[AccountRow]  # default order = urgency (n signals desc, then Revenue gap vs plan, worst first)
    rows_total: int
    disclaimer: str = "señal, no predicción"
    total: dict[str, V] = Field(default_factory=dict)  # footer row, same figures as the headline
    sort_rule: str = ""  # how `rows` are ordered by default (engine-written)
    signal_filters: list[SignalCount] = Field(
        default_factory=list
    )  # filter chips over the rows, with their counts


class SignalsSummaryData(Strict):
    disclaimer: str
    status: str
    accounts_evaluated: int
    items: list[SignalCount]


class ConcItem(Strict):
    label: str
    value: V
    share: V


class ConcGroup(Strict):
    label: str
    total: V
    top_share: V
    top: list[ConcItem]
    signal: SignalHit | None = None
    n_accounts: int | None = None  # accounts of the group in the filtered perimeter


class ConcentrationData(Strict):
    top_n: int
    groups: list[ConcGroup]
    threshold: V | None = None
    evaluated: int | None = None  # clusters evaluated when only the flagged ones are listed
    min_accounts: int | None = None  # the concentration signal needs at least this many accounts (config)
    scope: str = "sobre el perímetro filtrado"
    style: Literal["list", "stack"] = (
        "list"  # "stack": one group drawn as KPI + stacked bar of its top accounts
    )
    rest_share: V | None = None  # stack only: share of the accounts beyond the top N
    rest_accounts: int | None = None


# ---------------------------------------------------------------- clusters
class ClusterClient(Strict):
    """One client of a cluster (engine-built drill: Revenue, gap vs plan, CCI%, account signals)."""

    label: str
    revenue: V
    gap: V
    gap_pct: V | None = None
    cci_pct: V
    signals: list[SignalHit] = Field(default_factory=list)


class ContribRow(Strict):
    label: str
    path: str
    drill_link: str | None = None
    revenue: V | None = None
    clients: list[ClusterClient] = Field(default_factory=list)  # worst gap first; empty for small accounts
    gap: V
    share: V | None = None  # share of the total gap (None when total gap is 0 / mixed signs are shown anyway)
    small_accounts: bool = False
    signals: list[SignalHit] = Field(default_factory=list)  # cluster signals (señal, no predicción)


class ContributionData(Strict):
    metric: str
    total_gap: V
    performance: V
    small_accounts: V
    rows: list[ContribRow]  # worst first
    small_accounts_note: str = ""  # engine-written line shown instead of a bar (plan without client, apart)


class MatrixCell(Strict):
    row: str
    col: str
    revenue: V
    gap: V
    severity: CellSev


class MatrixData(Strict):
    row_dimension: str
    col_dimension: str
    rows: list[str]
    cols: list[str]
    cells: list[MatrixCell]  # absent (row, col) = sin actividad


class TreeRow(Strict):
    """One row of the Industria › cluster tree (engine figures only). kind: industry | cluster | group | small | total."""

    key: str
    label: str
    kind: Literal["industry", "cluster", "group", "small", "total"]
    revenue: V
    gap: V  # Revenue B/(W) Plan, k$
    gap_pct: V  # as % of plan
    cci_pct: V
    bar: float | None = None  # gap / largest |gap| among the rows drawn with a bar (-1..1); None = no bar
    cross_in: int | None = None  # cluster under this many Sub-Ind (> 1 = transversal)
    tag: str | None = None  # engine-written "transversal · en N Sub-Ind"
    children: list[TreeRow] = Field(default_factory=list)
    clients: list[ClusterClient] = Field(default_factory=list)  # cluster rows: its accounts, worst gap first


class IndustryTreeData(Strict):
    row_dimension: str
    child_dimension: str
    rows: list[TreeRow]  # Sub-Ind worst gap first; group / small-accounts rows last
    cross_totals: list[TreeRow] = Field(
        default_factory=list
    )  # one "<cluster> (total)" per transversal cluster
    total: TreeRow
    note: str = ""


class MixPart(Strict):
    label: str
    value: V
    share: V


class MixRow(Strict):
    label: str
    total: V
    parts: list[MixPart]


class ServiceMixData(Strict):
    axis: str
    dimension: str
    rows: list[MixRow]


class NoSourceData(Strict):
    metric: str
    label: str = "Sin fuente"
    source_needed: str
    reason: str


# ---------------------------------------------------------------- mid-market
class ComplianceRow(Strict):
    label: str
    path: str
    drill_link: str | None = None
    revenue: V
    plan: V
    compliance: V  # revenue / plan (%)
    gap: V
    severity: CellSev
    note: str | None = (
        None  # "cumplimiento anómalo: revisar mapeo/plan" (alerts.yaml `compliance.anomalous_lt`)
    )
    deviation: V | None = None  # compliance - 100 %, signed (pp): the distance to plan the bar draws
    bar: float | None = None  # deviation / largest |deviation| of the rows drawn (-1..1), engine-computed


class ComplianceData(Strict):
    rows: list[ComplianceRow]  # ordered by gap in k$, worst first (anomalous clusters are in `anomalies`)
    anomalies: list[ComplianceRow] = Field(
        default_factory=list
    )  # plan-mapping anomalies, apart from the bars
    total: ComplianceRow
    small_accounts: ComplianceRow | None = None  # the "0" MM-Cluster, shown apart


class SegmentRow(Strict):
    label: str
    revenue: V
    revenue_plan: V
    cci_pct: V
    compliance: V
    clients: int


class SegmentsData(Strict):
    rows: list[SegmentRow]


class ClientGapRow(Strict):
    label: str
    revenue: V
    plan: V
    gap: V
    gap_pct: V | None = None


class DistributionData(Strict):
    perimeter: str
    clients: int
    avg_revenue: V
    under_plan_clients: int
    under_plan_pct: V
    long_tail_threshold: V
    long_tail_clients: int
    long_tail_client_share: V
    long_tail_revenue_share: V
    note: str
    under_plan_list: list[ClientGapRow] = Field(default_factory=list)  # worst gap first
    long_tail_list: list[ClientGapRow] = Field(default_factory=list)  # worst gap first


class SmallTopRow(Strict):
    label: str
    value: V


class SmallAccountsData(Strict):
    label: str
    revenue: V
    revenue_plan: V
    revenue_conversion: V | None = None
    sales: V
    sales_plan: V
    sales_conversion: V | None = None
    unrealised_sales_plan: V
    top_rows: list[SmallTopRow]
    note: str


class ChaseRow(Strict):
    contract: str
    client: str
    missing_revenue: V
    missing_cci: V
    status: Literal["sin_revisar", "recuperable", "parcial", "no_recuperable"]
    recoverable: bool | None = None
    date: str | None = None
    comment: str | None = None


class ChaseClient(Strict):
    """Contracts of one client folded into a row (the same client fragmented across service groups)."""

    client: str
    missing_revenue: V  # sum of the contracts' displayed figures
    contracts: list[str]
    statuses: list[Literal["sin_revisar", "recuperable", "parcial", "no_recuperable"]]  # distinct, in order


class ChaseListData(Strict):
    total: V
    tracked: int
    untracked: int
    rows: list[ChaseRow]
    rows_total: int
    clients: list[ChaseClient] = Field(default_factory=list)


# ---------------------------------------------------------------- responsable
class MyClientRow(Strict):
    rank: int
    label: str
    path: str
    drill_link: str | None = None
    sub_ind: str | None = None
    revenue: V
    gap: V
    gap_pct: V | None = None
    contribution: V | None = None  # share of the block gap (negative gaps add up to 100 % of adverse gaps)
    bar: float | None = None  # gap / largest |client gap| of the block (-1..1), engine-computed


class ClientGroup(Strict):
    """One Sub-Ind of the block with its clients (worst first); the rest is the plug so the lines add up on screen."""

    label: str
    revenue: V
    gap: V
    share: V | None = None  # share of the block gap (same sign rule as the clients')
    bar: float | None = None  # gap / largest |Sub-Ind gap| (-1..1)
    clients: list[MyClientRow]
    clients_total: int
    rest_gap: V  # gap of the clients not listed (group gap - listed gaps)
    rest_clients: int


class MyClientsData(Strict):
    block: str
    rows: list[MyClientRow]  # worst gap first
    rows_total: int
    total_gap: V
    groups: list[ClientGroup] = Field(default_factory=list)  # Sub-Ind > client tree (rows = flat top list)


class MyAlertsData(Strict):
    block: str
    count: int
    by_severity: dict[str, int]


class Task(Strict):
    id: str
    kind: Literal["missing_rev", "alert"]
    title: str
    detail: str
    amount: V | None = None
    status: Literal["pendiente", "recuperable", "parcial", "no_recuperable", "revisar"]
    recoverable: bool | None = None
    date: str | None = None
    comment: str | None = None
    severity: Sev | None = None
    drill_link: str | None = None


class MyActionsData(Strict):
    block: str
    tasks: list[Task]
    counts: dict[str, int]
    alerts_count: int = 0  # alerts of the block (each is a task of kind "alert")
    alerts_by_severity: dict[str, int] = Field(default_factory=dict)


class VsTotalMetric(Strict):
    key: Literal["rev", "cci"]
    label: str
    mine: V
    total: V
    delta: V  # block - total in pp, from the displayed figures, signed
    mine_pos: float | None = None  # 0..1 position of the block mark on the bullet bar, engine-computed
    total_pos: float | None = None
    zero_pos: float | None = None  # "on plan" (0 %) on the Revenue bar only


class MyVsTotalData(Strict):
    block: str
    total_label: str
    metrics: list[VsTotalMetric]
    notes: list[str] = Field(default_factory=list)


SECTION_DATA: dict[str, type[BaseModel]] = {
    "headline": HeadlineData,
    "bridge": BridgeData,
    "agenda": AgendaData,
    "heatmap": HeatmapData,
    "forward": ForwardData,
    "accounts": AccountsData,
    "signals_summary": SignalsSummaryData,
    "concentration": ConcentrationData,
    "contribution": ContributionData,
    "matrix": MatrixData,
    "industry_tree": IndustryTreeData,
    "service_mix": ServiceMixData,
    "compliance": ComplianceData,
    "segments": SegmentsData,
    "distribution": DistributionData,
    "small_accounts": SmallAccountsData,
    "chase_list": ChaseListData,
    "my_clients": MyClientsData,
    "my_alerts": MyAlertsData,
    "my_actions": MyActionsData,
    "my_vs_total": MyVsTotalData,
    "no_source": NoSourceData,
}


class Section(Strict):
    id: str
    kind: SectionKind
    title: str
    subtitle: str | None = None
    data: dict[str, Any]
    components: list[dict[str, Any]] = Field(default_factory=list)  # chart | table | kpi | alert_list
    provenance: Provenance
    notes: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _data_matches_kind(self) -> Section:
        # normalise: defaults filled, so the JSON always carries the full per-kind shape
        self.data = SECTION_DATA[self.kind].model_validate(self.data).model_dump(mode="json")
        return self
