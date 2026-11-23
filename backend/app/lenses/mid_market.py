"""Mid Market (Segment = MM-PRD) · "Cumplimiento y eficiencia": headline, compliance, segments, distribution,
small_accounts, chase_list, no_source Utilización.

Everything is derived from the `mm` view's perimeter (MM-PRD, hidden segment items) through repo.aggregate.
The "0" MM-Cluster is the small-accounts bucket (K-074): shown apart, never counted as a performer.

TRACE: REQ FR-06, FR-08; ADR-0026; ADR-0018 amendment; ADR-0015; K-059
"""

from __future__ import annotations

from app import config_store as CS
from app.agents.diagnostico.engine import fmt_num
from app.api import lenses as L
from app.api.lens_models import (
    ChaseClient,
    ChaseListData,
    ChaseRow,
    ClientGapRow,
    ComplianceData,
    ComplianceRow,
    DistributionData,
    NoSourceData,
    Section,
    SegmentRow,
    SegmentsData,
    SmallAccountsData,
    SmallTopRow,
    V,
)
from app.lenses.common import (
    Grp,
    LensCtx,
    chart,
    col,
    grp_of_node,
    is_small,
    lab,
    pct_of,
    points,
    table,
    v,
    vk,
    vsigned,
)
from app.lenses.headline import build_headline
from app.lenses.tracking import missing_rows

CHASE_N = 25
CLIENT_DIM = "Master Client Level 1 Name"


def _compliance_row(
    ctx: LensCtx, part: L.BuiltPart, g: Grp, label: str | None = None, link: bool = True
) -> ComplianceRow:
    ratio = pct_of(g.revenue, g.plan)
    rule = ctx.book.compliance
    small = is_small(g.label) and bool(g.labels)
    # severity comes from the compliance bands (alerts.yaml), not from the gap's min_abs: 13,9 % is never "OK" (A4b)
    sev = "NA" if small else (rule.severity(ratio) if rule else ctx.sev_rev(g))
    return ComplianceRow(
        label=label or lab(g.label),
        path=" › ".join(str(x) for x in g.labels),
        drill_link=ctx.link(part, g.labels) if link else None,
        revenue=vk(g.revenue),
        plan=vk(g.plan),
        compliance=v(ratio, "ratio"),
        gap=vk(g.gap),
        severity=sev,  # type: ignore[arg-type]
        note=None if small or rule is None else rule.note(ratio),
    )


def _compliance_notes(ctx: LensCtx, rows: list[ComplianceRow], total: ComplianceRow) -> list[str]:
    """Severity rule in words (provisional bands) + the clusters whose compliance is anomalous."""
    rule = ctx.book.compliance
    if rule is None:
        return []
    out = [
        f"Severidad por cumplimiento (provisional, D5): menos de {fmt_num(rule.alerta_lt * 100)} % = ALERTA, "
        f"menos de {fmt_num(rule.revisar_lt * 100)} % = REVISAR."
    ]
    return out


def _compliance(ctx: LensCtx, part: L.BuiltPart) -> Section:
    kids = [grp_of_node(c) for c in part.root.children]
    perf = sorted(
        (g for g in kids if not is_small(g.label)),
        key=lambda g: (pct_of(g.revenue, g.plan) is None, pct_of(g.revenue, g.plan) or 0.0, str(g.label)),
    )
    small = [g for g in kids if is_small(g.label)]
    all_rows = [_compliance_row(ctx, part, g) for g in perf]
    anomalies = [r for r in all_rows if r.note]
    rows = sorted((r for r in all_rows if not r.note), key=lambda r: (r.gap.value or 0.0, r.label))
    # bars = distance to the 100 % mark, on one scale; worst gap in k$ first (a % hides which cluster moves the total)
    devs = {r.label: (r.compliance.value - 100.0 if r.compliance.value is not None else None) for r in rows}
    top = max((abs(d) for d in devs.values() if d is not None), default=0.0)
    rows = [
        r.model_copy(
            update={
                "deviation": V.model_validate(
                    vsigned(devs[r.label] / 100 if devs[r.label] is not None else None, "pp")
                ),
                "bar": None if devs[r.label] is None or top == 0 else round(devs[r.label] / top, 4),
            }
        )
        for r in rows
    ]
    total = _compliance_row(ctx, part, grp_of_node(part.root), "Total Mid Market", link=False)
    bar = chart("bar", "Cumplimiento del plan de Revenue por MM-Cluster", "ratio",
                [{"name": "Revenue / plan", "points": points(((lab(g.label), pct_of(g.revenue, g.plan)) for g in perf), "ratio")}])  # fmt: skip
    return ctx.section(
        "compliance",
        "compliance",
        "Cumplimiento del plan por MM-Cluster",
        ComplianceData(
            rows=rows,
            anomalies=anomalies,
            total=total,
            small_accounts=_compliance_row(ctx, part, small[0]) if small else None,
        ),
        subtitle="Distancia al 100 % del plan por MM-Cluster, ordenada por desviación en k$ (peores primero)",
        components=[bar],
        notes=[
            "Cumplimiento = Revenue / plan (100 % = plan). Las pequeñas cuentas van aparte.",
            *_compliance_notes(ctx, [*rows, *anomalies], total),
        ],
        req={"view": "mm", "group_by": ["MM-Cluster"]},
    )


