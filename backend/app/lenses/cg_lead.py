"""CG Lead · "Briefing de comité": headline, bridge, agenda, heatmap, forward (docs/design/16-LENS-DESIGNS.md).

The bridge is the Consulta waterfall (start / delta / end roles): Revenue Plan -> pequeñas cuentas -> top 5
Sub-CG contributions of the PERFORMANCE perimeter -> resto -> Real. Identity: start + sum(deltas) = end.

TRACE: REQ FR-06; ADR-0026; ADR-0018 amendment; K-074; K-050
"""

from __future__ import annotations

from app.agents.consulta import catalog as C
from app.agents.diagnostico import owners
from app.agents.diagnostico.engine import fmt_num, fmt_unit
from app.analysis.display_precision import at_display, plug_display, split_display
from app.api import lenses as L
from app.api.lens_models import (
    AgendaAside,
    AgendaData,
    AgendaItem,
    BridgeData,
    BridgeStep,
    HeatmapCell,
    HeatmapColumn,
    HeatmapData,
    HeatmapRow,
    Section,
)
from app.lenses import signals as SG
from app.lenses.common import (
    SMALL_LABEL,
    Grp,
    LensCtx,
    grp_of_node,
    is_small,
    lab,
    pct_of,
    v,
    vk,
    vm,
)
from app.lenses.headline import build_headline

TOP_N = 5
AGENDA_N = 3
TOL = 0.5  # k$ display tolerance of the bridge identity


def _adverse(part: L.BuiltPart) -> list[Grp]:
    """Sub-CG with a negative Revenue gap (small accounts apart), worst |gap| first: the agenda's candidates."""
    nodes = [c for c in part.root.children if not is_small(c.label)]
    return sorted((grp_of_node(c) for c in nodes if (c.kpis.get("Revenue B/(W) Plan") or 0.0) < 0),
                  key=lambda g: (-abs(g.gap), str(g.label)))  # fmt: skip


def _bridge(ctx: LensCtx, part: L.BuiltPart) -> Section:
    agenda_rank = {g.label: i for i, g in enumerate(_adverse(part)[:AGENDA_N], 1)}
    root = grp_of_node(part.root)
    kids = [grp_of_node(c) for c in part.root.children]
    small = [g for g in kids if is_small(g.label)]
    perf = sorted((g for g in kids if not is_small(g.label)), key=lambda g: (-abs(g.gap), str(g.label)))
    top, resto = perf[:TOP_N], perf[TOP_N:]
    small_sum = at_display(sum(g.gap for g in small))
    _, perf_sum, _ = split_display(root.revenue - root.plan, small_sum)
    # "resto" is the plug at displayed precision, so Plan + deltas == Real exactly on screen
    rest_sum = plug_display(root.revenue, root.plan, [small_sum, *(g.gap for g in top)])
    steps = [BridgeStep(label="Revenue Plan", role="start", kind="plan", value=vk(root.plan))]
    if small:
        steps.append(
            BridgeStep(
                label=SMALL_LABEL,
                role="delta",
                kind="small_accounts",
                value=vk(small_sum),
                drill_link=ctx.link(part, small[0].labels),
            )  # fmt: skip
        )
    for g in top:
        steps.append(
            BridgeStep(
                label=lab(g.label),
                role="delta",
                kind="contributor",
                value=vk(g.gap),
                drill_link=ctx.link(part, g.labels),
                agenda_rank=agenda_rank.get(g.label),
            )  # fmt: skip
        )
    if resto:
        steps.append(
            BridgeStep(label=f"Resto ({len(resto)} Sub-CG)", role="delta", kind="rest", value=vk(rest_sum))
        )
    steps.append(BridgeStep(label="Revenue real", role="end", kind="real", value=vk(root.revenue)))
    residual = at_display(root.revenue) - (
        at_display(root.plan) + small_sum + sum(at_display(g.gap) for g in top) + rest_sum
    )
    data = BridgeData(
        metric="Revenue",
        start=vk(root.plan),
        end=vk(root.revenue),
        performance=vk(perf_sum),
        small_accounts=vk(small_sum),
        steps=steps,
        identity_ok=abs(residual) <= TOL,
        residual=vk(residual),
    )
    return ctx.section(
        "bridge",
        "bridge",
        "De dónde viene la desviación",
        data,
        subtitle="Aportación de cada Sub-CG a la desviación Plan → Real (k$), peores primero",
        req={"view": "sub-cg", "metric": "Revenue", "group_by": ["Sub-CG"]},
    )


