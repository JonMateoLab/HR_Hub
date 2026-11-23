"""EngineDataAccess: `DataAccess` over the current engine (AppState + ConsultaTools helpers).

Interim adapter until `FinancialsRepository.aggregate()` lands (ADR-0024). It implements the same request
shape, so the swap is local to this file. Sums and ratios come from `ConsultaTools._sums/_metric_value`
(kpis.compute_kpis on group SUMS, K-013): the numbers are the v1 numbers.

TRACE: REQ FR-11 (TDS §7); K-013; ADR-0024, ADR-0025
"""

from __future__ import annotations

from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.tools import ConsultaTools, filter_alerts_by_level
from app.agents.consulta.v2 import blocks as B
from app.analysis.contracts import AggregateRequest, AggregateResult, AggregateRow, Filters, stable_hash
from app.analysis.data_access import DataError
from app.api.state import AppState, NoLoadError
from app.engine.kpis import KPI_BY_KEY, PORTFOLIO_COUNT
from app.semantic.errors import SemanticError

MAX_GROUPS = 500


class EngineDataAccess:
    def __init__(self, tools: ConsultaTools):
        self.tools = tools
        self.state: AppState = tools.state

    # ------------------------------------------------------------ load info
    @property
    def load_id(self) -> str:
        return self.state.current().load_id

    @property
    def period_label(self) -> str:
        return self.state.current().period_label

    def period_tokens(self) -> set[str]:
        d = self.state.current()
        p = d.manifest.get("period") or {}
        toks = {fold(str(x)) for x in (p.get("month"), d.meta.get("fy"), p.get("quarter")) if x}
        month = fold(str(p.get("month") or ""))
        if month == "sep":
            toks |= {"september", "septiembre"}
        return toks

    def dimension_values(self, dim: str, limit: int = 40) -> list[str]:
        """Distinct labels of a dimension (fenced), for the planner vocabulary."""
        col = self.tools._fact()[dim].astype("object")
        vals = sorted({C.fence_label(v) for v in col.where(col.notna(), None)}, key=str.casefold)
        return vals[:limit]

    def missing_rows(self) -> list[Any]:
        """Missing Rev rows (Book1 + the tracking fields), the page's own list: Consulta answers recoverability from it."""
        from app.api import missing_rev as MR

        st = self.state
        d = st.current()
        return MR.list_rows(st.repo, d.load_id, d.period_key, st.tracking_db, st.defs)

    def periods_available(self) -> int:
        return 1

    def parallel_sub_inds(self) -> list[str]:
        """Sub-Ind values owned by no Responsable block (cuentas paralelas, K-078), derived from the load."""
        from app.api import parallel_accounts  # lazy: pulls the API schemas

        return parallel_accounts.derive(self.state.current())

    # ------------------------------------------------------------ filters
    def canonical_filters(self, filters: Filters) -> Filters:
        out: Filters = {}
        for dim_in, val in (filters or {}).items():
            try:
                if fold(str(dim_in)) in ("period", "periodo"):
                    continue  # period is handled by the planner contract, not as a row filter
                dim = C.resolve_dimension(dim_in, set(self.tools._fact().columns))
                vals = val if isinstance(val, list) else [val]
                vals = self.tools._resolve_entity(dim, [str(v) for v in vals])
                col = self.tools._fact()[dim].astype("object")
                existing = {
                    str(x).strip().casefold(): str(x).strip() for x in col.dropna().unique()
                }  # canonical casing
                canon = []
                for v in vals:
                    key = C.label_from_display(str(v))
                    if key is None:
                        canon.append("(vacío)")
                        continue
                    hit = existing.get(key.strip().casefold())
                    if hit is None:
                        sample = ", ".join(sorted(existing)[:12])
                        raise DataError(f"Ninguna fila con {dim} = '{v}'. Valores de ejemplo: {sample}")
                    canon.append(hit)
                out[dim] = canon if isinstance(val, list) else canon[0]
            except C.ToolError as e:
                raise DataError(str(e)) from e
        return out

    # ------------------------------------------------------------ aggregate
    def _needed_columns(self, metrics: list[C.Metric]) -> list[str] | None:
        """Book1 measures the repository must sum for these metrics (None -> a pseudo-measure needs the legacy path)."""
        cols: list[str] = []
        for m in metrics:
            if m.kind == "derived":
                ins = list(C.DERIVED_INPUTS[m.key])
            else:
                ins = [m.key] if m.kind == "additive" else list(KPI_BY_KEY[m.key].inputs)
            if PORTFOLIO_COUNT in ins:
                return None
            cols += ins
        return list(dict.fromkeys(cols))

    def _repo_request(self, req: AggregateRequest, cols: list[str], gcols: list[str]) -> dict[str, Any]:
        filt: dict[str, Any] = {}
        for dim, val in req.filters.items():
            vals = val if isinstance(val, list) else [val]
            filt[dim] = {"include": [C.label_from_display(str(v)) for v in vals]}
        return {"measures": cols, "group_by": gcols, "filters": filt, "match": "raw"}

    def _sum_groups(
        self, req: AggregateRequest, metrics: list[C.Metric], gcols: list[str]
    ) -> tuple[list[tuple[tuple[Any, ...], dict[str, float]]], dict[str, float], int]:
        """(grouped sums, total sums, Book1 rows) via FinancialsRepository.aggregate (ADR-0024).
        Only the PORTFOLIO_COUNT pseudo-measure (count of non-blank Portfolio, not a Book1 column) uses the
        legacy in-memory path; no Consulta metric requested by the planner needs it today."""
        cols = self._needed_columns(metrics)
        t = self.tools
        if cols is None:
            data = t._filtered(req.filters)
            return t._sums(data, gcols), t._sums(data, [])[0][1], int(len(data))
        repo = self.state.repo
        try:
            grouped = None
            if gcols:  # a group with no P&L row (a client with only Missing Rev rows) is no «client at 0 of Revenue» (S086)
                try:
                    grouped = repo.aggregate({**self._repo_request(req, cols, gcols), "row_types": ["MMB"]})
                except SemanticError:  # a measure of another row type (Missing Revenues, EAC): every row type
                    grouped = None
            if grouped is None:
                grouped = repo.aggregate(self._repo_request(req, cols, gcols))
            total = repo.aggregate(self._repo_request(req, cols, []))[0]
        except SemanticError as e:
            raise DataError(str(e)) from e
        sums = [(tuple(r.get(g) for g in gcols), {c: float(r.get(c) or 0.0) for c in cols}) for r in grouped]
        return sums, {c: float(total.get(c) or 0.0) for c in cols}, int(total.get("_n_rows", 0))

    def aggregate(self, req: AggregateRequest) -> AggregateResult:
        t = self.tools
        try:
            metrics = [C.resolve_metric(m) for m in dict.fromkeys([*req.metrics, *req.aux])]  # aux: bases
            gcols = t._group_dims(req.group_by, filters=req.filters) if req.group_by else []
            sums, total_sums, n_rows = self._sum_groups(req, metrics, gcols)
            d = self.state.current()
        except (C.ToolError, NoLoadError) as e:
            raise DataError(str(e)) from e
        units = {m.key: m.unit for m in metrics}
        total = {m.key: t._metric_value(m, total_sums) for m in metrics}
        rows: list[AggregateRow] = []
        for labels, s in sums:
            group = {g: (None if lab is None else str(lab)) for g, lab in zip(gcols, labels, strict=True)}
            rows.append(AggregateRow(group=group, values={m.key: t._metric_value(m, s) for m in metrics}))
        key = req.order_by or (metrics[0].key if metrics else None)
        if key and rows:
            if key not in units:
                raise DataError(f"order_by '{key}' no está entre las métricas pedidas")
            present = [r for r in rows if r.values.get(key) is not None]
            missing = [r for r in rows if r.values.get(key) is None]
            sign = 1 if req.order == "asc" else -1
            present.sort(key=lambda r: (sign * (r.values[key] or 0.0), str(sorted(r.group.items()))))
            rows = present + missing
        rows_total = len(rows)
        cap = min(req.limit, MAX_GROUPS) if req.limit else MAX_GROUPS
        return AggregateResult(
            request=req,
            request_hash=req.hash(),
            load_id=d.load_id,
            period=d.period_label,
            units=units,
            total=total,
            rows=rows[:cap],
            rows_total=rows_total,
            row_count=n_rows,
        )

    # ------------------------------------------------------------ non-aggregate sources (in-process tool results)
    def alerts(
        self, lens: str | None, level: str | None, block: str | None = None, filters: Filters | None = None
    ) -> dict[str, Any]:
        """The engine's alerts. With a Responsable block or a perimeter, ONLY the alerts of that perimeter (round 3, P9:
        «alertas de mi bloque AG» listed the 36 of the whole close): the block's page, or the lenses that can be scoped
        to the filters (the ones that cannot are named in `skipped_lenses`)."""
        if not block and not filters:
            return self.tools.call("get_alerts", level=level, lens=lens)
        skipped: list[str] = []
        if block and block != "Fuera de portfolio":
            from app.lenses import build_page

            items = list(build_page(self.state, "responsable", {}, block=block).alerts)
            scope = f"Responsable {block}"
        else:
            items, skipped = self.scoped_alerts(filters or {})
            scope = self._perimeter_label(filters or {}) if filters else "todo el cierre"
        if level:
            items = filter_alerts_by_level(items, level)
        out = self.tools.alerts_payload(items, level=level, lens=lens, scope=scope)  # type: ignore[attr-defined]
        return {**out, "scope_label": scope, "skipped_lenses": skipped}

    def data_quality(self) -> dict[str, Any]:
        return self.tools.call("get_data_quality")

    def explain(self, metric: str) -> dict[str, Any]:
        return self.tools.call("explain_kpi", name=metric)

    def reconciliation(self) -> dict[str, Any]:
        """The portal's reconciliation report against the PRD (one entry per sheet): the same figures as /reconciliation,
        read from the engine's report, never recomputed. {"sheets": []} when this load has none (never a fake 100 %)."""
        from app.engine import reconcile as RC

        rep = self.state.reconciliation_report()  # type: ignore[attr-defined]
        if rep is None:
            return {"sheets": [], "target": 0.98}
        sheets = []
        for s in rep["sheets"]:
            summ = RC.summarise_diffs(s["diffs"])
            sheets.append(
                {
                    "sheet": s["sheet"],
                    "cells": s["cells_compared"],
                    "matched": s["cells_matched"],
                    "pct": None if s["pct"] is None else s["pct"] / 100.0,
                    "verdict": summ["verdict"],
                    "causes": [c["label"] for c in summ["causes"]],
                }
            )
        return {
            "sheets": sheets,
            "target": rep.get("target_pct", 98.0) / 100.0,
            "root_cause": rep.get("root_cause") or RC.root_cause_text(rep),
        }

    # ------------------------------------------------------------ acciones (Responsable «Mi cartera», g18)
    def actions(self, block: str | None, filters: Filters | None = None) -> dict[str, Any]:
        """What the owner of a perimeter has to do: the engine's alerts for the block (Diagnóstico), the block's
        `my_actions` tasks (Missing Rev to chase) and its clients by gap (lens `responsable`). Without a Responsable
        block (or for the parallel accounts) the same three blocks come from the whole close / the filters."""
        if block and block != "Fuera de portfolio":
            return self._block_actions(block)
        return self._generic_actions(block, filters or {})

    def _alert_rows(self, alerts: list[Any], title: str, cap: int | None = None) -> dict[str, Any]:
        """Rows / component of the first `cap` alerts; the count and the severity split are of ALL of them."""
        every, alerts = alerts, alerts[:cap]
        rows = [
            {
                "rule": a.rule, "severity": a.severity, "path": C.fence_label(a.path),
                "value": a.value_display or C.value_obj(a.value, a.unit)["display"],
                "action": C.fence_label(a.action, 300),
            }
            for a in alerts
        ]  # fmt: skip
        by: dict[str, int] = {}
        for a in every:
            by[a.severity] = by.get(a.severity, 0) + 1
        comp = {
            "id": "al_" + stable_hash({"actions": title, "ids": [a.id for a in alerts]})[:10],
            "type": "alert_list",
            "title": title,
            "alerts": [
                {
                    "id": a.id, "rule": a.rule, "level": a.level, "path": C.fence_label(a.path),
                    "severity": a.severity, "value": C.value_obj(a.value, a.unit),
                    "gap": C.value_obj(a.gap_abs, a.unit),
                    "contributors": [
                        {"label": C.fence_label(c.label), **C.value_obj(c.contribution, c.unit or "k$")}
                        for c in a.contributors[:3]
                    ],
                    "action": C.fence_label(a.action, 300), "drill_link": a.drill_link,
                }
                for a in alerts[: C.MAX_ROWS]
            ],
            "source": {"tool": "actions", "args_hash": stable_hash({"title": title})},
        }  # fmt: skip
        return {"alerts": rows, "alerts_total": len(every), "by_severity": by, "component": comp}

    def committee_agenda(self) -> dict[str, Any]:
        """The CG Lead lens «3 temas para el comité» (section `agenda`): the three biggest adverse Revenue-vs-plan gaps by
        Sub-CG with their main client and owning block, the small-accounts plan apart and the line that adds up."""
        from app.lenses import build_page

        page = build_page(self.state, "cg-lead", {})
        sec = next((s for s in page.sections if s.id == "agenda"), None)
        if sec is None:
            raise DataError("la lente CG Lead no trae la agenda de temas")
        out = dict(sec.data)
        by_client = self.aggregate(  # the clients with the biggest gap of the whole close (Not Assigned apart)
            AggregateRequest(
                metrics=["Revenue B/(W) Plan"], group_by=["Master Client Level 1 Name"], order_by="Revenue B/(W) Plan",
                order="asc", limit=8,
            )
        )  # fmt: skip
        out["clients"] = [
            {"label": C.fence_label(r.group["Master Client Level 1 Name"]),
             "gap": C.value_obj(r.values["Revenue B/(W) Plan"], "k$")}
            for r in by_client.rows
            if (r.values.get("Revenue B/(W) Plan") or 0) < 0
            and (r.group["Master Client Level 1 Name"] or "").casefold() != "not assigned"
        ][:3]  # fmt: skip
        return out

    def _block_actions(self, block: str) -> dict[str, Any]:
        from app.lenses import build_page

        page = build_page(self.state, "responsable", {}, block=block)
        sec = {s.kind: s for s in page.sections}
        out = self._alert_rows(list(page.alerts), f"Alertas · Responsable {block}")
        tasks = [t for t in sec["my_actions"].data["tasks"] if t["kind"] == "missing_rev"]
        out["tasks_total"] = len(tasks)
        out["tasks"] = [
            {"id": t["id"], "client": t["title"].removeprefix("Perseguir Missing Rev de "),
             "title": t["title"], "amount": t["amount"]["display"], "status": t["status"].replace("_", " ")}
            for t in tasks
        ]  # fmt: skip
        out["clients"] = [
            {"label": r["label"], "gap": r["gap"]["display"], "revenue": r["revenue"]["display"],
             "gap_value": r["gap"]["value"]}
            for r in sec["my_clients"].data["rows"] if (r["gap"]["value"] or 0) < 0
        ]  # fmt: skip
        out["label"] = f"Responsable {block}"
        return out

    def _lens_filters(self, lens_id: str, filters: Filters) -> dict[str, str] | None:
        """The lens-specific filters (ADR-0028) that express `filters` in this lens, or None when the lens cannot be
        scoped to the perimeter (its alerts are then left out and the answer says so)."""
        from app.api import filters as F

        specs = {sp.column: sp.key for sp in F.lens_specs(lens_id) if sp.column}
        sub_inds = {fold(str(x)): str(x) for x in self.tools._fact()["Sub-Ind"].dropna().unique()}
        out: dict[str, str] = {}
        for k, v in filters.items():
            vals = v if isinstance(v, list) else [v]
            if len(vals) != 1:
                return None
            dim = C.resolve_dimension(k)
            if dim in specs:
                out[specs[dim]] = str(vals[0])
            elif dim == "Sub-CG" and "Sub-Ind" in specs and fold(str(vals[0])) in sub_inds:
                out[specs["Sub-Ind"]] = sub_inds[
                    fold(str(vals[0]))
                ]  # an industry code is also a Sub-Ind value
            else:
                return None
        return out

    def scoped_alerts(self, filters: Filters) -> tuple[list[Any], list[str]]:
        """(alerts of the perimeter, labels of the lenses that cannot be scoped to it). No filters = every alert."""
        from app.agents.diagnostico import engine as D
        from app.api import lenses as L

        if not filters:
            return list(L.all_alerts(self.state, {})), []
        base = self._lens_of_perimeter(filters)
        if (
            base is not None
        ):  # the perimeter IS a lens («Mid Market», «Top Client»): its own alerts, unfiltered
            return list(L.dedupe_findings(D.rank(L.build_lens(self.state, base, {}).alerts))), []
        found: list[Any] = []
        skipped: list[str] = []
        for lid, ld in L.load_lenses().items():
            lf = self._lens_filters(lid, filters)
            if lf is None:
                skipped.append(ld.label)
                continue
            try:
                found += L.build_lens(self.state, lid, lf).alerts
            except LookupError:
                continue  # the perimeter has no node in this lens
        return list(L.dedupe_findings(D.rank(found))), skipped

    # ------------------------------------------------------------ «¿a quién llamo?» / «¿quién es el responsable?» (round 3, P14)
    def owners(self, block: str | None, filters: Filters | None, missing: bool) -> dict[str, Any]:
        """Who owns what: the Responsable block code (and the manager's name only if an admin assigned one in the users
        store, ADR-0036) for the clients with Missing Rev to chase (`missing`) or for the block / Sub-CG named. Names are
        never invented: the data only knows the codes (D6)."""
        from app import users as U
        from app.agents.diagnostico import owners as O

        client = "Master Client Level 1 Name"
        filters = dict(filters or {})
        named = {"value": False}

        def label_of(subs: list[tuple[str, float]]) -> str:
            codes, unowned = O.from_contributions(sorted(subs, key=lambda x: -x[1]))
            if any(U.owners_of_block(c) for c in codes) or any(U.owners_of_parallel(u) for u in unowned):
                named["value"] = True
            return O.display(codes, unowned) or "sin bloque asignado"

        rows: list[dict[str, str]] = []
        if missing:
            res = self.aggregate(
                AggregateRequest(metrics=["Missing Revenues"], filters=filters, group_by=[client, "Sub-Ind"])
            )
            per: dict[str, dict[str, Any]] = {}
            for r in res.rows:
                v = r.values.get("Missing Revenues") or 0.0
                if v <= 0 or (r.group[client] or "").casefold() == "not assigned":
                    continue
                e = per.setdefault(r.group[client] or "", {"total": 0.0, "subs": []})
                e["total"] += v
                e["subs"].append((r.group["Sub-Ind"] or "", v))
            for c, e in sorted(per.items(), key=lambda kv: -kv[1]["total"])[:5]:
                rows.append(
                    {
                        "subject": C.fence_label(c),
                        "amount": C.value_obj(e["total"], "k$")["display"],
                        "owner": label_of(e["subs"]),
                    }
                )
        elif block and block != "Fuera de portfolio":
            rows.append(
                {
                    "subject": f"bloque {block}",
                    "amount": "",
                    "owner": label_of([(s, 1.0) for s in B.sub_inds_of(block, self)][:1] or [(block, 1.0)]),
                }
            )
            rows[-1]["owner"] = O._labelled(block)
            named["value"] = bool(U.owners_of_block(block))
        else:
            res = self.aggregate(AggregateRequest(metrics=["Revenue"], filters=filters, group_by=["Sub-Ind"]))
            subs = [
                (r.group["Sub-Ind"] or "", abs(r.values.get("Revenue") or 0.0) + 1e-9)
                for r in res.rows
                if r.group["Sub-Ind"]
            ]
            rows.append(
                {
                    "subject": self._perimeter_label(filters) or "el cierre",
                    "amount": "",
                    "owner": label_of(subs),
                }
            )
        return {"rows": rows, "missing": missing, "has_names": named["value"]}

    @staticmethod
    def _lens_of_perimeter(filters: Filters) -> str | None:
        """The lens whose whole perimeter is `filters` (Mid Market = Segment MM-PRD; Top Clients = Sub-CG Top Client)."""
        if len(filters) != 1:
            return None
        ((k, v),) = filters.items()
        vals = v if isinstance(v, list) else [v]
        if len(vals) != 1:
            return None
        try:
            dim = C.resolve_dimension(k)
        except C.ToolError:
            return None
        if dim == "Segment" and fold(str(vals[0])) == "mm-prd":
            return "mid-market"
        if dim == "Sub-CG" and fold(str(vals[0])) == "top client":
            return "top-clients"
        return None

    def _generic_actions(self, block: str | None, filters: Filters) -> dict[str, Any]:
        alerts, skipped = self.scoped_alerts(filters)
        title = "Alertas · " + (self._perimeter_label(filters) if filters else "todo el cierre")
        out = self._alert_rows(alerts, title, cap=15)  # the count is the perimeter's, the list is capped
        out["alerts_skipped_lenses"] = skipped
        by_client = self.aggregate(
            AggregateRequest(metrics=["Revenue B/(W) Plan"], filters=filters, group_by=["Master Client Level 1 Name"],
                             order_by="Revenue B/(W) Plan", order="asc", limit=8)
        )  # fmt: skip
        out["clients"] = [
            {"label": C.fence_label(r.group["Master Client Level 1 Name"]),
             "gap": C.value_obj(r.values["Revenue B/(W) Plan"], "k$")["display"],
             "revenue": "", "gap_value": r.values["Revenue B/(W) Plan"]}
            for r in by_client.rows
            if r.values.get("Revenue B/(W) Plan") is not None and (r.values["Revenue B/(W) Plan"] or 0) < 0
            and (r.group["Master Client Level 1 Name"] or "").casefold() != "not assigned"
        ][:5]  # fmt: skip
        miss = self.aggregate(
            AggregateRequest(metrics=["Missing Revenues"], filters=filters, group_by=["Master Client Level 1 Name"],
                             order_by="Missing Revenues", order="desc", limit=5)
        )  # fmt: skip
        mrows = [r for r in miss.rows if (r.values.get("Missing Revenues") or 0) > 0]
        out["tasks_total"] = len(mrows)
        out["tasks"] = [
            {"id": f"mr:{i}", "client": C.fence_label(r.group["Master Client Level 1 Name"]),
             "title": f"Perseguir Missing Rev de {C.fence_label(r.group['Master Client Level 1 Name'])}",
             "amount": C.value_obj(r.values["Missing Revenues"], "k$")["display"], "status": "pendiente"}
            for i, r in enumerate(mrows)
        ]  # fmt: skip
        out["label"] = "el cierre" if not filters else self._perimeter_label(filters)
        return out

    @staticmethod
    def _perimeter_label(filters: Filters) -> str:
        return ", ".join(
            f"{k} {' / '.join(str(x) for x in (v if isinstance(v, list) else [v]))}"
            for k, v in filters.items()
        )


def default_data_access() -> EngineDataAccess:
    """Fresh AppState-backed access. NOTE: validates the semantic layer eagerly (fails loudly if it is broken)."""
    from app.agents.consulta.session import SessionRecorder

    state = AppState()
    state.ensure_loaded()
    load_semantic_layer()
    return EngineDataAccess(ConsultaTools(state, SessionRecorder()))
