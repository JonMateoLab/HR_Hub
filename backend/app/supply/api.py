"""Read-only routes of Supply & Demand (``/api/supply/*``), mounted on the same API as the other areas."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.supply import ask
from app.supply.engine import SupplyDemand
from app.supply.source import SourceError

Month = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM; default the latest")]
Country = Annotated[str | None, Query(pattern="^(Spain|Portugal|Andorra)$")]
Unit = Annotated[str | None, Query(max_length=120, description="Org Unit L3")]
Level = Annotated[str | None, Query(max_length=60, description="Management Level Group")]


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/supply")

    def engine_of(request: Request) -> SupplyDemand:
        try:
            return request.app.state.supply.get()
        except (SourceError, FileNotFoundError) as e:
            raise HTTPException(503, f"Supply & Demand data not available: {e}") from e

    @router.get("/meta")
    def meta(request: Request) -> dict:
        return engine_of(request).meta_view()

    @router.get("/options")
    def options(request: Request, month: Month = None) -> dict:
        return engine_of(request).options(month)

    @router.get("/supply")
    def supply(request: Request, month: Month = None, country: Country = None, l3: Unit = None, level: Level = None) -> dict:
        try:
            return engine_of(request).supply_view(month, country, l3, level)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.get("/demand")
    def demand(request: Request, month: Month = None, country: Country = None, l3: Unit = None, level: Level = None) -> dict:
        try:
            return engine_of(request).demand_view(month, country, l3, level)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.post("/ask")
    def ask_(request: Request, body: AskBody) -> dict:
        """Ask: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM)."""
        return ask.answer(body.question, engine_of(request), body.month)

    return router
