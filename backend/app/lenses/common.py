"""Shared pieces of the lens page builders: context, labels, V figures, Consulta-shaped components, aggregates.

Every figure of a page comes from the engine: either the ViewNode trees of the lens (built through
repo.aggregate by `build_view`) or one more `repo.aggregate` call here (`groups`). Nothing is computed in the
frontend and no pandas runs on the fact (ADR-0024). Components reuse the Consulta shapes (chart | table | kpi |
alert_list) with V objects `{value, unit, display}` so the portal has ONE renderer.

TRACE: REQ FR-06 (TDS §8); ADR-0026, ADR-0018 amendment; K-013 (ratios over sums), K-074 ("0" bucket)
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

from app.agents.consulta import catalog as C
from app.agents.diagnostico import engine as D
from app.agents.diagnostico.engine import SMALL_ACCOUNTS, fmt_num
from app.agents.diagnostico.rules import Rule, load_rulebook
from app.analysis.contracts import stable_hash
from app.api import filters as F
from app.api import lenses as L
from app.api import nodes as N
from app.api.lens_models import Provenance, Section
from app.api.state import AppState
from app.engine.kpis import BASE_MEASURES, compute_kpis
from app.engine.views import FilterDef, ViewNode
from app.semantic.request import AggregateRequest

BLANK_LABEL = "Sin valor"
SMALL_LABEL = SMALL_ACCOUNTS  # "Pequeñas cuentas (sin cliente)"
TOP_BUCKET = "0"
ALL_KPIS = (
    "Revenue",
    "Sales",
    "CCI%",
    "B2B",
    "Rev GILC%",
    "Revenue B/(W) Plan",
    "Sales B/(W) Plan",
    "CCI% B/(W) Plan",
    "Missing Revenues",
)
TAB_SEV = ("ALERTA", "REVISAR", "OK")


# ---------------------------------------------------------------- labels
def is_small(raw: object) -> bool:
    """Only the "0" bucket is the small-accounts portfolio (K-074); blanks are "Sin valor"."""
    return raw == TOP_BUCKET


def lab(raw: object, *, zero_is_small: bool = True) -> str:
    """Display label in business words: "0" -> Pequeñas cuentas (sin cliente); blank -> Sin valor.
    `zero_is_small=False` for dimensions where "0" is just a value (Service Dimension)."""
    if raw is None or str(raw).strip() in ("", "∅"):
        return BLANK_LABEL
    if not zero_is_small and raw == TOP_BUCKET:
        return TOP_BUCKET
    if zero_is_small and is_small(raw):
        return SMALL_LABEL
    return C.fence_label(raw)


# ---------------------------------------------------------------- V figures
def v(raw: float | None, unit: str) -> dict[str, Any]:
    """Consulta V object: ratio x100 -> %, pp x100 -> pp, k$/k€ unchanged."""
    return C.value_obj(None if raw is None else raw + 0.0 if raw != 0 else 0.0, unit)  # no "-0,00"


def vk(raw: float | None) -> dict[str, Any]:
    return v(raw, "k$")


def vsigned(raw: float | None, unit: str) -> dict[str, Any]:
    """Like `v` but a positive figure is displayed with an explicit "+" (the sign IS the meaning: a gap or a share
    of a gap that can go either way, e.g. a block with a positive B/(W) Plan). Zero and n/s stay unsigned."""
    out = v(raw, unit)
    if out["value"] is not None and out["value"] > 0:
        out["display"] = "+" + out["display"]
    return out


def vm(raw: float | None) -> dict[str, Any]:
    """Months of backlog (Current FY Backlog / Revenue of the month)."""
    if raw is None:
        return {"value": None, "unit": "meses", "display": "sin dato"}
    return {"value": round(raw, 2), "unit": "meses", "display": f"{fmt_num(raw, 1)} meses"}


def vc(n: int) -> dict[str, Any]:
    return {"value": float(n), "unit": "count", "display": fmt_num(float(n), 0)}


def pct_of(num: float, den: float) -> float | None:
    return num / den if den > 0 else None


# ---------------------------------------------------------------- nodes
@dataclass(frozen=True)
class Grp:
    """A group of rows: raw labels + the sums of every KPI input + the engine KPIs over those sums."""

    labels: tuple[str | None, ...]
    sums: dict[str, float]
    kpis: dict[str, float | None]
    n_rows: int = 0

    @property
    def label(self) -> str | None:
        return self.labels[-1] if self.labels else None

    def k(self, key: str) -> float | None:
        return self.kpis.get(key)

    @property
    def revenue(self) -> float:
        return float(self.sums.get("Revenue", 0.0))

    @property
    def gap(self) -> float:
        """Revenue B/(W) Plan (standard variant, ADR-0003)."""
        return float(self.kpis.get("Revenue B/(W) Plan") or 0.0)

    @property
    def plan(self) -> float:
        return self.revenue - self.gap

    @property
    def sales_gap(self) -> float:
        return float(self.kpis.get("Sales B/(W) Plan") or 0.0)

    @property
    def sales_plan(self) -> float:
        return float(self.sums.get("Sales", 0.0)) - self.sales_gap

    @property
    def backlog_months(self) -> float | None:
        rev = self.revenue
        return float(self.sums.get("Current FY Backlog", 0.0)) / rev if rev > 0 else None


def grp_of_node(node: ViewNode) -> Grp:
    return Grp(tuple(node.path), dict(node.sums), dict(node.kpis))


# ---------------------------------------------------------------- period
def period_unit(load_period: str, gf: dict[str, FilterDef]) -> tuple[str, str]:
    """(noun, name) of the slice the figures describe: the load's month ("mes", "Sep") unless a Trimestre / Mes
    filter is active (then that one). The load figures are the month of the close, never YTD."""
    for col, noun in (("Quarter", "trimestre"), ("Month", "mes")):
        f = gf.get(col)
        if f is not None and f.include:
            return noun, ", ".join(str(x) for x in f.include)
    return "mes", load_period.split()[0] if load_period else load_period


def period_title(load_period: str, gf: dict[str, FilterDef]) -> str:
    """ "Sep FY27 · mes" next to every total; "Q1 FY27 · trimestre" / "Oct FY27 · mes" when the period is filtered."""
    noun, name = period_unit(load_period, gf)
    parts = load_period.split()
    fy = parts[-1] if len(parts) > 1 else ""
    return f"{name} {fy} · {noun}".replace("  ", " ")


def scope_with_filters(ctx: LensCtx, scope: str) -> str:
    """ "Total Mid Market" -> "Total Mid Market · ELE · Transportation": a headline over a sliced lens says the slice."""
    parts = [
        lab(ctx.filters[s.key])
        for s in F.lens_specs(ctx.lens_id)
        if s.column is not None and s.key in ctx.filters
    ]
    return "".join([scope, *(f" · {p}" for p in parts)])


# ---------------------------------------------------------------- context
class LensCtx:
    """One page build: lens + filters + the engine access every section shares."""

    def __init__(
        self, state: AppState, built: L.BuiltLens, filters: dict[str, str], block: str | None = None
    ):
        self.state = state
        self.built = built
        self.filters = filters
        self.block = block
        self.data = state.current()
        self.load_id = self.data.load_id
        self.lens_id = built.lens_id
        self.gf: dict[str, FilterDef] = state.global_filters(filters)
        self.period = period_title(self.data.period_label, self.gf)
        self.month_name = period_unit(self.data.period_label, self.gf)[1]
        self.period_noun = period_unit(self.data.period_label, self.gf)[0]
        self.book = load_rulebook()

    # ------------------------------------------------------------ provenance / sections
    def prov(self, key: str, **req: Any) -> Provenance:
        h = stable_hash(
            {"lens": self.lens_id, "filters": self.filters, "block": self.block, "key": key, **req}
        )
        return Provenance(load_id=self.load_id, request_hash=h)

    def section(
        self,
        sid: str,
        kind: str,
        title: str,
        data: Any,
        *,
        subtitle: str | None = None,
        components: Sequence[dict[str, Any]] = (),
        notes: Iterable[str] = (),
        req: dict[str, Any] | None = None,
    ) -> Section:
        payload = data.model_dump(mode="json") if hasattr(data, "model_dump") else data
        return Section(
            id=sid,
            kind=kind,  # type: ignore[arg-type]
            title=title,
            subtitle=subtitle,
            data=payload,
            components=list(components),
            provenance=self.prov(sid, **(req or {})),
            notes=list(notes),
        )

    # ------------------------------------------------------------ links
    def link(self, part: L.BuiltPart | None, node_path: Sequence[Any] = ()) -> str:
        """/explore/<PRD view>?path=<labels in that view> (canonical, same targets as Diagnóstico alerts)."""
        if part is not None:
            view, labels = part.d.view, tuple(node_path)
        else:  # lens-relative path: map it to the part's view
            view, labels = L.canonical_target(self.lens_id, tuple(node_path)) or (
                self.lens_id,
                tuple(node_path),
            )
        path = D.encode_path(labels)
        gl = F.global_only(self.filters)  # Explore knows the global filters only
        q = {"path": path, **gl} if path else dict(gl)
        qs = urlencode(q, quote_via=quote)
        base = f"/explore/{view}"
        return f"{base}?{qs}" if qs else base

    # ------------------------------------------------------------ aggregates
    def groups(
        self,
        view_id: str,
        group_by: Sequence[str],
        *,
        path: tuple[str | None, ...] = (),
        extra: dict[str, FilterDef] | None = None,
        measures: Sequence[str] = (),
    ) -> list[Grp]:
        """One repo.aggregate: sums of every KPI input per `group_by` under the view's filters (+ node path).

        Ratios are computed over those sums (K-013). `measures` adds further additive columns (e.g.
        Missing CCI)."""
        view = self.state.defs[view_id]
        rv = N.resolve(view, self.state.defs)
        req = AggregateRequest(
            measures=tuple(dict.fromkeys([*BASE_MEASURES, *measures])),
            group_by=tuple(group_by),
            filters=N.node_filters(view, self.state.defs, path, self.gf, extra),
            load_id=self.load_id,
            match=rv.match,
        )
        out = []
        for r in self.state.repo.aggregate(req):
            sums = {m: float(r.get(m) or 0.0) for m in req.measures}
            out.append(
                Grp(
                    tuple(r.get(g) for g in group_by),
                    sums,
                    compute_kpis(sums, list(ALL_KPIS)),
                    int(r.get("_n_rows", 0)),
                )
            )
        return out

    def total(self, view_id: str, *, extra: dict[str, FilterDef] | None = None) -> Grp:
        return self.groups(view_id, (), extra=extra)[0]

    # ------------------------------------------------------------ severities from the rulebook
    def _rule(self, metric: str) -> Rule | None:
        return next((r for r in self.book.active() if r.metric == metric), None)

    def sev_rev(self, g: Grp) -> str:
        """Revenue B/(W) Plan as % of plan against the Diagnóstico rule (same threshold, bands and min_abs)."""
        r = self._rule("rev_bw_plan_pct")
        pct = pct_of(g.gap, g.plan)
        if r is None or pct is None or abs(g.gap) < r.min_abs or not r.threshold.crossed(pct):
            return "OK"
        return D.severity_for(r, pct)

    def low_rev(self, g: Grp) -> bool:
        """The % gap crosses the rule's threshold but |gap| is under its min_abs: "bajo materialidad", never OK."""
        r = self._rule("rev_bw_plan_pct")
        pct = pct_of(g.gap, g.plan)
        return r is not None and pct is not None and abs(g.gap) < r.min_abs and r.threshold.crossed(pct)

    def low_cci(self, g: Grp) -> bool:
        r = self._rule("cci_bw_plan_pp")
        pp = g.k("CCI% B/(W) Plan")
        return (
            r is not None and pp is not None and abs(pp * g.revenue) < r.min_abs and r.threshold.crossed(pp)
        )

    def sev_cci(self, g: Grp) -> str:
        r = self._rule("cci_bw_plan_pp")
        pp = g.k("CCI% B/(W) Plan")
        if r is None or pp is None or abs(pp * g.revenue) < r.min_abs or not r.threshold.crossed(pp):
            return "OK"
        return D.severity_for(r, pp)


