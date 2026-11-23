"""DQReport from the ingest DQ report (TDS §4, five check families), in the shape of types.ts.

TRACE: REQ FR-02, FR-10 (TDS §4); S4 (4/4 quality problems detected)
"""

from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import quote, urlencode

from app.agents.diagnostico.engine import encode_path, fmt_num
from app.api import schemas as S
from app.engine.reconcile import explained_pct, summarise_diffs

# Dimensions the PRD views group or filter on: their 0 / blank rows matter for the close.
VIEW_DIMS = ["Sub-CG", "Sub-Ind", "Cluster", "MM-Cluster", "Segment", "G Bucket", "Industry"]


# Explorer view whose first level is the dimension (drill target of its "0" bucket).
VIEW_OF_DIM = {
    "Sub-CG": "sub-cg",
    "Sub-Ind": "sub-ind",
    "Cluster": "cluster",
    "MM-Cluster": "mm",
    "Segment": "client-segment",
    "Industry": "industry",
}
SMALL_ACCOUNTS = "Pequeñas cuentas (sin cliente)"
TARGET_PCT = 98.0
MAX_NODE_LINKS = 5


# Ingest check name (dq.py) -> what it means for a controller, in business Spanish (no Excel jargon).
KPI_KIND_PLAIN = {
    "CCI% sin Revenue (Rev=0, CCI!=0)": "CCI% sin Revenue: el Revenue es 0 pero hay CCI, el % no se puede calcular",
    "Rev GILC% sin PY (RevPY=0, Restated!=0)": "GILC% de Revenue sin año anterior: el Revenue Prior Year es 0, el % no se puede calcular",
    "Sales GILC% sin PY (SalesPY=0, Restated!=0)": "GILC% de Sales sin año anterior: el Sales Prior Year es 0, el % no se puede calcular",
    "GILC no significativo (|Rev GILC| > 10)": "GILC% de Revenue por encima de ±1.000 %: el año anterior es casi 0 y el % no es representativo",
    "GILC no significativo (|Sales GILC| > 10)": "GILC% de Sales por encima de ±1.000 %: el año anterior es casi 0 y el % no es representativo",
}


def _explore(view: str, path: str | None = None, **query: str) -> str:
    q = {"path": path, **query} if path else dict(query)
    qs = urlencode(q, quote_via=quote)
    return f"/explore/{view}?{qs}" if qs else f"/explore/{view}"


def _unmapped_card(empties: dict[str, dict[str, Any]]) -> S.DQIssue | None:
    """ONE card for the plan sitting in the "0" bucket: the dimensions are columns of the same rows seen through
    different groupings, so seven near-identical cards say one thing. Headline = Sub-CG; dimensions listed."""
    rows: list[S.DQDimensionRow] = []
    for dim in VIEW_DIMS:
        e = empties.get(dim)
        if not e:
            continue
        z = e["impact_zero"]
        view = VIEW_OF_DIM.get(dim)
        rows.append(
            S.DQDimensionRow(
                dimension=dim,
                bucket=SMALL_ACCOUNTS,
                rows=e["rows_zero"],
                sales=z["Sales"],
                revenue=z["Revenue"],
                plan=z["Sales Plan"],
                link=_explore(view, "0") if view else _explore("sub-cg", gbucket="0"),
            )
        )
    if not rows:
        return None
    head = next((r for r in rows if r.dimension == "Sub-CG"), rows[0])
    lo, hi = min(r.plan or 0 for r in rows), max(r.plan or 0 for r in rows)
    spread = (
        f"{fmt_num(lo, 2)} k$"
        if round(lo, 2) == round(hi, 2)
        else f"entre {fmt_num(lo, 2)} y {fmt_num(hi, 2)} k$ según la dimensión"
    )
    return S.DQIssue(
        type="unmapped_plan",
        title=f"{SMALL_ACCOUNTS}: {fmt_num(head.plan or 0, 2)} k$ de Sales Plan sin asignar",
        detail=(
            f"{head.rows} filas con el valor «0» ({fmt_num(head.revenue or 0, 2)} k$ de Revenue y {fmt_num(head.plan or 0, 2)} k$ de "
            f"Sales Plan en Sub-CG): es la cartera de pequeñas cuentas con plan sin cliente y queda fuera de las vistas "
            f"de negocio. Mismo plan en {len(rows)} dimensiones ({spread})."
        ),
        impact=S.DQImpact(sales=head.sales, revenue=head.revenue, plan=head.plan, unit="k$"),
        count=head.rows,
        severity="aviso",
        dimensions=rows,
        links=[S.DQLink(label=f"{r.dimension}: ver «0»", href=r.link) for r in rows if r.link],
    )


