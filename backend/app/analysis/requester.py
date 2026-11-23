"""Data Requester (step 2, deterministic): Plan -> aggregate requests -> raw results + FactBook.

One function per intent family; the only I/O is `DataAccess.aggregate/alerts/data_quality/explain`.
Defaults here (decomposition dimension, n, order) are policy, not LLM choices.

TRACE: REQ FR-11 (TDS §7); K-050, K-058; ADR-0018, ADR-0025
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.agents.consulta import catalog as C
from app.analysis.contracts import AggregateRequest, AggregateResult, Plan
from app.analysis.data_access import DataAccess, DataError
from app.analysis.evidence import FactBook
from app.analysis.materiality import aux_for

DEFAULT_DIM = "Sub-CG"
CLIENT_DIM = "Master Client Level 1 Name"
MAX_COMPARE = 20  # groups a comparison lists (every cluster / Sub-CG / Service Group of the close fits)
DETAIL_MAX = 60
BRIDGE_BASES = ("Revenue", "Sales", "Contract CI")
BW_SUFFIXES = (" B/(W) Plan Operations", " B/(W) Plan")


@dataclass
class Gathered:
    plan: Plan
    book: FactBook
    results: dict[str, AggregateResult] = field(default_factory=dict)
    side: dict[str, Any] = field(default_factory=dict)  # alerts / data_quality / definition payloads
    group_dim: str | None = None
    requests: int = 0


def bridge_columns(metric: str) -> tuple[str, str, str, str] | None:
    """(base, actual column, plan column, B/(W) column) for the metrics that have a plan bridge."""
    base = metric
    for suf in BW_SUFFIXES:
        if base.endswith(suf):
            base = base.removesuffix(suf)
            break
    if base not in BRIDGE_BASES:
        return None
    return base, base, f"{base} Plan", f"{base} B/(W) Plan"


def is_deviation(metric: str) -> bool:
    return "B/(W)" in metric


def default_group_dim(plan: Plan) -> str:
    if plan.group_by:
        return plan.group_by[0]
    return CLIENT_DIM if _scoped_to_group(plan) else DEFAULT_DIM


def _scoped_to_group(plan: Plan) -> bool:
    """A Sub-CG / Sub-Ind (a Responsable block is a Sub-Ind set) perimeter decomposes by client, not by Sub-CG."""
    for k in plan.perimeter.filters:
        try:
            if C.resolve_dimension(k) in ("Sub-CG", "Sub-Ind"):
                return True
        except C.ToolError:
            continue
    return plan.perimeter.block is not None


def _metrics(plan: Plan, fallback: tuple[str, ...]) -> list[str]:
    keys = [C.resolve_metric(m).key for m in plan.metrics] or list(fallback)
    return list(dict.fromkeys(keys))


def request_for(plan: Plan) -> AggregateRequest | None:
    """The single aggregate request of a data intent (None for intents without one)."""
    f = plan.perimeter.filters
    if plan.intent == "valor":
        ms = _metrics(plan, ("Revenue",))
        return AggregateRequest(
            metrics=ms,
            filters=f,
            aux=[c for c in aux_for(ms) if "Prior Year" in c or "Restated" in c]
            + (["Missing Revenues"] if "Missing CCI" in ms else []),
        )
        # the prior-year bases of a GILC % decide «no significativo» (qset S048): fetched, never shown on their own
    if plan.intent == "comparacion":
        ms = _metrics(plan, ("Revenue",))
        aux = aux_for(ms)
        return AggregateRequest(
            metrics=ms,
            filters=f,
            group_by=[default_group_dim(plan)],
            order_by=ms[0],
            order=plan.order if plan.order in ("asc", "desc") else "desc",
            limit=None if aux else (plan.n or MAX_COMPARE),
            aux=aux,
        )  # fmt: skip  (a ratio comparison fetches every group: materiality drops some before the cut)
    if plan.intent == "ranking_desviacion":
        ms = _metrics(plan, ("Revenue B/(W) Plan",))
        if plan.condition is not None and plan.condition.metric not in ms:
            ms = [plan.condition.metric, *ms]
        order = plan.order or ("asc" if is_deviation(ms[0]) else "desc")
        aux = aux_for(ms)
        wide = (
            bool(aux) or order == "abs" or plan.condition is not None
        )  # the analyzer cuts after its filters
        return AggregateRequest(
            metrics=ms, filters=f, group_by=[default_group_dim(plan)], order_by=ms[0],
            order="desc" if order == "abs" else order,
            limit=None if wide else (plan.n or 5) + RANK_BUFFER, aux=aux,
        )  # fmt: skip
    if plan.intent == "puente_desviacion":
        cols = bridge_columns((plan.metrics or ["Revenue"])[0])
        if cols is None:
            raise DataError("puente_desviacion solo admite Revenue, Sales o Contract CI (con plan)")
        _, actual, plan_col, bw = cols
        return AggregateRequest(
            metrics=[actual, plan_col, bw], filters=f, group_by=[default_group_dim(plan)],
            order_by=bw, order="asc",
        )  # fmt: skip
    if plan.intent == "composicion":
        m = C.resolve_metric((plan.metrics or ["Revenue"])[0])
        if m.unit not in ("k$", "k€"):
            raise DataError(f"composicion solo admite métricas aditivas en k$/k€; '{m.key}' es {m.unit}")
        return AggregateRequest(
            metrics=[m.key], filters=f, group_by=[default_group_dim(plan)], order_by=m.key, order="desc", limit=50,
        )  # fmt: skip
    if plan.intent == "causas":
        return AggregateRequest(metrics=list(CAUSE_METRICS), filters=f)
    if plan.intent == "detalle":
        ms = _metrics(plan, C.CORE_KPIS)
        dims = (plan.group_by or [DEFAULT_DIM])[:2]
        dev = is_deviation(ms[0]) or ms[0].endswith("vs Plan %")  # a deviation table lists the worst first
        return AggregateRequest(
            metrics=ms,
            filters=f,
            group_by=dims,
            order_by=ms[0],
            order=plan.order if plan.order in ("asc", "desc") else "asc" if dev else "desc",
            limit=plan.n or (DETAIL_MAX if len(ms) > 1 else 10),
        )  # fmt: skip  (a multi-metric answer is never cut at 10: every group up to DETAIL_MAX, fit audit #5)
    return None


CAUSE_METRICS = (
    "Revenue", "Revenue Plan", "Revenue B/(W) Plan", "Contract CI", "Contract CI Plan", "CCI%", "CCI% Plan",
    "CCI% B/(W) Plan", "Sales", "Sales Plan", "Sales B/(W) Plan", "B2B", "Missing Revenues",
)  # fmt: skip
RANK_BUFFER = 3  # extra rows fetched for rankings so excluding the unassigned bucket still leaves n
DRILL_TOP = 3  # contributors drilled one level down (client)
DRILL_CLIENTS = 3
DRILL_PREFIX = "drill:"


def _is_client_dim(dim: str) -> bool:
    return dim.startswith("Master Client")


def drill_candidates(plan: Plan, res: AggregateResult) -> list[tuple[str, str]]:
    """(raw group label, metric) of the top contributors of a bridge / ranking, excluding the small-accounts
    bucket (no clients) and blanks. Same selection as the analyzer's top drivers (|contribution|)."""
    dim = res.request.group_by[0]
    if _is_client_dim(dim):
        return []
    if plan.intent == "puente_desviacion":
        metric = res.request.order_by or res.request.metrics[-1]
        rows = sorted(res.rows, key=lambda r: (-abs(r.values.get(metric) or 0.0), str(r.group)))
    elif plan.intent == "ranking_desviacion":
        metric = res.request.metrics[0]
        rows = list(res.rows)
    else:
        return []
    from app.analysis.analyzer import is_small_accounts

    out = [(r.group[dim], metric) for r in rows if not is_small_accounts(r.group.get(dim))]
    return (
        out[: min(DRILL_TOP, plan.n or DRILL_TOP)] if plan.intent == "ranking_desviacion" else out[:DRILL_TOP]
    )