# ---------------------------------------------------------------- Consulta-shaped components
def _cid(prefix: str, payload: Any) -> tuple[str, str]:
    h = stable_hash(payload)
    return f"{prefix}_{h[:10]}", h


def chart(kind: str, title: str, unit: str, series: list[dict[str, Any]]) -> dict[str, Any]:
    cid, h = _cid("ch", {"k": kind, "t": title, "s": series})
    return {
        "id": cid,
        "type": "chart",
        "kind": kind,
        "title": title,
        "unit": C.chart_unit(unit),
        "series": series,
        "source": {"tool": "lens", "args_hash": h},
    }


def points(rows: Iterable[tuple[str, float | None]], unit: str) -> list[dict[str, Any]]:
    nd = 6 if unit in ("ratio", "pp") else 2
    return [{"label": label, "value": round(x, nd)} for label, x in rows if x is not None]


def table(
    title: str,
    columns: list[dict[str, str]],
    rows: list[dict[str, Any]],
    total: dict[str, Any] | None = None,
    rows_total: int | None = None,
) -> dict[str, Any]:
    cid, h = _cid("tb", {"t": title, "c": columns, "r": [r["label"] for r in rows]})
    return {
        "id": cid,
        "type": "table",
        "title": title,
        "columns": columns,
        "rows": rows,
        "rows_total": len(rows) if rows_total is None else rows_total,
        "total": total or {},
        "source": {"tool": "lens", "args_hash": h},
    }


