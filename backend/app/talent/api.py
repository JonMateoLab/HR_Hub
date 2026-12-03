"""Read-only routes of Talent Acquisition (``/api/talent/*``), mounted on the same API as the other areas."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.talent import ask
from app.talent.engine import Talent
from app.talent.source import SourceError

Month = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM; default the latest")]
Country = Annotated[str | None, Query(max_length=40)]
Unit = Annotated[str | None, Query(max_length=120, description="Org Unit L3")]
Skill = Annotated[str | None, Query(max_length=120)]
Org = Annotated[str | None, Query(max_length=120, description="Org Unit L1 / L2")]
Level = Annotated[str | None, Query(max_length=60, description="Management level, e.g. 11-Analyst")]


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/talent")

    def engine_of(request: Request) -> Talent:
        try:
            return request.app.state.talent.get()
        except (SourceError, FileNotFoundError) as e:
            raise HTTPException(503, f"Talent Acquisition data not available: {e}") from e

    @router.get("/meta")
    def meta(request: Request) -> dict:
        return engine_of(request).meta_view()

    @router.get("/options")
    def options(request: Request, month: Month = None, l1: Org = None, l2: Org = None) -> dict:
        try:
            return engine_of(request).options(month, l1, l2)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.get("/recruiting")
    def recruiting(request: Request, month: Month = None, country: Country = None, l3: Unit = None, skill: Skill = None, level: Level = None, l1: Org = None, l2: Org = None) -> dict:
        try:
            return engine_of(request).recruiting_view(month, country, l3, skill, level, l1, l2)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.get("/partners")
    def partners(request: Request, month: Month = None, country: Country = None, l3: Unit = None, skill: Skill = None, level: Level = None, l1: Org = None, l2: Org = None) -> dict:
        """The Partners sheet; its ATP, attrition and last year's hires come from the HC Plan export (none if it is not available)."""
        try:
            plan = request.app.state.hcplan.get().partners_plan()
        except Exception:  # noqa: BLE001 - no ATP export is not an error here: the plan figures just show «—»
            plan = None
        try:
            return engine_of(request).partners_view(month, plan, country, l3, skill, level, l1, l2)
        except LookupError as e:
            raise HTTPException(404, str(e)) from e

    @router.post("/ask")
    def ask_(request: Request, body: AskBody) -> dict:
        """Ask: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM)."""
        return ask.answer(body.question, engine_of(request), body.month)

    return router
