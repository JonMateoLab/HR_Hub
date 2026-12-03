"""``GET /api/semantic/hr/{area}``: the semantic layer of an area (metrics, dimensions, rules), for people and for agents.

Read only. The vocabulary (Ask keywords) is not served: it is an implementation detail of Ask.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.hr_semantic.catalog import HR_SEMANTIC_DIR, CatalogError, load


def areas() -> list[str]:
    return sorted(p.name for p in HR_SEMANTIC_DIR.iterdir() if p.is_dir()) if HR_SEMANTIC_DIR.exists() else []


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/semantic/hr", tags=["semantic"])

    @router.get("")
    def index() -> dict[str, Any]:
        return {"areas": areas()}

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
        }

    return router
