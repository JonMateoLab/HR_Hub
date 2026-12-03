"""Read-only routes of the HC Plan, mounted on the same API as the chargeability monitor (``/api/hcplan/*``)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.hcplan import ask, variations
from app.hcplan.engine import SEGMENT_BY_KEY, TOTAL_KEY, TOTAL_LABEL, Plan
from app.hcplan.source import SourceError

Segment = Annotated[str, Query(pattern="^(MU|ATC_ES|ATC_PT|GO_ES|GO_PT|BOSLAN|Total)$", description="segment, or Total (the five added up)")]
Country = Annotated[str | None, Query(pattern="^(Spain|Portugal|Andorra)$")]
Unit = Annotated[str | None, Query(max_length=120, description="Org Unit 3 (of the MU, or of the Org Unit 2 chosen)")]
Level = Annotated[str | None, Query(max_length=60, description="Management Level Group")]
Org2 = Annotated[str | None, Query(max_length=120, description="Org Unit 2: SPP, Technology or Industry and Process")]
Dim = Annotated[str, Query(pattern="^(unit|level|country)$", description="how to cut the MU")]


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/hcplan")

    def plan_of(request: Request) -> Plan:
        try:
            return request.app.state.hcplan.get()
        except (SourceError, FileNotFoundError) as e:
            raise HTTPException(503, f"HC Plan data not available: {e}") from e

    @router.get("/meta")
    def meta(request: Request) -> dict:
        return plan_of(request).meta_view()

    @router.get("/segments")
    def segments(request: Request, segment: Segment = "Total", country: Country = None, l3: Unit = None, l2: Org2 = None, mlg: Level = None) -> dict:
        """The segments table, narrowed by the same filters as the trajectory (all of them cross)."""
        plan = plan_of(request)
        if not (l2 or l3 or country or mlg) and segment == TOTAL_KEY:
            return plan.segments()
        _check_filters(plan, segment, l2, l3, country, mlg)
        return plan.selection_segments(segment, l2, l3, mlg, country)

    @router.get("/involuntary")
    def involuntary(request: Request) -> dict:
        return plan_of(request).involuntary_by_country()

    @router.get("/org-options")
    def org_options(request: Request) -> dict:
        """What the Org Unit 2 and Org Unit 3 filters offer (hidden units are never listed)."""
        return plan_of(request).org_options()

    def _check_filters(plan: Plan, segment: str, l2: str | None, l3: str | None, country: str | None, mlg: str | None) -> None:
        if l2 and l2 not in plan.org2_options():
            raise HTTPException(404, f"No figures for the Org Unit 2 «{l2}»")
        if l3 and l3 not in {u for o in plan.org2_options() for u in plan.org3_options(o)}:  # unknown, or one the portal never shows
            raise HTTPException(404, f"No figures for the unit «{l3}»")
        if mlg and mlg not in plan.level_groups():
            raise HTTPException(404, f"No figures for the level group «{mlg}»")
        seg = SEGMENT_BY_KEY.get(segment)
        if country and seg is not None and seg.country not in (None, country):
            raise HTTPException(404, f"{seg.label} has no figures in {country}")
        try:
            plan.scoped_periods(plan.fy, segment, l2, l3, country, mlg)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @router.get("/evolution")
    def evolution(request: Request, segment: Segment = "Total", country: Country = None, l3: Unit = None, l2: Org2 = None, mlg: Level = None) -> dict:
        """The trajectory of a segment (or of the Total) narrowed by Org Unit 2, Org Unit 3, level group and country: every filter crosses the others."""
        plan = plan_of(request)
        _check_filters(plan, segment, l2, l3, country, mlg)
        cur = plan.scoped_periods(plan.fy, segment, l2, l3, country, mlg)
        prior = plan.scoped_periods(plan.prior, segment, l2, l3, country, mlg)
        if not cur and (l2 or l3 or country or mlg):
            raise HTTPException(404, "No figures for this combination of filters")
        seg = SEGMENT_BY_KEY.get(segment)
        parts = [None if seg is None and l2 else (TOTAL_LABEL if seg is None else seg.label), l2 if seg is None else None, l3, mlg, country if seg is None or seg.country is None else None]
        return {"meta": plan.meta_view(), "segment": segment, "label": " · ".join(x for x in parts if x), "points": cur, "prior_points": prior, "units": plan.units() if segment == "MU" else []}

    @router.get("/full-year")
    def full_year() -> dict:
        """The «Full Year FY27» ATP variations table (commitment, current, gap) of the team's dashboard file (no filters)."""
        try:
            return variations.view(variations.load())
        except (SourceError, FileNotFoundError) as e:
            raise HTTPException(503, f"Full Year table not available: {e}") from e

    @router.get("/dimension")
    def dimension(request: Request, dim: Dim = "unit") -> dict:
        return plan_of(request).dimension(dim)

    @router.post("/ask")
    def ask_(request: Request, body: AskBody) -> dict:
        """Ask: a question in English, Spanish or Portuguese answered from the engine (deterministic, no LLM)."""
        return ask.answer(body.question, plan_of(request))

    return router
