"""Lenses (FR-06): parts (engine views) + KPI cards + lens view + Diagnóstico alerts.

Cards read the SAME ViewNode objects the lens view is serialised from (one call site: engine
build_view / compute_kpis), so a card value always equals the view cell. Cards use the standard
B/(W) Plan variant (ADR-0003): Revenue vs plan = `Revenue B/(W) Plan` of the Sub CG view
(-5.372,28), not the Operations variant of Summary/SG (-5.284,67); the gap between both is alerted.

TRACE: REQ FR-06, FR-09, FR-10 (TDS §8); ADR-0003
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import yaml
from pydantic import BaseModel

from app.agents.diagnostico import engine as D
from app.agents.diagnostico.metrics import plan_split_many
from app.agents.diagnostico.rootcause import GroupedAlerts, group_alerts
from app.agents.diagnostico.rules import RuleBook, load_rulebook
from app.api import filters as F
from app.api import nodes as N
from app.api import schemas as S
from app.api.state import AppState
from app.config_store import config_version
from app.engine.kpis import UNITS, compute_kpis
from app.engine.views import ViewDef, ViewNode, walk
from app.paths import CONFIG_DIR


class PartDef(BaseModel):
    label: str
    view: str
    base_path: list[str] = []
    levels: list[str]
    evaluate: bool = False


class LensDef(BaseModel):
    layout: str | None = None
    title: str | None = None
    question: str | None = None
    total_label: str | None = None
    block_order: list[str] = []
    label: str
    composite: bool
    card_source: str
    root_label: str
    reconciliation_sheets: list[str] = []
    coherence: dict[str, str] | None = None
    parts: list[PartDef]


@lru_cache(maxsize=1)
def load_lenses() -> dict[str, LensDef]:
    raw = yaml.safe_load((CONFIG_DIR / "lenses.yaml").read_text(encoding="utf-8"))["lenses"]
    return {k: LensDef.model_validate(v) for k, v in raw.items()}


@dataclass
class BuiltPart:
    d: PartDef
    view: ViewDef
    root: ViewNode  # subtree root at base_path
    cols: list[N.Column]
    reclass: dict[tuple[str, ...], S.Reclass] = field(default_factory=dict)  # F-06

    @property
    def base(self) -> tuple[str, ...]:
        return tuple(self.d.base_path)


@dataclass
class BuiltLens:
    lens_id: str
    d: LensDef
    parts: list[BuiltPart]
    card_node: ViewNode
    card_cols: list[N.Column]
    filters: dict[str, str]  # global filters + the lens' row filters (engine and cache key)
    alerts: list[D.Alert] = field(default_factory=list)

    def part(self, label: str) -> BuiltPart | None:
        return next((p for p in self.parts if p.d.label == label), None)


def _sum_node(parts: list[BuiltPart], label: str) -> ViewNode:
    keys = [c.kpi for c in parts[0].cols]
    sums: dict[str, float] = {}
    for p in parts:
        for k, v in p.root.sums.items():
            sums[k] = sums.get(k, 0.0) + v
    return ViewNode(path=(), label=label, level=0, kpis=compute_kpis(sums, keys), sums=sums)


def build_lens(state: AppState, lens_id: str, filters: dict[str, str]) -> BuiltLens:
    ld = load_lenses()[lens_id]

    def make() -> BuiltLens:
        parts: list[BuiltPart] = []
        primary: dict[str, str] | None = None
        for pd_ in ld.parts:
            root = state.view(pd_.view, filters)
            node = N.find_node(root, tuple(pd_.base_path))
            if node is None:
                continue  # e.g. a filter removes the Top Client node
            cols = N.display_columns(state.defs[pd_.view], state.defs, primary)
            if primary is None:
                primary = {c.kpi: c.header for c in cols}
            parts.append(BuiltPart(pd_, state.defs[pd_.view], node, cols, reclass_index(state, pd_.view)))
        if not parts:
            raise LookupError(f"lens {lens_id} has no data under the current filters")
        if ld.card_source == "sum":
            card = _sum_node(parts, ld.root_label)
            cols = parts[0].cols
        else:
            src = next(p for p in parts if p.d.label == ld.card_source)
            card, cols = src.root, src.cols
        built = BuiltLens(lens_id, ld, parts, card, cols, filters)
        built.alerts = _alerts(state, built)
        return built

    # the config version is in the key: a saved threshold change can never be served from a stale cache (ADR-0027)
    # and so is the reconciliation report: the alerts read it, so a reconcile run must rebuild the lens
    key = f"lens:{lens_id}:cfg{config_version()}:rep{state.report_identity()}"
    return state.cached_lens((state.current().load_id, key, F.canonical(filters)), make)


# ---------------------------------------------------------------- PRD relabel markers (F-06)
def _norm_label(v: object) -> str:
    return "∅" if v is None else str(v).strip().casefold()


def norm_path(path: tuple[object, ...]) -> tuple[str, ...]:
    return tuple(_norm_label(p) for p in path)


def reclass_index(state: AppState, view_id: str) -> dict[tuple[str, ...], S.Reclass]:
    """Nodes whose k$ figures differ from the reference PRD because the PRD relabels Book1 by hand
    (K-061, ISSUE-004/018). Source: the reconciliation report diffs classified `reclassification`.
    delta = portal - PRD of the most affected money KPI (Sales / Revenue first)."""
    rep = state.reconciliation_report()
    best: dict[tuple[str, ...], tuple[int, float, str]] = {}
    for sheet in (rep or {}).get("sheets", []):
        for d in sheet.get("diffs", []):
            if d.get("view") != view_id or d.get("class") != "reclassification" or not d.get("delta"):
                continue
            kpi = d.get("kpi") or ""
            if UNITS.get(kpi) != "k$":
                continue
            rank = 0 if kpi in ("Sales", "Revenue") else 1
            key = norm_path(tuple(d["path"]))
            cur = best.get(key)
            if cur is None or (rank, -abs(d["delta"])) < (cur[0], -abs(cur[1])):
                best[key] = (rank, float(d["delta"]), kpi)
    return {k: S.Reclass(delta=b[1], kpi=b[2]) for k, b in best.items()}


def _reclass_fn(part: BuiltPart):
    return lambda n: part.reclass.get(norm_path(n.path)) if part.reclass else None


def reclassified_count(built: BuiltLens) -> int:
    return sum(1 for p in built.parts for n in walk(p.root) if p.reclass.get(norm_path(n.path)))


# ---------------------------------------------------------------- location labels (business words)
SMALL_ACCOUNTS = D.SMALL_ACCOUNTS
_ROOT_NAME = {"cg-lead": "SPP PRD"}


def _loc_label(label: object) -> str:
    return SMALL_ACCOUNTS if label in (None, "", "0", "∅") else str(label).strip()


def _slice_suffix(built: BuiltLens, part: BuiltPart, depth: int) -> str:
    """ " · Sub-Ind LS": a node ABOVE the level of an active lens filter is a total of the slice, not of the
    whole lens (its figures are recomputed over the filtered rows), so its breadcrumb says so."""
    out = []
    for spec in F.lens_specs(built.lens_id):
        value = built.filters.get(spec.key)
        if value is not None and spec.column in part.view.rows:
            if part.view.rows.index(spec.column) - len(part.base) >= depth:
                out.append(f"{spec.label} {_loc_label(value)}")
    return "".join(f" · {x}" for x in out)


def location_of(built: BuiltLens, part: BuiltPart, node: ViewNode) -> str:
    """ "Total Mid Market", "Mid Market › OEMs", "Total NS" / "NS › Consumer", "CG Lead › LS"; a node above an
    active lens filter's level ends with " · <filter> <value>" (see _slice_suffix)."""
    return _location(built, part, node) + _slice_suffix(built, part, len(node.path) - len(part.base))


