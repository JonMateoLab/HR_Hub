"""Rule definitions loaded from config/alerts.yaml (NFR-08: a new rule is a YAML entry, no code).

TRACE: REQ FR-09 (TDS §6); D5 thresholds are provisional (ISSUE-002)
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from app import config_store as CS
from app.paths import CONFIG_DIR

ALERTS_YAML = CONFIG_DIR / "alerts.yaml"


class Threshold(BaseModel):
    lt: float | None = None
    gt: float | None = None

    def crossed(self, x: float) -> bool:
        return (self.lt is not None and x < self.lt) or (self.gt is not None and x > self.gt)

    @property
    def direction(self) -> Literal["lt", "gt"]:
        return "lt" if self.lt is not None else "gt"

    @property
    def bound(self) -> float | None:
        return self.lt if self.lt is not None else self.gt


class Bands(BaseModel):
    alerta: float | None = None
    revisar: float | None = None


class Rule(BaseModel):
    id: str
    name: str
    metric: str
    levels: list[str]
    threshold: Threshold
    severity_bands: Bands = Field(default_factory=Bands)
    min_abs: float = 0.0
    min_abs_note: str | None = None
    explain: Literal["children", "dimension"] = "children"
    explain_by: list[str] = Field(default_factory=list)
    action_template: str
    card: str | None = None
    suppress_unmapped: bool = False
    enabled: bool = True
    disabled_reason: str | None = None
    status: str = (
        "provisional"  # "active" = validated by the business (engine: provisional = status != "active")
    )
    validated_by: str | None = None
    validated_at: str | None = None
    validated_note: str | None = None


class CoherenceRule(BaseModel):
    id: str
    name: str
    tolerance: float
    action_template: str
    status: str = "provisional"


class ReconciliationRule(BaseModel):
    id: str
    name: str
    target: float
    action_template: str
    status: str = "provisional"


class ComplianceRule(BaseModel):
    """Severity of a plan-compliance ratio (Revenue / plan; Mid Market table), independent of `min_abs`.

    Bands are provisional (D5): < alerta_lt ALERTA, < revisar_lt REVISAR, else OK; below `anomalous_lt` the figure
    is more likely a mapping / plan problem than performance, and the row carries `anomalous_note`."""

    id: str
    name: str
    alerta_lt: float
    revisar_lt: float
    anomalous_lt: float
    anomalous_note: str
    status: str = "provisional"

    def severity(self, compliance: float | None) -> str:
        if compliance is None:
            return "NA"
        if compliance < self.alerta_lt:
            return "ALERTA"
        return "REVISAR" if compliance < self.revisar_lt else "OK"

    def note(self, compliance: float | None) -> str | None:
        return self.anomalous_note if compliance is not None and compliance < self.anomalous_lt else None


class RuleBook(BaseModel):
    version: int
    status: str
    rules: list[Rule]
    coherence: CoherenceRule
    reconciliation: ReconciliationRule
    compliance: ComplianceRule | None = None

    def active(self) -> list[Rule]:
        return [r for r in self.rules if r.enabled]


def parse_rulebook(raw: dict[str, Any]) -> RuleBook:
    return RuleBook.model_validate(raw)


@lru_cache(maxsize=4)
def _load_yaml(path: Path) -> RuleBook:
    return parse_rulebook(yaml.safe_load(path.read_text(encoding="utf-8")))


_EFFECTIVE: dict[tuple, RuleBook] = {}


def load_rulebook(path: Path | None = None) -> RuleBook:
    """The rule book in force: the versioned YAML plus the overrides saved from /config (ADR-0027).

    An explicit `path` reads that YAML as is (tests, tooling); no path = effective config, re-parsed only when
    the config version changes. Dry runs (preview) are never cached."""
    if path is not None:
        return _load_yaml(path)
    key = CS.cache_key()
    if key is None:
        return parse_rulebook(CS.effective_alerts_raw())
    if key not in _EFFECTIVE:
        if len(_EFFECTIVE) > 8:
            _EFFECTIVE.clear()
        _EFFECTIVE[key] = parse_rulebook(CS.effective_alerts_raw())
    return _EFFECTIVE[key]
