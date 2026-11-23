"""Deterministic evaluation of the rule book over ViewNode trees (no LLM).

For every node of a tree and every active rule whose `levels` contain the node's level:
metric vs threshold (and `min_abs`), cause = top-3 children (or groups of `explain_by`) by contribution
to the gap, action from template, severity ALERTA / REVISAR, drill link.

TRACE: REQ FR-09, FR-10 (TDS §6); 06-EVALUATION §1
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode

import pandas as pd

from app.agents.diagnostico import owners
from app.agents.diagnostico.metrics import METRICS, Measurement, Metric, is_unmapped, mapped_sums
from app.agents.diagnostico.models import Alert, Contributor, Reclass, Severity, ThresholdInfo, Unit
from app.agents.diagnostico.rules import Rule, RuleBook
from app.engine.kpis import BASE_MEASURES
from app.engine.views import ViewNode, walk

MINUS = "−"
# The "0" Sub-CG / cluster is the small-accounts portfolio plan held without client (close email, 9 Oct 2026).
SMALL_ACCOUNTS = "Pequeñas cuentas (sin cliente)"
TOP_N = 3


# ---------------------------------------------------------------- formatting (es-ES, k$ rounded to units)
def fmt_num(x: float, digits: int = 0, signed: bool = False) -> str:
    r = round(x, digits)
    s = f"{abs(r):,.{digits}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    if r < 0:
        return MINUS + s
    return ("+" + s) if signed and r > 0 else s


def fmt_unit(x: float | None, unit: Unit, signed: bool = False) -> str:
    if x is None:
        return "sin dato"
    # same precision as the engine's display everywhere on screen (2 decimals; splits reconcile at it)
    if unit in ("ratio", "pp"):
        return fmt_num(x * 100, 2, signed) + (" pp" if unit == "pp" else " %")
    if unit == "x":  # a multiple (B2B): the plain number, never «%» nor «x»
        return fmt_num(x, 2, signed)
    return fmt_num(x, 2, signed) + f" {unit}"


class _Safe(dict):
    def __missing__(self, key: str) -> str:
        return "(sin dato)"


def encode_path(labels: tuple[Any, ...] | list[Any]) -> str:
    return " › ".join("∅" if v is None else str(v) for v in labels)


@dataclass
class EvalContext:
    lens: str
    levels: list[str]
    path_fn: Callable[[ViewNode], str]  # encoded path of a node (includes the part prefix)
    filters_query: dict[str, str] = field(default_factory=dict)
    rows_fn: Callable[[ViewNode], pd.DataFrame | None] | None = None
    # (node, dims) -> sums per dims[0] label (dimension + BASE_MEASURES columns); preferred over rows_fn: it
    # comes from repo.aggregate, so the full Book1 fact is never materialised (ADR-0024)
    grouped_fn: Callable[[ViewNode, list[str]], pd.DataFrame | None] | None = None
    explore_view: str | None = None  # id used in /explore/<id>
    base_depth: int = 0  # depth of the evaluated subtree root inside its view (Top Clients)
    location_fn: Callable[[ViewNode], str] | None = None  # perimeter breadcrumb (business words)
    reclass_fn: Callable[[ViewNode], Reclass | None] | None = None  # F-06 relabel marker
    # node -> (PRD view id, path of the node INSIDE that view): canonical drill target. `path_fn` stays the
    # alert identity (lens path incl. part prefix); only the link changes.
    link_fn: Callable[[ViewNode], tuple[str, str]] | None = None

    def link(self, path: str, node: ViewNode | None = None) -> str:
        view = self.explore_view or self.lens
        if self.link_fn is not None and node is not None:
            view, path = self.link_fn(node)
        q = {"path": path, **self.filters_query} if path else dict(self.filters_query)
        qs = urlencode(q, quote_via=quote)
        base = f"/explore/{view}"
        return f"{base}?{qs}" if qs else base


def label_text(label: Any) -> str:
    if label is None:
        return "(vacío)"
    return SMALL_ACCOUNTS if label in ("0", "∅", "") else str(label).strip()


# ---------------------------------------------------------------- severity
def severity_for(rule: Rule, cmp: float) -> Severity:
    band = rule.severity_bands.alerta
    if band is None:
        return "REVISAR"
    worse = cmp <= band if rule.threshold.direction == "lt" else cmp >= band
    return "ALERTA" if worse else "REVISAR"


def _fmt_bound(x: float, unit: str) -> str:
    return fmt_unit(x, unit) if unit != "k$" else f"{fmt_num(x)} k$"  # type: ignore[arg-type]


def _shown(x: float, unit: Unit) -> str:
    """The figure with its unit as the alert shows it (k$ to the cent, ratio as %, pp as pp)."""
    return f"{fmt_num(x, 2)} k$" if unit == "k$" else fmt_unit(x, unit)


def severity_reason(rule: Rule, severity: str, unit: str) -> str | None:
    """Why this severity: the rule's bands (same in every lens; the node's figure decides, not the lens)."""
    a, t = rule.severity_bands.alerta, rule.threshold.bound
    if a is None or t is None:
        return None
    ge = rule.threshold.direction == "gt"
    fa, ft = _fmt_bound(a, unit), _fmt_bound(t, unit)
    if severity == "ALERTA":
        return f"ALERTA: {'≥' if ge else '≤'} {fa} (banda de alerta); entre {ft} y {fa} sería REVISAR. Bandas provisionales (D5)."
    return f"REVISAR: cruza el umbral ({ft}) pero no la banda de alerta ({fa}). Bandas provisionales (D5)."


# ---------------------------------------------------------------- contributors
def _from_children(node: ViewNode, metric: Metric) -> list[tuple[str, float]]:
    out = []
    for c in node.children:
        if metric.perf and is_unmapped(c):
            continue  # performance alerts never blame the small-accounts bucket (F-01)
        v = metric.contribution(mapped_sums(c) if metric.perf else c.sums, node)
        if v is not None:
            out.append((label_text(c.label), v))
    return out


def _from_rows(
    node: ViewNode, metric: Metric, dims: list[str], rows: pd.DataFrame | None
) -> list[tuple[str, float]]:
    if rows is None or rows.empty or not dims or dims[0] not in rows.columns:
        return []
    cols = [c for c in BASE_MEASURES if c in rows.columns]
    grouped = rows.groupby(dims[0], dropna=False)[cols].sum()
    out = []
    for label, sums in zip(grouped.index, grouped.to_dict("records"), strict=True):
        v = metric.contribution(sums, node)
        if v is not None:
            out.append((label_text(None if pd.isna(label) else label), v))
    return out


def _adverse_sorted(rule: Rule, pairs: list[tuple[str, float]]) -> list[tuple[str, float]]:
    adverse = rule.threshold.direction == "lt"
    pairs = [p for p in pairs if (p[1] < 0 if adverse else p[1] > 0)]
    pairs.sort(key=lambda p: (p[1] if adverse else -p[1], p[0]))
    return pairs


def top_contributors(
    node: ViewNode, rule: Rule, metric: Metric, rows: pd.DataFrame | None, unit: Unit
) -> list[Contributor]:
    if rule.explain == "dimension":
        pairs = _from_rows(node, metric, rule.explain_by, rows)
    else:
        pairs = _from_children(node, metric)
        if not pairs and rule.explain_by:
            pairs = _from_rows(node, metric, rule.explain_by, rows)
    pairs = _adverse_sorted(rule, pairs)
    return [Contributor(label=lab, contribution=round(v, 4), unit="k$") for lab, v in pairs[:TOP_N]]


# ---------------------------------------------------------------- owner (B7)
def resolve_owner(
    rule: Rule, metric: Metric, node: ViewNode, path: str, ctx: EvalContext
) -> tuple[str | None, list[str]]:
    """(display, block codes) of the Responsable block(s) that own the node; (None, []) when it cannot be told."""
    codes = owners.from_path(path.split(" › ") if path else [])
    unowned: list[str] = []
    if not codes and ctx.grouped_fn is not None:
        rows = ctx.grouped_fn(node, [owners.OWNER_DIM])
        pairs = _from_rows(node, metric, [owners.OWNER_DIM], rows)
        if metric.perf:
            pairs = [p for p in pairs if p[0] != SMALL_ACCOUNTS]
        codes, unowned = owners.from_contributions(_adverse_sorted(rule, pairs))
        unowned = ["pequeñas cuentas" if u == SMALL_ACCOUNTS else u for u in unowned]
    return owners.display(codes, unowned), codes


def _breakdown(value: float, contribs: list[Contributor]) -> tuple[str, str]:
    """('CON 739,70 · SC 215,85 · SI 201,15 · resto 96,91 k$', 'CON (59 %) y SC (17 %)'): top groups + the rest,
    which add up to `value` (the alert figure)."""
    if not contribs:
        return "(sin desglose)", "(sin desglose)"
    parts = [f"{c.label} {fmt_num(c.contribution or 0.0, 2)}" for c in contribs]
    rest = value - sum(c.contribution or 0.0 for c in contribs)
    if abs(rest) >= 0.005:
        parts.append(f"resto {fmt_num(rest, 2)}")
    big = [c for c in contribs if value and (c.contribution or 0.0) / value >= 0.2][:2] or contribs[:1]
    tops = " y ".join(f"{c.label} ({fmt_num((c.contribution or 0.0) / value * 100)} %)" for c in big)
    return " · ".join(parts) + " k$", tops


# ---------------------------------------------------------------- one node x one rule
def _action(
    rule: Rule,
    node: ViewNode,
    m: Measurement,
    contribs: list[Contributor],
    path: str,
    level: str,
    owner: str | None = None,
    scope: str | None = None,
) -> str:
    tops = [c.label for c in contribs] + ["(sin desglose)"] * TOP_N
    breakdown, top_sgs = _breakdown(m.value, contribs) if rule.explain == "dimension" else ("", "")
    vals = _Safe(
        top1=tops[0],
        top2=tops[1],
        top3=tops[2],
        gap=fmt_num(m.k_equiv, 2),  # display precision, same as the figure on the card
        gap2=fmt_num(m.k_equiv, 2),
        owner=owner or "Responsable por asignar",
        scope=scope or label_text(node.label),
        breakdown=breakdown,
        top_sgs=top_sgs,
        pct=fmt_unit(m.cmp, "ratio") if METRICS[rule.metric].cmp_unit == "ratio" else fmt_unit(m.cmp, "k$"),
        pp=fmt_unit(m.value, "pp") if m.unit == "pp" else "",
        value=fmt_num(m.value, 2) if m.unit == "k$" else fmt_unit(m.value, m.unit),
        value2=fmt_num(m.value, 2) if m.unit == "k$" else fmt_unit(m.value, m.unit),
        label=label_text(node.label),
        path=path or "total",
        level=level,
    )
    text = rule.action_template.format_map(vals)
    return text[:-1] if text.endswith("..") else text  # a label ending in "." ("S.L.") + the closing period


def evaluate_node(rule: Rule, node: ViewNode, level: str, ctx: EvalContext) -> Alert | None:
    metric = METRICS[rule.metric]
    m = metric.measure(node, rule.threshold.bound)
    if m is None or not rule.threshold.crossed(m.cmp):
        return None
    if abs(m.k_equiv) < rule.min_abs:
        return None
    if rule.suppress_unmapped and is_unmapped(node):
        return None
    rows = None
    if rule.explain == "dimension" or not node.children:
        if ctx.grouped_fn and rule.explain_by:
            rows = ctx.grouped_fn(node, rule.explain_by)
        elif ctx.rows_fn:
            rows = ctx.rows_fn(node)
    contribs = top_contributors(node, rule, metric, rows, m.unit)
    path = ctx.path_fn(node)
    owner, owner_blocks = resolve_owner(rule, metric, node, path, ctx)
    scope = (
        label_text(node.label) if node.path else (ctx.location_fn(node) if ctx.location_fn else "el total")
    )
    severity = severity_for(rule, m.cmp)
    return Alert(
        id=f"{ctx.lens}:{rule.id}:{path or 'root'}",
        rule=rule.name,
        level=level,
        path=path or "total",
        value=m.value,
        threshold=m.threshold_in_unit,
        gap_abs=m.value,  # deviation vs plan / zero (the PRD figure, e.g. -5.372 k$); `threshold` is shown apart
        unit=m.unit,
        severity=severity,
        contributors=contribs,
        action=_action(rule, node, m, contribs, path, level, owner, scope),
        value_display=_shown(m.value, m.unit),
        threshold_display=None if m.threshold_in_unit is None else _shown(m.threshold_in_unit, m.unit),
        severity_reason=severity_reason(rule, severity, metric.cmp_unit),
        owner=owner,
        owner_blocks=owner_blocks,
        drill_link=ctx.link(path, node),
        provisional=rule.status != "active",
        location=ctx.location_fn(node) if ctx.location_fn else None,
        split=m.split,
        reclassified=ctx.reclass_fn(node) if ctx.reclass_fn else None,
    )


def evaluate_tree(root: ViewNode, book: RuleBook, ctx: EvalContext) -> list[Alert]:
    out: list[Alert] = []
    rules = book.active()
    for node in walk(root):
        depth = node.level - ctx.base_depth
        if depth < 0 or depth >= len(ctx.levels):
            continue
        level = ctx.levels[depth]
        for rule in rules:
            if level in rule.levels:
                a = evaluate_node(rule, node, level, ctx)
                if a is not None:
                    out.append(a)
    return out


# ---------------------------------------------------------------- FR-10: coherence + reconciliation
def coherence_alerts(
    standard: ViewNode, operations: ViewNode, book: RuleBook, ctx: EvalContext
) -> list[Alert]:
    """B/(W) Plan Operations (Summary / SG) vs standard (rest): replicate both, alert the gap (ADR-0003)."""
    rule = book.coherence
    pairs = [
        (
            "Revenue",
            standard.kpis.get("Revenue B/(W) Plan"),
            operations.kpis.get("Revenue B/(W) Plan Operations"),
        ),
        ("Sales", standard.kpis.get("Sales B/(W) Plan"), operations.kpis.get("Sales B/(W) Plan Operations")),
    ]
    deltas = [(n, s, o, s - o) for n, s, o in pairs if s is not None and o is not None]
    if not deltas or max(abs(d[3]) for d in deltas) <= rule.tolerance:
        return []
    head = deltas[0]
    contributors = [
        Contributor(
            label=f"{n} B/(W) Plan: estándar {fmt_num(s, 2)} vs Operations {fmt_num(o, 2)} k$",
            contribution=round(d, 4),
            unit="k$",
        )
        for n, s, o, d in deltas
    ]
    action = rule.action_template.format_map(
        _Safe(standard=fmt_num(head[1], 2), operations=fmt_num(head[2], 2), delta=fmt_num(head[3], 2))
    )
    value = abs(head[3])
    return [
        Alert(
            id=f"{ctx.lens}:{rule.id}:root",
            rule=rule.name,
            level="control",
            path="Summary › Sub CG",
            location="Control · Summary frente a Sub CG",
            provisional=rule.status != "active",
            value=value,
            threshold=rule.tolerance,
            gap_abs=value,
            unit="k$",
            severity="REVISAR",
            contributors=contributors,
            action=action,
            drill_link=ctx.link(""),
        )
    ]


def reconciliation_alerts(
    report: Mapping[str, Any], sheets: list[str], book: RuleBook, ctx: EvalContext
) -> list[Alert]:
    rule = book.reconciliation
    out: list[Alert] = []
    for s in report.get("sheets", []):
        if s["sheet"] not in sheets or s["pct"] is None:
            continue
        frac = s["pct"] / 100.0
        if frac >= rule.target:
            continue
        classes = s.get("diff_classes", {})
        dominant = max(classes, key=classes.get) if classes else "desconocida"
        unexplained = any(k in ("unknown", "desconocida") for k in classes)
        diffs = [d for d in s.get("diffs", []) if d.get("delta") and d.get("kpi") and _is_money(d["kpi"])]
        diffs.sort(key=lambda d: -abs(d["delta"]))
        contributors = [
            Contributor(
                label=f"{encode_path(d['path'])} › {d['column']}",
                contribution=d["delta"],
                unit="k$",
            )
            for d in diffs[:TOP_N]
        ]
        n = len(diffs)
        out.append(
            Alert(
                id=f"{ctx.lens}:{rule.id}:{s['sheet']}",
                rule=rule.name,
                level="control",
                path=f"Hoja {s['sheet']}",
                location=f"Control · Hoja {s['sheet']}",
                provisional=rule.status != "active",
                value=frac,
                threshold=rule.target,
                gap_abs=frac - rule.target,
                unit="ratio",
                severity="ALERTA" if unexplained else "REVISAR",
                contributors=contributors,
                action=rule.action_template.format_map(
                    _Safe(n=str(n), sheet=s["sheet"], pct=fmt_unit(frac, "ratio"), cause=dominant)
                ),
                drill_link="/reconciliation",
            )
        )
    return out


def _is_money(kpi: str) -> bool:
    from app.engine.kpis import UNITS

    return UNITS.get(kpi) == "k$"


# ---------------------------------------------------------------- ranking + thresholds
_RANK = {"ALERTA": 0, "REVISAR": 1, "OK": 2}


def rank(alerts: list[Alert]) -> list[Alert]:
    return sorted(alerts, key=lambda a: (_RANK[a.severity], -abs(a.value or 0.0), a.id))


def threshold_infos(book: RuleBook) -> list[ThresholdInfo]:
    out = []
    for r in book.active():
        b = r.threshold.bound
        if b is None:
            continue
        out.append(ThresholdInfo(rule=r.name, metric=r.metric, threshold=b, unit=METRICS[r.metric].cmp_unit))
    return out


def worst(alerts: list[Alert]) -> Severity:
    if any(a.severity == "ALERTA" for a in alerts):
        return "ALERTA"
    return "REVISAR" if any(a.severity == "REVISAR" for a in alerts) else "OK"


def by_card(alerts: list[Alert], book: RuleBook) -> dict[str, list[Alert]]:
    names: dict[str, str | None] = {r.name: r.card for r in book.rules}
    out: dict[str, list[Alert]] = defaultdict(list)
    for a in alerts:
        card = names.get(a.rule)
        if card:
            out[card].append(a)
    return out
