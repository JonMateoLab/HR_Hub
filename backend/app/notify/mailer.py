"""AlertMailer: the only function an Azure job will call. AlertEmail -> guards -> template -> Notifier.

Guards (in code, before anything is rendered or sent): recipient allow-list (@accenture.com exactly) and the
effective mode ("solo enlace" unless the data owner approved figures). Dedupe, retries with backoff, rate limit and
the outbox table are the Azure job's concern (docs/design/09 §14.4) and are NOT implemented here.

TRACE: REQ FR-15; NN-5; ADR-0029
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.notify.config import NotifyConfig, load_config
from app.notify.models import AlertEmail, Notifier, OutboundMail, SendResult
from app.notify.render import build_content, render


class RecipientNotAllowed(ValueError):
    """The address is not exactly @accenture.com (config/notify.yaml allowed_domains): nothing is rendered or sent."""


def build_mail(
    alert: AlertEmail, cfg: NotifyConfig | None = None, *, mail_id: int = 0, now: datetime | None = None
) -> OutboundMail:
    cfg = cfg or load_config()
    if not cfg.is_allowed(alert.recipient):
        raise RecipientNotAllowed(f"Destinatario fuera de la lista de permitidos: {alert.recipient!r}")
    mode = cfg.mode_of(alert.mode_requested)
    content = build_content(alert, mode)
    html, text = render(content)
    return OutboundMail(
        id=mail_id, created_at=(now or datetime.now(UTC)).isoformat(timespec="seconds"), mode=mode,
        recipients=[alert.recipient], subject=content.subject, html=html, text=text, dedupe_key=alert.dedupe_key,
    )  # fmt: skip


class AlertMailer:
    def __init__(self, notifier: Notifier, cfg: NotifyConfig | None = None):
        self.notifier, self.cfg = notifier, cfg or load_config()

    def send(self, alert: AlertEmail, *, mail_id: int = 0, now: datetime | None = None) -> SendResult:
        return self.notifier.send(build_mail(alert, self.cfg, mail_id=mail_id, now=now))
