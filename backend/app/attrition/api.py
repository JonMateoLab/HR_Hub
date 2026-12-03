"""Read-only routes of Attrition (``/api/attrition/*``), mounted on the same API as the other areas."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.attrition import ask
from app.attrition.engine import Attrition
from app.attrition.source import SourceError

Name = Annotated[str | None, Query(max_length=120)]
Country = Annotated[str | None, Query(max_length=60, description="Country; default all")]
Level = Annotated[str | None, Query(max_length=60, description="Management level group, e.g. Analyst")]


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/attrition")

    def engine_of(request: Request) -> Attrition:
        try:
            return request.app.state.attrition.get()
        except (SourceError, FileNotFoundError) as e:
            raise HTTPException(503, f"Attrition data not available: {e}") from e

    @router.get("/meta")
    def meta(request: Request) -> dict:
        return engine_of(request).meta_view()

    @router.get("/options")
    def options(
        request: Request,
        country: Country = None,
        org2: Name = None,
        org3: Name = None,
        org4: Name = None,
        org5: Name = None,
    ) -> dict:
        try:
            return engine_of(request).options(country, org2, org3, org4, org5)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.get("/overview")
    def overview(
        request: Request,
        country: Country = None,
        org2: Name = None,
        org3: Name = None,
        org4: Name = None,
        org5: Name = None,
        level: Level = None,
    ) -> dict:
        try:
            return engine_of(request).attrition_view(country, org2, org3, org4, org5, level)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.post("/ask")
    def ask_(request: Request, body: AskBody) -> dict:
        """Ask: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM)."""
        return ask.answer(body.question, engine_of(request))

    return router
