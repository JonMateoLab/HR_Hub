"""Loads and data quality: POST /api/loads, GET /api/loads/current, GET /api/quality, GET /api/filters.

TRACE: REQ FR-01, FR-02, FR-12 (TDS §8)
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.api import filters as F
from app.api import quality as Q
from app.api import schemas as S
from app.api.deps import current_load, get_state
from app.api.state import AppState, LoadedData
from app.ingest.loader import IngestError

router = APIRouter(prefix="/api")


def to_load(d: LoadedData) -> S.Load:
    return S.Load(
        id=d.load_id,
        period=d.period_label,
        rows_by_source={k: int(v) for k, v in d.manifest["rows_by_source"].items()},
        sha256=d.manifest["sha256"],
        dq_summary=Q.summary(Q.build_issues(d.dq)),
        synthetic=os.environ.get("SPP_DEMO_SYNTHETIC") == "1",
    )


@router.get("/loads/current", response_model=S.Load)
def loads_current(d: LoadedData = Depends(current_load)) -> S.Load:
    return to_load(d)


async def _path_from_request(request: Request, tmp: Path) -> Path:
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        form = await request.form()
        up = form.get("file")
        if up is None or not hasattr(up, "read"):
            raise HTTPException(422, "Falta el campo `file` (Book1 .xlsx)")
        dest = tmp / "Book1.xlsx"
        dest.write_bytes(await up.read())
        return dest
    try:
        body = await request.json()
    except ValueError as e:
        raise HTTPException(422, 'Se espera multipart (`file`) o JSON {"path": ...}') from e
    p = Path(str(body.get("path", ""))).expanduser() if isinstance(body, dict) else Path("")
    if p.suffix.lower() != ".xlsx" or not p.is_file():
        raise HTTPException(422, f"`path` debe ser un .xlsx existente: {p}")
    return p


@router.post("/loads", response_model=S.Load)
async def post_loads(request: Request) -> S.Load:
    state: AppState = get_state(request)
    with tempfile.TemporaryDirectory() as tmp:
        path = await _path_from_request(request, Path(tmp))
        try:
            d = await run_in_threadpool(state.ingest, path)
        except (
            IngestError
        ) as e:  # Book1 invalid: reject with the column diff, keep the previous load (TDS §12)
            raise HTTPException(422, e.to_dict()) from e
    return to_load(d)


@router.get("/quality", response_model=S.DQReport)
def quality(request: Request, d: LoadedData = Depends(current_load)) -> S.DQReport:
    issues = Q.build_issues(d.dq)
    v = Q.verdict(issues, get_state(request).reconciliation_report(), d.manifest)
    return S.DQReport(load_id=d.load_id, period=d.period_label, issues=issues, verdict=v)


@router.get("/filters", response_model=S.FiltersResponse)
def filter_options(d: LoadedData = Depends(current_load)) -> S.FiltersResponse:
    return S.FiltersResponse(**F.options(d.distinct_frame([*F.FILTER_COLUMN.values(), *F.PERIOD_COLUMNS])))
