"""ComponentFactory of Consulta v2: same component shapes as v1 (tools.py), built from the pipeline's evidence.

  kpi / table / alert_list -> the v1 builders (`ConsultaTools.make_kpi` / `make_table` / the alert component of
  `get_alerts`): identical shapes, so the portal renders them unchanged.
  bar / waterfall / stacked_bar / line -> native ChartSpec ({id, type:"chart", kind, title, unit, series, source})
  built from finding data, so a chart cannot disagree with the facts the writer quotes.

Waterfall points carry `role` ("start" | "delta" | "end"): Plan and Real are absolute bars, the rest are deltas.

TRACE: REQ FR-13 (TDS §7); ADR-0007, ADR-0010, ADR-0025
"""

from __future__ import annotations

from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.tools import MAX_STACK, ConsultaTools
from app.analysis.chart_titles import chart_title, measure_label
from app.analysis.contracts import Component, Evidence, Finding, Plan, stable_hash
from app.analysis.requester import Gathered
from app.analysis.visual_policy import Rule
from app.api import nodes as N


class ToolsComponentFactory:
    def __init__(self, tools: ConsultaTools, gathered: Gathered):
        self.tools = tools
        self.g = gathered

    def build(self, rule: Rule, plan: Plan, finding: Finding, evidence: Evidence) -> Component | None:
        t = rule.component.type
        if t == "kpi":
            return self._kpi(finding)
        if t == "table":
            return self._table(finding)
        if t == "alert_list":
            src = self.g.side.get("actions") if plan.intent == "acciones" else self.g.side.get("alerts")
            comp = (src or {}).get("component")
            return comp if isinstance(comp, dict) else None
        if t == "chart":
            return self._chart(rule, finding, evidence)
        return None

    def requested_chart(self, findings: list[Finding]) -> Component | None:
        """The bar chart of the first comparison / ranking the policy answered with a table although the user asked for a
        chart (a table lists the groups, the chart is what they asked for)."""
        for f in findings:
            if (
                f.kind in ("comparison", "ranking")
                and f.data.get("role") != "spread"
                and len(f.data.get("points") or []) >= 2
            ):
                return self._bar(f, None)
        return None

    # ------------------------------------------------------------ v1 builders
    def _filters(self) -> dict[str, Any]:
        res = self.g.results.get("main")
        return dict(res.request.filters) if res else {}

    def _kpi(self, f: Finding) -> Component | None:
        metric = f.data["metric"]
        if C.is_derived(metric):  # per-group derived ratio: no KPI card (the engine's list is in the text)
            return None
        filters = self._filters()
        single = f.data.get("single_group")
        if (
            single
        ):  # ranking / comparison that shows one group: its card (value + variation), not a 1-point chart
            filters = {**filters, **single}
            for suffix in (" B/(W) Plan", " B/(W) LFY"):
                if metric.endswith(suffix) and metric[: -len(suffix)] in ("Revenue", "Sales", "CCI%"):
                    metric = metric[: -len(suffix)]
        out = self.tools.call("make_kpi", metric=metric, filters=filters or None)
        return out.get("component")

    def _table(self, f: Finding) -> Component | None:
        if f.kind == "causes":
            return self._causes_table(f)
        if f.kind == "actions":
            return self._clients_table(f)
        res = self.g.results["main"]
        out = self.tools.call(
            "make_table",
            view_or_query="query",
            columns=list(res.request.metrics),
            filters=self._filters() or None,
            group_by=list(res.request.group_by),
            n=C.MAX_ROWS
            if (f.kind == "comparison" and f.data.get("points"))
            or (f.kind == "ranking" and "metrics" in f.data)
            else int(f.data.get("shown") or 12),
        )
        comp = out.get("component")
        if comp is not None and f.kind == "comparison" and f.data.get("points"):
            comp = self._as_listed(comp, f)  # the table shows what the sentence lists (qset S057)
        elif comp is not None and f.kind == "ranking" and "metrics" in f.data:
            comp = self._as_analyzed(comp, res)
        return comp

    @staticmethod
    def _as_analyzed(comp: Component, res: Any) -> Component:
        """A detail table holds the analyzer's groups, in its order. make_table ranks every group of the perimeter
        (a client with only EAC rows included) and cut at the analyzer's count, so it dropped a client with a real
        deviation and kept an empty one («por cuenta en Portugal», ISSUE-034). Labels match trimmed: the store keeps
        «Consumer » with its trailing space, the table's path does not (bank MM-06)."""
        gcols = list(res.request.group_by)
        paths = [
            N.SEP.join(N.BLANK if r.group.get(g) is None else str(r.group[g]).strip() for g in gcols)
            for r in res.rows
        ]
        by_path = {N.SEP.join(x.strip() for x in r["path"].split(N.SEP)): r for r in comp["rows"]}
        rows = [by_path[p] for p in paths if p in by_path]
        comp = {
            **comp,
            "rows": rows,
            "rows_total": res.rows_total,
        }  # a group it cannot show stays counted: no silent drop
        h = stable_hash({"tag": "analyzed", "rows": paths, "base": comp["id"]})
        comp["id"] = f"tb_{h[:10]}"
        comp["source"] = {**comp.get("source", {}), "args_hash": h}
        return comp

    @staticmethod
    def _as_listed(comp: Component, f: Finding) -> Component:
        """A comparison's table holds the groups its sentence lists, in its order: the engine's materiality floor and
        plausibility already dropped the tiny-base rows («66.895,24 %» of a client with 0,8 k$ of Revenue, qset S057), and
        `rows_total` counts the material groups, not the 432 of the query."""
        by_label = {r["label"]: r for r in comp["rows"]}
        rows = [by_label[p["label"]] for p in f.data["points"] if p["label"] in by_label]
        if not rows:
            return comp
        comp = {**comp, "rows": rows, "rows_total": max(int(f.data.get("material_total") or 0), len(rows))}
        h = stable_hash({"tag": "listed", "rows": [r["label"] for r in rows], "base": comp["id"]})
        comp["id"] = f"tb_{h[:10]}"
        comp["source"] = {**comp.get("source", {}), "args_hash": h}
        return comp

    # ------------------------------------------------------------ native charts
    def _chart(self, rule: Rule, f: Finding, evidence: Evidence) -> Component | None:
        kind = rule.component.kind
        by_id = evidence.by_id()
        if kind == "waterfall":
            return self._waterfall(f, by_id)
        if kind == "bar":
            return self._bar(f, rule.component.order)
        if kind == "stacked_bar":
            return self._stacked(f)
        if kind == "line":
            return self._spec(
                "line",
                f"{measure_label(f.data['metric'])} por periodo",
                f.data["unit"],
                [{"name": f.data["metric"], "points": f.data["points"]}],
                f,
            )
        return None

    def _spec(self, kind: str, title: str, unit: str, series: list[dict[str, Any]], f: Finding) -> Component:
        h = stable_hash({"kind": kind, "title": title, "series": series, "finding": f.id})
        return {
            "id": f"ch_{h[:10]}",
            "type": "chart",
            "kind": kind,
            "title": title,
            "unit": C.chart_unit(unit),
            "series": series,
            "source": {"tool": "visualizer", "args_hash": h},
        }

    def _res_unit(self, metric: str) -> str:
        return self.g.results["main"].units[metric]

    def _bar(self, f: Finding, order: str | None) -> Component:
        m = f.data["metric"]
        res = self.g.results["main"]
        pts = list(f.data["points"])
        if order == "asc":
            pts.sort(key=lambda p: p["value"])
        return self._spec(
            "bar",
            chart_title(m, list(res.request.group_by)),
            self._res_unit(m),
            [{"name": m, "points": pts}],
            f,
        )

    def _stacked(self, f: Finding) -> Component:
        m = f.data["metric"]
        res = self.g.results["main"]
        groups = f.data["groups"]
        keep, other = groups[:MAX_STACK], groups[MAX_STACK:]
        series = [{"name": g["label"], "points": [{"label": m, "value": g["value"]}]} for g in keep]
        if other:
            series.append(
                {"name": "Otros", "points": [{"label": m, "value": round(sum(g["value"] for g in other), 2)}]}
            )
        return self._spec(
            "stacked_bar",
            chart_title(
                m,
                list(res.request.group_by)
                or (["Quarter"] if self.g.plan.derive == "backlog_trimestres" else []),
                prefix="Composición de ",
            ),
            self._res_unit(m),
            series,
            f,
        )

    def _waterfall(self, f: Finding, facts: dict[str, Any]) -> Component:
        pts = []
        for s in f.data["steps"]:
            v = facts[s["fact"]].value
            pts.append({"label": s["label"], "value": v, "role": s["role"]})
        base = f.data["base"]
        return self._spec(
            "waterfall", f"{base}: puente Plan → Real", "k$", [{"name": base, "points": pts}], f
        )

    # ------------------------------------------------------------ tables built from analyzer findings (g18)
    def _causes_table(self, f: Finding) -> Component:
        rows = [
            {
                "label": r["label"],
                "path": r["label"],
                "values": {
                    k: {"value": r[k]["value"], "unit": r[k]["unit"], "display": r[k]["display"]}
                    for k in ("real", "plan", "gap")
                },
                "drill_link": None,
            }
            for r in f.data["rows"]
        ]
        body = {
            "type": "table", "title": "Causas de la desviación vs plan: real, plan y desviación",
            "columns": [{"key": "real", "label": "Real", "unit": ""}, {"key": "plan", "label": "Plan", "unit": ""}, {"key": "gap", "label": "Desviación", "unit": ""}],
            "rows": rows, "rows_total": len(rows),
        }  # fmt: skip
        return self._table_component(body, "causes")

    def _clients_table(self, f: Finding) -> Component:
        rows = [
            {"label": c["label"], "path": c["label"],
             "values": {"gap": {"value": c.get("gap_value"), "unit": "k$", "display": c["gap"]}}, "drill_link": None}
            for c in f.data["clients"]
        ]  # fmt: skip
        body = {
            "type": "table", "title": "Clientes con mayor desviación de Revenue vs plan",
            "columns": [{"key": "gap", "label": "Revenue B/(W) Plan", "unit": "k$"}],
            "rows": rows, "rows_total": len(rows),
        }  # fmt: skip
        return self._table_component(body, "clients")

    @staticmethod
    def _table_component(body: dict[str, Any], tag: str) -> Component:
        h = stable_hash({"tag": tag, "body": body})
        return {"id": f"tb_{h[:10]}", **body, "source": {"tool": "visualizer", "args_hash": h}}
