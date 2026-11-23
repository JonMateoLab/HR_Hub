"""The meta sources (design 18 §3, §5.4 `meta`): alerts, alert_rules, reconciliation, data_quality, provenance, load,
missing_rev_tracking and owners.

Each source calls the engine function the portal page calls (the `/api/alerts`, `/api/alerts/rules`, `/reconciliation`,
`/quality` handlers themselves, `lenses.grouped_alerts`, `missing_rev.list_rows`, `diagnostico.owners`), so a figure is
the figure on the screen: nothing is recomputed here beyond counts of those functions' own rows. Every figure carries
the name of the request that produced it, which `outputs/meta.py` hashes into `Provenance.request_hashes` (VC-01).

A source that has nothing for this load says so (`state="not_measured"`, e.g. no reconciliation report): never a 100 %
that was not measured, never «no hay» (HN-7: only HN-1…HN-6 may deny).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3, §5.4, §5.7, §9.1; v2/adapter.py; REQ FR-08, FR-09
"""

from __future__ import annotations

import re
from collections import Counter
from types import SimpleNamespace
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold
from app.agents.consulta.v4.meta.model import (
    Column,
    Fig,
    Line,
    MetaData,
    Row,
    amount,
    count,
    pct,
)
from app.agents.consulta.v4.meta.scope import NO_BLOCK_LABEL, Scope
from app.agents.diagnostico.engine import fmt_num

MAX_ROWS = 10  # rows of a table / list: the page's own list is longer, the count says how many


class MetaError(ValueError):
    """A meta question the engine functions cannot answer for this perimeter (said to the user, never widened)."""


class _Request:
    """The only part of a FastAPI `Request` the portal handlers read: `request.app.state.spp` (the AppState)."""

    def __init__(self, state: Any):
        self.app = SimpleNamespace(state=SimpleNamespace(spp=state))


def _req_name(source: str, **params: Any) -> str:
    """The name of an engine call, stable and readable: `alerts?lens=x&severity=ALERTA`."""
    q = "&".join(f"{k}={v}" for k, v in sorted(params.items()) if v not in (None, "", {}))
    return f"meta.{source}" + (f"?{q}" if q else "")


