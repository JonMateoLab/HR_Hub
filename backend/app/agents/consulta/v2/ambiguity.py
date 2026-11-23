"""One deterministic line when a word names two dimensions («Portugal» = Sub-CG PORTUGAL and Country/ Location
Portugal). The plan keeps the Sub-CG reading (consistent with the lenses, K-058); the other reading's figure comes
from the engine, never from the LLM, and is appended after verification like the perimeter footer.

TRACE: REQ FR-11 (TDS §7); K-058; ADR-0025; battery 2026-10-27 (g16) case 8
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.semantic import fold
from app.agents.consulta.v2.guards import _BASES  # noqa: PLC2701
from app.analysis.contracts import AggregateRequest, Plan
from app.analysis.data_access import DataAccess, DataError

COUNTRY = "Country/ Location"
_NAMES_COUNTRY = re.compile(r"pa[ií]s|country|ubicaci[oó]n|location|\bspain\b|\bespa[ñn]a\b", re.I)


def _metric(plan: Plan) -> str | None:
    if plan.intent == "puente_desviacion":
        base = (plan.metrics or ["Revenue"])[0].split(" B/(W)")[0]
        return f"{base} B/(W) Plan" if base in _BASES else None
    if plan.intent == "valor" and plan.metrics:
        dev = [m for m in plan.metrics if "B/(W)" in m]
        return (dev or plan.metrics)[0]
    return None


def ambiguity_note(plan: Plan, question: str, data: DataAccess) -> str:
    """«Portugal como Sub-CG; por país (Country/ Location) sería −25,41 k$ en Revenue B/(W) Plan.» or ""."""
    metric = _metric(plan)
    if metric is None or _NAMES_COUNTRY.search(question or "") or plan.perimeter.block:
        return ""
    sub = next((v for k, v in plan.perimeter.filters.items() if _is(k, "Sub-CG")), None)
    if not isinstance(sub, str):
        return ""
    values = getattr(data, "dimension_values", None)
    if values is None:
        return ""
    try:
        hit = next((c for c in values(COUNTRY) if fold(c) == fold(sub)), None)
        if hit is None:
            return ""
        rest = {k: v for k, v in plan.perimeter.filters.items() if not _is(k, "Sub-CG")}
        res = data.aggregate(AggregateRequest(metrics=[metric], filters={**rest, COUNTRY: hit}))
    except (DataError, C.ToolError):
        return ""
    disp = C.value_obj(res.total.get(metric), res.units[metric])["display"]
    return f"*{sub.title() if sub.isupper() else sub} como Sub-CG; por país ({COUNTRY.replace('/ ', '/')}) sería {disp} en {metric}.*"


def _is(key: str, dim: str) -> bool:
    try:
        return C.resolve_dimension(key) == dim
    except C.ToolError:
        return False


__all__: list[Any] = ["ambiguity_note"]