def _clients_by(ctx: LensCtx, dims: list[str]) -> list[Grp]:
    return ctx.groups("mm", dims)


def _segments(ctx: LensCtx) -> Section:
    segs = ctx.groups("mm", ["Segment Classification-NEW"])
    n_clients: dict[str | None, int] = {}
    for g in _clients_by(ctx, ["Segment Classification-NEW", CLIENT_DIM]):
        if g.revenue > 0:
            n_clients[g.labels[0]] = n_clients.get(g.labels[0], 0) + 1
    rows = [
        SegmentRow(
            label=lab(g.label),
            revenue=vk(g.revenue),
            revenue_plan=vk(g.plan),
            cci_pct=v(g.k("CCI%"), "ratio"),
            compliance=v(pct_of(g.revenue, g.plan), "ratio"),
            clients=n_clients.get(g.label, 0),
        )
        for g in sorted(segs, key=lambda g: (-g.revenue, str(g.label)))
        if not is_small(g.label)
    ]
    return ctx.section(
        "segments",
        "segments",
        "Accenture Edge frente a ELE",
        SegmentsData(rows=rows),
        subtitle="Revenue, CCI% y cumplimiento por segmento de cliente",
        req={"view": "mm", "group_by": ["Segment Classification-NEW"]},
    )


def _gap_rows(groups: list[Grp]) -> list[ClientGapRow]:
    """Client list for a drill: worst Revenue gap vs plan first (then name)."""
    return [
        ClientGapRow(
            label=lab(g.label),
            revenue=vk(g.revenue),
            plan=vk(g.plan),
            gap=vk(g.gap),
            gap_pct=v(pct_of(g.gap, g.plan), "ratio"),
        )
        for g in sorted(groups, key=lambda g: (g.gap, str(g.label)))
    ]


def _distribution(ctx: LensCtx) -> Section:
    # distinct clients over the whole MM perimeter, performance only (the "0" MM-Cluster is small accounts)
    from app.engine.views import FilterDef

    clients = ctx.groups("mm", [CLIENT_DIM], extra={"MM-Cluster": FilterDef(exclude=["0"])})
    active = [g for g in clients if g.revenue > 0]
    total = sum(g.revenue for g in active)
    n = len(active)
    under = [g for g in active if g.gap < 0]
    long_tail_k = CS.param("long_tail_k")  # k$, general parameter (config/params.yaml, ADR-0027)
    tail = [g for g in active if g.revenue < long_tail_k]
    data = DistributionData(
        perimeter="Mid Market (MM-PRD) sin pequeñas cuentas",
        clients=n,
        avg_revenue=vk(total / n if n else None),
        under_plan_clients=len(under),
        under_plan_pct=v(pct_of(len(under), n), "ratio"),
        long_tail_threshold=vk(long_tail_k),
        long_tail_clients=len(tail),
        long_tail_client_share=v(pct_of(len(tail), n), "ratio"),
        long_tail_revenue_share=v(pct_of(sum(g.revenue for g in tail), total), "ratio"),
        under_plan_list=_gap_rows(under),
        long_tail_list=_gap_rows(tail),
        note=f"Cliente = Master Client con Revenue > 0; 'bajo plan' = Revenue B/(W) Plan < 0; cola larga = Revenue < {fmt_num(long_tail_k)} k$.",
    )
    return ctx.section(
        "distribution",
        "distribution",
        "Cola larga: distribución de clientes",
        data,
        req={"view": "mm", "group_by": [CLIENT_DIM], "exclude": {"MM-Cluster": ["0"]}},
    )


