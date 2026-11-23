"""Responsable · "Mi cartera" (`?block=NS|JMP|AM|JC|BP|AG|MO`): headline, my_clients, my_alerts, my_actions,
my_vs_total. The page is scoped to ONE block (its engine view `responsable-<block>`); the comparison is against
the total of the 7 blocks (user feedback 2026-10-28: no block-vs-block comparison).

TRACE: REQ FR-06, FR-08, FR-09; ADR-0026; ADR-0018 amendment; K-018
"""

from __future__ import annotations

import dataclasses

from app.analysis.display_precision import at_display
from app.api import lenses as L
from app.api.lens_models import (
    ClientGroup,
    MyActionsData,
    MyClientRow,
    MyClientsData,
    MyVsTotalData,
    Section,
    Task,
    VsTotalMetric,
)
from app.lenses.common import LensCtx, grp_of_node, lab, pct_of, v, vk, vsigned
from app.lenses.headline import build_headline
from app.lenses.tracking import missing_rows

CLIENTS_N = 15


def scoped_lens(built: L.BuiltLens, part: L.BuiltPart, alerts: list) -> L.BuiltLens:
    """The lens as seen by one block: cards / headline from that block's root node only."""
    ld = built.d.model_copy(
        update={"composite": False, "card_source": part.d.label, "root_label": f"Total {part.d.label}"}
    )
    return dataclasses.replace(
        built, d=ld, parts=[part], card_node=part.root, card_cols=part.cols, alerts=alerts
    )


def block_alerts(built: L.BuiltLens, block: str) -> list:
    return [a for a in built.alerts if a.path == block or a.path.startswith(f"{block} › ")]


def _share(root_gap: float, gap: float) -> dict:
    """Share of the block gap. The "+" only shows in a block with a positive gap, where the sign is the meaning
    (a client that subtracts); in an adverse block a plain share reads "explains X % of the shortfall" (fit #20)."""
    ratio = gap / root_gap if root_gap else None
    return vsigned(ratio, "ratio") if root_gap > 0 else v(ratio, "ratio")


def _my_clients(ctx: LensCtx, part: L.BuiltPart, block: str) -> Section:
    root = grp_of_node(part.root)
    rows = []
    subs = []
    for sub in part.root.children:
        subs.append(grp_of_node(sub))
        for c in sub.children:
            g = grp_of_node(c)
            rows.append((lab(sub.label), g))
    rows.sort(key=lambda t: (t[1].gap, str(t[1].label)))
    max_client = max((abs(g.gap) for _, g in rows), default=0.0)

    def client_row(i: int, sub: str, g) -> MyClientRow:
        return MyClientRow(
            rank=i,
            label=lab(g.label),
            path=" › ".join(str(x) for x in g.labels),
            drill_link=ctx.link(part, g.labels),
            sub_ind=sub,
            revenue=vk(g.revenue),
            gap=vsigned(g.gap, "k$"),
            gap_pct=v(pct_of(g.gap, g.plan), "ratio"),
            contribution=_share(root.gap, g.gap),
            bar=round(g.gap / max_client, 4) if max_client else None,
        )  # fmt: skip

    out = [client_row(i, sub, g) for i, (sub, g) in enumerate(rows[:CLIENTS_N], 1)]
    # Sub-Ind > client tree: Sub-Ind gaps add up to the block gap at displayed precision (the smallest absorbs the cent)
    gaps = [at_display(g.gap) for g in subs]
    if gaps:
        small = min(range(len(gaps)), key=lambda i: (abs(gaps[i]) == 0, abs(gaps[i])))
        gaps[small] = at_display(gaps[small] + at_display(root.gap) - sum(gaps))
    max_sub = max((abs(x) for x in gaps), default=0.0)
    groups = []
    for g, shown_gap in sorted(zip(subs, gaps, strict=True), key=lambda p: (p[1], str(p[0].label))):
        members = [(sub, c) for sub, c in rows if sub == lab(g.label)]
        listed = [client_row(i, sub, c) for i, (sub, c) in enumerate(members[:CLIENTS_N], 1)]
        rest_gap = at_display(shown_gap - sum(at_display(c.gap) for _, c in members[:CLIENTS_N]))
        groups.append(
            ClientGroup(
                label=lab(g.label),
                revenue=vk(g.revenue),
                gap=vsigned(shown_gap, "k$"),
                share=_share(root.gap, shown_gap),
                bar=round(shown_gap / max_sub, 4) if max_sub else None,
                clients=listed,
                clients_total=len(members),
                rest_gap=vsigned(rest_gap, "k$"),
                rest_clients=max(len(members) - len(listed), 0),
            )  # fmt: skip
        )
    return ctx.section(
        "my_clients",
        "my_clients",
        "Mis clientes por desviación",
        MyClientsData(
            block=block, rows=out, rows_total=len(rows), total_gap=vsigned(root.gap, "k$"), groups=groups
        ),
        subtitle="Sub-Ind > cliente, peores primero; la barra es la desviación frente al plan y el % la parte de la desviación del bloque",
        req={"view": f"responsable-{block.lower()}", "group_by": ["Sub-Ind", "Master Client Level 1 Name"]},
    )


