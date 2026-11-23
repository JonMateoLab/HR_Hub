"""Clusters · "Posición por industria": headline, contribution, industry_tree, concentration, service_mix, no_source.

Cluster-level figures aggregate the `cluster` view by Cluster (a cluster can sit under several Sub-Ind); the industry_tree
is the view's own Sub-Ind x Cluster tree (the old "matrix" kind is no longer emitted). Signals (margin-down, concentration) come from config/signals.yaml.

TRACE: REQ FR-06; ADR-0026; ADR-0018 amendment; K-074
"""

from __future__ import annotations

from collections import defaultdict

from app import config_store as CS
from app.analysis.display_precision import split_display
from app.api import lenses as L
from app.api.lens_models import (
    ClusterClient,
    ConcentrationData,
    ContribRow,
    ContributionData,
    IndustryTreeData,
    MixPart,
    MixRow,
    NoSourceData,
    Section,
    ServiceMixData,
)
from app.engine.kpis import compute_kpis
from app.lenses import signals as SG
from app.lenses.common import ALL_KPIS, Grp, LensCtx, chart, grp_of_node, is_small, lab, pct_of, points, v, vk
from app.lenses.headline import build_headline
from app.lenses.top_clients import concentration_group, evaluate_account

TOP_N = 3
ACTIVITY_EPS = 0.005  # k$: below this a cell/client has no activity at display precision


def min_accounts() -> int:
    """Accounts a cluster needs before the concentration signal applies: general parameter
    `concentration_min_accounts` (config/params.yaml, editable in /config, provisional). With 2-3 accounts
    "the top 3 weigh > 60 %" is arithmetic, not a finding."""
    return int(CS.param("concentration_min_accounts"))


def _active(g: Grp) -> bool:
    return abs(g.revenue) > ACTIVITY_EPS or abs(g.gap) > ACTIVITY_EPS


def _cluster_hits(g: Grp, top3: float | None, n_accounts: int):
    """Cluster signals; `concentration` needs `min_accounts()` accounts with Revenue in the filtered perimeter."""
    floor = min_accounts()
    return [
        h for h in SG.evaluate("cluster", _metrics(g, top3)) if h.id != "concentration" or n_accounts >= floor
    ]


def _n_accounts(clients: list[Grp]) -> int:
    return sum(1 for c in clients if c.revenue > 0)


def _client_rows(clients: list[Grp]) -> list[ClusterClient]:
    out = []
    for c in sorted((c for c in clients if _active(c)), key=lambda c: (c.gap, str(c.label))):
        sig, hits = evaluate_account(c)  # same account rules as Top Clients
        out.append(
            ClusterClient(
                label=lab(c.label),
                revenue=vk(c.revenue),
                gap=vk(c.gap),
                gap_pct=v(pct_of(c.gap, c.plan), "ratio"),
                cci_pct=v(c.k("CCI%"), "ratio"),
                signals=hits,
            )
        )
    return out


def _metrics(g: Grp, top3: float | None) -> dict[str, float | None]:
    m = SG.metrics_of(g.sums, g.kpis, None)
    m["top3_share"] = top3
    return m


def _top3_shares(by_cluster: dict[str | None, list[Grp]]) -> dict[str | None, float | None]:
    out = {}
    for c, clients in by_cluster.items():
        total = sum(g.revenue for g in clients)
        top = sorted((g.revenue for g in clients), reverse=True)[:TOP_N]
        out[c] = sum(top) / total if total > 0 else None
    return out


def _by_cluster(ctx: LensCtx) -> dict[str | None, list[Grp]]:
    by: dict[str | None, list[Grp]] = defaultdict(list)
    for g in ctx.groups("cluster", ["Cluster", "Master Client Level 1 Name"]):
        by[g.labels[0]].append(Grp((g.labels[1],), g.sums, g.kpis))
    return by