def _location(built: BuiltLens, part: BuiltPart, node: ViewNode) -> str:
    rel: list[str] = []
    for x in node.path[len(part.base) :]:  # collapse consecutive duplicates ("Pequeñas cuentas" twice)
        lab = _loc_label(x)
        if not rel or rel[-1] != lab:
            rel.append(lab)
    ld = built.d
    if built.lens_id == "responsable":
        return " › ".join([f"Total {part.d.label}"] if not rel else [part.d.label, *rel])
    if not rel:
        return f"Total {_ROOT_NAME.get(built.lens_id, ld.label)}"
    return " › ".join([ld.label, *rel])


# ---------------------------------------------------------------- canonical PRD view of a lens path
def canonical_target(
    lens_id: str, labels: tuple[str | None, ...]
) -> tuple[str, tuple[str | None, ...]] | None:
    """Map a path of composite lens `lens_id` (/explore/<lens>?path=...) to (PRD view id, path in that view).

    Composite lenses: the first label is the part label ("NS/LS" -> responsable-ns + "LS"; empty -> the card
    source / first block). Non-composite: the lens is the subtree of its single part at base_path, so the path
    is base_path + labels. None if the part is unknown."""
    ld = load_lenses().get(lens_id)
    if ld is None:
        return None
    if not ld.composite:
        p = ld.parts[0]
        return p.view, (*p.base_path, *labels)
    if not labels:
        first = ld.block_order[0] if ld.block_order else None
        p = next((x for x in ld.parts if x.label in (ld.card_source, first)), ld.parts[0])
        return p.view, ()
    p = next((x for x in ld.parts if x.label == str(labels[0])), None)
    return None if p is None else (p.view, (*p.base_path, *labels[1:]))


