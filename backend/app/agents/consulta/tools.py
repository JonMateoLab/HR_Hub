"""Read-only Consulta tools over the deterministic engine (called in-process; exposed over MCP by server.py).

Rules (PRD §4, TDS §7): aggregates only, max 200 rows, a unit on every value, non-additive columns refused,
never a full Book1 row. All figures are computed here, by the engine (kpis.compute_kpis on group SUMS);
the LLM only quotes them. Client / contract names are untrusted labels and are sanitised (fence_label).

TRACE: REQ FR-11, FR-13 (TDS §7); NFR-07; K-012, K-013, K-030, K-056; ADR-0006, ADR-0007
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import pandas as pd

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import client_alias_index, fold, load_semantic_layer, simplify_name
from app.agents.consulta.session import SessionRecorder, digest
from app.analysis.chart_titles import chart_title
from app.api import filters as F
from app.api import lenses as L
from app.api import nodes as N
from app.api.state import AppState, NoLoadError
from app.engine.kpis import BASE_MEASURES, KPI_BY_KEY, PORTFOLIO_COUNT, compute_kpis
from app.engine.views import ViewNode, resolve

Filters = dict[str, "str | list[str]"]
CHART_KINDS = ("bar", "line", "stacked_bar", "waterfall")
MAX_STACK = 6


def _measure_cols(fact: pd.DataFrame) -> list[str]:
    return [c for c in dict.fromkeys([*BASE_MEASURES, *C.extra_additive()]) if c in fact.columns]


def filter_alerts_by_level(items: list[Any], level: str) -> list[Any]:
    """`level` is the hierarchy level of the node (sub_cg, cluster...) OR the severity band (ALERTA / REVISAR): «solo las
    de severidad ALERTA» planned `level = ALERTA` and matched nothing («0 alertas ALERTA» with 25 of them, qset M15.T2)."""
    lv = str(level).strip().casefold()
    return [a for a in items if str(a.level).casefold() == lv or str(a.severity).casefold() == lv]


GILC_PY_COLUMN_KEYS = (
    "Rev GILC%",
    "Sales GILC%",
    "Rev GILC% (Missing Rev incl)",
)  # = app.api.nodes.GILC_PY_COLUMN
FUZZY_CLIENT_RATIO = (
    0.83  # below this there is no close match: the honest «no encuentro un cliente llamado X»
)
FUZZY_CLIENT_MARGIN = 0.05  # the best match must beat the second by this much (two look-alikes = ambiguous)


def _fuzzy_client(name: str, names: list[str]) -> str | None:
    """The one client of the close whose simplified name is a close match of `name` (typos: «Ferovial» = «GRUPO
    FERROVIAL, S.A»), or None when nothing is close enough or two are (a made-up name never resolves)."""
    import difflib

    target = simplify_name(name)
    if len(target) < 5:
        return None
    by_simple: dict[str, str] = {}
    for n in names:
        by_simple.setdefault(simplify_name(n), n)
    scored = sorted(
        ((difflib.SequenceMatcher(None, target, k).ratio(), k) for k in by_simple if k and k[0] == target[0]),
        reverse=True,
    )
    if not scored or scored[0][0] < FUZZY_CLIENT_RATIO:
        return None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < FUZZY_CLIENT_MARGIN:
        return None
    return by_simple[scored[0][1]]


class ConsultaTools:
    """Tool implementations. ``state`` is the AppState (current load); ``recorder`` logs every call."""

    def __init__(self, state: AppState, recorder: SessionRecorder | None = None):
        self.state = state
        self.rec = recorder or SessionRecorder()

    # ------------------------------------------------------------------ plumbing
    def _fact(self) -> pd.DataFrame:
        return self.state.current().fact

    def _meta(self) -> dict[str, Any]:
        d = self.state.current()
        return {"load_id": d.load_id, "period": d.period_label}

    def call(self, tool: str, **args: Any) -> dict[str, Any]:
        """Runs a tool, converts errors to {'error': ...} (never raises to the LLM), records the call."""
        fn = getattr(self, tool)
        try:
            result = fn(**args)
        except C.ToolError as e:
            result = {"error": str(e)}
        except NoLoadError as e:
            result = {"error": f"Sin datos cargados: {e}"}
        except (KeyError, LookupError) as e:
            result = {"error": f"No encontrado: {e}"}
        self.rec.record(tool, args, result)
        return result

    # ------------------------------------------------------------------ filtering / aggregation
    def _filtered(self, filters: Filters | None) -> pd.DataFrame:
        fact = self._fact()
        data = fact
        for dim_in, val in (filters or {}).items():
            vals = val if isinstance(val, list) else [val]
            if str(dim_in).casefold() in ("period", "periodo"):
                col = "Quarter" if (fact["Quarter"].astype("object") == vals[0]).any() else "Month"
            else:
                col = C.resolve_dimension(dim_in, set(fact.columns))
            vals = self._resolve_entity(col, vals)
            targets = {C.label_from_display(str(v)) for v in vals}
            keys = (
                data[col]
                .astype("object")
                .map(lambda x: None if x is None or pd.isna(x) else str(x).strip().casefold())
            )
            folded = {None if t is None else t.strip().casefold() for t in targets}
            mask = keys.isin({t for t in folded if t is not None})
            if None in folded:
                mask = mask | keys.isna()
            if not mask.any():
                if col in ("Month", "Quarter"):
                    raise C.ToolError(load_semantic_layer().time["other_period_answer"])
                raise C.ToolError(
                    f"Ninguna fila con {col} = {vals}. Usa list_values('{col}') para ver los valores."
                )
            data = data[mask]
        return data

    def _resolve_entity(self, col: str, vals: list[Any]) -> list[Any]:
        """Master Client names: accept curated + automatic aliases ('El Corte Inglés' -> canonical Book1 name)."""
        if col != load_semantic_layer().entities["master_client_l1"]["column"]:
            return vals
        names = [str(x) for x in self._fact()[col].dropna().unique()]
        idx = client_alias_index(names)
        canon = {fold(n) for n in names}
        out = []
        for v in vals:
            s = str(v)
            if fold(s) in canon:
                out.append(s)
            elif simplify_name(s) in idx or fold(s) in idx:
                out.append(idx.get(fold(s)) or idx[simplify_name(s)])
            elif (fuzzy := _fuzzy_client(s, names)) is not None:
                out.append(
                    fuzzy
                )  # «Ferovial», «Sanofy»: one clear near match of the close is the client named
            else:
                near = [n for n in names if fold(s) in fold(n)][:5]
                hint = f" ¿Quizá: {', '.join(C.fence_label(n) for n in near)}?" if near else ""
                raise C.ToolError(f"Cliente no encontrado: '{s}'.{hint}")
        return out

    def _sums(
        self, data: pd.DataFrame, group_cols: list[str]
    ) -> list[tuple[tuple[Any, ...], dict[str, float]]]:
        cols = _measure_cols(data)
        work = data[cols].copy()
        work[PORTFOLIO_COUNT] = data["Portfolio"].notna().astype("float64")
        cols = [*cols, PORTFOLIO_COUNT]
        if not group_cols:
            return [((), {c: float(work[c].sum()) for c in cols})]
        for i, g in enumerate(group_cols):
            work[f"__g{i}"] = data[g].astype("object").where(data[g].notna(), None)
        keys = [f"__g{i}" for i in range(len(group_cols))]
        grouped = work.groupby(keys, dropna=False, sort=False)[cols].sum()
        out = []
        for idx, row in zip(grouped.index, grouped.to_dict("records"), strict=True):
            idx = idx if isinstance(idx, tuple) else (idx,)
            out.append((tuple(None if pd.isna(v) else v for v in idx), {c: float(row[c]) for c in cols}))
        return out

    @staticmethod
    def _metric_value(m: C.Metric, sums: dict[str, float]) -> float | None:
        if m.kind == "additive":
            return float(sums.get(m.key, 0.0))
        if m.kind == "derived":
            return C.derived_value(m.key, sums)
        return compute_kpis(sums, [m.key])[m.key]

    def _group_dims(
        self, by: str | list[str], max_dims: int = 2, filters: Filters | None = None
    ) -> list[str]:
        names = [by] if isinstance(by, str) else list(by)
        if not names or len(names) > max_dims:
            raise C.ToolError(f"Indica entre 1 y {max_dims} dimensiones.")
        fact_cols = set(self._fact().columns)
        dims = [C.resolve_dimension(n, fact_cols, for_group=True) for n in names]
        C.check_grouping(dims, filters)
        return dims

    # ------------------------------------------------------------------ tools
    def list_dimensions(self) -> dict[str, Any]:
        """Dimensions (Book1 columns usable in filters / group_by), metrics with units, views and refused columns."""
        fact = self._fact()
        dims = [
            {"name": d, "distinct_values": int(fact[d].nunique(dropna=True))}
            for d in C.dimension_names()
            if d in fact.columns
        ]
        state = self.state
        views = [
            {
                "id": vid,
                "label": v.sheet
                + (f" · {resolve(v, state.defs).block}" if resolve(v, state.defs).block else ""),
            }
            for vid, v in state.defs.items()
        ]
        metrics = [
            {
                "name": m.key,
                "unit": C.to_display_value(0.0, m.unit)[1],
                "additive_columns": m.kind == "additive",
            }
            for m in C.metric_catalog().values()
        ]
        return {
            **self._meta(),
            "dimensions": dims,
            "metrics": metrics,
            "views": views,
            "lenses": list(L.load_lenses()),
            "refused": load_semantic_layer().refused(),
            "no_source": [{"topic": n.topic, "answer": n.answer} for n in load_semantic_layer().no_source],
            "time": load_semantic_layer().time,
        }

    def list_values(self, dimension: str, filter: str | None = None) -> dict[str, Any]:  # noqa: A002
        """Distinct values of one dimension (labels only), optional case-insensitive substring filter, max 200."""
        dim = C.resolve_dimension(dimension, set(self._fact().columns))
        vals = self._fact()[dim].astype("object")
        distinct = sorted(
            {C.fence_label(v) for v in vals.where(vals.notna(), None)},
            key=lambda s: (s == "(vacío)", s.casefold()),
        )
        if filter:
            f = filter.casefold()
            distinct = [v for v in distinct if f in v.casefold()]
        return {
            **self._meta(),
            "dimension": dim,
            "total": len(distinct),
            "truncated": len(distinct) > C.MAX_ROWS,
            "values": distinct[: C.MAX_ROWS],
        }

    def get_kpis(
        self,
        filters: Filters | None = None,
        group_by: str | list[str] | None = None,
        kpis: list[str] | None = None,
    ) -> dict[str, Any]:
        """KPIs on the SUMS of the filtered rows (K-013), total or grouped by 1-2 dimensions (max 200 rows)."""
        data = self._filtered(filters)
        gcols = self._group_dims(group_by, filters=filters) if group_by else []
        if kpis:
            ms = [C.resolve_metric(k) for k in kpis]
        elif gcols:
            ms = [C.metric_catalog()[k] for k in C.CORE_KPIS]
        else:
            ms = list(C.metric_catalog().values())
        rows = self._sums(data, gcols)
        out_rows = []
        for labels, sums in rows:
            vals = {m.key: C.value_obj(self._metric_value(m, sums), C.display_unit(m.key, m.unit)) for m in ms}
            out_rows.append((labels, sums, vals))
        res: dict[str, Any] = {**self._meta(), "filters": filters or {}, "row_count": int(len(data))}
        if not gcols:
            res["kpis"] = out_rows[0][2]
            return res
        key = "Revenue" if any(m.key == "Revenue" for m in ms) else ms[0].key
        out_rows.sort(key=lambda r: -(abs(r[2][key]["value"] or 0.0)))
        res.update(
            group_by=gcols,
            rows_total=len(out_rows),
            truncated=len(out_rows) > C.MAX_ROWS,
            rows=[
                {"group": {g: C.fence_label(lab) for g, lab in zip(gcols, labels, strict=True)}, "kpis": vals}
                for labels, _, vals in out_rows[: C.MAX_ROWS]
            ],
        )
        return res

    def top_contributors(
        self, metric: str, filters: Filters | None = None, by: str = "Sub-CG", n: int = 5, order: str = "desc"
    ) -> dict[str, Any]:
        """Top-n groups of dimension `by` ranked by `metric` (desc = largest first; asc = smallest/most negative first)."""
        m = C.resolve_metric(metric)
        if order not in ("desc", "asc"):
            raise C.ToolError("order debe ser 'desc' o 'asc'")
        n = max(1, min(int(n), 50))
        data = self._filtered(filters)
        (dim,) = self._group_dims(by, max_dims=1, filters=filters)
        scored = [
            (labels[0], v, sums)
            for labels, sums in self._sums(data, [dim])
            if (v := self._metric_value(m, sums)) is not None
        ]
        scored.sort(key=lambda r: (r[1] if order == "asc" else -r[1], str(r[0])))
        total_sums = self._sums(data, [])[0][1]
        total = self._metric_value(m, total_sums)
        additive = m.unit in ("k$", "k€")
        rows = []
        for i, (lab, v, _) in enumerate(scored[:n], 1):
            row: dict[str, Any] = {"rank": i, "label": C.fence_label(lab), **C.value_obj(v, C.display_unit(m.key, m.unit))}
            if additive and total:
                row["share_of_total_pct"] = round(v / total * 100, 2)
            rows.append(row)
        return {
            **self._meta(),
            "metric": m.key,
            "by": dim,
            "order": order,
            "filters": filters or {},
            "groups_total": len(scored),
            "total": C.value_obj(total, C.display_unit(m.key, m.unit)),
            "rows": rows,
        }

    def get_view(
        self, view_id: str, path: str | None = None, filters: dict[str, str] | None = None
    ) -> dict[str, Any]:
        """A PRD view node (as in the portal): its KPIs and its children's KPIs, max 200 rows, with a portal link."""
        state = self.state
        if view_id not in state.defs:
            raise C.ToolError(f"Vista desconocida: '{view_id}'. Vistas: {', '.join(sorted(state.defs))}")
        gf = F.parse_filters(None)
        for k, v in (filters or {}).items():
            if k not in F.FILTER_KEYS:
                raise C.ToolError(f"Filtro global desconocido: '{k}'. Válidos: {', '.join(F.FILTER_KEYS)}")
            gf[k] = str(v)
        root = state.view(view_id, gf)
        labels = N.decode_path(path)
        node = N.find_node(root, labels)
        if node is None:
            raise C.ToolError(
                f"Ruta no encontrada en '{view_id}': {path!r}. Llama a get_view sin path para ver los hijos."
            )
        vd = state.defs[view_id]
        cols = N.display_columns(vd, state.defs)

        def kp(n: ViewNode) -> dict[str, Any]:
            return {
                c.header: C.value_obj(n.kpis.get(c.kpi), C.kpi_unit(c.kpi)) for c in cols if c.kpi in n.kpis
            }

        kids = node.children
        link = f"/explore/{view_id}" + (
            f"?path={quote(N.SEP.join(N.BLANK if x is None else str(x) for x in labels))}" if labels else ""
        )
        rv = resolve(vd, state.defs)
        return {
            **self._meta(),
            "view_id": view_id,
            "sheet": vd.sheet,
            "levels": rv.row_captions or rv.rows,
            "path": [C.fence_label(x) for x in labels],
            "node_label": C.fence_label(node.label) if node.path else "Total",
            "kpis": kp(node),
            "children_total": len(kids),
            "truncated": len(kids) > C.MAX_ROWS,
            "children": [{"label": C.fence_label(c.label), "kpis": kp(c)} for c in kids[: C.MAX_ROWS]],
            "link": link,
        }

    def get_alerts(self, level: str | None = None, lens: str | None = None) -> dict[str, Any]:
        """Diagnóstico alerts (rule-based, deterministic), optionally by level or lens; max 200."""
        state = self.state
        if lens:
            if lens not in L.load_lenses():
                raise C.ToolError(f"Lente desconocida: '{lens}'. Lentes: {', '.join(L.load_lenses())}")
            items = L.build_lens(state, lens, {}).alerts
        else:
            items = L.all_alerts(state, {})
        if level:
            items = filter_alerts_by_level(items, level)
        return self.alerts_payload(items, level=level, lens=lens)

    def alerts_payload(
        self, items: list[Any], level: str | None = None, lens: str | None = None, scope: str | None = None
    ) -> dict[str, Any]:
        """The `get_alerts` result for ANY list of engine alerts (a lens, a Responsable block, a filtered perimeter):
        the same shape, so the pipeline's analyzer and the alert_list component do not care where they come from."""
        out = []
        for a in items[: C.MAX_ROWS]:
            out.append(
                {
                    "rule": a.rule,
                    "level": a.level,
                    "path": C.fence_label(a.path),
                    "severity": a.severity,
                    "value": C.value_obj(a.value, a.unit),
                    "gap_vs_threshold": C.value_obj(a.gap_abs, a.unit),
                    "top_contributors": [
                        {"label": C.fence_label(c.label), **C.value_obj(c.contribution, c.unit or "k$")}
                        for c in a.contributors[:3]
                    ],
                    "action": C.fence_label(a.action, 300),
                    "link": a.drill_link,
                }
            )
        args = {"level": level, "lens": lens, **({"scope": scope} if scope else {})}
        ah = digest(args)
        comp = {
            "id": f"al_{ah[:10]}",
            "type": "alert_list",
            "title": "Alertas"
            + (f" · {scope}" if scope else "")
            + (f" · {lens}" if lens else "")
            + (f" · {level}" if level else ""),
            "alerts": [
                {
                    "id": a.id,
                    "rule": o["rule"],
                    "level": o["level"],
                    "path": o["path"],
                    "severity": o["severity"],
                    "value": o["value"],
                    "gap": o["gap_vs_threshold"],
                    "contributors": o["top_contributors"],
                    "action": o["action"],
                    "drill_link": o["link"],
                }
                for a, o in zip(items[: C.MAX_ROWS], out, strict=True)
            ],
            "source": {"tool": "get_alerts", "args_hash": ah},
        }
        self.rec.register_component(comp)
        return {
            **self._meta(),
            "count_total": len(items),
            "truncated": len(items) > C.MAX_ROWS,
            "alerts": out,
            "component_id": comp["id"],
            "component": comp,
            "usage": self._usage(comp),
        }

    def get_data_quality(self) -> dict[str, Any]:
        """Data-quality findings of the current load (ingest DQ report): unmapped rows (0) per dimension and their impact."""
        from app.api.quality import build_issues

        dq = self.state.current().dq
        issues = build_issues(dq)
        return {
            **self._meta(),
            "issues": [
                {
                    "type": i.type,
                    "title": C.fence_label(i.title, 120),
                    "detail": C.fence_label(i.detail, 400),
                    "rows": i.count,
                    "impact": None
                    if i.impact is None
                    else {
                        "sales": C.value_obj(i.impact.sales, "k$"),
                        "revenue": C.value_obj(i.impact.revenue, "k$"),
                        "plan": C.value_obj(i.impact.plan, "k$"),
                    },
                }
                for i in issues[: C.MAX_ROWS]
            ],
            "unmapped": [
                {
                    "dimension": e["dimension"],
                    "rows_with_0": e["rows_zero"],
                    "sales_plan": C.value_obj(e["impact_zero"]["Sales Plan"], "k$"),
                    "revenue": C.value_obj(e["impact_zero"]["Revenue"], "k$"),
                }
                for e in dq.get("empty_dimensions", [])
            ],
        }

    def explain_kpi(self, name: str) -> dict[str, Any]:
        """Definition of a KPI: unit, literal formula (K-012), inputs with currency, additivity."""
        m = C.resolve_metric(name)
        if m.kind == "additive":
            return {
                "name": m.key,
                "unit": m.unit,
                "formula": f"suma de la columna Book1 '{m.key}'",
                "additive": True,
            }
        spec = KPI_BY_KEY[m.key]
        from app.engine.kpis import COLUMN_CURRENCY

        return {
            "name": m.key,
            "unit": C.to_display_value(0.0, spec.unit)[1],
            "formula": C.kpi_formula(m.key) or f"suma de '{spec.inputs[0]}'",
            "inputs": [{"column": c, "currency": COLUMN_CURRENCY.get(c, "n/d")} for c in spec.inputs],
            "additive": spec.unit in ("k$", "k€", "count"),
            "note": spec.note or None,
            "rule": "Los ratios se calculan sobre las SUMAS del grupo, nunca promediando ratios (K-013). k$ y k€ no se mezclan (K-030).",
        }

    # ------------------------------------------------------------------ charts (FR-13, ADR-0007)
    def make_chart(
        self,
        kind: str,
        metric: str,
        filters: Filters | None = None,
        by: str | list[str] = "Sub-CG",
        n: int | None = None,
    ) -> dict[str, Any]:
        """Engine-built ChartSpec registered under an id. kinds: bar | line | stacked_bar | waterfall."""
        if kind not in CHART_KINDS:
            raise C.ToolError(f"kind debe ser uno de {', '.join(CHART_KINDS)}")
        m = C.resolve_metric(metric)
        if kind in ("stacked_bar", "waterfall") and m.unit not in ("k$", "k€"):
            raise C.ToolError(f"'{kind}' solo admite métricas aditivas en k$/k€; '{m.key}' es {m.unit}.")
        data = self._filtered(filters)
        dims = self._group_dims(by, max_dims=2 if kind == "stacked_bar" else 1, filters=filters)
        if kind == "stacked_bar" and len(dims) != 2:
            raise C.ToolError("stacked_bar necesita by=[dimensión_eje, dimensión_pila]")
        limit = max(1, min(int(n), 50)) if n else (24 if kind == "line" else 10)
        series = self._series(kind, m, data, dims, limit)
        args = {"kind": kind, "metric": m.key, "filters": filters or {}, "by": dims, "n": limit}
        ah = digest(args)
        title = chart_title(m.key, dims, suffix=" (desviación)" if kind == "waterfall" else "")
        spec = {
            "id": f"ch_{ah[:10]}",
            "type": "chart",
            "kind": kind,
            "title": title,
            "unit": C.chart_unit(m.unit),
            "series": series,
            "source": {"tool": "make_chart", "args_hash": ah},
        }
        self.rec.register_component(spec)
        show_unit = C.to_display_value(0.0, m.unit)[1]
        return {
            **self._meta(),
            "component_id": spec["id"],
            "title": title,
            "unit": show_unit,
            "series": [
                {
                    "name": s["name"],
                    "points": [{"label": p["label"], **C.value_obj(p["value"], m.unit)} for p in s["points"]],
                }
                for s in series
            ],
            "component": spec,
            "usage": f'Inserta en la respuesta un bloque ```ui {{"id": "{spec["id"]}"}}```',
        }

    def _series(
        self, kind: str, m: C.Metric, data: pd.DataFrame, dims: list[str], limit: int
    ) -> list[dict[str, Any]]:
        def scored(group_cols: list[str]) -> list[tuple[tuple[Any, ...], float]]:
            return [
                (lab, v)
                for lab, s in self._sums(data, group_cols)
                if (v := self._metric_value(m, s)) is not None
            ]

        def lab(x: Any) -> str:
            return C.fence_label(x)

        def rnd(v: float) -> float:
            return round(v, 6 if m.unit in ("ratio", "pp") else 2)

        if kind == "line":
            pts = scored(dims)
            if dims[0] not in ("Month", "Quarter"):
                pts.sort(key=lambda r: str(r[0][0]).casefold())
            return [
                {"name": m.key, "points": [{"label": lab(k[0]), "value": rnd(v)} for k, v in pts[:limit]]}
            ]
        if kind == "bar":
            pts = sorted(scored(dims), key=lambda r: -r[1])
            return [
                {"name": m.key, "points": [{"label": lab(k[0]), "value": rnd(v)} for k, v in pts[:limit]]}
            ]
        if kind == "waterfall":
            pts = sorted(scored(dims), key=lambda r: -abs(r[1]))[:limit]
            total = self._metric_value(m, self._sums(data, [])[0][1]) or 0.0
            points = [{"label": lab(k[0]), "value": rnd(v)} for k, v in pts]
            rest = total - sum(v for _, v in pts)
            if abs(rest) > 0.005:
                points.append({"label": "Otros", "value": rnd(rest)})
            points.append({"label": "Total", "value": rnd(total)})
            return [{"name": m.key, "points": points}]
        # stacked_bar: dims = [axis, stack]
        cells = {(k[0], k[1]): v for k, v in scored(dims)}
        axis_tot: dict[Any, float] = {}
        stack_tot: dict[Any, float] = {}
        for (a, s), v in cells.items():
            axis_tot[a] = axis_tot.get(a, 0.0) + v
            stack_tot[s] = stack_tot.get(s, 0.0) + v
        axes = sorted(axis_tot, key=lambda a: -abs(axis_tot[a]))[:limit]
        stacks = sorted(stack_tot, key=lambda s: -abs(stack_tot[s]))
        keep, other = stacks[:MAX_STACK], stacks[MAX_STACK:]
        out = [
            {
                "name": lab(s),
                "points": [{"label": lab(a), "value": rnd(cells.get((a, s), 0.0))} for a in axes],
            }
            for s in keep
        ]
        if other:
            out.append(
                {
                    "name": "Otros",
                    "points": [
                        {"label": lab(a), "value": rnd(sum(cells.get((a, s), 0.0) for s in other))}
                        for a in axes
                    ],
                }
            )
        return out

    # ------------------------------------------------------------------ tables and KPI cards (A2UI-style)
    def _component(
        self, prefix: str, tool: str, args: dict[str, Any], body: dict[str, Any]
    ) -> dict[str, Any]:
        ah = digest(args)
        spec = {"id": f"{prefix}_{ah[:10]}", **body, "source": {"tool": tool, "args_hash": ah}}
        self.rec.register_component(spec)
        return spec

    def _drill_link(self, dim: str, label: Any, filters: Filters | None) -> str | None:
        if filters:
            return None
        for vid, v in self.state.defs.items():
            if v.rows and v.rows[0] == dim and not v.source_view:
                return f"/explore/{vid}?path={quote(N.BLANK if label is None else str(label))}"
        return None

    def make_table(
        self,
        view_or_query: str = "query",
        columns: list[str] | None = None,
        filters: Filters | None = None,
        group_by: str | list[str] | None = None,
        n: int = 20,
        path: str | None = None,
    ) -> dict[str, Any]:
        """Engine-built table component. 'query' = KPIs grouped by `group_by`; a view id = children of `path`."""
        n = max(1, min(int(n), C.MAX_ROWS))
        if view_or_query != "query":
            return self._table_from_view(view_or_query, columns, filters, path, n)
        if not group_by:
            raise C.ToolError("make_table('query') necesita group_by")
        data = self._filtered(filters)
        gcols = self._group_dims(group_by, filters=filters)
        ms = (
            [C.resolve_metric(c) for c in columns]
            if columns
            else [C.metric_catalog()[k] for k in C.CORE_KPIS]
        )
        scored = []
        for labels, sums in self._sums(data, gcols):
            scored.append((labels, {m.key: self._metric_value(m, sums) for m in ms}))
        scored.sort(key=lambda r: -abs(r[1][ms[0].key] or 0.0))
        total_sums = self._sums(data, [])[0][1]
        rows = []
        for labels, vals in scored[:n]:
            lab = " · ".join(C.fence_label(x) for x in labels)
            rows.append(
                {
                    "label": lab,
                    "path": N.SEP.join(N.BLANK if x is None else str(x) for x in labels),
                    "values": {m.key: C.value_obj(vals[m.key], m.unit) for m in ms},
                    "drill_link": self._drill_link(gcols[0], labels[0], filters) if len(gcols) == 1 else None,
                }
            )
        body = {
            "type": "table",
            "title": f"{', '.join(m.key for m in ms[:3])}{'…' if len(ms) > 3 else ''} por {' / '.join(gcols)}",
            "columns": [
                {"key": m.key, "label": m.key, "unit": C.to_display_value(0.0, m.unit)[1]} for m in ms
            ],
            "rows": rows,
            "rows_total": len(scored),
            "total": {m.key: C.value_obj(self._metric_value(m, total_sums), m.unit) for m in ms},
        }
        args = {"q": "query", "columns": [m.key for m in ms], "filters": filters or {}, "by": gcols, "n": n}
        spec = self._component("tb", "make_table", args, body)
        return {**self._meta(), "component_id": spec["id"], "component": spec, "usage": self._usage(spec)}

    def _table_from_view(
        self,
        view_id: str,
        columns: list[str] | None,
        filters: dict[str, str] | None,
        path: str | None,
        n: int,
    ) -> dict[str, Any]:
        v = self.get_view(
            view_id, path, filters
        )  # validates view / filters / path; same engine nodes as the portal
        state = self.state
        gf = {k: str(x) for k, x in (filters or {}).items()}
        root = state.view(view_id, gf)
        labels = N.decode_path(path)
        node = N.find_node(root, labels)
        assert node is not None
        cols = N.display_columns(state.defs[view_id], state.defs)
        if columns:
            wanted = {fold(c) for c in columns}
            sel = [c for c in cols if fold(c.header) in wanted or fold(c.kpi) in wanted]
            if not sel:
                raise C.ToolError(
                    f"Ninguna columna válida en {columns}. Columnas de la vista: {', '.join(c.header for c in cols)}"
                )
            cols = sel

        def vals(nd: ViewNode) -> dict[str, Any]:
            return {
                c.header: C.value_obj(nd.kpis.get(c.kpi), C.kpi_unit(c.kpi)) for c in cols if c.kpi in nd.kpis
            }

        rows = []
        for ch in node.children[:n]:
            lp = (*labels, ch.label)
            rows.append(
                {
                    "label": C.fence_label(ch.label),
                    "path": N.SEP.join(N.BLANK if x is None else str(x) for x in lp),
                    "values": vals(ch),
                    "drill_link": f"/explore/{view_id}?path={quote(N.SEP.join(N.BLANK if x is None else str(x) for x in lp))}",
                }
            )
        body = {
            "type": "table",
            "title": f"{v['sheet']}" + (f" · {' › '.join(v['path'])}" if v["path"] else ""),
            "columns": [
                {"key": c.header, "label": c.header, "unit": C.to_display_value(0.0, C.kpi_unit(c.kpi))[1]}
                for c in cols
            ],
            "rows": rows,
            "rows_total": len(node.children),
            "total": vals(node),
        }
        args = {"q": view_id, "columns": [c.header for c in cols], "filters": gf, "path": path, "n": n}
        spec = self._component("tb", "make_table", args, body)
        return {**self._meta(), "component_id": spec["id"], "component": spec, "usage": self._usage(spec)}

    @staticmethod
    def _usage(spec: dict[str, Any]) -> str:
        return f'Inserta en la respuesta un bloque ```ui {{"id": "{spec["id"]}"}}```'

    def make_kpi(self, metric: str, filters: Filters | None = None) -> dict[str, Any]:
        """Engine-built KPI card: value + variation vs plan (B/(W)) and vs LFY (GILC, k€) where the PRD defines them."""
        m = C.resolve_metric(metric)
        data = self._filtered(filters)
        sums = self._sums(data, [])[0][1]
        val = self._metric_value(m, sums)
        vs_plan = vs_lfy = None
        if m.key in GILC_PY_COLUMN_KEYS:
            from app.api.nodes import (  # lazy: the API layer imports this module
                GILC_PY_COLUMN,
                gilc_significance,
            )

            if not gilc_significance(val, float(sums.get(GILC_PY_COLUMN[m.key], 0.0) or 0.0)):
                val = (
                    None  # «no significativo» on a negligible prior-year base (qset S048), never «7.697,80 %»
                )
        if m.key in ("Revenue", "Sales"):
            bw = compute_kpis(sums, [f"{m.key} B/(W) Plan"])[f"{m.key} B/(W) Plan"]
            plan = (val or 0.0) - (bw or 0.0)
            vs_plan = {
                "abs": C.value_obj(bw, "k$"),
                "pct": C.value_obj(bw / plan if bw is not None and plan > 0 else None, "ratio"),
            }
            pre = "Revenue" if m.key == "Revenue" else "Sales"
            gk = "Rev GILC%" if m.key == "Revenue" else "Sales GILC%"
            from app.api.nodes import gilc_significance  # lazy: the API layer imports this module

            gilc = compute_kpis(sums, [gk])[gk]
            py = float(sums.get(f"{pre} Prior Year", 0.0) or 0.0)
            vs_lfy = {
                "abs": C.value_obj(
                    sums.get(f"{pre} Restated", 0.0) - sums.get(f"{pre} Prior Year", 0.0), "k€"
                ),
                # the same significance rule as the lenses and the text (gilc_max_abs / gilc_min_py): a GILC on a ~0
                # base is «no significativo», never «30.045.860,62 %» in the card (bank baseline CT-18)
                "pct": C.value_obj(gilc if gilc_significance(gilc, py) else None, "ratio"),
                "basis": "GILC en k€ (Restated vs Prior Year)",
            }
        elif m.key == "CCI%":
            k = compute_kpis(sums, ["CCI% B/(W) Plan", "CCI% B/(W) LFY"])
            vs_plan = {"abs": C.value_obj(k["CCI% B/(W) Plan"], "pp"), "pct": None}
            vs_lfy = {"abs": C.value_obj(k["CCI% B/(W) LFY"], "pp"), "pct": None, "basis": "pp vs LFY"}
        body = {
            "type": "kpi",
            "label": m.key
            + (f" · {', '.join(f'{k}={v}' for k, v in (filters or {}).items())}" if filters else ""),
            "value": C.value_obj(val, m.unit),
            "unit": C.to_display_value(0.0, m.unit)[1],
            "vs_plan": vs_plan,
            "vs_lfy": vs_lfy,
        }
        spec = self._component("kp", "make_kpi", {"metric": m.key, "filters": filters or {}}, body)
        return {**self._meta(), "component_id": spec["id"], "component": spec, "usage": self._usage(spec)}