def build_issues(dq: dict[str, Any]) -> list[S.DQIssue]:
    issues: list[S.DQIssue] = []
    card = _unmapped_card({e["dimension"]: e for e in dq.get("empty_dimensions", [])})
    if card:
        issues.append(card)
    fams = [a for a in dq.get("alias_families", []) if not a.get("free_text") and a.get("detail")]
    if fams:
        listed = "; ".join(
            f"{a['dimension']}: {' / '.join(v for d in a['detail'] for v in d['variants'])}" for a in fams
        )
        issues.append(
            S.DQIssue(
                type="alias_families",
                title="Etiquetas incoherentes",
                detail=f"Misma etiqueta con distinta capitalización o espacios ({listed}). Se normalizan sin perder el valor original.",
                count=sum(a["families"] for a in fams),
                severity="aviso",
                links=[
                    S.DQLink(
                        label=f"{a['dimension']}: ver en el Explorador",
                        href=_explore(VIEW_OF_DIM[a["dimension"]]),
                    )
                    for a in fams
                    if a["dimension"] in VIEW_OF_DIM
                ],
            )
        )
    und = dq.get("undefined_kpis", {})
    if und.get("by_kind"):
        kinds = "; ".join(f"{KPI_KIND_PLAIN.get(k, k)}: {v}" for k, v in und["by_kind"].items())
        nodes: list[list[str]] = []
        for f in und.get("flags", []):
            if f["node"] not in nodes:
                nodes.append(f["node"])
        issues.append(
            S.DQIssue(
                type="undefined_kpis",
                title="KPIs no significativos",
                detail=(
                    f"Prior Year es 0 (o casi 0): el % no se puede calcular o no es representativo, y no se muestra como cifra ({kinds})."
                ),
                count=sum(und["by_kind"].values()),
                severity="aviso",
                links=[
                    S.DQLink(label=" › ".join(n), href=_explore("sub-cg", encode_path(n)))
                    for n in nodes[:MAX_NODE_LINKS]
                ],
            )
        )
    bw = dq.get("bw_coherence", {})
    if bw:
        r, s = bw.get("Revenue B/(W) Plan"), bw.get("Sales B/(W) Plan")
        issues.append(
            S.DQIssue(
                type="bw_coherence",
                title="B/(W) Operations frente al estándar",
                detail="Summary y SG usan B/(W) Plan Operations; el resto de hojas, el estándar. "
                f"Revenue: {fmt_num(r['standard'], 2)} (estándar) vs {fmt_num(r['operations'], 2)} (Operations); "
                f"Sales: {fmt_num(s['standard'], 2)} vs {fmt_num(s['operations'], 2)}. Replicado por hoja (ADR-0003).",
                impact=S.DQImpact(sales=s["delta"], revenue=r["delta"], plan=None, unit="k$"),
                count=r["sub_cg_with_delta_gt_0_05"],
                severity="info",
                links=[
                    S.DQLink(label="Summary (Operations)", href=_explore("summary")),
                    S.DQLink(label="Sub CG (estándar)", href=_explore("sub-cg")),
                ],
            )
        )
    zero = {c: z for c, z in dq.get("zero_period_rows", {}).items() if z["rows"]}
    if zero:
        cols = " y ".join(zero)
        z0 = next(iter(zero.values()))
        same = len({z["rows"] for z in zero.values()}) == 1
        src = ", ".join(f"{k}: {v}" for k, v in z0["by_source"].items())
        detail = (
            f"{z0['rows']} filas sin {cols} ({src}); no entran en filtros por periodo."
            if same
            else "; ".join(
                f"{z['rows']} filas sin {c} ({', '.join(f'{k}: {v}' for k, v in z['by_source'].items())})"
                for c, z in zero.items()
            )
            + "; no entran en filtros por periodo."
        )
        issues.append(
            S.DQIssue(
                type="zero_period",
                title=f"Filas con {' y '.join(f'{c} = 0' for c in zero)}",
                detail=detail,
                count=max(z["rows"] for z in zero.values()),
                severity="aviso",
                links=[S.DQLink(label="Missing Rev", href="/missing-rev")]
                if "Missing Revenues" in z0["by_source"]
                else [],
            )
        )
    return issues