def _small_accounts(ctx: LensCtx, part: L.BuiltPart) -> Section | None:
    from app.engine.views import FilterDef

    small = [grp_of_node(c) for c in part.root.children if is_small(c.label)]
    g = small[0] if small else Grp(("0",), {}, {})
    if g.plan <= 0 and g.sales_plan <= 0:
        return (
            None  # no plan held without client: one footer line under the compliance bars says so (fit #15)
        )
    unreal = -g.sales_gap  # Sales Plan - Sales: plan held without client that is not realised
    top = ctx.groups("mm", [CLIENT_DIM], extra={"MM-Cluster": FilterDef(include=["0"])}) if small else []
    top_rows = sorted(((c, -c.sales_gap) for c in top), key=lambda t: (-t[1], str(t[0].label)))[:3]
    data = SmallAccountsData(
        label="Pequeñas cuentas (sin cliente)",
        revenue=vk(g.revenue),
        revenue_plan=vk(g.plan),
        revenue_conversion=v(pct_of(g.revenue, g.plan), "ratio"),
        sales=vk(float(g.sums.get("Sales", 0.0))),
        sales_plan=vk(g.sales_plan),
        sales_conversion=v(pct_of(float(g.sums.get("Sales", 0.0)), g.sales_plan), "ratio"),
        unrealised_sales_plan=vk(unreal),
        top_rows=[SmallTopRow(label=lab(c.label), value=vk(x)) for c, x in top_rows if x > 0],
        note="Conversión = real / plan del bucket '0' de MM-Cluster (plan de cartera sin cliente, K-074)."
        + (
            ""
            if g.plan > 0
            else " En este cierre el bucket no tiene plan de Revenue asignado: no hay conversión que medir."
        ),
    )
    return ctx.section(
        "small_accounts",
        "small_accounts",
        "Conversión del plan de pequeñas cuentas",
        data,
        req={"view": "mm", "path": ["0"]},
    )


def _chase(ctx: LensCtx) -> Section:
    rows = missing_rows(ctx, "mm")
    total = sum(r.missing_revenue for r in rows)
    shown = rows[:CHASE_N]
    crow = [
        ChaseRow(
            contract=r.contract,
            client=r.client,
            missing_revenue=vk(r.missing_revenue),
            missing_cci=vk(r.missing_cci),
            status=r.status,
            recoverable=r.recoverable,
            date=r.date,
            comment=r.comment,
        )  # type: ignore[arg-type]  # fmt: skip
        for r in shown
    ]
    clients: dict[str, ChaseClient] = {}
    for r in crow:
        c = clients.get(r.client)
        if c is None:
            clients[r.client] = ChaseClient(
                client=r.client,
                missing_revenue=r.missing_revenue,
                contracts=[r.contract],
                statuses=[r.status],
            )
            continue
        c.contracts.append(r.contract)
        if r.status not in c.statuses:
            c.statuses.append(r.status)
        c.missing_revenue = V.model_validate(
            vk((c.missing_revenue.value or 0.0) + (r.missing_revenue.value or 0.0))
        )
    tracked = sum(1 for r in rows if r.status != "sin_revisar")
    comp = table(
        "Missing Rev por perseguir",
        [col("missing_revenue", "Missing Rev", "k$"), col("missing_cci", "Missing CCI", "k$"), col("status", "Estado", "texto")],
        [
            {"label": r.client, "path": r.contract, "values": {
                "missing_revenue": vk(r.missing_revenue), "missing_cci": vk(r.missing_cci),
                "status": {"value": None, "unit": "texto", "display": r.status.replace("_", " ")}}, "drill_link": None}
            for r in shown
        ],
        {"missing_revenue": vk(total)},
        rows_total=len(rows),
    )  # fmt: skip
    return ctx.section(
        "chase_list",
        "chase_list",
        "Missing Rev por perseguir",
        ChaseListData(
            total=vk(total),
            tracked=tracked,
            untracked=len(rows) - tracked,
            rows=crow,
            rows_total=len(rows),
            clients=list(clients.values()),
        ),
        subtitle="Estado de seguimiento = el de la página Missing Rev",
        components=[comp],
        req={"view": "mm", "rows": "Missing Revenues"},
    )


def _utilization(ctx: LensCtx) -> Section:
    return ctx.section(
        "utilizacion",
        "no_source",
        "Utilización",
        NoSourceData(
            metric="Utilización",
            source_needed="HR (utilización por persona y mes)",
            reason="Sin fuente: este extracto (Book1, de MMS/MMB/MME) no incluye horas ni utilización (datos de RR. HH.); no se aproxima con Revenue.",
        ),
        req={"metric": "Utilización"},
    )


def build(ctx: LensCtx) -> list[Section]:
    part = ctx.built.parts[0]
    sections = [
        build_headline(ctx, ctx.built, "Total Mid Market"),
        _compliance(ctx, part),
        _segments(ctx),
        _distribution(ctx),
        _small_accounts(ctx, part),
        _chase(ctx),
        _utilization(ctx),
    ]
    return [s for s in sections if s is not None]
