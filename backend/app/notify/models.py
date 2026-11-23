"""Typed vocabulary of the alert email (ADR-0029, design only): what the email says, and the message that leaves.

TRACE: REQ FR-15 (notifications, alerts only); ADR-0029
"""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

Mode = Literal["solo_enlace", "resumen"]
Frequency = Literal["immediate", "daily"]


class AlertLine(BaseModel):
    """One alert as the engine reports it (Diagnóstico): rule, where, and the engine's action text (figures with units)."""

    model_config = ConfigDict(frozen=True)

    severity: Literal["ALERTA", "REVISAR"] = "ALERTA"
    rule: str
    location: str | None = None
    detail: str


class AlertEmail(BaseModel):
    """What to tell ONE recipient about new ALERTA alerts in their perimeter. `alerts` is dropped in "solo_enlace"."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipient: (
        str  # corporate address resolved from config/users.yaml (never the identity provider's profile)
    )
    frequency: Frequency = "immediate"
    period_label: str  # "Sep FY27"
    lens_title: str  # "Mi cartera"
    block: str | None = None
    alerts: list[AlertLine] = Field(default_factory=list)
    mode_requested: Mode = "solo_enlace"
    link_url: str
    prefs_url: str
    dedupe_key: str  # e.g. "alert_new:<login>:<load_id>:<immediate|daily date>" (idempotency lives in the Azure outbox)


class OutboundMail(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: int = 0
    created_at: str
    event: str = "alert_new"
    mode: Mode
    recipients: list[str]
    subject: str
    html: str
    text: str
    dedupe_key: str


class SendResult(BaseModel):
    provider: str
    detail: str  # "sent (local): <file>" / the ACS operation id


class Notifier(Protocol):
    """The seam between the app and a mail transport. LocalFileProvider for tests, AcsEmailProvider on Azure."""

    name: str

    def send(self, mail: OutboundMail) -> SendResult: ...