class MetaSources:
    """Reads the portal's functions through the `EngineDataAccess` (`data.state` is the `AppState`)."""

    def __init__(self, data: Any):
        self.data = data
        self.state = data.state

    # ------------------------------------------------------------ dispatch
    def read(
        self, source: str, scope: Scope, *, severity: str | None = None, rule: str | None = None,
        lens: str | None = None, sheet: str | None = None, focus: Any = None, cat: Any = None,
        limit: int | None = None,
    ) -> MetaData:  # fmt: skip
        if source == "alerts":
            return self.alerts(scope, severity, rule, lens, limit)
        if source == "alert_rules":
            return self.alert_rules(rule)
        if source == "reconciliation":
            return self.reconciliation(sheet)
        if source == "data_quality":
            return self.data_quality()
        if source == "load":
            return self.load()
        if source == "missing_rev_tracking":
            return self.missing_rev_tracking(scope)
        if source == "owners":
            return self.owners(scope, focus, cat)
        if source == "acciones":
            return self.chase(scope, limit) if limit else self.actions(scope)
        if source == "headline":
            return self.headline(scope)
        if source == "provenance":
            return self.provenance(focus, cat)
        raise MetaError(f"Fuente meta desconocida: {source}")

    # ------------------------------------------------------------ alerts
    def alerts(
        self, scope: Scope, severity: str | None, rule: str | None, lens_override: str | None = None,
        limit: int | None = None,
    ) -> MetaData:  # fmt: skip
        from app.api import lenses as L
        from app.api.routers import views

        lens = lens_override or scope.lens
        skipped: list[str] = []
        if scope.block:
            from app.lenses import build_page

            items = list(build_page(self.state, "responsable", {}, block=scope.block).alerts)
        elif scope.filters:
            items, skipped = self.data.scoped_alerts(scope.filters)
        elif lens:
            items = list(L.build_lens(self.state, lens, {}).alerts)
        else:  # the page itself: /api/alerts with no filters
            items = list(views.alerts(_Request(self.state), None, None, {}, self.state.current()).alerts)
        grouped = L.grouped_alerts(items)
        s = grouped.summary
        req = _req_name("alerts", scope=scope.label, lens=lens, block=scope.block)
        by_sev = Counter(a.severity for a in items)
        total = count("total", "Alertas", len(items), req)
        a_n = count("alerta", "Alertas en ALERTA", by_sev.get("ALERTA", 0), req)
        r_n = count("revisar", "Alertas en REVISAR", by_sev.get("REVISAR", 0), req)
        groups = count("causas", "Causas raíz", s.n_groups, req)
        g_a = count("causas_alerta", "Causas raíz en ALERTA", s.alerta, req)
        g_r = count("causas_revisar", "Causas raíz en REVISAR", s.revisar, req)
        shown = items
        if rule:
            shown = [a for a in shown if _rule_id(a) == rule]
        if severity:
            shown = [a for a in shown if a.severity == severity]
        n_shown = count("listadas", "Alertas listadas", len(shown), req)
        if severity or rule:
            head = Line(
                "meta.alerts.headline_filtered",
                {
                    "F_n": n_shown,
                    "filtro": _filter_words(severity, rule),
                    "perimetro": scope.label,
                    "F_total": total,
                },  # fmt: skip
            )
        else:
            head = Line(
                "meta.alerts.top",
                {"F_total": total, "F_alerta": a_n, "F_revisar": r_n, "perimetro": scope.label},
            )
        body: list[Line] = []
        if not rule and s.n_groups and s.n_groups != len(items):
            body.append(Line("meta.alerts.causes", {"F_causas": groups, "F_alerta": g_a, "F_revisar": g_r}))
        for rc in () if rule else s.by_rule:
            body.append(
                Line(
                    "meta.alerts.by_rule",
                    {"regla": rc.rule, "F_n": count(f"rule:{rc.rule_id}", rc.rule, rc.alerts, req),
                     "F_g": count(f"rule_groups:{rc.rule_id}", rc.rule, rc.groups, req)},
                )
            )  # fmt: skip
        lens_counts = _by_lens(items)
        if len(lens_counts) > 1 and not rule:
            body.append(
                Line(
                    "meta.alerts.by_lens",
                    {"lentes": "; ".join(f"{k} {fmt_num(float(v), 0)}" for k, v in lens_counts)},
                )
            )
        if rule and not shown:
            body.append(_rule_state(rule))
        pairs = [(a, _alert_row(a, req)) for a in shown]
        all_rows = [r for _a, r in pairs]
        amounts = [r.cells["value"] for r in all_rows if r.cells["value"].unit == "k$" and r.cells["value"].value is not None]
        by_size = len(amounts) == len(all_rows)  # «las 3 más grandes»: the biggest by SIZE (a -1.893 is bigger than a -513)
        if limit and by_size:
            pairs.sort(key=lambda p: -abs(p[1].cells["value"].value or 0.0))  # stable: ties keep the engine's order
            all_rows = [r for _a, r in pairs]
        rows = tuple(all_rows[: min(limit, MAX_ROWS) if limit else MAX_ROWS])
        listed = tuple(a for a, _r in pairs[: len(rows)])
        if limit:  # a top-N is LISTED in the text too: severity · rule · perimeter · owner and the amount of each
            body += [Line("meta.row", {"label": r.label, "F_valor": r.cells["value"]}) for r in rows]
        elif rule and len(amounts) > 1 and by_size:  # «¿y de cuánto la mayor?»: the biggest, said in the text
            body.append(Line("meta.alerts.largest", {"F_valor": max(amounts, key=lambda f: abs(f.value or 0.0))}))
        notes = [Line("meta.alerts.skipped", {"lentes": ", ".join(skipped)})] if skipped else []
        return MetaData(
            "alerts", scope.label, head, tuple(body),
            (Column("value", "Valor", "text"), Column("threshold", "Umbral", "text")), rows, len(shown),
            title="Alertas", notes=tuple(notes), items=listed,
            request={"source": "alerts", "scope": scope.label, "severity": severity, "rule": rule, "lens": lens},
        )  # fmt: skip

    # ------------------------------------------------------------ alert rules
    def alert_rules(self, rule: str | None) -> MetaData:
        from app.api.routers import views

        book = views.alert_rules()
        req = _req_name("alert_rules", rule=rule)
        rules = [r for r in book["rules"] if not rule or r["id"] == rule]
        active = [r for r in rules if r["enabled"]]
        off = [r for r in rules if not r["enabled"]]
        n_on = count("activas", "Reglas de alerta activas", len(active), req)
        n_off = count("desactivadas", "Reglas de alerta desactivadas", len(off), req)
        body: list[Line] = []
        rows: list[Row] = []
        for r in rules:
            if not r["enabled"] or r["threshold"] is None:
                body.append(
                    Line(
                        "meta.alert_rules.off",
                        {"regla": r["name"], "motivo": r["disabled_reason"] or "sin umbral validado"},
                    )
                )
                continue
            u = r["unit"]
            thr = _rule_fig(f"{r['id']}:threshold", f"Umbral de {r['name']}", r["threshold"], u, req)
            cells = {"threshold": thr}
            slots: dict[str, Any] = {"regla": r["name"], "dir": _dir(r["direction"]), "F_umbral": thr}
            if r["alerta"] is not None:
                al = _rule_fig(f"{r['id']}:alerta", f"Banda ALERTA de {r['name']}", r["alerta"], u, req)
                cells["alerta"], slots["F_alerta"] = al, al
            if r["min_abs"]:
                mn = _rule_fig(f"{r['id']}:min", f"Mínimo de {r['name']}", r["min_abs"], "k$", req)
                cells["min"], slots["F_min"] = mn, mn
            tpl = (
                "meta.alert_rules.rule"
                + ("" if "F_alerta" in slots else "_review")
                + ("_min" if "F_min" in slots else "")
            )
            body.append(Line(tpl, slots))
            rows.append(Row(r["name"], cells))
        notes = (
            [Line("meta.alert_rules.provisional", {})] if any(r["status"] != "active" for r in rules) else []
        )
        head = Line("meta.alert_rules.top", {"F_activas": n_on, "F_off": n_off})
        return MetaData(
            "alert_rules", "reglas de alerta", head, tuple(body),
            (Column("threshold", "Umbral REVISAR", "text"), Column("alerta", "Umbral ALERTA", "text"), Column("min", "Mínimo", "text")),
            tuple(rows), len(rows), title="Reglas de alerta", notes=tuple(notes), request={"source": "alert_rules", "rule": rule},
        )  # fmt: skip

    # ------------------------------------------------------------ reconciliation
    def reconciliation(self, sheet: str | None) -> MetaData:
        from app.api.routers import tracking

        rep = tracking.reconciliation(_Request(self.state), self.state.current())
        req = _req_name("reconciliation", sheet=sheet)
        if not rep.sheets:
            on_disk = (self.state.reports_dir / "reconciliation.json").exists()  # there is a report, but of another load
            return MetaData(
                "reconciliation", "el cierre cargado",
                Line("meta.reconciliation.stale" if on_disk else "meta.reconciliation.not_measured", {}),
                state="not_measured", request={"source": "reconciliation"}, title="Cuadre con el PRD",
            )  # fmt: skip
        key = fold(sheet).replace(" ", "") if sheet else ""
        sheets = [s for s in rep.sheets if not key or fold(s.sheet).replace(" ", "") == key]  # the exact sheet first: «MM» is not «Summary»
        if not sheets:
            sheets = [s for s in rep.sheets if key in fold(s.sheet).replace(" ", "")]
        target = pct("target", "Objetivo de cuadre", rep.target, req)
        if not sheets:
            raise MetaError(f"El informe de reconciliación no tiene una hoja «{sheet}».")
        ok = [s for s in sheets if s.meets_target]
        head = Line(
            "meta.reconciliation.top",
            {"F_ok": count("ok", "Hojas que alcanzan el objetivo", len(ok), req),
             "F_hojas": count("hojas", "Hojas comparadas", len(sheets), req), "F_target": target},
        )  # fmt: skip
        body: list[Line] = []
        rows: list[Row] = []
        for s in sheets:
            p = pct(f"{s.sheet}:pct", f"Cuadre de {s.sheet}", s.match_pct, req, n_rows=s.cells_compared)
            body.append(
                Line(
                    "meta.reconciliation.sheet",
                    {"hoja": s.sheet, "F_pct": p,
                     "F_matched": count(f"{s.sheet}:matched", "Celdas que cuadran", s.cells_matching, req),
                     "F_cells": count(f"{s.sheet}:cells", "Celdas comparadas", s.cells_compared, req),
                     "objetivo": "alcanza el objetivo" if s.meets_target else "no alcanza el objetivo",
                     "veredicto": s.verdict_text},
                )
            )  # fmt: skip
            for c in s.causes[:3]:
                body.append(
                    Line(
                        "meta.reconciliation.cause",
                        {"hoja": s.sheet, "causa": c.label, "F_n": count(f"{s.sheet}:cause:{c.label}", c.label, c.count, req)},
                    )
                )  # fmt: skip
            rows.append(Row(s.sheet, {"pct": p}))
        notes = [Line("meta.reconciliation.root_cause", {"texto": rep.root_cause})] if rep.root_cause else []
        reference = (self.state.reconciliation_report() or {}).get("reference")
        if reference:  # the source line: which report, compared with which PRD file
            notes.append(Line("meta.reconciliation.source", {"referencia": str(reference)}))
        return MetaData(
            "reconciliation", "el cierre cargado", head, tuple(body), (Column("pct", "Cuadre", "%"),), tuple(rows),
            len(rows), title="Cuadre con el PRD", notes=tuple(notes), items=tuple(sheets),
            request={"source": "reconciliation", "sheet": sheet},
        )  # fmt: skip

    # ------------------------------------------------------------ data quality
    def data_quality(self) -> MetaData:
        from app.api.routers import loads

        d = self.state.current()
        rep = loads.quality(_Request(self.state), d)
        req = _req_name("data_quality")
        v = rep.verdict
        head = Line(
            "meta.data_quality.top",
            {"F_bloqueos": count("bloqueos", "Bloqueos de calidad", v.blockers, req),
             "F_avisos": count("avisos", "Avisos de calidad", v.warnings, req), "veredicto": v.label},
        )  # fmt: skip
        body: list[Line] = []
        rows: list[Row] = []
        for i in rep.issues:
            n = None if i.count is None else count(f"issue:{i.type}", i.title, i.count, req, n_rows=i.count)
            sev = {"bloqueo": "bloqueo", "aviso": "aviso", "info": "informativo"}.get(
                i.severity or "", "informativo"
            )
            body.append(
                Line(
                    "meta.data_quality.issue" if n else "meta.data_quality.issue_text",
                    {"titulo": i.title, "severidad": sev, **({"F_n": n} if n else {})},
                )
            )
            if n:
                rows.append(Row(i.title, {"count": n}))
        return MetaData(
            "data_quality", "la carga actual", head, tuple(body), (Column("count", "Casos", "count"),), tuple(rows),
            len(rows), title="Calidad de datos", request={"source": "data_quality", "load_id": d.load_id},
        )  # fmt: skip

    # ------------------------------------------------------------ load
    def load(self) -> MetaData:
        d = self.state.current()
        m = d.manifest
        req = _req_name("load", load_id=d.load_id)
        by_type = {str(k): int(v) for k, v in (m.get("rows_by_source") or {}).items()}
        rows_total = int(m.get("rows") or sum(by_type.values()))
        n = count("filas", "Filas de Book1", rows_total, req, n_rows=rows_total, row_types=tuple(by_type))
        fy = (d.meta or {}).get("fy")
        period = f"{d.period_label} · {fy}" if fy and str(fy) not in d.period_label else d.period_label
        head = Line("meta.load.top", {"libro": "Book1", "carga": d.load_id, "periodo": period, "F_filas": n})
        body = [
            Line("meta.load.rows_by_type", {"tipo": t, "F_n": count(f"tipo:{t}", f"Filas {t}", v, req, n_rows=v, row_types=(t,))})
            for t, v in by_type.items()
        ]  # fmt: skip
        body.append(
            Line(
                "meta.load.file",
                {"archivo": str(m.get("source_file") or "Book1"), "sha": str(m.get("sha256") or "")},
            )
        )
        loaded = (self.state.repo.get_meta(d.load_id) or {}).get("loaded_at")
        body.append(
            Line("meta.load.when", {"cuando": str(loaded)}) if loaded else Line("meta.load.when_unknown", {})
        )
        cols = m.get("columns")
        if cols:
            body.append(
                Line(
                    "meta.load.columns",
                    {"libro": "Book1", "F_cols": count("columnas", "Columnas de Book1", int(cols), req)},
                )
            )
        return MetaData(
            "load",
            "la carga actual",
            head,
            tuple(body),
            title="Carga",
            request={"source": "load", "load_id": d.load_id},
        )

    # ------------------------------------------------------------ Missing Rev tracking
    def missing_rev_tracking(self, scope: Scope) -> MetaData:
        if not scope.supported:
            raise MetaError("El perímetro no se puede acotar a las partidas de Missing Rev.")
        rows = _scope_missing(list(self.data.missing_rows()), scope)
        req = _req_name("missing_rev_tracking", scope=scope.label)
        label = {"si": "recuperables", "parcial": "parciales", "no": "no recuperables", None: "sin revisar"}
        by = Counter(r.recoverability for r in rows)
        total = sum((r.missing_revenue or 0.0) for r in rows)
        figs = {
            k: count(
                f"rec:{k}",
                f"Partidas {label[k]}",
                by.get(k, 0),
                req,
                n_rows=by.get(k, 0),
                row_types=("Missing Revenues",),
            )
            for k in label
        }
        head = Line(
            "meta.missing_rev_tracking.top",
            {"F_n": count("n", "Partidas de Missing Rev", len(rows), req, n_rows=len(rows), row_types=("Missing Revenues",)),
             "perimetro": scope.label, "F_importe": amount("importe", "Missing Rev", total, "k$", req, n_rows=len(rows), row_types=("Missing Revenues",)),
             "F_si": figs["si"], "F_parcial": figs["parcial"], "F_no": figs["no"], "F_sin": figs[None]},
        )  # fmt: skip
        dated = sum(1 for r in rows if r.date)
        commented = sum(1 for r in rows if r.comment)
        body = [
            Line(
                "meta.missing_rev_tracking.fields",
                {
                    "F_fecha": count("fecha", "Partidas con fecha prevista", dated, req),
                    "F_coment": count("comentario", "Partidas con comentario", commented, req),
                },
            )
        ]
        out_rows: list[Row] = []
        for r in sorted(rows, key=lambda r: -(r.missing_revenue or 0.0))[:MAX_ROWS]:
            amt = amount(
                f"row:{r.contract}",
                f"Missing Rev de {r.client}",
                r.missing_revenue or 0.0,
                "k$",
                req,
                n_rows=1,
                row_types=("Missing Revenues",),
            )
            who = f"{C.fence_label(r.client)} · {r.service_group or '—'} · {r.estado.replace('_', ' ')}"
            extra = (f" · fecha prevista {r.date}" if r.date else "") + (
                f" · «{C.fence_label(r.comment)}»" if r.comment else ""
            )
            out_rows.append(Row(who + extra, {"amount": amt}))
        notes = [Line("meta.missing_rev_tracking.where", {"libro": "Book1"})]
        return MetaData(
            "missing_rev_tracking", scope.label, head, tuple(body), (Column("amount", "Missing Rev", "k$"),), tuple(out_rows),
            len(rows), title="Missing Rev en seguimiento", notes=tuple(notes),
            request={"source": "missing_rev_tracking", "scope": scope.label},
        )  # fmt: skip

    # ------------------------------------------------------------ headline («¿cómo vamos?»)
    def headline(self, scope: Scope) -> MetaData:
        """The four headline KPIs (Revenue, Sales, CCI%, Missing Rev) of a perimeter with their deviation against plan and
        their severity: the CARDS of the lens page (`lenses.build_page(...).cards`, the function behind
        `/api/lenses/{lens}`), so the answer and the portal show the same figure and the same label by construction
        (decisión del controller 2026-11-04). The severity is the alert rules' own (`build_cards` -> `D.worst`)."""
        from app.lenses import build_page
        from app.lenses.common import v as lens_v

        lens, block = "cg-lead", None
        if not scope.supported:
            raise MetaError("Ese perímetro no se puede acotar a los KPI de una lente; pregúntame por un Sub-CG, un bloque o el cierre entero.")
        if scope.block:
            lens, block = "responsable", scope.block
        elif scope.lens == "responsable":
            raise MetaError("Dime de qué bloque (NS, JMP, AM…) quieres el resumen: la lente Responsable no tiene un total propio.")
        elif scope.lens:
            lens = scope.lens
        elif scope.filters:
            base = self.data._lens_of_perimeter(scope.filters)  # Mid Market, Top Client: a lens of their own
            if base is None:  # a client, a cluster, a Sub-CG with no lens: the engine's four KPIs, no severity (ISSUE-075)
                return self._headline_engine(scope)
            lens = base
        try:
            page = build_page(self.state, lens, {}, block)
        except LookupError as e:  # the perimeter has no node in this lens
            raise MetaError("Ese perímetro no tiene datos en la lente que resume sus KPI.") from e
        req = _req_name("headline", scope=scope.label, lens=lens, block=block)
        unit_of = {"k$": "k$", "k€": "k€", "ratio": "%", "pp": "pp", "%": "%"}

        def fig(key: str, label: str, raw: float | None, unit: str) -> Fig:
            o = lens_v(raw, unit)
            return Fig(key, label, o["value"], unit_of.get(o["unit"], o["unit"]), o["display"], req)

        body: list[Line] = []
        order = {k: i for i, k in enumerate(("Revenue", "Sales", "CCI%", "Missing Rev"))}
        for c in sorted(page.cards, key=lambda c: order.get(c.kpi, len(order))):
            slots: dict[str, Any] = {"kpi": c.kpi, "F_valor": fig(f"{c.kpi}:valor", c.kpi, c.value, c.unit),
                                     "severidad": c.severity}  # fmt: skip
            d = c.vs_plan
            if d is None or d.abs is None:
                body.append(Line("meta.headline.line_plain", slots))
                continue
            slots["F_abs"] = fig(f"{c.kpi}:vs_plan", f"{c.kpi} frente a plan", d.abs, d.unit or "k$")
            if d.pct is not None:
                slots["F_pct"] = fig(f"{c.kpi}:vs_plan_pct", f"{c.kpi} frente a plan (%)", d.pct, "ratio")
                sp = d.split  # the lens's own split (`plan_split_many` in `build_cards`): an unmapped plan shows on the same line
                if sp is not None and lens_v(sp.small_accounts, "k$")["value"] != 0:
                    slots["F_small"] = fig(f"{c.kpi}:small_accounts", f"{c.kpi}: plan sin mapear (pequeñas cuentas)", sp.small_accounts, "k$")
                    slots["F_perf"] = fig(f"{c.kpi}:performance", f"{c.kpi}: rendimiento frente a plan", sp.performance, "k$")
                    body.append(Line("meta.headline.line_split", slots))
                else:
                    body.append(Line("meta.headline.line_pct", slots))
            else:
                body.append(Line("meta.headline.line_abs", slots))
        head = Line("meta.headline.top", {"perimetro": scope.label})
        notes = (Line("meta.headline.severity", {}),)
        return MetaData(
            "headline", scope.label, head, tuple(body), notes=notes, title="Cómo va el cierre",
            request={"source": "headline", "scope": scope.label, "lens": lens, "block": block},
        )  # fmt: skip

    def _headline_engine(self, scope: Scope) -> MetaData:
        """The four KPIs of a perimeter that has no lens page (a client, a cluster, a Sub-CG without lens): the engine's own
        figures (`EngineDataAccess.aggregate`, the function behind every Consulta number), with their deviation frente a
        plan (abs + %, pp for CCI%) and NO severity, because the alert rules are per lens (decisión del controller 2026-11-04).
        A KPI with nothing to compare says «sin plan»; a Missing Rev with no entry says so (the same reason as a plain question)."""
        from app.agents.consulta.v2.adapter import DataError
        from app.analysis.contracts import AggregateRequest
        from app.lenses.common import v as lens_v

        metrics = ["Revenue", "Revenue Plan", "Revenue B/(W) Plan", "Revenue vs Plan %", "Sales", "Sales Plan",
                   "Sales B/(W) Plan", "Sales vs Plan %", "CCI%", "CCI% B/(W) Plan", "Missing Revenues"]  # fmt: skip
        try:
            res = self.data.aggregate(AggregateRequest(metrics=metrics, filters=dict(scope.filters)))
        except DataError as e:
            raise MetaError(f"No puedo acotar los KPI a {scope.label}: {e}") from e
        if not res.row_count:
            raise MetaError(f"{scope.label} no tiene filas en el cierre cargado.")
        tot = res.total
        req = _req_name("headline", scope=scope.label, kpis="engine")
        unit_of = {"k$": "k$", "k€": "k€", "ratio": "%", "pp": "pp", "%": "%"}

        def fig(key: str, label: str, raw: float | None, unit: str) -> Fig:
            o = lens_v(raw, unit)
            return Fig(key, label, o["value"], unit_of.get(o["unit"], o["unit"]), o["display"], req)

        def no_plan(plan: float | None) -> bool:
            return plan is None or abs(plan) < 0.005

        body: list[Line] = []
        for kpi, unit in (("Revenue", "k$"), ("Sales", "k$"), ("CCI%", "ratio")):
            slots: dict[str, Any] = {"kpi": kpi, "F_valor": fig(f"{kpi}:valor", kpi, tot.get(kpi), unit)}
            bw = tot.get(f"{kpi} B/(W) Plan")
            base = tot.get("Sales" if kpi == "Sales" else "Revenue")  # CCI% is compared to the plan of its Revenue
            rev_bw = tot.get("Sales B/(W) Plan" if kpi == "Sales" else "Revenue B/(W) Plan")
            plan = None if base is None or rev_bw is None else base - rev_bw  # the lens' own plan: actual - B/(W)
            if bw is None or no_plan(plan):
                body.append(Line("meta.headline.kpi_no_plan", slots))
                continue
            slots["F_abs"] = fig(f"{kpi}:vs_plan", f"{kpi} frente a plan", bw, "pp" if kpi == "CCI%" else "k$")
            pct = tot.get(f"{kpi} vs Plan %")
            if pct is not None:
                slots["F_pct"] = fig(f"{kpi}:vs_plan_pct", f"{kpi} frente a plan (%)", pct, "ratio")
                body.append(Line("meta.headline.kpi_pct", slots))
            else:
                body.append(Line("meta.headline.kpi_abs", slots))
        missing = tot.get("Missing Revenues") or 0.0
        body.append(Line("meta.headline.kpi_plain", {"kpi": "Missing Rev", "F_valor": fig("Missing Rev:valor", "Missing Rev", missing, "k$")}))
        notes: list[Line] = []
        if abs(missing) < 0.005:
            try:  # Book1 activity and no entry in the Missing Revenues sheet: a real 0 with its reason (qset2 S142)
                no_entry = not _scope_missing(list(self.data.missing_rows()), scope)
            except MetaError:
                no_entry = False
            if no_entry:
                notes.append(Line("caveat.no_entry", {"perimetro": scope.label, "metrica": "Missing Revenues",
                                                      "periodo": self.state.current().period_label, "fuente": "Book1"}))  # fmt: skip
        notes.append(Line("meta.headline.no_light", {}))
        head = Line("meta.headline.top", {"perimetro": scope.label})
        return MetaData(
            "headline", scope.label, head, tuple(body), notes=tuple(notes), title="Cómo va el cierre",
            request={"source": "headline", "scope": scope.label, "lens": None, "block": None},
        )  # fmt: skip

    # ------------------------------------------------------------ acciones («¿qué hago esta semana?»)
    def actions(self, scope: Scope) -> MetaData:
        """What the owner of a perimeter has to do: the engine's alerts, the Missing Rev to chase and the clients with the
        biggest gap, from `EngineDataAccess.actions` (the Diagnóstico + «Mi cartera» functions of the portal)."""
        if not scope.supported or scope.lens:
            raise MetaError("Las acciones se acotan a un bloque, un Sub-CG o un cliente.")
        res = self.data.actions(scope.block, scope.filters or None)
        req = _req_name("acciones", scope=scope.label, block=scope.block)
        by = res.get("by_severity") or {}
        head = Line("acciones.headline", {"perimetro": scope.label})
        body: list[Line] = [
            Line(
                "acciones.alerts",
                {"F_alerta": count("alerta", "Alertas en ALERTA", by.get("ALERTA", 0), req),
                 "F_revisar": count("revisar", "Alertas en REVISAR", by.get("REVISAR", 0), req)},
            )
        ]  # fmt: skip
        rows: list[Row] = []
        for i, a in enumerate(res["alerts"][:MAX_ROWS]):
            val = Fig(f"accion:{i}", f"{a['rule']}", None, "text", a["value"], req, formula=a["rule"])
            if i < 3:
                body.append(
                    Line(
                        "acciones.alert",
                        {
                            "label": f"{a['severity']} · {a['rule']} · {a['path']}",
                            "F_valor": _num_fig(val),
                            "accion": a["action"],
                        },
                    )
                )
            rows.append(Row(f"{a['severity']} · {a['rule']} · {a['path']}", {"value": _num_fig(val)}))
        tasks = res.get("tasks") or []
        if tasks:
            body.append(Line("acciones.missing_intro", {}))
            for i, t in enumerate(tasks[:3]):
                fig = _num_fig(
                    Fig(
                        f"mr:{i}",
                        f"Missing Rev de {t['client']}",
                        None,
                        "k$",
                        t["amount"],
                        req,
                        n_rows=1,
                        row_types=("Missing Revenues",),
                    )
                )
                body.append(Line("acciones.item", {"label": t["client"], "F_valor": fig}))
        clients = res.get("clients") or []
        if clients:
            body.append(Line("acciones.gap_intro", {}))
            for i, c in enumerate(clients[:3]):
                fig = Fig(
                    f"gap:{i}",
                    f"Gap de {c['label']}",
                    round(c["gap_value"], 2) if c.get("gap_value") is not None else None,
                    "k$",
                    c["gap"],
                    req,
                    n_rows=1,
                )
                body.append(Line("acciones.item", {"label": c["label"], "F_valor": fig}))
        skipped = res.get("alerts_skipped_lenses") or []
        notes = [Line("meta.alerts.skipped", {"lentes": ", ".join(skipped)})] if skipped else []
        return MetaData("acciones", scope.label, head, tuple(body), (Column("value", "Valor", "text"),), tuple(rows),
                        len(rows), title="Acciones", notes=tuple(notes),
                        request={"source": "acciones", "scope": scope.label})  # fmt: skip

    def chase(self, scope: Scope, n: int) -> MetaData:
        """«¿qué debería perseguir?» (decision of the controller 2026-11-05, D-ACTION): the clients with the most Missing Revenues to claim and the largest
        NEGATIVE gaps against plan, each with the code of its owner block. Engine figures only: no alerts, no advice."""
        if not scope.supported or scope.lens:
            raise MetaError("Lo que perseguir se acota a un bloque, un Sub-CG o un cliente.")
        res = self.data.actions(scope.block, scope.filters or None)
        req = _req_name("perseguir", scope=scope.label, block=scope.block)
        client_dim = "Master Client Level 1 Name"

        def owner(label: str) -> str:
            rows = self.data.owners(None, {client_dim: label}, missing=False)["rows"]
            return rows[0]["owner"] if rows else "sin bloque asignado"

        body: list[Line] = []
        rows: list[Row] = []
        tasks = (res.get("tasks") or [])[:n]
        if tasks:
            body.append(Line("acciones.chase.missing_intro", {}))
            for i, t in enumerate(tasks):
                fig = _num_fig(Fig(f"mr:{i}", f"Missing Rev de {t['client']}", None, "k$", t["amount"], req, n_rows=1, row_types=("Missing Revenues",)))
                body.append(Line("acciones.chase.item", {"label": t["client"], "owner": owner(t["client"]), "F_valor": fig}))
                rows.append(Row(f"Missing Rev · {t['client']}", {"value": fig}))
        gaps = [c for c in (res.get("clients") or []) if c.get("gap_value") is not None and c["gap_value"] < 0][:n]
        if gaps:
            body.append(Line("acciones.chase.gap_intro", {}))
            for i, c in enumerate(gaps):
                fig = Fig(f"gap:{i}", f"Gap de {c['label']}", round(c["gap_value"], 2), "k$", c["gap"], req, n_rows=1)
                body.append(Line("acciones.chase.item", {"label": c["label"], "owner": owner(c["label"]), "F_valor": fig}))
                rows.append(Row(f"Desviación · {c['label']}", {"value": fig}))
        if not body:
            body.append(Line("acciones.chase.none", {}))
        return MetaData("acciones", scope.label, Line("acciones.chase.headline", {}), tuple(body), (Column("value", "Valor", "text"),), tuple(rows),
                        len(rows), title="Para perseguir", request={"source": "perseguir", "scope": scope.label})  # fmt: skip

    # ------------------------------------------------------------ owners (D6: codes, never names that are not in the data)
    def _focus_items(self, scope: Scope, focus: Any, cat: Any) -> tuple[str, list[tuple[str, str]]] | None:
        """ISSUE-086: the items of the answer in force, `(dimension, [(raw label, shown label)])`, when the owners
        question is about THAT answer (its own perimeter, grouped by a dimension): re-run with the compiler and the
        executor alone, as `provenance` does. None = the question names something else (a block, a Sub-CG)."""
        from app.agents.consulta.v4.compile import compile_query
        from app.agents.consulta.v4.execute.executor import Executor
        from app.agents.consulta.v4.meta.scope import scope_of
        from app.agents.consulta.v4.state.model import shown_step

        if focus is None or cat is None:
            return None
        step = shown_step(focus)
        axes = [a for a in step.group_by if a.kind == "dim"]
        if step.sides is not None or len(axes) != 1 or len(step.group_by) != 1 or scope.block:
            return None
        if scope_of(step.perimeter, cat).label != scope.label:
            return None  # «¿quién lleva LS?» inside a ranking of Sub-CG: the Sub-CG named, not the ranking
        d = self.state.current()
        res = Executor(self.state.repo, cat, load_id=d.load_id).run(compile_query(focus, cat))
        sr = res.result(step.id)
        items = [(str(r.key[0]), r.labels[0] if r.labels else str(r.key[0])) for r in sr.rows if not r.extra and r.key]
        return axes[0].name, items[:MAX_ROWS]

    def owners(self, scope: Scope, focus: Any = None, cat: Any = None) -> MetaData:
        items = self._focus_items(scope, focus, cat)
        if items is not None:
            return self._owners_of_items(scope, *items)
        block = scope.block
        res = self.data.owners(block, scope.filters or None, missing=False)
        row = res["rows"][0] if res["rows"] else {"subject": scope.label, "owner": "sin bloque asignado"}
        head = Line(
            "meta.owners.top",
            {"perimetro": row["subject"][:1].upper() + row["subject"][1:], "codigo": row["owner"]},
        )
        body = [Line("meta.owners.named" if res["has_names"] else "meta.owners.no_names", {"libro": "Book1"})]
        return MetaData(
            "owners",
            scope.label,
            head,
            tuple(body),
            title="Responsable",
            request={"source": "owners", "scope": scope.label},
        )

    def _owners_of_items(self, scope: Scope, dim: str, items: list[tuple[str, str]]) -> MetaData:
        """«¿a quién le pido cuentas?»: the RESPONSIBLE BLOCK of each item of the answer in force, the engine's own owners
        function per item. The close has no people's names and it is said; the previous ranking is never re-printed."""
        req = _req_name("owners", scope=scope.label, items=len(items))
        if not items:
            return MetaData(
                "owners", scope.label, Line("meta.owners.no_items", {}), (), (), (), 0, title="Responsable",
                request={"source": "owners", "scope": scope.label},
            )  # fmt: skip
        body: list[Line] = []
        named = False
        for raw, shown in items:
            res = self.data.owners(None, {dim: raw}, missing=False)
            row = res["rows"][0] if res["rows"] else {"owner": "sin bloque asignado"}
            named = named or bool(res["has_names"])
            body.append(Line("meta.owners.item", {"item": shown, "codigo": row["owner"]}))
        head = Line("meta.owners.items_top", {"F_n": count("items", "Elementos con responsable", len(items), req)})
        if named:
            body.append(Line("meta.owners.named", {"libro": "Book1"}))
        return MetaData(
            "owners", scope.label, head, tuple(body), title="Responsable", items=tuple((dim, raw, shown) for raw, shown in items),
            request={"source": "owners", "scope": scope.label, "items": len(items)},
        )  # fmt: skip

    # ------------------------------------------------------------ provenance
    def provenance(self, focus: Any, cat: Any) -> MetaData:
        """The Book1 rows behind the figures of the answer in force: the focus query is re-run with the compiler and the
        executor alone (the same code path) and its own step provenance is read, not recomputed."""
        from app.agents.consulta.v4.compile import compile_query
        from app.agents.consulta.v4.execute.executor import Executor
        from app.agents.consulta.v4.state.model import shown_step

        if focus is None:
            raise MetaError("No hay una respuesta anterior de la que trazar la procedencia.")
        d = self.state.current()
        ep = compile_query(focus, cat)
        res = Executor(self.state.repo, cat, load_id=d.load_id).run(ep)
        step = shown_step(focus)
        sr = res.result(step.id)
        sp = sr.provenance
        req = _req_name("provenance", step=step.id, hashes=",".join(sp.request_hashes) if sp else "")
        n = sp.n_rows if sp else 0
        types = tuple(dict.fromkeys(sp.row_types)) if sp else ()
        m = d.manifest
        by_type = {str(k): int(v) for k, v in (m.get("rows_by_source") or {}).items()}
        head = Line(
            "meta.provenance.top",
            {"libro": "Book1", "perimetro": sr.compiled.perimeter_text or "todo el cierre",
             "F_filas": count("filas", "Filas de Book1 detrás de la cifra", n, req, n_rows=n, row_types=types),
             "carga": d.load_id},
        )  # fmt: skip
        body: list[Line] = []
        for rm in sr.compiled.measures:
            if rm.id in sr.compiled.shown or not sr.compiled.shown:
                body.append(
                    Line(
                        "meta.provenance.measure",
                        {
                            "libro": "Book1",
                            "medida": rm.label,
                            "formula": rm.formula,
                            "columnas": ", ".join(rm.leaves) or "—",
                        },
                    )
                )
        for t in types:
            if t in by_type:
                body.append(
                    Line(
                        "meta.provenance.row_type",
                        {
                            "tipo": t,
                            "F_n": count(
                                f"tipo:{t}",
                                f"Filas {t} de la carga",
                                by_type[t],
                                req,
                                n_rows=by_type[t],
                                row_types=(t,),
                            ),
                        },
                    )
                )
        body.append(
            Line(
                "meta.provenance.source",
                {"archivo": str(m.get("source_file") or "Book1"), "sha": str(m.get("sha256") or "")},
            )
        )
        return MetaData("provenance", sr.compiled.perimeter_text or "todo el cierre", head, tuple(body), title="Procedencia",
                        request={"source": "provenance", "hashes": list(sp.request_hashes) if sp else []})  # fmt: skip