def owner_of(label: str, subinds: list[tuple[str, float]] | None = None) -> str:
    """Responsable block code(s) of a Sub-CG (B7): its own label when it is a Sub-Ind / block of the Responsable
    map, else the blocks of the Sub-Inds that carry its adverse gap (e.g. "Top Client" spans several blocks)."""
    codes = owners.from_path([label])
    unowned: list[str] = []
    if not codes and subinds:
        codes, unowned = owners.from_contributions(
            sorted((p for p in subinds if p[1] < 0), key=lambda p: p[1])
        )
    return owners.display(codes, unowned or ([label] if not codes else [])) or owners.NO_BLOCK


def _agenda(ctx: LensCtx, part: L.BuiltPart) -> Section:
    nodes = [c for c in part.root.children if not is_small(c.label)]
    adverse = _adverse(part)
    by_label = {c.label: c for c in nodes}
    items: list[AgendaItem] = []
    by_sub_cg: dict[str | None, list[tuple[str, float]]] = {}
    for sg in ctx.groups(part.d.view, ["Sub-CG", "Sub-Ind"]):  # who carries each Sub-CG's gap (owner, B7)
        by_sub_cg.setdefault(sg.labels[0], []).append((lab(sg.labels[1]), sg.gap))
    for i, g in enumerate(adverse[:3], 1):
        clients = sorted(
            (grp_of_node(c) for c in by_label[g.label].children), key=lambda x: (x.gap, str(x.label))
        )
        worst = clients[0] if clients and clients[0].gap < 0 else None
        pct = pct_of(g.gap, g.plan)
        title = f"{lab(g.label)}: Revenue {vk(g.gap)['display']} frente a plan" + (
            f" ({fmt_unit(pct, 'ratio')} del plan)" if pct is not None else ""
        )
        if worst is not None:
            title += f"; mayor aportación: {lab(worst.label)} {vk(worst.gap)['display']}"
        items.append(
            AgendaItem(
                rank=i,
                title=title,
                gap=vk(g.gap),
                scope=f"Sub-CG {lab(g.label)}",
                drill_link=ctx.link(part, g.labels),
                owner=owner_of(lab(g.label), by_sub_cg.get(g.label)),
                contributor=None if worst is None else lab(worst.label),
                contributor_gap=None if worst is None else vk(worst.gap),
            )
        )
    small = [grp_of_node(c) for c in part.root.children if is_small(c.label)]
    aside = None
    if small:
        s = small[0]
        aside = AgendaAside(
            label="Plan de pequeñas cuentas sin realizar",
            text="plan de cartera sin cliente; se gestiona aparte, no es rendimiento.",
            gap=vk(s.gap),
            drill_link=ctx.link(part, s.labels),
        )
    root = grp_of_node(part.root)
    explained = sum(at_display(g.gap) for g in adverse[:AGENDA_N]) + sum(at_display(s.gap) for s in small)
    data = AgendaData(
        rule="Tres mayores desviaciones adversas de Revenue vs plan por Sub-CG, ordenadas por |desviación|; "
        "perímetro de rendimiento (sin pequeñas cuentas, que van aparte y se listan como tema fijo).",
        items=items,
        aside=aside,
        explained=vk(explained),
        # the other Sub-CG net positive, so topics can exceed the gap: show the rest so the line adds up on screen
        rest=vk(at_display(at_display(root.gap) - explained)),
        total_gap=vk(root.gap),
    )
    return ctx.section(
        "agenda",
        "agenda",
        "3 temas para el comité",
        data,
        subtitle="Los hallazgos de mayor impacto, una línea cada uno",
        req={"view": "sub-cg", "rule": "top3-adverse-revenue-gap"},
    )


HEAT_COLS = [
    HeatmapColumn(key="rev_vs_plan_pct", label="Revenue vs plan", unit="%"),
    HeatmapColumn(key="cci_vs_plan_pp", label="CCI% vs plan", unit="pp"),
    HeatmapColumn(key="b2b", label="B2B", unit=""),  # label set per page (b2b_column_label)
    HeatmapColumn(key="backlog_months", label="Meses de backlog", unit="meses"),
]


def _lt_sev(x: float | None, bound: float | None) -> str:
    if x is None or bound is None:
        return "NA"
    return "REVISAR" if x < bound else "OK"


