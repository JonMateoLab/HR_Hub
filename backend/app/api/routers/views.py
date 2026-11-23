"""Views, lenses, drill and alerts.

TRACE: REQ FR-06, FR-07, FR-09, FR-12 (TDS §8)
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from app.agents.diagnostico.rules import load_rulebook
from app.api import drill as DR
from app.api import filters as F
from app.api import lens_filters as LF
from app.api import lenses as L
from app.api import nodes as N
from app.api import schemas as S
from app.api.deps import Target, api_node, current_load, get_state, parse_filters, resolve_target
from app.api.state import LoadedData
from app.engine.views import resolve
from app.lenses import BadBlock, build_page, resolve_block
from app.lenses.responsable import block_alerts

router = APIRouter(prefix="/api")


@router.get("/views", response_model=list[S.ViewSummary])
def list_views(request: Request, _: LoadedData = Depends(current_load)) -> list[S.ViewSummary]:
    state = get_state(request)
    out = []
    for vid, v in state.defs.items():
        rv = resolve(v, state.defs)
        label = v.sheet + (f" · {rv.block}" if rv.block else "")
        out.append(S.ViewSummary(id=vid, label=label))
    return out


@router.get("/views/resolve")
def resolve_view(
    request: Request, view: str, path: str | None = None, _: LoadedData = Depends(current_load)
) -> dict[str, str]:
    """Old composite-lens link (/explore/<lens>?path=) -> canonical PRD view + path ({view, path}).
    A real view id maps to itself."""
    state = get_state(request)
    if view in state.defs:
        return {"view": view, "path": path or ""}
    tgt = L.canonical_target(view, N.decode_path(path))
    if tgt is None:
        raise HTTPException(404, f"Vista o lente desconocida: {view}")
    return {"view": tgt[0], "path": N.encode_path(tgt[1])}


@router.get("/views/{view_id}", response_model=S.ViewNode)
def get_view(
    view_id: str,
    request: Request,
    path: str | None = None,
    filters: dict[str, str] = Depends(parse_filters),
    _: LoadedData = Depends(current_load),
) -> S.ViewNode:
    """Node at `path` with children and grandchildren (depth 2). `view_id` may be a lens id (/explore/<lens>)."""
    state = get_state(request)
    t = resolve_target(state, view_id, path, filters)
    if t.node is None:
        assert t.built is not None
        return L.lens_view(t.built)
    return api_node(t, depth=2)


def _lens_filters(state, request: Request, lens: str, filters: dict[str, str]) -> dict[str, str]:
    """Lens-specific params of the request (`?block=&sub_ind=&segment=...`, only the lens' own), validated against
    the real options (422 otherwise)."""
    lf = LF.parse(lens, request.query_params)
    try:
        LF.validate(state, lens, lf, filters)
    except F.FilterError as e:
        raise HTTPException(422, str(e)) from e
    return lf


@router.get("/lenses/{lens}/filters", response_model=list[S.LensFilter])
def lens_filters(
    lens: str,
    request: Request,
    filters: dict[str, str] = Depends(parse_filters),
    _: LoadedData = Depends(current_load),
) -> list[S.LensFilter]:
    """The lens-specific filters (ADR-0028) with their options, read from the lens' real view tree. Dependent
    filters follow the current selection (`?block=NS` narrows Sub-Ind to that block's)."""
    if lens not in L.load_lenses():
        raise HTTPException(404, f"Lente desconocida: {lens}")
    state = get_state(request)
    return LF.options(state, lens, LF.parse(lens, request.query_params), filters)


@router.get("/lenses/{lens}", response_model=S.LensPage)
def get_lens(
    lens: str,
    request: Request,
    block: str | None = Query(None, description="responsable only: NS|JMP|AM|JC|BP|AG|MO (default: first)"),
    filters: dict[str, str] = Depends(parse_filters),
    _: LoadedData = Depends(current_load),
) -> S.LensPage:
    """One page per persona lens (ADR-0026): the previous {cards, view, alerts, thresholds, provisional}
    plus `layout`, `title`, `question` and `sections[]` (docs/design/16-LENS-DESIGNS.md).
    Lens-specific filters (ADR-0028) are flat query params, see GET /api/lenses/{lens}/filters."""
    if lens not in L.load_lenses():
        raise HTTPException(404, f"Lente desconocida: {lens}")
    state = get_state(request)
    lf = _lens_filters(state, request, lens, filters)
    try:
        return build_page(state, lens, filters, block, lf)
    except BadBlock as e:
        raise HTTPException(422, str(e)) from e
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


# Identification columns of the Book1 rows table (Explorer drill and CSV), shown in this order when present.
_DRILL_EXTRA_COLUMNS = ["Contract Number", "Sub-Ind", "Country/ Location"]


def _drill_rows(state, view, path, filters, d):  # noqa: ANN001, ANN202
    t: Target = resolve_target(state, view, path, filters)
    if t.node is None or t.view is None:
        raise HTTPException(422, "Elige un nodo (path) de una parte de la lente")
    gf = state.global_filters(filters)
    rv = resolve(t.view, state.defs)
    cols = list(dict.fromkeys(DR.needed_columns(rv) + _DRILL_EXTRA_COLUMNS))
    rows = N.node_rows_page(state.repo, d.load_id, t.view, state.defs, t.node.path, gf, cols)
    return t, rv, cols, rows


@router.get("/drill", response_model=S.DrillResponse)
def drill(
    request: Request,
    view: str,
    path: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    filters: dict[str, str] = Depends(parse_filters),
    d: LoadedData = Depends(current_load),
) -> S.DrillResponse:
    state = get_state(request)
    t, rv, cols, rows = _drill_rows(state, view, path, filters, d)
    kids = [
        N.to_api(c, t.cols, prefix=t.prefix, base_depth=t.base_depth, level_offset=t.level_offset, depth=0)
        for c in t.node.children
    ]
    return S.DrillResponse(
        children=kids,
        book1_rows=DR.page_rows(rows, cols, page, page_size),
        page=page,
        page_size=page_size,
        total=int(len(rows)),
        formula=DR.formula(t.node, rv, int(len(rows)), api_node(t, 0).path),
    )


@router.get("/drill.csv")
def drill_csv(
    request: Request,
    view: str,
    path: str | None = None,
    filters: dict[str, str] = Depends(parse_filters),
    d: LoadedData = Depends(current_load),
) -> Response:
    """Every Book1 row behind the node (same columns and order as the drill table), as CSV (UTF-8 with BOM for Excel)."""
    state = get_state(request)
    _, _, cols, rows = _drill_rows(state, view, path, filters, d)
    present = [c for c in cols if c in rows.columns]
    ordered = rows.sort_values(DR.SORT_BY, ascending=False, na_position="last", kind="mergesort")[present]
    body = "\ufeff" + ordered.to_csv(index=False)
    return Response(
        body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="book1-nodo.csv"'},
    )


# Unit of each Diagnóstico metric's threshold (see config/alerts.yaml header).
_RULE_UNITS = {
    "rev_bw_plan_pct": "ratio",
    "sales_bw_plan_pct": "ratio",
    "cci_bw_plan_pp": "pp",
    "cci_bw_lfy_pp": "pp",
    "missing_rev_abs": "k$",
    "unmapped_plan": "k$",
}


@router.get("/alerts/rules")
def alert_rules() -> dict:
    """Read-only rulebook (config/alerts.yaml) so leaders can see why something is flagged.

    Deterministic rules, no LLM. Thresholds are provisional until business validates them (D5).
    """
    book = load_rulebook()
    rules = [
        {
            "id": r.id,
            "name": r.name,
            "metric": r.metric,
            "unit": _RULE_UNITS.get(r.metric, "ratio"),
            "direction": r.threshold.direction,
            "threshold": r.threshold.bound,
            "alerta": r.severity_bands.alerta,
            "revisar": r.severity_bands.revisar,
            "min_abs": r.min_abs,
            "min_abs_unit": "k$",
            "min_abs_note": r.min_abs_note,
            "levels": r.levels,
            "enabled": r.enabled,
            "disabled_reason": r.disabled_reason,
            "status": r.status,
            "validated_by": r.validated_by,
            "validated_at": r.validated_at,
            "validated_note": r.validated_note,
        }
        for r in book.rules
    ]
    return {
        "version": book.version,
        "status": book.status,
        "source": "config/alerts.yaml",
        "defined_by": "Reglas deterministas (sin LLM). Umbrales provisionales (PRD §15 D5) pendientes de validar por negocio.",
        "rules": rules,
        "coherence": {
            "id": book.coherence.id,
            "name": book.coherence.name,
            "tolerance": book.coherence.tolerance,
            "status": book.coherence.status,
        },
        "reconciliation": {
            "id": book.reconciliation.id,
            "name": book.reconciliation.name,
            "target": book.reconciliation.target,
            "status": book.reconciliation.status,
        },
    }


@router.get("/alerts", response_model=S.AlertsResponse)
def alerts(
    request: Request,
    level: str | None = None,
    lens: str | None = None,
    filters: dict[str, str] = Depends(parse_filters),
    _: LoadedData = Depends(current_load),
) -> S.AlertsResponse:
    state = get_state(request)
    if lens:
        if lens not in L.load_lenses():
            raise HTTPException(404, f"Lente desconocida: {lens}")
        lf = _lens_filters(state, request, lens, filters)
        try:
            built = L.build_lens(state, lens, F.with_lens_filters(filters, lens, lf))
            blk, _blocks = resolve_block(built, lf.get("block")) if lf.get("block") else (None, None)
        except BadBlock as e:
            raise HTTPException(422, str(e)) from e
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        items = built.alerts if blk is None else block_alerts(built, blk)
    else:
        items = L.all_alerts(state, filters)
    if level:
        items = [a for a in items if a.level == level]
    return S.AlertsResponse(alerts=items, thresholds=L.lens_thresholds(), grouped=L.grouped_alerts(items))