# ---------------------------------------------------------------- helpers
def _rule_id(a: Any) -> str:
    parts = a.id.split(":")
    return parts[1] if len(parts) > 1 else a.rule


def _filter_words(severity: str | None, rule: str | None) -> str:
    parts = [p for p in (severity, f"de la regla {rule}" if rule else None) if p]
    return " ".join(parts)


def _rule_state(rule: str) -> Line:
    from app.agents.diagnostico.rules import load_rulebook

    r = next((r for r in load_rulebook().rules if r.id == rule), None)
    if r is not None and not r.enabled:
        return Line(
            "meta.alert_rules.off", {"regla": r.name, "motivo": r.disabled_reason or "sin umbral validado"}
        )
    return Line("meta.alerts.rule_clear", {"regla": r.name if r else rule})


def _by_lens(items: list[Any]) -> list[tuple[str, int]]:
    from app.api import lenses as L

    labels = {lid: ld.label for lid, ld in L.load_lenses().items()}
    c: Counter[str] = Counter()
    for a in items:
        names = a.lenses or [labels.get(a.id.split(":", 1)[0], a.id.split(":", 1)[0])]
        for n in dict.fromkeys(names):
            c[n] += 1
    return sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))


_UNIT_OF_ALERT = {"ratio": "%", "pp": "pp", "k$": "k$", "k€": "k€"}