def drill_key(label: str) -> str:
    return DRILL_PREFIX + label


def _drill(plan: Plan, data: DataAccess, g: Gathered) -> None:
    """One extra aggregate per top contributor, one level down (clients), so the answer can name clients."""
    res = g.results["main"]
    dim = res.request.group_by[0]
    for label, metric in drill_candidates(plan, res):
        total = res.total.get(metric) or 0.0
        order = (
            "asc"
            if (total < 0 or plan.intent == "ranking_desviacion" and res.request.order == "asc")
            else "desc"
        )
        req = AggregateRequest(
            metrics=[metric], filters={**res.request.filters, dim: label}, group_by=[CLIENT_DIM],
            order_by=metric, order=order, limit=DRILL_CLIENTS + 1,
        )  # fmt: skip
        try:
            sub = data.aggregate(req)
        except DataError:
            continue  # a drill that cannot run must never break the answer
        g.book.register_request(sub)
        g.results[drill_key(label)] = sub
        g.requests += 1


PAIR_PREFIX = "pair:"
BD_KEY = "bd-plan"
BLOCK_METRIC = "Revenue B/(W) Plan"
BLOCK_KEY = "block-clients"
RECONCILIATION_TOPIC = "reconciliacion"
OWNERS_TOPICS = (
    "responsables_missing",
    "responsables",
)  # «¿a quién llamo para el Missing Rev?» / «¿quién es el responsable de LS?»
AGENDA_TOPIC = "agenda_comite"  # `acciones` with this topic = the CG Lead agenda («3 temas para el comité»)
MARGIN_METRIC = "CCI% B/(W) Plan"
MARGIN_KEY = "margin-clients"


