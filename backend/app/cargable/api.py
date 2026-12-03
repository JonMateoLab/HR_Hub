"""Read-only FastAPI app of the chargeability monitor. Bind 127.0.0.1 only (confidential data, spec A4).

Run: ``uv run uvicorn app.cargable.api:app --host 127.0.0.1 --port 8100``
The API never ingests: loads are created by the CLI (``python -m app.cargable.ingest --save``).
Every endpoint serves the most recent cut unless ``as_of=YYYY-MM-DD`` (or ``load_id``) picks another one.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app import methodology
from app.attrition import api as attrition_api
from app.attrition.store import AttritionStore
from app.cargable import alerts, ask, quality, report, views, ytd
from app.cargable.repo import CargableRepository, RepositoryError, StoredLoad
from app.hcplan import api as hcplan_api
from app.hcplan.store import PlanStore
from app.hr_semantic import api as hr_semantic_api
from app.supply import api as supply_api
from app.supply.store import SupplyStore
from app.talent import api as talent_api
from app.talent.store import TalentStore

ALLOWED_ORIGINS = ["http://localhost:3000", "http://localhost:3001"]
Period = Annotated[str, Query(pattern="^(PTD|QTD)$", description="PTD or QTD")]
# Las pantallas que leen una seleccion admiten ademas el ejercicio, que no viene en el extracto y se encadena con
# los cortes guardados (``ytd``, ADR-0052). Las alertas, la calidad y Consulta siguen con los dos del fichero.
ViewPeriod = Annotated[str, Query(pattern="^(PTD|QTD|YTD)$", description="PTD, QTD or YTD (chained)")]
Dim = Annotated[
    str, Query(pattern="^(country|mgmt_level|job_family|industry)$", description="dimension to cut by")
]
AsOf = Annotated[
    str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$", description="cut date, default: the latest")
]


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    period: str = Field(default="PTD", pattern="^(PTD|QTD)$")
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


def _warm_alerts(repo: CargableRepository) -> None:
    """Compute the current cut's alerts for both periods in the background, so nobody pays for the first request."""
    try:
        lid = repo.current_load_id()
        if lid:
            load = repo.get(lid)
            for period in views.PERIODS:
                alerts.evaluate_for(repo, load, period)
    except Exception:  # noqa: BLE001  warming is an optimisation: a failure here surfaces on the first real request
        logging.getLogger(__name__).warning("alerts warm-up failed", exc_info=True)


def _warm_hcplan(store: PlanStore) -> None:
    try:
        plan = store.get()  # reads the export, then prepares the heaviest views
        for dim in ("unit", "level", "country"):
            plan.dimension(dim)
    except Exception:  # noqa: BLE001  warming is an optimisation: the first real request reports the error
        logging.getLogger(__name__).warning("HC Plan warm-up failed", exc_info=True)


def _warm_supply(store: SupplyStore) -> None:
    try:
        store.get()
    except Exception:  # noqa: BLE001  warming is an optimisation: the first real request reports the error
        logging.getLogger(__name__).warning("Supply & Demand warm-up failed", exc_info=True)


def _warm_talent(store: TalentStore) -> None:
    try:
        store.get()
    except Exception:  # noqa: BLE001  warming is an optimisation: the first real request reports the error
        logging.getLogger(__name__).warning("Talent Acquisition warm-up failed", exc_info=True)


def _warm_attrition(store: AttritionStore) -> None:
    try:
        store.get()
    except Exception:  # noqa: BLE001  warming is an optimisation: the first real request reports the error
        logging.getLogger(__name__).warning("Attrition warm-up failed", exc_info=True)