def _alert_row(a: Any, req: str) -> Row:
    """One alert as the card shows it: the engine's own value / threshold strings, and the value behind them."""
    unit = _UNIT_OF_ALERT.get(a.unit, str(a.unit))
    scale = 100.0 if a.unit in ("ratio", "pp") else 1.0
    v = None if a.value is None else round(a.value * scale, 2)
    t = None if a.threshold is None else round(a.threshold * scale, 2)
    cells = {
        "value": Fig(
            f"alert:{a.id}:value",
            f"Valor de {a.rule}",
            v,
            unit,
            a.value_display or "n/s",
            req,
            formula=a.rule,
        ),
    }
    if a.threshold_display:
        cells["threshold"] = Fig(
            f"alert:{a.id}:threshold",
            f"Umbral de {a.rule}",
            t,
            unit,
            a.threshold_display,
            req,
            formula=a.rule,
        )
    place = a.location or a.path
    owner = f" · {a.owner}" if a.owner else ""
    return Row(f"{a.severity} · {a.rule} · {C.fence_label(place)}{owner}", cells)


def _num_fig(f: Fig) -> Fig:
    """A figure the engine gave as an es-ES display string ("−2.880,33 k$"): its value is read back from that string."""
    m = re.match(r"^\s*([−+-]?)\s*([\d.]+(?:,\d+)?)", f.display)
    if m is None:
        return f
    v = float(m.group(2).replace(".", "").replace(",", "."))
    unit = next((u for u in ("k$", "k€", "pp", "%") if f.display.rstrip().endswith(u)), f.unit)
    return Fig(
        f.key,
        f.label,
        -v if m.group(1) in ("−", "-") else v,
        unit,
        f.display,
        f.request,
        f.n_rows,
        f.row_types,
        f.formula,
    )