def _has_client(plan: Plan) -> bool:
    return any(_is_client_dim(k) or C.resolve_dimension(k) == CLIENT_DIM for k in plan.perimeter.filters)


def _block_clients(plan: Plan, data: DataAccess, g: Gathered) -> None:
    """A block overview names the clients that weigh most in its Revenue vs plan (worst first)."""
    metric = (  # «¿por qué?» after a Sales gap: the clients that weigh most in SALES vs plan, not in Revenue
        "Sales B/(W) Plan"
        if plan.intent == "causas" and plan.metrics and plan.metrics[0].startswith("Sales")
        else BLOCK_METRIC
    )
    req = AggregateRequest(
        metrics=[metric], filters=plan.perimeter.filters, group_by=[CLIENT_DIM], order_by=metric,
        order="asc", limit=DRILL_CLIENTS + 2,
    )  # fmt: skip
    try:
        sub = data.aggregate(req)
    except DataError:
        return
    g.book.register_request(sub)
    g.results[BLOCK_KEY] = sub
    g.requests += 1


def is_margin_focus(plan: Plan) -> bool:
    """A «¿por qué cae el margen?» question: its clients are ranked by CCI% vs plan (pp), not by Revenue."""
    from app.agents.consulta.v2.rules import metric_family

    return (
        plan.intent == "causas"
        and bool(plan.metrics)
        and all(metric_family(m) == "margin" for m in plan.metrics)
    )


def _margin_clients(plan: Plan, data: DataAccess, g: Gathered) -> None:
    """Every client's CCI% vs plan (worst first) with the denominators the materiality gate needs."""
    req = AggregateRequest(
        metrics=[MARGIN_METRIC], filters=plan.perimeter.filters, group_by=[CLIENT_DIM], order_by=MARGIN_METRIC,
        order="asc", aux=aux_for([MARGIN_METRIC]),
    )  # fmt: skip
    try:
        sub = data.aggregate(req)
    except DataError:
        return
    g.book.register_request(sub)
    g.results[MARGIN_KEY] = sub
    g.requests += 1


def _bd_plan(plan: Plan, data: DataAccess, g: Gathered) -> None:
    """BD B/(W) Plan = BD Plan - BD Actual: when BD Plan is 0 the result is «sin plan de BD», not «sin desviación»
    (ISSUE-012, ISSUE-015): the plan total decides what the 0,00 k€ means."""
    try:
        res = data.aggregate(AggregateRequest(metrics=["BD Plan"], filters=plan.perimeter.filters))
    except DataError:
        return
    g.book.register_request(res)
    g.results[BD_KEY] = res
    g.requests += 1


