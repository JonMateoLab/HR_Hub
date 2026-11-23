"""`headline` section: the lens' KPI cards (same objects as `cards`, so a headline always equals the view cell),
with the gap split performance / small accounts (ADR-0018 amendment) and ONE hero figure (Revenue).

TRACE: REQ FR-06; ADR-0026 (máximo una cifra protagonista por página); ADR-0018 amendment
"""

from __future__ import annotations

from app.api import lenses as L
from app.api import schemas as S
from app.api.lens_models import HeadlineData, HeadlineKpi, HeadlineSplit, Section
from app.lenses.common import LensCtx, kpi_component, scope_with_filters, v

KPI_NOTES = {
    "Revenue": "Desviación frente a plan = rendimiento + pequeñas cuentas (plan de cartera sin cliente).",
    "Sales": "B/(W) Plan estándar (ADR-0003).",
    "CCI%": "Puntos porcentuales frente a plan y LFY.",
    "Missing Rev": "Ingreso no reconocido pendiente de perseguir (k$).",
}


def _kpi(c: S.KpiCard) -> HeadlineKpi:
    vs_plan = c.vs_plan
    vs_lfy = c.vs_lfy
    lfy_v = None
    sig = None
    if vs_lfy is not None:
        lfy_v = v(vs_lfy.pct, "ratio") if vs_lfy.pct is not None else v(vs_lfy.abs, vs_lfy.unit or "pp")
        sig = vs_lfy.significant
    split = None
    if vs_plan is not None and vs_plan.split is not None:
        s = vs_plan.split
        split = HeadlineSplit(
            total=v(s.total, "k$"),
            performance=v(s.performance, "k$"),
            small_accounts=v(s.small_accounts, "k$"),
            performance_pct=None if s.performance_pct is None else v(s.performance_pct, "ratio"),
        )
    return HeadlineKpi(
        key=c.kpi,
        label=c.kpi,
        value=v(c.value, c.unit),
        hero=c.kpi == "Revenue",
        vs_plan=None if vs_plan is None or vs_plan.abs is None else v(vs_plan.abs, vs_plan.unit or "k$"),
        vs_plan_pct=None if vs_plan is None or vs_plan.pct is None else v(vs_plan.pct, "ratio"),
        vs_lfy=lfy_v,
        vs_lfy_significant=sig,
        split=split,
        severity=c.severity,
        note=KPI_NOTES.get(c.kpi),
    )


def _component(c: S.KpiCard, k: HeadlineKpi) -> dict:
    plan = None
    if k.vs_plan is not None:
        plan = {
            "abs": k.vs_plan.model_dump(),
            "pct": None if k.vs_plan_pct is None else k.vs_plan_pct.model_dump(),
        }
    lfy = None
    if c.vs_lfy is not None and (c.vs_lfy.abs is not None or c.vs_lfy.pct is not None):
        lfy = {
            "abs": v(c.vs_lfy.abs, c.vs_lfy.unit or "pp"),
            "pct": None if c.vs_lfy.pct is None else v(c.vs_lfy.pct, "ratio"),
            "basis": "GILC en k€ (Restated vs Prior Year)" if c.vs_lfy.unit == "k€" else "pp vs LFY",
        }
    return kpi_component(c.kpi, k.value.model_dump(), k.value.unit, plan, lfy)


def build_headline(ctx: LensCtx, built: L.BuiltLens, scope: str, title: str | None = None) -> Section:
    scope = scope_with_filters(ctx, scope)
    title = scope_with_filters(ctx, title) if title else None
    cards = L.build_cards(built)
    kpis = [_kpi(c) for c in cards]
    data = HeadlineData(scope=scope, period=ctx.period, kpis=kpis)
    comps = [_component(c, k) for c, k in zip(cards, kpis, strict=True)]
    return ctx.section(
        "headline",
        "headline",
        title or scope,
        data,
        subtitle=f"{ctx.period} · k$ salvo indicación",
        components=comps,
        req={"scope": scope},
    )