def create_app(
    repo: CargableRepository | None = None,
    hcplan: PlanStore | None = None,
    supply: SupplyStore | None = None,
    talent: TalentStore | None = None,
    attrition: AttritionStore | None = None,
) -> FastAPI:
    app = FastAPI(title="Chargeability Monitor API", version="0.2.0")
    app.state.repo = repo or CargableRepository()
    app.state.hcplan = hcplan or PlanStore()
    app.include_router(hcplan_api.create_router())
    app.state.supply = supply or SupplyStore()
    app.include_router(supply_api.create_router())
    app.state.talent = talent or TalentStore()
    app.include_router(talent_api.create_router())
    app.state.attrition = attrition or AttritionStore()
    app.include_router(attrition_api.create_router())
    app.include_router(methodology.create_router())
    app.include_router(hr_semantic_api.create_router())
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            *ALLOWED_ORIGINS,
            *(o for o in os.environ.get("CARGABLE_CORS_EXTRA_ORIGINS", "").split(",") if o),
        ],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    def _with_basis(body: dict, basis: dict | None) -> dict:
        """Una respuesta con el aviso de donde sale el periodo, cuando el periodo no viene del extracto."""
        return {**body, "period_basis": basis} if basis else body

    def load_of(request: Request, load_id: str | None = None, as_of: str | None = None) -> StoredLoad:
        try:
            return request.app.state.repo.get(load_id, as_of)
        except RepositoryError as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/health")
    def health(request: Request) -> dict:
        repo_ = request.app.state.repo
        return {"status": "ok", "current_load": repo_.current_load_id(), "loads": repo_.list_loads()}

    @app.get("/api/cargable/cuts")
    def cuts(request: Request) -> dict:
        repo_ = request.app.state.repo
        return {"current": repo_.current_load_id(), "cuts": repo_.cuts()}

    @app.get("/api/cargable/summary")
    def summary(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return views.summary(load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/views/service")
    def view_service(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return views.by_service(load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/views/level")
    def view_level(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return views.by_level(load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/views/service-level")
    def view_service_level(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return views.service_by_level(load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/views/dimension")
    def view_dimension(
        request: Request,
        dim: Dim,
        period: Period = "PTD",
        path: str | None = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        try:
            return views.by_dimension(load_of(request, load_id, as_of), period, dim, path)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/tree")
    def tree(
        request: Request,
        period: Period = "PTD",
        path: str | None = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        try:
            return views.tree(load_of(request, load_id, as_of), period, path)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/bridge")
    def bridge(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return views.bridge(load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/evolution")
    def evolution(
        request: Request,
        period: Period = "PTD",
        country: Annotated[str | None, Query(max_length=80)] = None,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        l4: Annotated[str | None, Query(max_length=120)] = None,
        l5: Annotated[str | None, Query(max_length=120)] = None,
        l6: Annotated[str | None, Query(max_length=120)] = None,
        level: Annotated[str | None, Query(max_length=80, description="Management Level Group")] = None,
        mgmt_level: Annotated[str | None, Query(max_length=80, description="Management Level (career level)")] = None,
    ) -> dict:
        """Every cut for Iberia and its services, or for the selection the filters describe (its own line and its children's)."""
        try:
            loads = request.app.state.repo.get_all()
            if not any((country, l3, l4, l5, l6, level, mgmt_level)):
                return views.evolution(loads, period)
            return report.evolution_for(loads, period, country or None, l3 or None, l4 or None, l5 or None, l6 or None, level or None, mgmt_level or None)
        except views.UnknownNode as e:
            raise HTTPException(404, "No cuts available: run `python -m app.cargable.ingest --save`") from e

    @app.get("/api/cargable/report")
    def report_(
        request: Request,
        period: ViewPeriod = "PTD",
        country: Annotated[str | None, Query(max_length=80)] = None,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        l4: Annotated[str | None, Query(max_length=120)] = None,
        l5: Annotated[str | None, Query(max_length=120)] = None,
        l6: Annotated[str | None, Query(max_length=120)] = None,
        level: Annotated[str | None, Query(max_length=80, description="Management Level Group")] = None,
        mgmt_level: Annotated[str | None, Query(max_length=80, description="Management Level (career level)")] = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """The report page: a selection of Iberia (all, a country, an Org Unit L3 > L4 > L5 > L6, or both) with its tables and trend."""
        repo_ = request.app.state.repo
        cur = load_of(request, load_id, as_of)
        loads = [cur if c["load_id"] == cur.load_id else repo_.get(c["load_id"]) for c in repo_.cuts()]
        cur, loads, basis = ytd.prepare(cur, loads, period)
        try:
            return _with_basis(report.report(cur, loads, period, country or None, l3 or None, l4 or None, l5 or None, l6 or None, level or None, mgmt_level or None), basis)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/focus")
    def focus_(
        request: Request,
        period: ViewPeriod = "PTD",
        country: Annotated[str | None, Query(max_length=80)] = None,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        l4: Annotated[str | None, Query(max_length=120)] = None,
        l5: Annotated[str | None, Query(max_length=120)] = None,
        l6: Annotated[str | None, Query(max_length=120)] = None,
        level: Annotated[str | None, Query(max_length=80, description="Management Level Group")] = None,
        mgmt_level: Annotated[str | None, Query(max_length=80, description="Management Level (career level)")] = None,
        by: Annotated[str, Query(pattern="^(org|level|country|mgmt_level|job_family|industry)$")] = "org",
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """Focus: one selection as a meeting reads it (hours, who is worst by which measure, gross and net deficit, the rows)."""
        repo_ = request.app.state.repo
        cur = load_of(request, load_id, as_of)
        loads = [cur if c["load_id"] == cur.load_id else repo_.get(c["load_id"]) for c in repo_.cuts()]
        cur, loads, basis = ytd.prepare(cur, loads, period)
        try:
            return _with_basis(report.focus(cur, loads, period, country or None, l3 or None, l4 or None, l5 or None, l6 or None, level or None, by, mgmt_level or None), basis)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/hours")
    def hours_(
        request: Request,
        cat: Annotated[str, Query(pattern="^(BD|MD&I|M&O|S&U|PD&R|Absence)$", description="non-chargeable category")],
        period: ViewPeriod = "PTD",
        country: Annotated[str | None, Query(max_length=80)] = None,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        l4: Annotated[str | None, Query(max_length=120)] = None,
        l5: Annotated[str | None, Query(max_length=120)] = None,
        l6: Annotated[str | None, Query(max_length=120)] = None,
        level: Annotated[str | None, Query(max_length=80, description="Management Level Group")] = None,
        mgmt_level: Annotated[str | None, Query(max_length=80, description="Management Level (career level)")] = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """Hours: where the hours of one non-chargeable category are (by Org Unit, level, country, job family, industry) and its trend."""
        repo_ = request.app.state.repo
        cur = load_of(request, load_id, as_of)
        loads = [cur if c["load_id"] == cur.load_id else repo_.get(c["load_id"]) for c in repo_.cuts()]
        cur, loads, basis = ytd.prepare(cur, loads, period)
        try:
            return _with_basis(report.hours(cur, loads, period, cat, country or None, l3 or None, l4 or None, l5 or None, l6 or None, level or None, mgmt_level or None), basis)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/analysis")
    def analysis_(
        request: Request,
        period: ViewPeriod = "PTD",
        country: Annotated[str | None, Query(max_length=80)] = None,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        l4: Annotated[str | None, Query(max_length=120)] = None,
        l5: Annotated[str | None, Query(max_length=120)] = None,
        l6: Annotated[str | None, Query(max_length=120)] = None,
        level: Annotated[str | None, Query(max_length=80, description="Management Level Group")] = None,
        mgmt_level: Annotated[str | None, Query(max_length=80, description="Management Level (career level)")] = None,
    ) -> dict:
        """Analysis: what a single photo does not say, over every published cut, for the selection of the filters."""
        repo_ = request.app.state.repo
        try:
            loads = [repo_.get(c["load_id"]) for c in repo_.cuts()]
            _, loads, basis = ytd.prepare(loads[-1], loads, period)
            return _with_basis(report.analysis(loads, period, country or None, l3 or None, l4 or None, l5 or None, l6 or None, level or None, mgmt_level or None), basis)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/filter-options")
    def filter_options(
        request: Request,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        l4: Annotated[str | None, Query(max_length=120)] = None,
        l5: Annotated[str | None, Query(max_length=120)] = None,
        level: Annotated[str | None, Query(max_length=80, description="Management Level Group")] = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """What the filters of the left column offer for the selection so far (every sheet shares them)."""
        org = {k: v for k, v in (("l3", l3), ("l4", l4), ("l5", l5)) if v}
        return report.options(load_of(request, load_id, as_of), org, level or None)

    @app.get("/api/cargable/alerts")
    def alerts_(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return alerts.evaluate_for(request.app.state.repo, load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/quality/alerts")
    def quality_alerts(request: Request, load_id: str | None = None, as_of: AsOf = None) -> dict:
        load = load_of(request, load_id, as_of)
        return quality.evaluate_quality(load, previous=request.app.state.repo.get_previous(load.load_id))

    @app.post("/api/cargable/ask")
    def ask_(request: Request, body: AskBody) -> dict:
        """Consulta: a question in Spanish answered from the views (deterministic, stateless, no LLM)."""
        load = load_of(request, None, body.as_of)
        return ask.answer(body.question, load, body.period, request.app.state.repo)

    @app.get("/api/cargable/quality")
    def quality_report(request: Request, load_id: str | None = None, as_of: AsOf = None) -> dict:
        return views.quality(load_of(request, load_id, as_of))

    if (
        os.environ.get("CARGABLE_WARM_ALERTS") == "1"
    ):  # opt-in (the launchers set it); tests never start the thread
        threading.Thread(
            target=_warm_alerts, args=(app.state.repo,), daemon=True, name="alerts-warmup"
        ).start()
        threading.Thread(target=_warm_hcplan, args=(app.state.hcplan,), daemon=True, name="hcplan-warmup").start()
        threading.Thread(target=_warm_supply, args=(app.state.supply,), daemon=True, name="supply-warmup").start()
        threading.Thread(target=_warm_talent, args=(app.state.talent,), daemon=True, name="talent-warmup").start()
        threading.Thread(target=_warm_attrition, args=(app.state.attrition,), daemon=True, name="attrition-warmup").start()
    return app


app = create_app()
