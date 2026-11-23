"""config/notify.yaml loader + the two guards that protect confidential data: the recipient allow-list and the
effective mode (a "resumen" is only honoured once the SPP data owner approved figures by email).

TRACE: REQ FR-15; NN-5 (confidential data); ADR-0029
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

import yaml

from app.notify.models import Mode
from app.paths import CONFIG_DIR

NOTIFY_YAML = CONFIG_DIR / "notify.yaml"


class NotifyConfig:
    def __init__(self, raw: dict[str, Any]):
        self.raw = raw

    @property
    def portal_url(self) -> str:
        return str(self.raw["portal_url"]).rstrip("/")

    @property
    def sender(self) -> tuple[str, str]:
        s = self.raw["sender"]
        return s["name"], s["address"]

    @property
    def acs(self) -> dict[str, Any]:
        return self.raw.get("acs", {})

    @property
    def figures_approved(self) -> bool:
        return bool((self.raw.get("data_owner_approval") or {}).get("figures_by_email"))

    def mode_of(self, requested: Mode | None = None) -> Mode:
        """Effective mode: "resumen" only if asked for AND the data owner approved figures by email."""
        wanted = requested or self.raw["events"]["alert_new"].get("mode", "solo_enlace")
        return "resumen" if wanted == "resumen" and self.figures_approved else "solo_enlace"

    @property
    def allowed_domains(self) -> tuple[str, ...]:
        return tuple(str(d).strip().lower().lstrip("@") for d in self.raw.get("allowed_domains", []))

    def is_allowed(self, address: str | None) -> bool:
        """True only for a plain address whose domain is exactly an allowed one (no subdomains, lists or header injection)."""
        if not address or address.count("@") != 1 or any(c in address for c in " ,;<>\r\n\t"):
            return False
        local, domain = address.rsplit("@", 1)
        return bool(local) and domain.lower() in self.allowed_domains


@lru_cache(maxsize=1)
def load_config() -> NotifyConfig:
    return NotifyConfig(yaml.safe_load(NOTIFY_YAML.read_text(encoding="utf-8")))
