"""Pydantic schemas of /api/users and /api/blocks (ADR-0036). Mirrored in frontend/src/lib/users-types.ts.

TRACE: REQ FR-09; ADR-0036
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PerimeterBody(Strict):
    lens: str | None = Field(default=None, max_length=80)
    key: str = Field(default="", max_length=80)
    value: str = Field(default="", max_length=120)


class UserOut(Strict):
    login: str
    display_name: str
    email: str | None
    role: Literal["admin", "viewer"]
    active: bool
    blocks: list[str]
    perimeters: list[PerimeterBody]
    created_by: str
    created_at: str
    updated_by: str
    updated_at: str


class UserCreate(Strict):
    login: str = Field(max_length=64)
    display_name: str = Field(max_length=120)
    email: str | None = Field(default=None, max_length=200)
    role: Literal["admin", "viewer"] = "viewer"
    blocks: list[str] = Field(default_factory=list, max_length=20)
    perimeters: list[PerimeterBody] = Field(default_factory=list, max_length=20)
    reason: str | None = Field(default=None, max_length=300)


class UserUpdate(Strict):
    """Only the fields sent change (the login is the path)."""

    display_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=200)
    role: Literal["admin", "viewer"] | None = None
    blocks: list[str] | None = Field(default=None, max_length=20)
    perimeters: list[PerimeterBody] | None = Field(default=None, max_length=20)
    reason: str | None = Field(default=None, max_length=300)


class ActiveBody(Strict):
    reason: str | None = Field(default=None, max_length=300)


class HistoryOut(Strict):
    id: int
    login: str
    at: str
    by: str
    action: Literal["seed", "create", "update", "deactivate", "activate"]
    before: dict | None
    after: dict | None
    reason: str | None


class Manager(Strict):
    login: str
    display_name: str


class BlockOut(Strict):
    block: str
    managers: list[Manager]
    has_manager: bool
    label: str  # "NS · María P."


class ParallelOut(Strict):
    """A cuenta paralela: a Sub-Ind outside the 7 portfolios (derived from the data), managed in parallel (K-078)."""

    value: str
    label: str  # "Fuera de portfolio · Sonae"
    managers: list[Manager]
    has_manager: bool


class BlocksResponse(Strict):
    blocks: list[BlockOut]
    parallel: list[ParallelOut] = []
    unassigned: list[str]
    note: str