# ---------------------------------------------------------------- lens view
def lens_view(built: BuiltLens, depth: int = 2) -> S.ViewNode:
    ld = built.d
    if not ld.composite:
        p = built.parts[0]
        return N.to_api(
            p.root,
            p.cols,
            base_depth=len(p.base),
            depth=depth,
            root_label=ld.root_label,
            reclass=_reclass_fn(p),
        )
    kids = [
        N.to_api(
            p.root,
            p.cols,
            prefix=(p.d.label,),
            base_depth=len(p.base),
            level_offset=1,
            depth=depth - 1,
            reclass=_reclass_fn(p),
        )
        for p in built.parts
    ]
    for k, p in zip(kids, built.parts, strict=True):
        k.label = p.d.label if ld.card_source != "sum" else f"Responsable {p.d.label}"
    return S.ViewNode(
        path="", label=ld.root_label, level=0, kpis=N.kpi_map(built.card_node, built.card_cols), children=kids
    )


# ---------------------------------------------------------------- alerts
def _alerts(state: AppState, built: BuiltLens) -> list[D.Alert]:
    book: RuleBook = load_rulebook()
    data = state.current()
    gf = state.global_filters(built.filters)
    fq = F.global_only(built.filters)  # drill links: Explore knows the global filters only
    out: list[D.Alert] = []
    for p in built.parts:
        if not p.d.evaluate:
            continue
        prefix = (p.d.label,) if built.d.composite else ()
        base = len(p.base)
        ctx = D.EvalContext(
            lens=built.lens_id,
            levels=p.d.levels,
            path_fn=lambda n, prefix=prefix, base=base: D.encode_path(prefix + n.path[base:]),
            filters_query=fq,
            grouped_fn=lambda n, dims, p=p: N.node_grouped(
                state.repo, data.load_id, p.view, state.defs, n.path, gf, dims
            ),
            explore_view=p.d.view,
            link_fn=lambda n, p=p: (p.d.view, D.encode_path(n.path)),
            base_depth=base,
            location_fn=lambda n, p=p: location_of(built, p, n),
            reclass_fn=_reclass_fn(p),
        )
        out += D.evaluate_tree(p.root, book, ctx)
    # lens-level (control) alerts judge the whole PRD close (Summary vs Sub CG, reconciliation): a sliced lens
    # (any lens filter active) does not show them. They drill to the standard part's root, never to a composite lens.
    if not any(k in built.filters for k in F.LENS_ROW_COLUMN):
        std = ops = None
        if built.d.coherence:
            std, ops = built.part(built.d.coherence["standard"]), built.part(built.d.coherence["operations"])
        ctx0 = D.EvalContext(lens=built.lens_id, levels=[], path_fn=lambda n: "", filters_query=fq,
                             explore_view=(std or built.parts[0]).d.view)  # fmt: skip
        if std and ops:
            out += D.coherence_alerts(std.root, ops.root, book, ctx0)
        rep = state.reconciliation_report()
        if rep:
            out += D.reconciliation_alerts(rep, built.d.reconciliation_sheets, book, ctx0)
    return D.rank(out)


# ---------------------------------------------------------------- cards
def _delta_plan(node: ViewNode, key: str, bw_key: str, split: S.GapSplit | None = None) -> S.Delta | None:
    actual, bw = node.kpis.get(key), node.kpis.get(bw_key)
    if actual is None or bw is None:
        return None
    plan = actual - bw
    return S.Delta(
        abs=bw, pct=(bw / plan if plan > 0 else None), unit=UNITS[bw_key], variant="standard", split=split
    )  # type: ignore[arg-type]


