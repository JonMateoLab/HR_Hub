"""``GET /api/semantic/hr/{area}``: the semantic layer of an area, for people (Methodology) and for agents.

Read only. Since ADR-0059 the WHOLE contract is served, not a readable subset: ``queries`` (which request returns
each metric) and ``as_of`` (where the cut comes from) so an agent can call without guessing, and ``vocabulary``
because a word like «attrition» belongs to two areas and only the vocabulary disambiguates it. ``GET /api/semantic/hr``
adds the cross-area contract: which joins hold, which words are homonyms and which crosses are refused.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.hr_semantic.catalog import HR_SEMANTIC_DIR, CatalogError, crosswalk, load


def areas() -> list[str]:
    return sorted(p.name for p in HR_SEMANTIC_DIR.iterdir() if p.is_dir()) if HR_SEMANTIC_DIR.exists() else []


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/semantic/hr", tags=["semantic"])

    @router.get("")
    def index() -> dict[str, Any]:
        """The areas that have a catalogue, plus the cross-area contract (ADR-0059): an agent reads this first."""
        try:
            cross = crosswalk()
        except CatalogError as err:  # a broken contract is a bug, not a user error
            raise HTTPException(500, str(err)) from err
        return {
            "areas": areas(),
            "in_scope": cross["areas"]["in_scope"],
            "out_of_scope": cross["areas"]["out_of_scope"],
            "org_trees": cross["org_trees"],
            "joins": cross["joins"],
            "homonyms": cross["homonyms"],
            "forbidden": cross["forbidden"],
        }

    @router.get("/{area}")
    def area(area: str) -> dict[str, Any]:
        if area not in areas():
            raise HTTPException(404, f"No semantic layer for {area!r}")
        try:
            cat = load(area)
        except CatalogError as err:  # a broken catalogue is a bug, not a user error
            raise HTTPException(500, str(err)) from err
        return {
            "area": cat.area,
            "metrics": list(cat.metrics.values()),
            "dimensions": list(cat.dimensions.values()),
            "rules": cat.rules,
            "queries": list(cat.queries.values()),
            "as_of": cat.as_of,
            "served_metrics": cat.served_metrics(),
            "vocabulary": cat.vocabulary,
        }

    return router
