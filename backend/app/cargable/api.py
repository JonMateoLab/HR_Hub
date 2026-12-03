"""FastAPI app of the chargeability monitor. Bind 127.0.0.1 only (confidential data, spec A4).

Run: ``uv run uvicorn app.cargable.api:app --host 127.0.0.1 --port 8100``
Every endpoint serves the most recent cut unless ``as_of=YYYY-MM-DD`` (or ``load_id``) picks another one.

Reading is the bulk of it, but the API is no longer read-only. Three groups write, each in its own place and none of
them touching the figures:

* ``/panel`` — Mi panel: saved view DEFINITIONS (never a figure), per owner.
* ``/loads/staged`` — uploading a cut leaves it in a SEPARATE staging area that the portal does not read. **Subir no es
  publicar**: a cut only becomes visible through ``/loads/staged/{id}/publish``, and never if its quality checks fail.
* the CLI (``python -m app.cargable.ingest --save``) still works and is unchanged.

Nothing here ever computes a figure: every number comes from ``views`` / ``focus`` / ``alerts``.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Annotated

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.cargable import alerts, analysis, ask, focus, panel, quality, report, upload, views
from app.cargable.panel_store import CardNotFound, CargablePanelStore, PanelError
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


def current_owner(x_cargable_user: Annotated[str | None, Header()] = None) -> str:
    """Quién es el dueño de las tarjetas. Es un espacio de nombres, NO un permiso: ver ``panel.owner_of``."""
    return panel.owner_of(x_cargable_user)


# A nivel de módulo a propósito: con ``from __future__ import annotations`` toda anotación es una cadena y FastAPI la
# resuelve contra los globales del módulo. Un alias definido dentro de ``create_app`` no se resuelve, y el parámetro
# acabaría tratándose como un query param obligatorio (422 en todas las rutas del panel).
Owner = Annotated[str, Depends(current_owner)]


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


class PinBody(BaseModel):
    """Guardar una vista en Mi panel. Nunca se manda una cifra: solo lo que hay que volver a calcular."""

    kind: str = Field(pattern="^(focus|consulta)$")
    definition: dict = Field(default_factory=dict)
    period: str = Field(default="PTD", pattern="^(PTD|QTD)$")
    # 'pinned' = el resultado de esta quincena, congelado. 'latest' = una pregunta viva, recalculada cada corte.
    cut_mode: str = Field(default="pinned", pattern="^(pinned|latest)$")
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    title: str | None = Field(default=None, max_length=200)


class CardPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    order: int | None = Field(default=None, ge=0, le=200)
    cut_mode: str | None = Field(default=None, pattern="^(pinned|latest)$")


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    period: str = Field(default="PTD", pattern="^(PTD|QTD)$")
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    # el perímetro que el usuario tiene en pantalla (Foco)
    context: AskScope | None = None
    # el ámbito que usó la respuesta anterior: lo devuelve esta misma API en `context_used`
    previous: AskScope | None = None


def _warm_alerts(repo: CargableRepository) -> None:
    """Compute the current cut's alerts AND the cross-cut analysis for both periods in the background, so nobody pays for
    the first request. The analysis reads every published cut (~3-4 s per period), the alerts only the last two."""
    try:
        lid = repo.current_load_id()
        if lid:
            load = repo.get(lid)
            for period in views.PERIODS:
                alerts.evaluate_for(repo, load, period)
                analysis.analyse_for(repo, period)
    except Exception:  # noqa: BLE001  warming is an optimisation: a failure here surfaces on the first real request
        logging.getLogger(__name__).warning("alerts warm-up failed", exc_info=True)


def create_app(
    repo: CargableRepository | None = None,
    panel_store: CargablePanelStore | None = None,
    staging: CargableRepository | None = None,
) -> FastAPI:
    app = FastAPI(title="Chargeability Monitor API", version="0.3.0")
    app.state.repo = repo or CargableRepository()
    app.state.panel = panel_store or CargablePanelStore()
    # área de preparación: un repositorio aparte que NINGUNA vista del portal lee
    app.state.staging = staging or upload.staging_repo()
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            *ALLOWED_ORIGINS,
            *(o for o in os.environ.get("CARGABLE_CORS_EXTRA_ORIGINS", "").split(",") if o),
        ],
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],  # PATCH/DELETE: tarjetas de Mi panel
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

    @app.get("/api/cargable/hours")
    def hours_(
        request: Request,
        cat: Annotated[str, Query(max_length=20)],
        period: Period = "PTD",
        path: str | None = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """Donde estan las horas de UNA categoria no cargable dentro de un nodo, por todas las dimensiones a la vez, y
        que vienen haciendo en los cortes publicados (por eso lee tambien el repositorio entero)."""
        repo_ = request.app.state.repo
        try:
            return views.hours_split(load_of(request, load_id, as_of), repo_.get_all(), period, cat, path or None)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except views.UnknownNode as e:
            raise HTTPException(404, str(e)) from e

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
        path: Filter = None,
        level: Filter = None,
        country: Filter = None,
        mgmt_level: Filter = None,
        job_family: Filter = None,
        industry: Filter = None,
        load_id: str | None = None,
        as_of: AsOf = None,
    ) -> dict:
        """El Resumen sobre el MISMO perímetro que Foco (ADR-0050): un nodo del árbol más los filtros que se le acumulan."""
        repo_ = request.app.state.repo
        cur = load_of(request, load_id, as_of)
        loads = [cur if c["load_id"] == cur.load_id else repo_.get(c["load_id"]) for c in repo_.cuts()]
        try:
            return report.report(
                cur,
                loads,
                period,
                path,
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

    @app.get("/api/cargable/alerts")
    def alerts_(
        request: Request, period: Period = "PTD", load_id: str | None = None, as_of: AsOf = None
    ) -> dict:
        return alerts.evaluate_for(request.app.state.repo, load_of(request, load_id, as_of), period)

    @app.get("/api/cargable/analysis")
    def analysis_(request: Request, period: Period = "PTD") -> dict:
        """Lo que una sola foto no dice: cronicidad por nodo, mix frente a tasa, agregados que esconden y la lista de
        prioridad. Lee TODOS los cortes publicados (por eso no acepta ``as_of``: el analisis es la serie entera)."""
        try:
            return analysis.analyse_for(request.app.state.repo, period)
        except (views.UnknownNode, IndexError, RepositoryError) as e:
            raise HTTPException(404, "No cuts available: run `python -m app.cargable.ingest --save`") from e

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

    # ------------------------------------------------------------------------------------ Cargar un corte
    # Subir NO es publicar: el fichero entra en un área de preparación aparte y solo se ve en el portal cuando
    # alguien lo publica mirando el cuadre. Un corte con fallos de calidad no se puede publicar.
    @app.post("/api/cargable/loads/staged", status_code=201)
    async def stage_load(request: Request, file: Annotated[UploadFile, File()]) -> dict:
        """Lee y valida un `Detalle_Cargable_*.xlsx` y devuelve su cuadre. No cambia nada de lo que ve el portal."""
        data = await file.read()
        try:
            return upload.stage(data, file.filename or "", request.app.state.repo, request.app.state.staging)
        except upload.UploadError as e:
            raise HTTPException(e.status, e.message) from e

    @app.get("/api/cargable/loads/staged")
    def staged_list(request: Request) -> dict:
        return upload.list_staged(request.app.state.staging, request.app.state.repo)

    @app.get("/api/cargable/loads/staged/{staged_id}")
    def staged_one(request: Request, staged_id: str) -> dict:
        try:
            return upload.get_staged(request.app.state.staging, staged_id, request.app.state.repo)
        except upload.UploadError as e:
            raise HTTPException(e.status, e.message) from e

    @app.post("/api/cargable/loads/staged/{staged_id}/publish")
    def staged_publish(request: Request, staged_id: str) -> dict:
        """El único punto donde un corte pasa a verse en el portal. Deliberadamente, un paso aparte."""
        try:
            return upload.publish(staged_id, request.app.state.staging, request.app.state.repo)
        except upload.UploadError as e:
            raise HTTPException(e.status, e.message) from e

    @app.delete("/api/cargable/loads/staged/{staged_id}", status_code=204)
    def staged_discard(request: Request, staged_id: str) -> None:
        try:
            upload.discard(staged_id, request.app.state.staging)
        except upload.UploadError as e:
            raise HTTPException(e.status, e.message) from e

    # ---------------------------------------------------------------------------------------------- Mi panel
    @app.get("/api/cargable/panel")
    def panel_list(request: Request, who: Owner, render: bool = False) -> dict:
        """Las tarjetas del usuario. Con ``render=true`` vienen ya recalculadas sobre el corte que cada una pide."""
        return panel.list_cards(request.app.state.repo, request.app.state.panel, who, with_payload=render)

    @app.post("/api/cargable/panel", status_code=201)
    def panel_add(request: Request, body: PinBody, who: Owner) -> dict:
        try:
            return panel.add_card(
                request.app.state.repo,
                request.app.state.panel,
                who,
                kind=body.kind,
                raw_definition=body.definition,
                period=body.period,
                cut_mode=body.cut_mode,
                as_of=body.as_of,
                title=body.title,
            )
        except PanelError as e:
            raise HTTPException(e.status, e.message) from e

    @app.get("/api/cargable/panel/{card_id}")
    def panel_card(request: Request, card_id: str, who: Owner) -> dict:
        """Una tarjeta, recalculada ahora. Nunca devuelve una cifra guardada."""
        try:
            card = request.app.state.panel.get(who, card_id)
        except CardNotFound as e:
            raise HTTPException(404, "Esa tarjeta no existe.") from e
        return panel.render(request.app.state.repo, card)

    @app.patch("/api/cargable/panel/{card_id}")
    def panel_update(request: Request, card_id: str, body: CardPatch, who: Owner) -> dict:
        try:
            card = request.app.state.panel.update(
                who, card_id, title=body.title, order=body.order, cut_mode=body.cut_mode
            )
        except CardNotFound as e:
            raise HTTPException(404, "Esa tarjeta no existe.") from e
        except PanelError as e:
            raise HTTPException(e.status, e.message) from e
        return card.as_dict()

    @app.delete("/api/cargable/panel/{card_id}", status_code=204)
    def panel_delete(request: Request, card_id: str, who: Owner) -> None:
        try:
            request.app.state.panel.delete(who, card_id)
        except CardNotFound as e:
            raise HTTPException(404, "Esa tarjeta no existe.") from e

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