def _delta_gilc(node: ViewNode, gilc_key: str, restated: str, prior: str) -> S.Delta | None:
    pct = node.kpis.get(gilc_key)
    if pct is None:
        return None
    py = float(node.sums.get(prior, 0.0) or 0.0)
    # k€ restated vs k€ PY (K-030): its own unit, never mixed with k$
    return S.Delta(
        abs=node.sums.get(restated, 0.0) - py, pct=pct, unit="k€",
        significant=N.gilc_significance(pct, py), base_py=py,
    )  # fmt: skip


def build_cards(built: BuiltLens, book: RuleBook | None = None) -> list[S.KpiCard]:
    book = book or load_rulebook()
    n = built.card_node
    # A card's severity = alerts of its metric at the lens total (a child's breach shows in the alert list,
    # not as "the card is red"); the summed Responsable lens has no total node, so all its blocks count.
    root_levels = {p.d.levels[0] for p in built.parts}
    scoped = [a for a in built.alerts if built.d.card_source == "sum" or a.level in root_levels]
    sev = {c: D.worst(a) for c, a in D.by_card(scoped, book).items()}

    plan_nodes = [p.root for p in built.parts] if built.d.card_source == "sum" else [n]

    def split(value_key: str, bw_key: str) -> S.GapSplit | None:
        return plan_split_many(plan_nodes, value_key, bw_key)

    def card(kpi: str, key: str, vs_plan, vs_lfy) -> S.KpiCard:
        return S.KpiCard(
            kpi=kpi, value=n.kpis.get(key), unit=UNITS[key], vs_plan=vs_plan, vs_lfy=vs_lfy,  # type: ignore[arg-type]
            severity=sev.get(kpi, "OK"),
        )  # fmt: skip

    return [
        card(
            "Revenue",
            "Revenue",
            _delta_plan(n, "Revenue", "Revenue B/(W) Plan", split("Revenue", "Revenue B/(W) Plan")),
            _delta_gilc(n, "Rev GILC%", "Revenue Restated", "Revenue Prior Year"),
        ),
        card(
            "CCI%",
            "CCI%",
            S.Delta(abs=n.kpis.get("CCI% B/(W) Plan"), pct=None, unit="pp"),
            S.Delta(abs=n.kpis.get("CCI% B/(W) LFY"), pct=None, unit="pp"),
        ),
        card(
            "Sales",
            "Sales",
            _delta_plan(n, "Sales", "Sales B/(W) Plan", split("Sales", "Sales B/(W) Plan")),
            None,
        ),
        card("Missing Rev", "Missing Revenues", None, None),
    ]


def lens_thresholds() -> list[D.ThresholdInfo]:
    return D.threshold_infos(load_rulebook())


def _finding_key(a: D.Alert) -> tuple:
    contribs = tuple((c.label, round(c.contribution, 3)) for c in a.contributors)
    return (a.rule, a.unit, round(a.value or 0.0, 4), contribs, a.path if a.level == "control" else None)


def dedupe_findings(alerts: list[D.Alert]) -> list[D.Alert]:
    """Cross-lens list: the same finding seen from several lenses (same rule, value and contributors) is one
    card carrying `lenses` (labels of every lens where it applies). Input order = rank, first one wins."""
    labels = {lid: ld.label for lid, ld in load_lenses().items()}
    groups: dict[tuple, list[D.Alert]] = {}
    for a in alerts:
        groups.setdefault(_finding_key(a), []).append(a)
    out = []
    for g in groups.values():
        names = list(dict.fromkeys(labels.get(a.id.split(":", 1)[0], a.id.split(":", 1)[0]) for a in g))
        out.append(g[0].model_copy(update={"lenses": names}))
    return D.rank(out)


def all_alerts(state: AppState, filters: dict[str, str]) -> list[D.Alert]:
    out: list[D.Alert] = []
    for lid in load_lenses():
        try:
            out += build_lens(state, lid, filters).alerts
        except LookupError:
            continue
    return dedupe_findings(D.rank(out))


def grouped_alerts(items: list[D.Alert]) -> GroupedAlerts:
    """Root-cause groups of an alert list (g20 #3); `items` keeps being served flat as well."""
    return group_alerts(items, {lid: ld.label for lid, ld in load_lenses().items()})