def _dir(direction: str) -> str:
    return "por debajo de" if direction == "lt" else "por encima de"


def _rule_fig(key: str, label: str, bound: float, unit: str, req: str) -> Fig:
    if unit == "ratio":
        return pct(key, label, bound, req)
    if unit == "pp":
        return Fig(key, label, round(bound * 100, 2), "pp", f"{fmt_num(bound * 100, 2)} pp", req)
    return amount(key, label, bound, unit, req)


def _scope_missing(rows: list[Any], scope: Scope) -> list[Any]:
    """Missing Rev rows of a perimeter, by the attributes the page's own rows carry."""
    attr = {"Master Client Level 1 Name": "client", "Sub-Ind": "sub_ind", "Sub-CG": "sub_cg", "Service Group": "service_group",
            "Segment Classification-NEW": "segmento", "MM-Cluster": "mm_cluster"}  # fmt: skip
    out = rows
    if scope.block:
        code = None if scope.block == NO_BLOCK_LABEL else scope.block
        out = [r for r in out if r.responsable == code]
    for dim, val in scope.filters.items():
        a = attr.get(dim)
        if a is None:
            raise MetaError(f"Missing Rev no se puede acotar por {dim}.")
        out = [r for r in out if fold(str(getattr(r, a) or "")) == fold(val)]
    return out
