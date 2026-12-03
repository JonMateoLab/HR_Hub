"""Loader of ``config/hr_semantic/<area>/*.yaml``.

The layer DESCRIBES; the engines compute. It holds no figures. Every cross reference is checked when the catalogue loads,
so a broken one stops the start-up and never a question (tests/hr_semantic also compare it with the engine).

Files of an area: ``metrics.yaml``, ``dimensions.yaml``, ``vocabulary.yaml`` (Ask keywords) and ``rules.yaml``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from app.paths import CONFIG_DIR

HR_SEMANTIC_DIR = CONFIG_DIR / "hr_semantic"
KINDS = {"sum", "ratio", "derived", "label"}
UNITS = {"fte", "hours", "pct", "pp", "kusd", "text", "positions"}


class CatalogError(ValueError):
    """The catalogue is inconsistent: fix the YAML."""


def _read(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise CatalogError(f"{path.name}: expected a mapping")
    return data


@dataclass(frozen=True)
class Catalog:
    area: str
    metrics: dict[str, dict[str, Any]]
    dimensions: dict[str, dict[str, Any]]
    vocabulary: dict[str, Any]
    rules: dict[str, Any]
    dimensions_doc: dict[str, Any] = field(default_factory=dict, compare=False)  # the whole dimensions.yaml (segments, orders…)
    _compiled: dict[str, re.Pattern[str]] = field(default_factory=dict, repr=False, compare=False)

    def pattern(self, pid: str) -> str:
        """A keyword pattern of the vocabulary, as written (for the engines that already ``re.search`` strings)."""
        return self.vocabulary["patterns"][pid]

    def intents(self) -> list[tuple[str, str]]:
        return [(i["id"], i["pattern"]) for i in self.vocabulary.get("intents", [])]

    def by_dimension(self) -> list[tuple[str, str]]:
        return [(i["id"], i["pattern"]) for i in self.vocabulary.get("by_dimension", [])]

    def dimension_labels(self) -> dict[str, str]:
        return {i["id"]: i["label"] for i in self.vocabulary.get("by_dimension", [])}

    def breakdowns(self) -> list[tuple[str, str, str]]:
        """(keyword pattern, dimension id, name) for «by country», «by industry»..."""
        return [(self.pattern(b["pattern"]), b["id"], b["label"]) for b in self.vocabulary.get("ask_breakdowns", [])]

    def hours_measures(self) -> list[tuple[str, str, str]]:
        return [(h["pattern"], h["column"], h["label"]) for h in self.vocabulary.get("hours_measures", [])]

    def metric_by_engine(self, column: str) -> dict[str, Any] | None:
        return next((m for m in self.metrics.values() if m.get("engine") == column), None)


def _validate(cat: Catalog) -> None:
    for mid, m in cat.metrics.items():
        if m.get("kind") not in KINDS:
            raise CatalogError(f"metric {mid}: unknown kind {m.get('kind')!r}")
        if m.get("unit") not in UNITS:
            raise CatalogError(f"metric {mid}: unknown unit {m.get('unit')!r}")
        if m["kind"] == "ratio" and m.get("additive"):
            raise CatalogError(f"metric {mid}: a ratio is never additive")
        for ref in ("numerator", "denominator"):
            if ref in m and m[ref] not in cat.metrics:
                raise CatalogError(f"metric {mid}: {ref} {m[ref]!r} is not a metric")
    pats = cat.vocabulary.get("patterns", {})
    for src in (cat.vocabulary.get("ask_breakdowns", []),):
        for b in src:
            if b["pattern"] not in pats:
                raise CatalogError(f"vocabulary: pattern {b['pattern']!r} is not defined")
    for key in ("intents", "by_dimension", "hours_measures"):
        for e in cat.vocabulary.get(key, []):
            re.compile(e["pattern"])
    for pid, p in pats.items():
        try:
            re.compile(p)
        except re.error as err:
            raise CatalogError(f"vocabulary: pattern {pid!r} does not compile: {err}") from err
    seen: set[str] = set()
    for d in cat.dimensions.values():
        if d["column"] in seen:
            raise CatalogError(f"dimension column {d['column']!r} is declared twice")
        seen.add(d["column"])


@cache
def load(area: str, root: Path | None = None) -> Catalog:
    base = (root or HR_SEMANTIC_DIR) / area
    if not base.is_dir():
        raise CatalogError(f"no semantic catalogue for area {area!r} in {base}")
    metrics = _read(base / "metrics.yaml")
    dims = _read(base / "dimensions.yaml")
    cat = Catalog(
        area=area,
        metrics={m["id"]: m for m in metrics["metrics"]},
        dimensions={d["id"]: d for d in dims["dimensions"]},
        vocabulary=_read(base / "vocabulary.yaml"),
        rules=_read(base / "rules.yaml"),
        dimensions_doc=dims,
    )
    if len(cat.metrics) != len(metrics["metrics"]):
        raise CatalogError("a metric id is repeated")
    _validate(cat)
    return cat