def gather(plan: Plan, data: DataAccess) -> Gathered:
    book = FactBook(data.load_id, data.periods_available())
    g = Gathered(plan=plan, book=book)
    if plan.intent in ("sin_fuente", "fuera_de_alcance"):
        return g
    if (
        plan.intent == "alertas" and plan.versus
    ):  # «¿cuál es la más grave de las dos?»: the alerts of each named perimeter
        from app.agents.consulta.v2.pairs import side_label

        g.side["alerts_pair"] = [
            (side_label(per), data.alerts(per.lens, plan.level, block=per.block, filters=per.filters))  # type: ignore[call-arg]
            for per in plan.versus
        ]
        g.requests += len(plan.versus)
    elif plan.intent == "alertas":
        if (
            plan.perimeter.block or plan.perimeter.filters
        ):  # the entity's OWN alerts, never the close's (round 3, P9)
            g.side["alerts"] = data.alerts(  # type: ignore[call-arg]
                plan.perimeter.lens, plan.level, block=plan.perimeter.block, filters=plan.perimeter.filters
            )
        else:
            g.side["alerts"] = data.alerts(plan.perimeter.lens, plan.level)
        g.requests += 1
        if plan.alert_family and "alerts" in g.side and "error" not in g.side["alerts"]:
            from app.agents.consulta.v2.rules import ALERT_RULE_RX

            p, rx = g.side["alerts"], ALERT_RULE_RX[plan.alert_family]
            kept = [a for a in p["alerts"] if rx.search(a.get("rule") or "")]
            comp = p.get("component")
            if comp:
                comp = {**comp, "alerts": [a for a in comp["alerts"] if rx.search(a.get("rule") or "")]}
            g.side["alerts"] = {
                **p,
                "alerts": kept,
                "count_total": len(kept),
                "family_only": plan.alert_family,
                **({"component": comp} if comp else {}),
            }
        if plan.severity and "alerts" in g.side and "error" not in g.side["alerts"]:
            p = g.side["alerts"]
            kept = [a for a in p["alerts"] if a["severity"] == plan.severity]
            comp = p.get("component")
            if comp:
                comp = {**comp, "alerts": [a for a in comp["alerts"] if a["severity"] == plan.severity]}
            g.side["alerts"] = {
                **p,
                "alerts": kept,
                "count_total": len(kept),
                "severity_only": plan.severity,
                **({"component": comp} if comp else {}),
            }
    elif plan.intent == "acciones" and plan.topic in OWNERS_TOPICS:
        g.side["owners"] = data.owners(  # type: ignore[attr-defined]
            plan.perimeter.block, plan.perimeter.filters, plan.topic == OWNERS_TOPICS[0]
        )
        g.requests += 1
    elif plan.intent == "acciones" and plan.topic == AGENDA_TOPIC:
        g.side["agenda"] = data.committee_agenda()  # type: ignore[attr-defined]
        g.requests += 1
    elif plan.intent == "acciones":
        g.side["actions"] = data.actions(plan.perimeter.block, plan.perimeter.filters)  # type: ignore[attr-defined]
        g.requests += 1
    elif plan.intent == "calidad" and plan.topic == RECONCILIATION_TOPIC:
        g.side["reconciliation"] = data.reconciliation()  # type: ignore[attr-defined]
        g.requests += 1
    elif plan.intent == "calidad":
        g.side["data_quality"] = data.data_quality()
        g.requests += 1
    elif plan.intent == "definicion":
        for m in plan.metrics[:3]:
            g.side.setdefault("definitions", []).append(data.explain(m))
            g.requests += 1
    elif plan.intent == "comparacion" and plan.versus:
        ms = _metrics(plan, ("Revenue B/(W) Plan",))
        for i, side in enumerate(plan.versus):  # each named perimeter alone, the same metrics (round 3, P3)
            res = data.aggregate(AggregateRequest(metrics=ms, filters=side.filters, aux=aux_for(ms)))
            book.register_request(res)
            g.results[f"{PAIR_PREFIX}{i}"] = res
            g.requests += 1
    else:
        req = (
            request_for(plan)
            if plan.derive != "backlog_trimestres"
            else AggregateRequest(
                metrics=[*plan.metrics, "Current FY Backlog"], filters=plan.perimeter.filters
            )
        )  # the four quarters + their sum, side by side (no group_by: they are columns, not groups)
        assert req is not None
        res = data.aggregate(req)
        book.register_request(res)
        g.results["main"] = res
        g.group_dim = req.group_by[0] if req.group_by else None
        g.requests += 1
        simple_rank = (
            plan.intent == "ranking_desviacion"
            and not req.aux
            and plan.order != "abs"
            and plan.condition is None
        )
        if (plan.intent == "puente_desviacion" or simple_rank) and g.group_dim:
            _drill(plan, data, g)
        if plan.intent == "valor" and plan.perimeter.block and not _has_client(plan):
            _block_clients(plan, data, g)
        if plan.intent == "valor" and "BD B/(W) Plan" in req.metrics:
            _bd_plan(plan, data, g)
        if plan.intent == "causas" and not _has_client(plan):
            (_margin_clients if is_margin_focus(plan) else _block_clients)(plan, data, g)
    return g
