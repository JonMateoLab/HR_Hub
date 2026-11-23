"""Records of the user & block store (ADR-0036). Pure data: no I/O here.

TRACE: REQ FR-09 (admin), FR-15 (perimeter); ADR-0036; ADR-0030 (GitHub login is the key)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["admin", "viewer"]


class Perimeter(BaseModel):
    """An extra perimeter besides blocks, e.g. {lens: "mid-market", key: "segment", value: "ELE"}.

    key "" = the whole lens; key "all" = everything; key cluster|client|path|block = that inbox kind; key "parallel" = a cuenta paralela (Sub-Ind outside the
    portfolios, K-078; value = the Sub-Ind); any other key
    (segment, ...) narrows by its value, matched against the breadcrumb.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    lens: str | None = None
    key: str = ""
    value: str = ""


class UserRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    login: str  # lower-case local user id / GitHub login
    display_name: str
    email: str | None = None
    role: Role = "viewer"
    active: bool = True
    blocks: list[str] = Field(default_factory=list)  # Responsable blocks this user manages
    perimeters: list[Perimeter] = Field(default_factory=list)
    created_by: str
    created_at: str
    updated_by: str
    updated_at: str


class HistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: int
    login: str
    at: str
    by: str
    action: Literal["seed", "create", "update", "deactivate", "activate"]
    before: dict | None = None
    after: dict | None = None
    reason: str | None = None


class UserError(Exception):
    """Business refusal. `status` is the HTTP status the router maps it to; `issues` = [(field, message)]."""

    def __init__(self, status: int, message: str, issues: list[tuple[str, str]] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.issues = issues or []