def weak_book_sev(g: Grp) -> str:
    """REVISAR only when BOTH conditions of the 'Cartera débil' signal hold (B2B and backlog months under their
    bounds): one low figure alone is not a signal (it was noise on most rows)."""
    b2b_s = _lt_sev(g.k("B2B"), SG.lower_bound("b2b"))
    mon_s = _lt_sev(g.backlog_months, SG.lower_bound("backlog_months"))
    if b2b_s == mon_s == "REVISAR":
        return "REVISAR"
    return "NA" if "NA" in (b2b_s, mon_s) else "OK"


def heat_row(
    ctx: LensCtx, part: L.BuiltPart, g: Grp, label: str | None = None, link: bool = True
) -> HeatmapRow:
    small = is_small(g.label) and bool(g.labels)
    b2b, months = g.k("B2B"), g.backlog_months
    pct = pct_of(g.gap, g.plan)
    cells = {
        "rev_vs_plan_pct": HeatmapCell(
            value=v(pct, "ratio"),
            severity="NA" if small else ctx.sev_rev(g),  # type: ignore[arg-type]
            low_materiality=not small and ctx.low_rev(g),
        ),
        "cci_vs_plan_pp": HeatmapCell(
            value=v(g.k("CCI% B/(W) Plan"), "pp"),
            severity="NA" if small else ctx.sev_cci(g),  # type: ignore[arg-type]
            low_materiality=not small and ctx.low_cci(g),
        ),
        "b2b": HeatmapCell(value=v(b2b, C.display_unit("B2B")), severity=weak_book_sev(g)),  # type: ignore[arg-type]
        "backlog_months": HeatmapCell(value=vm(months), severity=weak_book_sev(g)),  # type: ignore[arg-type]
    }
    return HeatmapRow(
        label=label or lab(g.label),
        path=" › ".join(str(x) for x in g.labels),
        drill_link=ctx.link(part, g.labels) if link else None,
        small_accounts=small,
        cells=cells,
    )


def _ordered(part: L.BuiltPart) -> list[Grp]:
    kids = [grp_of_node(c) for c in part.root.children]
    return [g for g in kids if not is_small(g.label)] + [g for g in kids if is_small(g.label)]


def _heatmap(ctx: LensCtx, part: L.BuiltPart) -> Section:
    cols = [c.model_copy(update={"label": b2b_column_label(ctx)}) if c.key == "b2b" else c for c in HEAT_COLS]
    rows = [heat_row(ctx, part, g) for g in _ordered(part)]
    total = heat_row(ctx, part, grp_of_node(part.root), "Total SPP PRD", link=False)
    data = HeatmapData(
        columns=cols,
        rows=rows,
        total=total,
        legend=weak_book_legend(),
    )
    return ctx.section(
        "heatmap",
        "heatmap",
        "Sub-CG de un vistazo",
        data,
        subtitle=f"Revenue vs plan %, CCI% vs plan pp, B2B del {ctx.period_noun} y meses de backlog",
        notes=[SG.load_signals().months_basis],
        req={"view": "sub-cg", "group_by": ["Sub-CG"], "metrics": ["B2B", "Current FY Backlog", "Revenue"]},
    )


def weak_book_legend() -> str:
    """The heatmap legend; the thresholds of 'Cartera débil' are read from the signal (B2B as a number, never a %)."""
    b2b = SG.display("b2b", SG.lower_bound("b2b"))
    months = SG.lower_bound("backlog_months")
    months_txt = "" if months is None else f" y < {fmt_num(months, 0)} meses de backlog"
    return (
        "Severidad de Revenue y CCI% = reglas de Diagnóstico (provisionales); B2B y backlog se marcan solo si se "
        f"cumplen las dos condiciones de la señal 'Cartera débil' (B2B < {b2b}{months_txt}). "
        "'Bajo materialidad' = desviación sobre el umbral en % pero por debajo del mínimo en k$ de la regla: no es OK ni alerta. "
        "Las pequeñas cuentas no se califican (plan sin cliente)."
    )


def b2b_column_label(ctx: LensCtx) -> str:
    """B2B is the closing month's figure (a single month, not LTM): say which."""
    return f"B2B del {ctx.period_noun} ({ctx.month_name})"


def build(ctx: LensCtx) -> list[Section]:
    part = ctx.built.part("Sub CG")
    assert part is not None
    return [
        build_headline(ctx, ctx.built, "Total SPP PRD"),
        _agenda(ctx, part),  # the committee's 3 topics sit in the first screen, next to the headline
        _bridge(ctx, part),
        _heatmap(ctx, part),
    ]
