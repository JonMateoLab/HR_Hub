"""Alert models (TDS §6 Alert{...}); field names mirror frontend/src/lib/types.ts.

TRACE: REQ FR-09 (TDS §6, §8)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

Unit = Literal["k$", "k€", "ratio", "pp", "x"]  # "x": a multiple (B2B), shown as the plain number (ISSUE-181)
Severity = Literal["ALERTA", "REVISAR", "OK"]


class Contributor(BaseModel):
    label: str
    contribution: float | None = None
    unit: Unit | None = None


class GapSplit(BaseModel):
    """B/(W) Plan gap split (F-01, ISSUE-013): total = performance + small_accounts (identity, k$).

    `performance`: nodes with a mapped Sub-CG / cluster; `small_accounts`: the "0" bucket
    (small-accounts portfolio plan held without client, not a mapping error)."""

    total: float
    performance: float
    small_accounts: float
    performance_pct: float | None = None  # performance / mapped plan (drives severity)
    unit: Unit = "k$"


class Reclass(BaseModel):
    """Node differs from the reference PRD because of a manual relabel (K-061, ISSUE-018)."""

    delta: float
    kpi: str
    unit: Unit = "k$"
    note: str = "Reclasificado respecto al PRD"


class Alert(BaseModel):
    id: str
    rule: str
    level: str
    path: str
    value: float | None
    threshold: float | None
    gap_abs: float | None
    unit: Unit
    severity: Severity
    contributors: list[Contributor]
    action: str
    drill_link: str
    # `unit` pp/ratio values (value, threshold, gap_abs) are FRACTIONS (0.02 = 2 pp / 2 %); k$/k€ are absolute.
    provisional: bool = True  # F-07: every rule is provisional until business validates D5 (ISSUE-002)
    location: str | None = None  # perimeter breadcrumb in business words ("Mid Market › OEMs")
    split: GapSplit | None = None  # performance vs small-accounts split (plan-relative rules)
    reclassified: Reclass | None = None
    # Display strings from the engine (es-ES, with unit): the raw `value`/`threshold` of pp/ratio alerts are fractions.
    value_display: str | None = None
    threshold_display: str | None = None
    # Why this severity (the rule's bands, not the lens): same rule = same bands in every lens (review A4a).
    severity_reason: str | None = None
    # Responsable block code(s) owning the node (B7): "NS", "NS · JC", "Fuera de portfolio · TRV"; None only for whole-PRD
    # controls (coherence / reconciliation). `owner_blocks` = the codes alone (D6: names pending, codes only).
    owner: str | None = None
    owner_blocks: list[str] = []
    # cross-lens list only: labels of every lens where this same finding applies ("CG Lead", "Clusters")
    lenses: list[str] = []


class ThresholdInfo(BaseModel):
    rule: str
    metric: str
    threshold: float
    unit: Unit
