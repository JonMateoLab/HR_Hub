"""Missing Rev tracking, reconciliation report and export stub (Consulta lives in routers/consulta.py).

TRACE: REQ FR-08, FR-04 (TDS §8)
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.agents.diagnostico.engine import encode_path
from app.api import missing_rev as MR
from app.api import schemas as S
from app.api.deps import current_load, get_state, parse_filters
from app.api.identity import User, current_user
from app.api.state import LoadedData
from app.engine import reconcile as RC

router = APIRouter(prefix="/api")


def _filters(
    responsable: str | None = Query(None),
    sub_cg: str | None = Query(None),
    segmento: str | None = Query(None),
    mm_cluster: str | None = Query(None),
    sg: str | None = Query(None),
    estado: str | None = Query(None),
) -> dict[str, str | None]:
    if estado and estado not in MR.ESTADOS:
        raise HTTPException(
            422, "Estado desconocido: usa sin_revisar, recuperable, parcial o no_recuperable."
        )
    return {
        "responsable": responsable, "sub_cg": sub_cg, "segmento": segmento,
        "mm_cluster": mm_cluster, "sg": sg, "estado": estado,
    }  # fmt: skip


def _all_rows(request: Request, d: LoadedData) -> list[S.MissingRevRow]:
    st = get_state(request)
    return MR.list_rows(st.repo, d.load_id, d.period_key, st.tracking_db, st.defs)


@router.get("/missing-rev", response_model=list[S.MissingRevRow])
def get_missing_rev(
    request: Request, d: LoadedData = Depends(current_load), f: dict[str, str | None] = Depends(_filters)
) -> list[S.MissingRevRow]:
    return [r for r in _all_rows(request, d) if MR.matches(r, f)]


@router.get("/missing-rev/summary", response_model=MR.MissingRevSummary)
def get_missing_rev_summary(
    request: Request, d: LoadedData = Depends(current_load), f: dict[str, str | None] = Depends(_filters)
) -> MR.MissingRevSummary:
    rows = _all_rows(request, d)
    return MR.summary(get_state(request).repo, d.load_id, rows, [r for r in rows if MR.matches(r, f)])


@router.get("/missing-rev/history", response_model=list[MR.HistoryEntry])
def get_missing_rev_history(
    request: Request, contract: str = Query(...), d: LoadedData = Depends(current_load)
) -> list[MR.HistoryEntry]:
    return MR.history(get_state(request).tracking_db, d.period_key, contract)


@router.put("/missing-rev", response_model=S.MissingRevRow)
def put_missing_rev(
    body: S.MissingRevUpdate,
    request: Request,
    d: LoadedData = Depends(current_load),
    user: User = Depends(current_user),
) -> S.MissingRevRow:
    st = get_state(request)
    try:
        return MR.update(st.repo, d.load_id, d.period_key, st.tracking_db, st.defs, body, user.user)
    except KeyError as e:
        raise HTTPException(404, f"Fila Missing Rev desconocida: {body.contract}") from e
    except MR.TrackingError as e:
        raise HTTPException(422, str(e)) from e


def _diff_link(view: str, path: list[Any]) -> str | None:
    if view == "missing-rev":
        return "/missing-rev"
    enc = encode_path(path)
    return f"/explore/{view}?{urlencode({'path': enc}, quote_via=quote)}" if enc else f"/explore/{view}"


def _verdict_text(s: dict[str, Any], pct: float | None) -> str:
    n = s["explained"] + s["unexplained"]
    if s["verdict"] == "ok":
        return "Sin diferencias"
    below = pct is not None and pct < 98.0
    if s["verdict"] == "explicado":
        tail = ": por debajo del 98 %, pero todas tienen causa" if below else ""
        return f"Explicado: {n} diferencias, todas con causa{tail}"
    return f"Sin explicar: {s['unexplained']} de {n} diferencias sin causa"


@router.get("/reconciliation", response_model=S.ReconciliationReport)
def reconciliation(request: Request, _: LoadedData = Depends(current_load)) -> S.ReconciliationReport:
    """reports/reconciliation.json mapped to types.ts. No report for this load -> no sheets (never a fake 100 %)."""
    rep = get_state(request).reconciliation_report()
    if rep is None:
        return S.ReconciliationReport(sheets=[])
    sheets = []
    for s in rep["sheets"]:
        # cause / verdict are read from the diff list (works on reports written before the summary fields)
        summ = RC.summarise_diffs(s["diffs"])
        ex = RC.explained_pct(s["cells_compared"], s["cells_matched"], s["diffs"])
        sheets.append(
            S.ReconciliationSheet(
                sheet=s["sheet"],
                cells_compared=s["cells_compared"],
                cells_matching=s["cells_matched"],
                match_pct=None if s["pct"] is None else s["pct"] / 100.0,
                meets_target=s.get("meets_target"),
                explained=summ["explained"],
                unexplained=summ["unexplained"],
                verdict=summ["verdict"],
                verdict_text=_verdict_text(summ, s["pct"]),
                match_pct_explained=None if ex is None else ex / 100.0,
                causes=[S.ReconciliationCause(**c) for c in summ["causes"]],
                differences=[_difference(d) for d in s["diffs"]],
            )
        )
    return S.ReconciliationReport(
        sheets=sheets,
        target=rep.get("target_pct", 98.0) / 100.0,
        all_explained=all(x.verdict != "sin_explicar" for x in sheets),
        root_cause=rep.get("root_cause") or RC.root_cause_text(rep),
    )


def _difference(d: dict[str, Any]) -> S.ReconciliationDifference:
    key = RC.cause_key(d["class"], d.get("note", ""), d["row_kind"])
    label, _, explained = RC.CAUSES[key]
    return S.ReconciliationDifference(
        path=encode_path(d["path"]),
        column=d["column"],
        expected=d["sheet_value"],
        actual=d["engine_value"],
        cause=d["class"] + (f": {d['note']}" if d.get("note") else ""),
        view=d["view"],
        kpi=d["kpi"],
        unit=RC.UNITS.get(d["kpi"]),
        delta=d["delta"],
        cause_key=key,
        cause_label=label,
        explained=explained,
        link=_diff_link(d["view"], d["path"]),
    )


@router.get("/export.xlsx")
def export_xlsx(
    request: Request,
    d: LoadedData = Depends(current_load),
    filters: dict[str, str] = Depends(parse_filters),
):
    """FR-05: the PRD Close as a static, deterministic .xlsx (engine/export.py), streamed with its filename."""
    from fastapi import Response

    from app.engine.export import build_prd_close

    state = get_state(request)
    data, info = build_prd_close(
        state.repo,
        state.global_filters(filters) or None,
        load_id=d.load_id,
        fy=d.meta.get("fy"),
        tracking_db=state.tracking_db,
        reconciliation=state.reconciliation_report(),
        defs=state.defs,
    )
    return Response(
        data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{info["filename"]}"'},
    )