def _my_actions(ctx: LensCtx, block: str, view_id: str, alerts: list) -> Section:
    tasks: list[Task] = []
    for r in missing_rows(ctx, view_id):
        tasks.append(
            Task(
                id=f"missing-rev:{r.contract}",
                kind="missing_rev",
                title=f"Perseguir Missing Rev de {r.client}",
                detail=f"{r.contract}: {vk(r.missing_revenue)['display']} de Missing Rev sin reconocer ({r.status.replace('_', ' ')}).",
                amount=vk(r.missing_revenue),
                status="pendiente" if r.status == "sin_revisar" else r.status,  # type: ignore[arg-type]
                recoverable=r.recoverable,
                date=r.date,
                comment=r.comment,
                severity=None,
                drill_link="/missing-rev",
            )
        )
    for a in alerts:
        tasks.append(
            Task(
                id=f"alert:{a.id}",
                kind="alert",
                title=a.rule,
                detail=a.action,
                status="revisar",
                severity=a.severity,
                drill_link=a.drill_link,
            )
        )
    counts: dict[str, int] = {}
    for t in tasks:
        counts[t.status] = counts.get(t.status, 0) + 1
    return ctx.section(
        "my_actions",
        "my_actions",
        "Qué tengo que hacer esta semana",
        MyActionsData(
            block=block,
            tasks=tasks,
            counts=counts,
            alerts_count=len(alerts),
            alerts_by_severity={
                sv: sum(1 for a in alerts if a.severity == sv)
                for sv in ("ALERTA", "REVISAR", "OK")
                if any(a.severity == sv for a in alerts)
            },
        ),
        subtitle="Alertas del bloque y Missing Rev por perseguir (con su estado), en una sola lista",
        req={"view": view_id, "rows": "Missing Revenues", "alerts": [a.id for a in alerts]},
    )


TOTAL_LABEL = "Total de los bloques (cuentas asignadas)"
TOTAL_NOTES = [
    "Total de los bloques = los 7 bloques de Responsable agregados (cociente de sumas: desviación total / plan total y CCI total / Revenue total), sobre las cuentas asignadas a algún bloque.",
    "No es el Total SPP PRD: excluye el plan de las pequeñas cuentas sin cliente y las cuentas fuera de la cartera de los bloques.",
]


def _metric(key: str, label: str, mine: float | None, total: float | None, with_zero: bool) -> VsTotalMetric:
    """One comparison row. The difference is taken between the DISPLAYED figures (pp at 2 decimals) so that
    block - total reconciles on screen; bar positions (0..1) are engine-computed."""
    shown = lambda x: None if x is None else at_display(x * 100)  # noqa: E731
    sm, st = shown(mine), shown(total)
    delta = None if sm is None or st is None else at_display(sm - st) / 100
    vals = [x for x in (mine, total, 0.0 if with_zero else None) if x is not None]
    lo, hi = (min(vals), max(vals)) if vals else (0.0, 0.0)
    pad = (hi - lo) * 0.25 or 0.01
    lo, hi = lo - pad, hi + pad

    def pos(x: float | None) -> float | None:
        return None if x is None else round((x - lo) / (hi - lo), 4)

    return VsTotalMetric(
        key=key, label=label, mine=v(mine, "ratio"), total=v(total, "ratio"), delta=vsigned(delta, "pp"),
        mine_pos=pos(mine), total_pos=pos(total), zero_pos=pos(0.0) if with_zero else None,
    )  # fmt: skip


def _my_vs_total(ctx: LensCtx, mine: str) -> Section:
    parts = {p.d.label: p for p in ctx.built.parts}
    gs = {b: grp_of_node(p.root) for b, p in parts.items()}
    g = gs[mine]
    # Total = the 7 blocks AGGREGATED (ratio of sums), not the mean of 7 ratios (review A4e): the like-for-like
    # perimeter of assigned accounts, NOT Total SPP PRD (no small-accounts plan, no accounts outside the portfolio).
    sum_gap, sum_plan = sum(x.gap for x in gs.values()), sum(x.plan for x in gs.values())
    sum_rev = sum(x.revenue for x in gs.values())
    sum_cci = sum(float(x.sums.get("Contract CI", 0.0)) for x in gs.values())
    t_rev = sum_gap / sum_plan if sum_plan > 0 else None
    t_cci = sum_cci / sum_rev if sum_rev > 0 else None
    return ctx.section(
        "my_vs_total",
        "my_vs_total",
        "Mi bloque frente al total",
        MyVsTotalData(
            block=mine,
            total_label=TOTAL_LABEL,
            notes=TOTAL_NOTES,
            metrics=[
                _metric("rev", "Revenue vs plan %", pct_of(g.gap, g.plan), t_rev, True),
                _metric("cci", "CCI%", g.k("CCI%"), t_cci, False),
            ],
        ),
        req={"views": [f"responsable-{b.lower()}" for b in parts]},
    )


def build(ctx: LensCtx) -> list[Section]:
    block = ctx.block
    assert block is not None
    part = ctx.built.part(block)
    assert part is not None
    alerts = block_alerts(ctx.built, block)
    scoped = scoped_lens(ctx.built, part, alerts)
    view_id = part.d.view
    return [
        build_headline(ctx, scoped, f"Total {block}", f"Total {block}"),
        _my_clients(ctx, part, block),
        _my_actions(ctx, block, view_id, alerts),
        _my_vs_total(ctx, block),
    ]