def _contribution(
    ctx: LensCtx, part: L.BuiltPart, clusters: list[Grp], top3: dict, by_cluster: dict
) -> Section:
    root = grp_of_node(part.root)
    total_gap = root.gap
    small = [g for g in clusters if is_small(g.label)]
    rows = []
    for g in sorted(clusters, key=lambda g: (g.gap, str(g.label))):
        sm = is_small(g.label)
        clients = [] if sm else by_cluster.get(g.label, [])
        rows.append(
            ContribRow(
                label=lab(g.label),
                path=str(g.label),
                drill_link=None,
                revenue=vk(g.revenue),
                clients=[] if sm else _client_rows(clients),
                gap=vk(g.gap),
                share=v(g.gap / total_gap if total_gap else None, "ratio"),
                small_accounts=sm,
                signals=[] if sm else _cluster_hits(g, top3.get(g.label), _n_accounts(clients)),
            )
        )
    tg, pg, sg = split_display(total_gap, sum(g.gap for g in small))
    data = ContributionData(
        metric="Revenue B/(W) Plan",
        total_gap=vk(tg),
        performance=vk(pg),
        small_accounts=vk(sg),
        rows=rows,
        small_accounts_note=f"Pequeñas cuentas: {vk(sg)['display']} (plan sin cliente, aparte)",
    )
    # the chart is the performance perimeter only: small accounts (plan with no client) would flatten the clusters
    bar = chart("bar", "Aportación de cada cluster al gap de Revenue (rendimiento)", "k$",
                [{"name": "Revenue B/(W) Plan", "points": points(((r.label, r.gap.value) for r in rows if not r.small_accounts), "k$")}])  # fmt: skip
    return ctx.section(
        "contribution",
        "contribution",
        "Aportación de cada cluster al gap",
        data,
        subtitle="Revenue B/(W) Plan por cluster con cliente (k$), peores primero; los clientes de cada cluster están en el árbol Industria › cluster",
        components=[bar],
        notes=[
            "Pequeñas cuentas (sin cliente) = plan de cartera sin cliente; se muestran aparte del rendimiento."
        ],
        req={"view": "cluster", "group_by": ["Cluster"], "metric": "Revenue B/(W) Plan"},
    )


TOP_CLIENT_CLUSTER = "Top Client"  # the one cluster the client Sub-Inds (Inditex, Airbus, ...) carry


def _row(key: str, label: str, kind: str, g: Grp, **kw) -> dict:
    return {
        "key": key,
        "label": label,
        "kind": kind,
        "revenue": vk(g.revenue),
        "gap": vk(g.gap),
        "gap_pct": v(pct_of(g.gap, g.plan), "ratio"),
        "cci_pct": v(g.k("CCI%"), "ratio"),
        "bar": None,
        "cross_in": None,
        "tag": None,
        "children": [],
        "clients": [],
        **kw,
    }


def _bars(rows: list[dict], gaps: dict[str, float], scale: float) -> None:
    for r in rows:
        r["bar"] = round(gaps[r["key"]] / scale, 4) if scale > 0 else None


