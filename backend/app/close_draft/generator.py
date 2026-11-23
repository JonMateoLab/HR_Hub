"""Deterministic generator of the "comentario de cierre": sections in the controller's order (K-070, K-071):
SALES · REVENUES & GILC · PROFITABILITY CCI% · MISSING REVENUES · ADDITIONAL INDICATORS · SUMMARY MTD/QTD/YTD.

Every figure comes from `Row.kpis` (engine, K-013) through `Ctx`; whatever Book1 does not hold (CoPQ, Forecast, LCI%,
QTD/YTD, plan/target references, causes) is a visible placeholder. No LLM here; no randomness; no clock.

TRACE: REQ FR-15; K-070..K-077; non-negotiables 1, 2, 6; ADR-0032
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.analysis.display_precision import split_display
from app.api.state import AppState
from app.close_draft import components as K
from app.close_draft import data as D
from app.close_draft.context import Ctx
from app.close_draft.fmt import join_es
from app.close_draft.models import CloseDraft, DraftSection
from app.engine.kpis import mix_share

UNIT_NOTE = (
    "Cifras del motor en k$ (Sales, Revenue, CCI, B/(W) Plan, Missing Revenues); el texto las escribe en M$ "
    "(k$ / 1.000, misma moneda). GILC y Prior Year, en k€/k€, solo como %. CCI% en %, diferencias en bps."
)
SMALL = "Pequeñas cuentas (sin cliente)"
TOW_CONSULTING, SC_DIMENSION = "Consulting", "STRATEGY & CONSULTING"
SUB, SG, IND = "Sub-CG", "Service Group", "Industry"
DIM_NAME = {SUB: "Sub-CG", SG: "SG", IND: "Industry"}


@dataclass
class Data:
    load_id: str
    total: D.Row
    sub: list[D.Row]
    sg: list[D.Row]
    industry: list[D.Row]
    dimension: list[D.Row]
    cluster: list[D.Row]
    segment: list[D.Row]
    country: list[D.Row]
    mm: list[D.Row]
    clients: list[D.Row]
    consulting: D.Row  # Type of Work = Consulting (the "TOW Mix" slice, ADR-0032)
    snc: D.Row  # Service Dimension = STRATEGY & CONSULTING (the "S&C Mix" slice)
    ytd_is_mtd: bool  # the load holds only the first month of the FY -> YTD = MTD

    def small(self, rows: list[D.Row]) -> D.Row | None:
        return next((r for r in rows if "0" in r.labels), None)


def load(state: AppState) -> Data:
    cur = state.current()
    repo, lid = state.repo, cur.load_id

    def g(dims: list[str], filters: dict[str, list[str]] | None = None) -> list[D.Row]:
        return D.grouped(repo, lid, dims, filters)

    return Data(
        load_id=lid,
        total=D.total(repo, lid),
        sub=g([SUB]),
        sg=[r for r in g([SG]) if r.label not in ("N/A", "Not assigned", "0", None)],
        industry=g([IND]),
        dimension=[r for r in g(["Service Dimension", SG]) if r.labels[1] not in ("N/A", "Not assigned", "0", None)],
        cluster=g(["Cluster"]),
        segment=g(["Segment"]),
        country=[r for r in g(["Country/ Location"]) if r.label not in ("N/A", None)],
        mm=g(["MM-Cluster"], {"Segment": ["MM-PRD"]}),
        clients=sorted(g(["Master Client Level 1 Name"]), key=lambda r: -r.sums["Sales"]),
        consulting=D.total(repo, lid, {"Type of Work": [TOW_CONSULTING]}),
        snc=D.total(repo, lid, {"Service Dimension": [SC_DIMENSION]}),
        ytd_is_mtd=D.loaded_months(repo, lid) == {D.FY_FIRST_MONTH},
    )  # fmt: skip


# ------------------------------------------------------------------ helpers
def _num(r: D.Row, key: str) -> float:
    """A KPI already known to be defined (callers filter `is not None` first)."""
    v = r.kpis[key]
    assert v is not None, key
    return v


def _word(v: float | None, below: str = "por debajo del plan", above: str = "por encima del plan") -> str:
    if v is None:
        return "sin comparación con el plan (n/s)"
    return below if v < 0 else above


def _scope(dim: str, r: D.Row) -> str:
    return f"{DIM_NAME[dim]}={r.label}"


def _name(r: D.Row) -> str:
    return K.label_of(r.label)


def ranking(
    rows: list[D.Row],
    key: str,
    fmt_item: Callable[[D.Row], str],
    *,
    n_best: int = 2,
    n_worst: int = 3,
    skip_small: bool = True,
) -> tuple[list[str], list[str]]:
    """(best items above plan, worst items below plan) by `key`; the small-accounts bucket is reported apart."""
    el = [r for r in rows if r.kpis.get(key) is not None and not (skip_small and "0" in r.labels)]
    el.sort(key=lambda r: -_num(r, key))  # `el` holds defined values only
    best = [fmt_item(r) for r in el[:n_best] if _num(r, key) > 0]
    worst = [fmt_item(r) for r in reversed(el[-n_worst:]) if _num(r, key) < 0]
    return best, worst


def _sentence(dim: str, best: list[str], worst: list[str], what: str = "vs plan") -> str | None:
    if not best and not worst:
        return None
    up = join_es(best) if best else "ninguno"
    down = join_es(worst) if worst else "ninguno"
    return f"Por {DIM_NAME[dim]} ({what}), por encima del plan: {up}; por debajo: {down}."


def _bridge(ctx: Ctx, metric: str, d: Data) -> str | None:
    """Total B/(W) Plan = small accounts + performance, at displayed precision (K-074), exact k$ so it adds up."""
    sm = d.small(d.sub)
    if sm is None:
        return None
    key = f"{metric} B/(W) Plan"
    tot, perf, small = split_display(d.total.kpis[key], sm.kpis[key])
    return (
        f"De la desviación de {metric} ({ctx.money(key, tot, signed=True, exact=True)}), "
        f"{ctx.money(key, small, scope=SMALL, signed=True, exact=True)} corresponden a la cartera de {SMALL.lower()}, "
        f"cuyo plan se mantiene a nivel de cartera (K-074), y "
        f"{ctx.money(key, perf, scope='rendimiento', signed=True, exact=True)} al rendimiento del resto del perímetro."
    )  # fmt: skip


def _bw_item(ctx: Ctx, dim: str, metric: str, level: str | None = None) -> Callable[[D.Row], str]:
    key = f"{metric} B/(W) Plan"

    def f(r: D.Row) -> str:
        bw = ctx.money(key, r.kpis[key], _scope(dim, r), signed=True)
        if level:
            return f"{_name(r)} ({bw}; {level} {ctx.money(level, r.kpis[level], _scope(dim, r))})"
        return f"{_name(r)} ({bw})"

    return f


def _drop(items: list[str | None]) -> list[str]:
    return [i for i in items if i]


# ------------------------------------------------------------------ sections
def sales(ctx: Ctx, d: Data) -> DraftSection:
    k = d.total.kpis
    p = [
        f"Sales cerró en {ctx.money('Sales', k['Sales'])} (MTD Sep FY27), "
        f"{_word(k['Sales B/(W) Plan'])} (B/(W) Plan {ctx.money('Sales B/(W) Plan', k['Sales B/(W) Plan'], signed=True)}) "
        f"y con GILC Sales de {ctx.pct('Sales GILC%', k['Sales GILC%'], signed=True)}."
    ]  # fmt: skip
    p += _drop([_bridge(ctx, "Sales", d)])
    for dim, rows in ((SUB, d.sub), (SG, d.sg), (IND, d.industry)):
        best, worst = ranking(rows, "Sales B/(W) Plan", _bw_item(ctx, dim, "Sales", "Sales"))
        p += _drop([_sentence(dim, best, worst)])
    p += _b2b(ctx, d)
    cols = ["Sales", "Revenue", "B2B", "Sales GILC%", "Sales B/(W) Plan"]
    comps = [
        K.table(d.load_id, "Sales por Sub-CG", d.sub, d.total, cols, dims=[SUB]),
        K.table(d.load_id, "Sales por SG", d.sg, d.total, cols, dims=[SG]),
    ]
    return DraftSection(id="sales", title="SALES", paragraphs=p, components=comps)


def _b2b(ctx: Ctx, d: Data) -> list[str]:
    b2b = d.total.kpis["B2B"]
    out = [
        f"El B2B (Sales / Revenue) queda en {ctx.ratio('B2B', b2b)} MTD, por debajo del equilibrio: "
        "el Sales del mes no cubre el Revenue del mes."
    ]
    low = [
        r for r in d.sub
        if "0" not in r.labels and r.kpis["B2B"] is not None and r.kpis["B2B"] < b2b / 2
    ]  # fmt: skip
    low.sort(key=lambda r: r.kpis["Sales B/(W) Plan"])
    if low:
        items = [f"{_name(r)} ({ctx.ratio('B2B', r.kpis['B2B'], _scope(SUB, r))})" for r in low[:4]]
        out.append(
            f"B2B por debajo de la mitad del total en {join_es(items)}. "
            f"Traducción de pipeline a revenue y presión sobre el Backlog: "
            f"{ctx.cause('Sales: causa del B2B bajo (pipeline a revenue) en ' + ', '.join(_name(r) for r in low[:4]))}"
        )  # fmt: skip
    return out


def revenues(ctx: Ctx, d: Data) -> DraftSection:
    k = d.total.kpis
    p = [
        f"Revenue cerró en {ctx.money('Revenue', k['Revenue'])}, "
        f"{_word(k['Revenue B/(W) Plan'])} (B/(W) Plan {ctx.money('Revenue B/(W) Plan', k['Revenue B/(W) Plan'], signed=True)}), "
        f"con GILC Revenue de {ctx.pct('Rev GILC%', k['Rev GILC%'], signed=True)}."
    ]  # fmt: skip
    p += _drop([_bridge(ctx, "Revenue", d)])
    for dim, rows in ((SUB, d.sub), (SG, d.sg), (IND, d.industry)):
        best, worst = ranking(rows, "Revenue B/(W) Plan", _bw_item(ctx, dim, "Revenue"), n_worst=2)
        p += _drop([_sentence(dim, best, worst)])
    rtot = ctx.money("Rev Total (Incl. Missing Rev)", k["Rev Total (Incl. Missing Rev)"])
    gil = k["Rev GILC% (Missing Rev incl)"]
    gtxt = f" y el GILC Revenue (Missing Rev incl.) a {ctx.pct('Rev GILC% (Missing Rev incl)', gil, signed=True)}" if gil is not None else ""  # fmt: skip
    p.append(
        f"Con los Missing Revenues ({ctx.money('Missing Revenues', k['Missing Revenues'])}) el Revenue total llega a {rtot}{gtxt}. "
        f"Frente al Forecast enviado para septiembre: {ctx.ext('Forecast de Revenue de septiembre', 'Revenue: Forecast de septiembre (este extracto de Book1 no lo incluye)')}."
    )  # fmt: skip
    p += [
        "Factores a explicar frente al Forecast:",
        f"• Missing Revenues por encima de lo habitual (nivel habitual: {ctx.ext('nivel BAU mensual de Missing Revenues', 'Missing Revenues: BAU mensual')}).",
        f"• Conversión residual de Sales a Revenue en la cartera de pequeñas cuentas (Revenue B/(W) Plan {ctx.money('Revenue B/(W) Plan', _small_bw(d, 'Revenue'), SMALL, signed=True)}).",
        f"• Reversión de Revenue por CoPQ: {ctx.ext('importe de la reversión de Revenue por CoPQ de septiembre', 'Revenue: reversión por CoPQ')}.",
        f"Causa de la desviación en LS y Top Client (negativa) y en CGS (positiva): {ctx.cause('Revenue: causa de la desviación en LS, Top Client y CGS')}",
    ]  # fmt: skip
    cols = ["Revenue", "Revenue B/(W) Plan", "Rev GILC%", "Missing Revenues", "Rev Total (Incl. Missing Rev)"]
    comps = [K.table(d.load_id, "Revenue por Sub-CG", d.sub, d.total, cols, dims=[SUB])]
    return DraftSection(id="revenues", title="REVENUES & GILC", paragraphs=p, components=comps)


def _small_bw(d: Data, metric: str) -> float | None:
    sm = d.small(d.sub)
    return sm.kpis[f"{metric} B/(W) Plan"] if sm else None


def cci(ctx: Ctx, d: Data) -> DraftSection:
    k = d.total.kpis
    cc = k["CCI%"]
    p = [
        f"El CCI% cerró en {ctx.pct('CCI%', cc)} (CCI {ctx.money('Contract CI', k['Contract CI'])}), "
        f"{ctx.bps('CCI% B/(W) Plan', k['CCI% B/(W) Plan'])} frente al plan "
        f"({ctx.pct('CCI% Plan', k['CCI% Plan'])}) y {ctx.bps('CCI% B/(W) LFY', k['CCI% B/(W) LFY'])} frente al año fiscal anterior."
    ]  # fmt: skip
    p += _cci_ranking(ctx, d)
    sm = d.small(d.sub)
    if sm is not None and sm.kpis["CCI%"] is not None:
        p.append(
            f"{SMALL}, aparte: CCI% de {ctx.pct('CCI%', sm.kpis['CCI%'], _scope(SUB, sm))} "
            f"({ctx.bps('CCI% B/(W) Plan', sm.kpis['CCI% B/(W) Plan'], _scope(SUB, sm))} vs plan)."
        )  # fmt: skip
    ci = k["CCI% (incl. Missing Rev)"]
    p.append(
        f"Incluyendo Missing Revenues, el CCI% mejora a {ctx.pct('CCI% (incl. Missing Rev)', ci)}. "
        f"CoPQ de septiembre: {ctx.ext('importe del CoPQ de septiembre y su impacto en bps sobre el CCI% PRD', 'CCI%: CoPQ de septiembre (importe y bps)')}; "
        f"clientes principales: {ctx.ext('clientes que concentran el CoPQ', 'CCI%: principales contribuyentes al CoPQ')}. "
        f"Frente al Forecast: {ctx.ext('CCI% del Forecast de septiembre', 'CCI%: Forecast de septiembre')}."
    )  # fmt: skip
    cols = ["Revenue", "Contract CI", "CCI%", "CCI% B/(W) Plan", "CCI% B/(W) LFY", "CCI% (incl. Missing Rev)"]
    comps = [K.table(d.load_id, "CCI% por Sub-CG", d.sub, d.total, cols, dims=[SUB])]
    return DraftSection(id="cci", title="PROFITABILITY — CCI%", paragraphs=p, components=comps)


def _cci_ranking(ctx: Ctx, d: Data) -> list[str]:
    def item(r: D.Row) -> str:
        sc = _scope(SUB, r)
        return f"{_name(r)} ({ctx.pct('CCI%', r.kpis['CCI%'], sc)}, {ctx.bps('CCI% B/(W) Plan', r.kpis['CCI% B/(W) Plan'], sc)})"

    best, worst = ranking(d.sub, "CCI% B/(W) Plan", item, n_best=2, n_worst=3)
    out = _drop([_sentence(SUB, best, worst, "CCI% y bps vs plan")])
    top = sorted(
        (r for r in d.sub if "0" not in r.labels and r.kpis["CCI%"] is not None),
        key=lambda r: -_num(r, "CCI%"),  # filtered `is not None` above
    )[:2]  # fmt: skip
    if top:
        out.append(
            "Mayor CCI% por Sub-CG: "
            + join_es([f"{_name(r)} ({ctx.pct('CCI%', r.kpis['CCI%'], _scope(SUB, r))})" for r in top])
            + "."
        )  # fmt: skip
    return out


def missing_revenues(ctx: Ctx, d: Data) -> DraftSection:
    k = d.total.kpis
    mr = k["Missing Revenues"]
    ci_mr, cci_ = k["CCI% (incl. Missing Rev)"], k["CCI%"]
    delta = None if ci_mr is None or cci_ is None else ci_mr - cci_
    p = [
        f"En septiembre se generaron Missing Revenues por {ctx.money('Missing Revenues', mr)} "
        f"(nivel habitual: {ctx.ext('nivel BAU mensual de Missing Revenues', 'Missing Revenues: BAU mensual')}), "
        f"con un impacto de {ctx.bps('Impacto de Missing Revenues en CCI%', delta)} en el CCI% MTD.",
        f"Sin y con Missing Revenues: Revenue {ctx.money('Revenue', k['Revenue'])} frente a "
        f"{ctx.money('Rev Total (Incl. Missing Rev)', k['Rev Total (Incl. Missing Rev)'])}; "
        f"CCI% {ctx.pct('CCI%', k['CCI%'])} frente a {ctx.pct('CCI% (incl. Missing Rev)', k['CCI% (incl. Missing Rev)'])}.",
    ]  # fmt: skip
    for dim, rows in ((SUB, d.sub), (SG, d.sg)):
        top = sorted((r for r in rows if _num(r, "Missing Revenues") > 0), key=lambda r: -_num(r, "Missing Revenues"))[:3]  # fmt: skip
        if top:
            items = [f"{_name(r)} ({ctx.money('Missing Revenues', r.kpis['Missing Revenues'], _scope(dim, r))})" for r in top]  # fmt: skip
            p.append(f"Mayores Missing Revenues por {DIM_NAME[dim]}: {join_es(items)}.")
    p.append(f"Motivo del nivel por encima de lo habitual: {ctx.cause('Missing Revenues: por qué están por encima de BAU')}")  # fmt: skip
    cols = [
        "Revenue",
        "Missing Revenues",
        "Rev Total (Incl. Missing Rev)",
        "CCI%",
        "CCI% (incl. Missing Rev)",
    ]
    comps = [K.table(d.load_id, "Missing Revenues por Sub-CG", d.sub, d.total, cols, dims=[SUB])]
    return DraftSection(id="missing_revenues", title="MISSING REVENUES", paragraphs=p, components=comps)


def _mix(ctx: Ctx, d: Data, part: D.Row, metric: str, ref: str, missing: str) -> str:
    """Mix text 'x % Sales / y % Rev' from the engine (`mix_share`); a placeholder unless YTD = the loaded month."""
    if not d.ytd_is_mtd:
        return ctx.ext(
            missing,
            f"{metric} YTD (este extracto de Book1 solo incluye el mes en curso y no es el primer mes del FY)",
        )
    s = ctx.pct(f"{metric} Sales", mix_share(part.sums, d.total.sums, "Sales"))
    r = ctx.pct(f"{metric} Revenue", mix_share(part.sums, d.total.sums, "Revenue"))
    pending = ctx.ext(f"{ref} de {metric}", f"{metric}: {ref} (no está en este extracto de Book1)")
    return f"{s} Sales / {r} Rev (YTD = MTD: septiembre es el primer mes del FY) — {pending}"


def additional(ctx: Ctx, d: Data) -> DraftSection:
    p = [
        f"• LCI% YTD: {ctx.ext('LCI% YTD (y su importe) frente a Plan y LFY', 'LCI% YTD, importe, bps vs Plan y vs LFY')}.",
        f"• TOW Mix YTD: {_mix(ctx, d, d.consulting, 'TOW Mix', 'plan', 'TOW Mix YTD de Sales y de Revenue, y su plan')}.",
        f"• S&C Mix YTD: {_mix(ctx, d, d.snc, 'S&C Mix', 'objetivo', 'S&C Mix YTD de Sales y de Revenue, y su objetivo')}.",
        f"• BD% Revenue: {ctx.pct('BD% Rev', d.total.kpis['BD% Rev'])} MTD — {ctx.ext('plan de referencia de BD% Revenue', 'Benchmarks de plan de BD% Revenue (pendientes en el email del controller)')}.",
    ]  # fmt: skip
    return DraftSection(id="additional", title="ADDITIONAL INDICATORS — YTD", paragraphs=p)


def summary(ctx: Ctx, d: Data) -> DraftSection:
    k = d.total.kpis
    p = [
        "MTD",
        f"• Sales: {ctx.money('Sales', k['Sales'])} | B/(W) Plan: {ctx.money('Sales B/(W) Plan', k['Sales B/(W) Plan'], signed=True)}",
        f"• Revenue: {ctx.money('Revenue', k['Revenue'])} | B/(W) Plan: {ctx.money('Revenue B/(W) Plan', k['Revenue B/(W) Plan'], signed=True)}",
        f"• GILC Revenue: {ctx.pct('Rev GILC%', k['Rev GILC%'], signed=True)}",
        f"• CCI%: {ctx.pct('CCI%', k['CCI%'])} | B/(W) Plan: {ctx.bps('CCI% B/(W) Plan', k['CCI% B/(W) Plan'])} | B/(W) LFY: {ctx.bps('CCI% B/(W) LFY', k['CCI% B/(W) LFY'])}",
        f"• BD% Rev: {ctx.pct('BD% Rev', k['BD% Rev'])}",
        f"QTD: {ctx.ext('cierre QTD (este extracto de Book1 solo incluye el MTD de Sep FY27)', 'Resumen QTD: este extracto de Book1 solo incluye MTD')}",
        f"YTD: {ctx.ext('cierre YTD (este extracto de Book1 solo incluye el MTD de Sep FY27)', 'Resumen YTD: este extracto de Book1 solo incluye MTD')}",
        "B/(W) Plan en variante estándar (ADR-0003). La tabla por Service Dimension / SG usa además la variante Operations: "
        f"Sales {ctx.money('Sales B/(W) Plan Operations', k['Sales B/(W) Plan Operations'], signed=True)}, "
        f"Revenue {ctx.money('Revenue B/(W) Plan Operations', k['Revenue B/(W) Plan Operations'], signed=True)}.",
    ]  # fmt: skip
    return DraftSection(
        id="summary",
        title="SUMMARY RESULTS — MTD / QTD / YTD",
        paragraphs=p,
        components=_summary_components(d),
    )


def _summary_components(d: Data) -> list[dict[str, Any]]:
    keys, t, lid = list(D.TABLE_KEYS), d.total, d.load_id
    ops = ["Sales B/(W) Plan Operations", "Revenue B/(W) Plan Operations"]
    cols_sg = [*keys, *ops]
    rename = {k: f"{k} (Operations)" for k in ops}
    return [
        *(K.kpi(lid, m, t) for m in ("Sales", "Revenue", "CCI%")),
        K.table(lid, "MTD vs Plan por Service Dimension / SG", d.dimension, t, cols_sg, dims=["Service Dimension", SG], columns=rename),
        K.table(lid, "MTD por Sub-CG", d.sub, t, keys, dims=[SUB]),
        K.table(lid, "MTD por Cluster", d.cluster, t, keys, dims=["Cluster"]),
        K.table(lid, "MTD por Client segment", d.segment, t, keys, dims=["Segment"]),
        K.table(lid, "MTD por País", d.country, t, keys, dims=["Country/ Location"]),
        K.table(lid, "MTD por MM (Mid Market, MM-Cluster)", d.mm, t, keys, dims=["MM-Cluster"]),
        K.table(lid, "Top 10 Sales MTD por cliente", d.clients, t, keys, dims=["Master Client Level 1 Name"], n=10),
    ]  # fmt: skip


SECTIONS = (sales, revenues, cci, missing_revenues, additional, summary)


def build_draft(state: AppState) -> CloseDraft:
    """The deterministic draft of the loaded close (sections in the controller's order)."""
    d = load(state)
    ctx = Ctx()
    sections = []
    for fn in SECTIONS:
        ctx.section = fn.__name__  # section ids equal the builder names
        sections.append(fn(ctx, d))
    cur = state.current()
    return CloseDraft(
        load_id=d.load_id,
        period=cur.period_label,
        unit_note=UNIT_NOTE,
        sections=sections,
        placeholders=ctx.placeholders,
        facts=ctx.facts,
    )
