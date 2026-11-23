"""Mail transports behind the `Notifier` protocol. NOTHING in this repository sends a real email.

- LocalFileProvider: writes a standards-compliant .eml (tests and design review only).
- AcsEmailProvider: Azure Communication Services Email, typed stub. It knows the exact payload of
  azure-communication-email's EmailClient.begin_send and nothing else: `send` raises NotImplementedError. Wiring
  (managed identity, endpoint, verified sender): docs/design/09-AZURE-ARCHITECTURE.md §14.
- Alternative (documented, not implemented): Microsoft Graph sendMail from a shared mailbox.

TRACE: REQ FR-15; NN-5; ADR-0029
"""

from __future__ import annotations

from datetime import datetime
from email.message import EmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from pathlib import Path
from typing import Any

from app.notify.models import OutboundMail, SendResult

NOT_HERE = "AcsEmailProvider: solo en Azure (el envío real se conecta tras la migración, ver 09 §14)"


def build_eml(mail: OutboundMail, sender: tuple[str, str]) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr(sender)
    msg["To"] = ", ".join(mail.recipients)
    msg["Subject"] = mail.subject
    msg["Date"] = format_datetime(datetime.fromisoformat(mail.created_at))
    msg["Message-ID"] = make_msgid(idstring=f"spp-{mail.id}", domain="spp-monitor.local")
    msg["X-SPP-Event"] = mail.event
    msg["X-SPP-Mode"] = mail.mode
    msg["X-SPP-Dedupe-Key"] = mail.dedupe_key
    msg.set_content(mail.text)
    msg.add_alternative(mail.html, subtype="html")
    return msg


class LocalFileProvider:
    name = "local"

    def __init__(self, outbox_dir: Path, sender: tuple[str, str]):
        self.dir, self.sender = Path(outbox_dir), sender

    def send(self, mail: OutboundMail) -> SendResult:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self.dir / f"{mail.id:06d}-{mail.event}.eml"
        path.write_bytes(bytes(build_eml(mail, self.sender)))
        return SendResult(provider="local", detail=f"sent (local): {path.name}")


class AcsEmailProvider:
    """Typed stub for Azure Communication Services Email."""

    name = "acs"

    def __init__(self, *, endpoint: str, sender_address: str):
        self.endpoint, self.sender_address = endpoint, sender_address

    def payload(self, mail: OutboundMail) -> dict[str, Any]:
        """The `message` dict of EmailClient.begin_send (azure-communication-email 1.x)."""
        return {
            "senderAddress": self.sender_address,
            "recipients": {"to": [{"address": a} for a in mail.recipients]},
            "content": {"subject": mail.subject, "plainText": mail.text, "html": mail.html},
            "headers": {"X-SPP-Dedupe-Key": mail.dedupe_key},
        }

    def send(self, mail: OutboundMail) -> SendResult:
        # Azure wiring, when the migration happens (never from a laptop):
        #   from azure.communication.email import EmailClient
        #   from azure.identity import DefaultAzureCredential      # the app's user-assigned managed identity
        #   result = EmailClient(self.endpoint, DefaultAzureCredential()).begin_send(self.payload(mail)).result()
        raise NotImplementedError(NOT_HERE)
