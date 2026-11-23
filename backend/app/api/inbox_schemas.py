"""API models of the notifications inbox (ADR-0033). Re-exported by app.api.schemas.

TRACE: REQ FR-15; ADR-0033
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agents.diagnostico.models import Severity


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InboxItem(_Strict):
    id: str  # opaque, URL-safe; unique per user x load x alert
    alert_id: str  # engine id "<lens>:<rule>:<path>" (the frontend derives the headline from it)
    rule_id: str  # what "silenciar esta regla" mutes
    rule: str
    severity: Severity
    location: str | None = None  # perimeter breadcrumb in business words
    path: str
    block: str | None = None  # Responsable block that owns it ("owner block"), if any
    lenses: list[str] = Field(default_factory=list)
    detail: str  # the engine's action text (figures with units, as the Alertas page shows them)
    drill_link: str
    load_id: str
    period_label: str
    status: Literal["unread", "read", "dismissed"]
    created_at: str
    read_at: str | None = None


class InboxResponse(_Strict):
    items: list[InboxItem]
    unread_count: int
    total: int  # matching the filters, before `limit`
    load_id: str | None = None
    period_label: str | None = None


class InboxAck(_Strict):
    unread_count: int
    updated: int = 0


class PerimeterOption(_Strict):
    value: str
    label: str


class InboxPreferences(_Strict):
    perimeter: list[str]  # effective subscription (never wider than `allowed_perimeter`)
    allowed_perimeter: list[str]  # the grant in config/users.yaml
    perimeter_options: list[PerimeterOption]
    muted_rules: list[str]
    rule_names: dict[str, str] = Field(
        default_factory=dict
    )  # rule id -> engine rule name, for the muted list
    email_digest: bool = False  # opt-in, off by default; only effective on Azure (ADR-0033)


class InboxPreferencesUpdate(_Strict):
    """Only the fields sent change. `perimeter: null` = back to the whole grant."""

    perimeter: list[str] | None = None
    muted_rules: list[str] | None = None
    email_digest: bool | None = None
