"""Loads config/semantic_layer.yaml + config/columns.yaml into an immutable SemanticLayer, and
generates the SQL slug map (Book1 column name -> snake_case identifier) with a collision check.

TRACE: ADR-0024; semantic_layer.yaml (single source of truth); K-050..K-061
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.ingest.schema import load_schema
from app.paths import CONFIG_DIR
from app.semantic.errors import SemanticError

RAW_SUFFIX = "_raw"  # same suffix as ingest.normalise.RAW_SUFFIX (raw Book1 label)
CK_SUFFIX = "_ck"  # case-folded effective raw label: the grouping/filter key of Excel-style matching
RESERVED = frozenset({"load_id", "row_id"})
PORTFOLIO_COUNT = "Portfolio count"  # pseudo-measure: COUNT of non-blank Portfolio (Client Detail)
PORTFOLIO_DIM = "Portfolio"


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = s.replace("%", " pct ").replace("$", " usd ").replace("#", " nr ")
    s = re.sub(r"[^0-9a-zA-Z]+", "_", s).strip("_").lower()
    return s if not s[:1].isdigit() else f"c_{s}"


def build_slug_map(names: list[str]) -> dict[str, str]:
    """Book1 column -> slug. Raises SemanticError on any collision (incl. with reserved / derived names)."""
    out: dict[str, str] = {}
    seen: dict[str, str] = {}
    for n in names:
        s = slugify(n)
        if not s or s in RESERVED or s.endswith((RAW_SUFFIX, CK_SUFFIX)):
            raise SemanticError(f"column {n!r} slugifies to a reserved/derived identifier {s!r}")
        if s in seen:
            raise SemanticError(f"slug collision: {n!r} and {seen[s]!r} -> {s!r}")
        seen[s] = n
        out[n] = s
    return out


@dataclass(frozen=True)
class Dimension:
    name: str
    slug: str
    groupable: bool = True
    requires_filter: dict[str, str] = field(default_factory=dict)
    hierarchy: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Measure:
    name: str
    slug: str | None  # None for the pseudo-measure
    unit: str
    additive: bool
    queryable: bool
    row_types: tuple[str, ...] | None  # None = any row type
    refuse_reason: str | None = None
    derived_from: str | None = None
    kind: str = "column"  # column | count_nonblank


@dataclass(frozen=True)
class SemanticLayer:
    dimensions: dict[str, Dimension]
    measures: dict[str, Measure]
    slugs: dict[str, str]  # every Book1 column -> slug
    raw_columns: tuple[str, ...]  # dims that have <slug>_raw / <slug>_ck columns (all dimensions of Book1)
    row_types: frozenset[str]

    def dim_columns(self) -> list[str]:
        return list(load_schema().dimensions)

    def metric_columns(self) -> list[str]:
        return list(load_schema().metrics)


@lru_cache(maxsize=2)
def load_layer(path: Path | None = None) -> SemanticLayer:
    p = path or CONFIG_DIR / "semantic_layer.yaml"
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    schema = load_schema()
    slugs = build_slug_map(schema.names)
    dims: dict[str, Dimension] = {}
    for d in raw.get("dimensions", []):
        name = d["column"]
        if name not in slugs:
            raise SemanticError(f"semantic dimension {name!r} is not a Book1 column")
        dims[name] = Dimension(
            name,
            slugs[name],
            groupable=bool(d.get("groupable", True)),
            requires_filter=dict(d.get("requires_filter") or {}),
            hierarchy=dict(d.get("hierarchy") or {}),
        )
    measures: dict[str, Measure] = {}
    for m in raw.get("measures", []):
        name = m["column"]
        if name not in slugs:
            raise SemanticError(f"semantic measure {name!r} is not a Book1 column")
        rt = m.get("row_type")
        measures[name] = Measure(
            name,
            slugs[name],
            str(m.get("unit", "unknown")),
            bool(m.get("additive", False)),
            bool(m.get("queryable", False)),
            tuple(rt) if rt else None,
            m.get("refuse_reason"),
            m.get("derived_from"),
        )
    measures[PORTFOLIO_COUNT] = Measure(
        PORTFOLIO_COUNT, slugs[PORTFOLIO_DIM], "count", True, True, None, kind="count_nonblank"
    )
    row_types = frozenset(t for m in measures.values() for t in (m.row_types or ()))
    return SemanticLayer(
        dimensions=dims,
        measures=measures,
        slugs=slugs,
        raw_columns=tuple(schema.dimensions),
        row_types=row_types,
    )