def build_tree(
    subs: list[tuple[Grp, list[Grp]]],
    cluster_totals: dict[str | None, Grp],
    *,
    total: Grp,
    clients: dict[str, list] | None = None,
) -> dict:
    """Industria > cluster tree from (Sub-Ind group, its cluster groups) pairs and the per-cluster totals.

    Pure over engine groups (no I/O): Sub-Ind rows worst gap first; a cluster under > 1 Sub-Ind is transversal
    (derived from the data) and also gets one "<cluster> (total)" row; the "0" Sub-Ind is the small-accounts row,
    apart and last; Sub-Inds whose only cluster is Top Client collapse into one group row."""
    parent_count: dict[str | None, int] = defaultdict(int)
    for sub, cls in subs:
        act = [c for c in cls if _active(c)]
        if is_small(sub.label) or (act and all(c.label == TOP_CLIENT_CLUSTER for c in act)):
            continue  # small accounts and the Top Client group are not "industries" a cluster is shared by
        for c in cls:
            if _active(c) and not is_small(c.label):
                parent_count[c.label] += 1
    cross = {c for c, n in parent_count.items() if n > 1}
    gaps: dict[str, float] = {}

    def cluster_row(parent: str, c: Grp) -> dict:
        n = parent_count.get(c.label, 0)
        key = f"{parent}\u203a{c.label}"
        gaps[key] = c.gap
        extra = {"cross_in": n, "tag": f"transversal · en {n} Sub-Ind"} if c.label in cross else {}
        return _row(key, lab(c.label), "cluster", c, clients=(clients or {}).get(key, []), **extra)

    industries, small_row, top_members = [], None, []
    for sub, cls in sorted(subs, key=lambda sc: (sc[0].gap, str(sc[0].label))):
        if not _active(sub):
            continue
        active = [c for c in cls if _active(c)]
        if is_small(sub.label):
            small_row = _row(str(sub.label), lab(sub.label), "small", sub)
            continue
        key = str(sub.label)
        kids = [cluster_row(key, c) for c in sorted(active, key=lambda c: (c.gap, str(c.label)))]
        row = _row(key, lab(sub.label), "industry", sub, children=kids)
        if active and all(c.label == TOP_CLIENT_CLUSTER for c in active):
            top_members.append((sub, row))
        else:
            gaps[key] = sub.gap
            industries.append(row)
    for sub, _ in top_members:
        gaps[str(sub.label)] = sub.gap
    rows = list(industries)
    if top_members:
        merged: dict[str, float] = defaultdict(float)
        for sub, _ in top_members:
            for k, x in sub.sums.items():
                merged[k] += x
        gsum = Grp(("Top Client",), dict(merged), compute_kpis(dict(merged), list(ALL_KPIS)))
        members = [r for _, r in top_members]
        for r in members:
            r["children"] = []  # the one cluster is the group's name; no sub-level to open
        rows.append(
            _row("top-client-group", f"Cuentas Top Client ({len(members)})", "group", gsum, children=members)
        )
        rows[-1]["tag"] = f"{len(members)} Sub-Ind de cliente con el cluster Top Client"
    if small_row:
        rows.append(small_row)
    # bars: one scale per level, engine gaps only (small accounts and totals carry no bar)
    perf = [r for r in industries]
    _bars(perf, gaps, max((abs(gaps[r["key"]]) for r in perf), default=0))
    if top_members:
        _bars(rows[len(industries)]["children"], gaps, max(abs(g.gap) for g, _ in top_members))
        rows[len(industries)]["bar"] = None
    kid_rows = [k for r in industries for k in r["children"]]
    kid_scale = max((abs(gaps[k["key"]]) for k in kid_rows), default=0)
    for k in kid_rows:
        _bars([k], gaps, kid_scale)
    cross_rows = []
    for c in sorted(cross, key=lambda c: (-parent_count[c], cluster_totals[c].gap, str(c))):
        g = cluster_totals[c]
        cross_rows.append(
            _row(
                f"total:{c}",
                f"{lab(c)} (total)",
                "total",
                g,
                cross_in=parent_count[c],
                clients=(clients or {}).get(f"total:{c}", []),
            )
        )
        gaps[cross_rows[-1]["key"]] = g.gap
    _bars(cross_rows, gaps, max((abs(gaps[r["key"]]) for r in cross_rows), default=0))
    return {
        "rows": rows,
        "cross_totals": cross_rows,
        "total": _row("total", "Total Clusters", "total", total),
    }


def _industry_tree(ctx: LensCtx, part: L.BuiltPart, clusters: list[Grp], by_cluster: dict) -> Section:
    subs = [(grp_of_node(n), [grp_of_node(c) for c in n.children]) for n in part.root.children]
    by_pair: dict[str, list[Grp]] = defaultdict(list)
    for g in ctx.groups("cluster", ["Sub-Ind", "Cluster", "Master Client Level 1 Name"]):
        by_pair[f"{g.labels[0]}\u203a{g.labels[1]}"].append(Grp((g.labels[2],), g.sums, g.kpis))
    cl = {k: _client_rows(v) for k, v in by_pair.items() if not is_small(k.split("\u203a")[1])}
    for c, grps in by_cluster.items():
        if not is_small(c):
            cl[f"total:{c}"] = _client_rows(grps)
    tree = build_tree(subs, {g.label: g for g in clusters}, total=grp_of_node(part.root), clients=cl)
    data = IndustryTreeData(
        row_dimension="Industria",
        child_dimension="Cluster",
        note="Peores primero. Un cluster presente en más de una Sub-Ind es transversal: aparece bajo cada una y tiene su fila de total al final. Pequeñas cuentas (sin cliente) va aparte.",
        **tree,
    )
    return ctx.section(
        "industry_tree",
        "industry_tree",
        "Industria › cluster",
        data,
        subtitle="Revenue, gap vs plan y CCI% por Sub-Ind, peores primero; despliega una Sub-Ind para ver sus clusters y un cluster para ver sus clientes",
        req={"view": "cluster", "group_by": ["Sub-Ind", "Cluster"]},
    )