def kpi_component(
    label: str,
    value: dict[str, Any],
    unit: str,
    vs_plan: dict[str, Any] | None = None,
    vs_lfy: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cid, h = _cid("kp", {"l": label, "v": value, "p": vs_plan})
    return {
        "id": cid,
        "type": "kpi",
        "label": label,
        "value": value,
        "unit": unit,
        "vs_plan": vs_plan,
        "vs_lfy": vs_lfy,
        "source": {"tool": "lens", "args_hash": h},
    }


def alert_list(title: str, alerts: Sequence[Any]) -> dict[str, Any]:
    """Same shape as Consulta's alert component (tools.get_alerts)."""
    items = []
    for a in alerts:
        items.append(
            {
                "id": a.id,
                "rule": a.rule,
                "level": a.level,
                "path": C.fence_label(a.path),
                "severity": a.severity,
                "value": v(a.value, a.unit),
                "gap": v(a.gap_abs, a.unit),
                "contributors": [
                    {"label": C.fence_label(c.label), **v(c.contribution, c.unit or "k$")}
                    for c in a.contributors[:3]
                ],
                "action": C.fence_label(a.action, 300),
                "drill_link": a.drill_link,
            }
        )
    cid, h = _cid("al", {"t": title, "i": [i["id"] for i in items]})
    return {
        "id": cid,
        "type": "alert_list",
        "title": title,
        "alerts": items,
        "source": {"tool": "lens", "args_hash": h},
    }


def col(key: str, label: str, unit: str) -> dict[str, str]:
    return {"key": key, "label": label, "unit": unit}


def sort_worst(items: list[Any], key: Callable[[Any], float]) -> list[Any]:
    return sorted(items, key=lambda x: (key(x), str(getattr(x, "labels", ""))))