def _es(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")


def verdict(
    issues: list[S.DQIssue], reconciliation: dict[str, Any] | None, manifest: dict[str, Any]
) -> S.DQVerdict:
    """Distribution verdict from deterministic rules (no judgement call):

    BLOCKING: a load error (manifest errors / no rows); a sheet whose reconciliation is below 98 % even counting
    the differences that have a cause (unexplained). WARNING: any DQ issue marked ``aviso``; a sheet below 98 %
    whose every difference is explained; reconciliation not measured for this load. INFO is not counted.
    Ready = no blockers.
    """
    reasons: list[S.DQReason] = []
    errs = manifest.get("errors") or []
    if errs or manifest.get("rows") == 0:
        reasons.append(
            S.DQReason(
                severity="bloqueo",
                text="Errores de carga: " + ("; ".join(map(str, errs)) or "Book1 sin filas"),
            )
        )
    if reconciliation is None:
        reasons.append(
            S.DQReason(
                severity="aviso",
                text="Reconciliación no medida para esta carga: no se puede afirmar que cuadre con el PRD.",
                link="/reconciliation",
            )
        )
    for sh in (reconciliation or {}).get("sheets", []):
        cells, pct = sh["cells_compared"], sh.get("pct")
        if not cells or pct is None or pct >= TARGET_PCT:
            continue
        ex = explained_pct(cells, sh["cells_matched"], sh["diffs"])
        summ = summarise_diffs(sh["diffs"])
        link = f"/reconciliation?sheet={quote(sh['sheet'])}"
        if ex is None or ex < TARGET_PCT:
            reasons.append(
                S.DQReason(
                    severity="bloqueo",
                    text=f"Hoja {sh['sheet']}: coincide el {_es(pct)} % y quedan diferencias sin explicar "
                    f"({summ['unexplained']} celdas); explicado + coincidente: {_es(0 if ex is None else ex)} % (< 98 %).",
                    link=link,
                )
            )
        else:
            reasons.append(
                S.DQReason(
                    severity="aviso",
                    text=f"Hoja {sh['sheet']}: coincide el {_es(pct)} % (< 98 %), con las {summ['explained']} diferencias "
                    "explicadas (reclasificación entre grupos).",
                    link=link,
                )
            )
    for i in issues:
        if i.severity == "aviso":
            reasons.append(
                S.DQReason(severity="aviso", text=i.title, link=i.links[0].href if i.links else None)
            )
    blockers = sum(r.severity == "bloqueo" for r in reasons)
    warnings = sum(r.severity == "aviso" for r in reasons)
    ready = blockers == 0
    label = (
        "Listo para distribuir"
        if ready
        else f"{blockers} {'bloqueo' if blockers == 1 else 'bloqueos'} · {warnings} {'aviso' if warnings == 1 else 'avisos'}"
    )
    return S.DQVerdict(ready=ready, label=label, blockers=blockers, warnings=warnings, reasons=reasons)


def summary(issues: list[S.DQIssue]) -> S.DQSummary:
    return S.DQSummary(issues=len(issues), by_type=dict(Counter(i.type for i in issues)))