def _concentration(ctx: LensCtx, clusters: list[Grp], by_cluster: dict, top3: dict) -> Section:
    """Only the clusters that cross the concentration threshold (with enough accounts), highest share first."""
    groups, evaluated = [], 0
    for g in clusters:
        clients = by_cluster.get(g.label, [])
        if is_small(g.label) or g.revenue <= 0 or not clients:
            continue
        evaluated += 1
        n = _n_accounts(clients)
        hits = [h for h in _cluster_hits(g, top3.get(g.label), n) if h.id == "concentration"]
        if hits:
            groups.append(concentration_group(lab(g.label), clients, g.revenue, TOP_N, hits[0], n))
    groups.sort(key=lambda x: (-(x.top_share.value or 0.0), x.label))
    thr = next((c.value for s in SG.load_signals().signals if s.id == "concentration" for c in s.all), None)
    return ctx.section(
        "concentration",
        "concentration",
        "Concentración por cluster",
        ConcentrationData(
            top_n=TOP_N,
            groups=groups,
            threshold=v(thr, "ratio"),
            min_accounts=min_accounts(),
            evaluated=evaluated,
        ),
        subtitle=f"Solo los clusters donde las {TOP_N} primeras cuentas pesan más que el umbral y hay al menos {min_accounts()} cuentas; de mayor a menor peso",
        req={"view": "cluster", "group_by": ["Cluster", "Master Client Level 1 Name"], "top_n": TOP_N},
    )


def _service_mix(ctx: LensCtx, clusters: list[Grp]) -> Section:
    """Share of each cluster's Revenue by Service Dimension (100 % bars drawn from `parts`), in the order of the
    contribution (worst gap first, small accounts last); no zero segments."""
    cells: dict[str | None, dict[str | None, float]] = defaultdict(lambda: defaultdict(float))
    for g in ctx.groups("cluster", ["Cluster", "Service Dimension"]):
        cells[g.labels[0]][g.labels[1]] += g.revenue
    order = [
        g.label
        for g in sorted(clusters, key=lambda g: (is_small(g.label), g.gap, str(g.label)))
        if g.revenue > 0
    ]
    rows = []
    for c in order:
        total = sum(cells[c].values())
        parts = [
            (sd, x)
            for sd, x in sorted(cells[c].items(), key=lambda kv: (-kv[1], str(kv[0])))
            if abs(x) > 0.005
        ]
        rows.append(
            MixRow(
                label=lab(c),
                total=vk(total),
                parts=[
                    MixPart(
                        label=lab(sd, zero_is_small=False), value=vk(x), share=v(pct_of(x, total), "ratio")
                    )
                    for sd, x in parts
                ],
            )
        )
    return ctx.section(
        "service_mix",
        "service_mix",
        "Mix de servicio por cluster",
        ServiceMixData(axis="Cluster", dimension="Service Dimension", rows=rows),
        subtitle="% del Revenue de cada cluster por Service Dimension; mismo orden que la aportación al gap (peores primero)",
        req={"view": "cluster", "group_by": ["Cluster", "Service Dimension"], "metric": "Revenue"},
    )


def _pipeline(ctx: LensCtx) -> Section:
    return ctx.section(
        "pipeline",
        "no_source",
        "Pipeline",
        NoSourceData(
            metric="Pipeline",
            source_needed="MME (Market Maker Engine): este extracto (Book1, de MMS/MMB/MME) no incluye el pipeline de oportunidades por cluster; habría que añadirlo al extracto o conectar MME",
            reason="Sin fuente: no se aproxima con Sales ni con backlog.",
        ),
        req={"metric": "Pipeline"},
    )


def build(ctx: LensCtx) -> list[Section]:
    part = ctx.built.parts[0]
    clusters = ctx.groups("cluster", ["Cluster"])
    by_cluster = _by_cluster(ctx)
    top3 = _top3_shares(by_cluster)
    return [
        build_headline(ctx, ctx.built, "Total Clusters"),
        _contribution(ctx, part, clusters, top3, by_cluster),
        _industry_tree(ctx, part, clusters, by_cluster),
        _concentration(ctx, clusters, by_cluster, top3),
        _service_mix(ctx, clusters),
        _pipeline(ctx),
    ]
