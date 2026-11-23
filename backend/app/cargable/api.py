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

from app.cargable import alerts, ask, focus, quality, report, views
from app.cargable.repo import CargableRepository, RepositoryError, StoredLoad

ALLOWED_ORIGINS = ["http://localhost:3000", "http://localhost:3001"]
Period = Annotated[str, Query(pattern="^(PTD|QTD)$", description="PTD or QTD")]
Dim = Annotated[
    str, Query(pattern="^(country|mgmt_level|job_family|industry)$", description="dimension to cut by")
]
AsOf = Annotated[
    str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$", description="cut date, default: the latest")
]
By = Annotated[
    str,
    Query(pattern="^(org|level|country|mgmt_level|job_family|industry)$", description="breakdown dimension"),
]
Filter = Annotated[str | None, Query(max_length=120)]


class AskScope(BaseModel):
    """Un perímetro que viaja con la pregunta: los filtros de la pantalla, o el ámbito que usó la respuesta anterior.

    Mantiene la Consulta sin estado: el servidor no recuerda nada entre preguntas, el contexto va y viene.
    """

    path: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, max_length=80)
    industry: str | None = Field(default=None, max_length=120)
    level: str | None = Field(default=None, max_length=80)
    mgmt_level: str | None = Field(default=None, max_length=80)
    job_family: str | None = Field(default=None, max_length=120)
    dim: str | None = Field(default=None, pattern="^(org|level|country|mgmt_level|job_family|industry)$")


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    period: str = Field(default="PTD", pattern="^(PTD|QTD)$")
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    # el perímetro que el usuario tiene en pantalla (Foco)
    context: AskScope | None = None
    # el ámbito que usó la respuesta anterior: lo devuelve esta misma API en `context_used`
    previous: AskScope | None = None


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


def create_app(repo: CargableRepository | None = None) -> FastAPI:
    app = FastAPI(title="Chargeability Monitor API", version="0.2.0")
    app.state.repo = repo or CargableRepository()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            *ALLOWED_ORIGINS,
            *(o for o in os.environ.get("CARGABLE_CORS_EXTRA_ORIGINS", "").split(",") if o),
        ],
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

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

    @app.get("/api/cargable/focus")
    def focus_(
        request: Request,
        period: Period = "PTD",
        path: Filter = None,
        by: By = "org",
        level: Filter = None,
        country: Filter = None,
        mgmt_level: Filter = None,
        job_family: Filter = None,
        industry: Filter = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """Un perímetro que acumula filtros (unidad + nivel + país + ...), su desglose y la evidencia de cada cifra."""
        try:
            return focus.focus(
                load_of(request, load_id, as_of),
                period,
                path,
                by,
                {
                    "level": level,
                    "country": country,
                    "mgmt_level": mgmt_level,
                    "job_family": job_family,
                    "industry": industry,
                },
            )
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

    @app.get("/api/cargable/bridge")
    def bridge(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return views.bridge(load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/evolution")
    def evolution(request: Request, period: Period = "PTD") -> dict:
        try:
            loads = request.app.state.repo.get_all()
            return views.evolution(loads, period)
        except views.UnknownNode as e:
            raise HTTPException(404, "No cuts available: run `python -m app.cargable.ingest --save`") from e

    @app.get("/api/cargable/report")
    def report_(
        request: Request,
        period: Period = "PTD",
        country: Annotated[str | None, Query(max_length=80)] = None,
        l3: Annotated[str | None, Query(max_length=120)] = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """The report page: a selection of Iberia (all, one country, one Org Unit L3, or both) with its tables and trend."""
        repo_ = request.app.state.repo
        cur = load_of(request, load_id, as_of)
        loads = [cur if c["load_id"] == cur.load_id else repo_.get(c["load_id"]) for c in repo_.cuts()]
        try:
            return report.report(cur, loads, period, country or None, l3 or None)
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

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
        """Consulta: a question in Spanish answered from the views (deterministic, stateless, no LLM).

        ``context`` (the screen's perimeter) and ``previous`` (the scope the last answer used) let a follow-up be
        resolved. Without them a follow-up is refused by name instead of being answered about something else.
        """
        load = load_of(request, None, body.as_of)
        return ask.answer(
            body.question,
            load,
            body.period,
            request.app.state.repo,
            context=body.context.model_dump() if body.context else None,
            previous=body.previous.model_dump() if body.previous else None,
        )

    @app.get("/api/cargable/quality")
    def quality_report(request: Request, load_id: str | None = None, as_of: AsOf = None) -> dict:
        return views.quality(load_of(request, load_id, as_of))

    if (
        os.environ.get("CARGABLE_WARM_ALERTS") == "1"
    ):  # opt-in (the launchers set it); tests never start the thread
        threading.Thread(
            target=_warm_alerts, args=(app.state.repo,), daemon=True, name="alerts-warmup"
        ).start()
    return app


app = create_app()
