"""Global filters (FR-12): compact JSON `filters=` -> engine FilterDef map (applied before the view filters).

TRACE: REQ FR-12 (TDS §5.3); frontend lib/filters.ts
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

import pandas as pd

from app.engine.views import FilterDef

FILTER_COLUMN = {
    "country": "Country/ Location",
    "dimension": "Service Dimension",
    "group": "Service Group",
    "gbucket": "G Bucket",
}
PERIOD_COLUMNS = ("Quarter", "Month")
FILTER_KEYS = ("country", "dimension", "group", "period", "gbucket")

# ---------------------------------------------------------------- lens-specific filters (ADR-0028)
# Each lens offers a few perimeter filters of its own on top of the global ones. They travel as flat query
# params (`?block=NS&sub_ind=LS`), never inside the `filters=` JSON, and only the keys of the requested lens
# apply. Inside the engine a lens filter is an ordinary row filter on its Book1 column (same path as the global
# ones, merged before aggregation), so every figure of the lens is recomputed by the engine:
#   perimeter: the lens is restricted to a subtree of its view; the alert list keeps only alerts whose node is
#              inside it (ancestors of the perimeter, whose figures would now describe a slice, are dropped).
#   data:      a row filter that changes the data itself (segment); the whole tree and every alert are recomputed.
# `block` (Responsable) selects one of the 7 per-block views, so it has no column: it is resolved by the lens.
LensKind = Literal["perimeter", "data"]


@dataclass(frozen=True)
class LensFilterSpec:
    key: str
    label: str
    kind: LensKind
    column: (
        str | None
    )  # Book1 column of the row filter; None = block selector (chooses a part, no row filter)


BLOCK_KEY = "block"
LENS_FILTERS: dict[str, tuple[LensFilterSpec, ...]] = {
    "responsable": (
        LensFilterSpec(BLOCK_KEY, "Responsable", "perimeter", None),
        LensFilterSpec("sub_ind", "Sub-Ind", "perimeter", "Sub-Ind"),
    ),
    "mid-market": (
        LensFilterSpec("segment", "Segmento", "data", "Segment Classification-NEW"),
        LensFilterSpec("mm_cluster", "MM-Cluster", "perimeter", "MM-Cluster"),
    ),
    "clusters": (
        LensFilterSpec("sub_ind", "Sub-Ind", "perimeter", "Sub-Ind"),
        LensFilterSpec("cluster", "Cluster", "perimeter", "Cluster"),
    ),
    "top-clients": (LensFilterSpec("client", "Cliente", "perimeter", "Master Client Level 1 Name"),),
    "cg-lead": (LensFilterSpec("sub_cg", "Sub-CG", "perimeter", "Sub-CG"),),
}
LENS_ROW_COLUMN: dict[str, str] = {
    s.key: s.column for specs in LENS_FILTERS.values() for s in specs if s.column is not None
}
LENS_FILTER_KEYS = tuple(dict.fromkeys(s.key for specs in LENS_FILTERS.values() for s in specs))


def lens_specs(lens: str) -> tuple[LensFilterSpec, ...]:
    return LENS_FILTERS.get(lens, ())


def pick_lens_filters(lens: str, params: Mapping[str, str | None]) -> dict[str, str]:
    """The lens-specific params that apply to `lens` (others are ignored, so a link kept from another tab
    never breaks): {key: value}, blanks dropped."""
    return {s.key: str(params[s.key]) for s in lens_specs(lens) if params.get(s.key) not in (None, "")}


def with_lens_filters(filters: dict[str, str], lens: str, lens_filters: dict[str, str]) -> dict[str, str]:
    """Global filters + the row-filter part of the lens filters = the dict the engine and the caches key on
    (`block` is not a row filter: the lens always builds all its blocks)."""
    row = {k: v for k, v in lens_filters.items() if any(s.key == k and s.column for s in lens_specs(lens))}
    return {**filters, **row}


def global_only(filters: Mapping[str, str]) -> dict[str, str]:
    """Drop the lens row filters (links to Explore and Diagnóstico queries carry the global ones only)."""
    return {k: v for k, v in filters.items() if k in FILTER_KEYS}


class FilterError(ValueError):
    pass


def parse_filters(raw: str | None) -> dict[str, str]:
    """`filters` query param -> {key: value}. Unknown keys / bad JSON raise FilterError (HTTP 422)."""
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as e:
        raise FilterError(f"filters is not valid JSON: {e.msg}") from e
    if not isinstance(obj, dict):
        raise FilterError("filters must be a JSON object")
    bad = sorted(set(obj) - set(FILTER_KEYS))
    if bad:
        raise FilterError(f"unknown filter keys: {bad}")
    return {k: str(v) for k, v in obj.items() if v not in (None, "")}


def canonical(filters: dict[str, str]) -> str:
    return json.dumps(filters, sort_keys=True, ensure_ascii=False)


def to_engine(filters: dict[str, str], fact: pd.DataFrame) -> dict[str, FilterDef]:
    out: dict[str, FilterDef] = {}
    for key, value in filters.items():
        if key == "period":
            col = "Quarter" if (fact["Quarter"].astype("object") == value).any() else "Month"
            out[col] = FilterDef(include=[value])
        else:
            out[FILTER_COLUMN.get(key) or LENS_ROW_COLUMN[key]] = FilterDef(include=[value])
    return out


def options(fact: pd.DataFrame) -> dict[str, list[str]]:
    """Distinct values per filter (real data, never invented). '0' is kept: the UI labels it 'Sin asignar (0)'."""

    def distinct(col: str) -> list[str]:
        vals = fact[col].dropna().astype(str).unique().tolist()
        return sorted(vals, key=lambda v: (v == "0", v.casefold()))

    period = []
    for col in PERIOD_COLUMNS:
        period += [v for v in distinct(col) if v not in period]
    return {
        "country": distinct(FILTER_COLUMN["country"]),
        "dimension": distinct(FILTER_COLUMN["dimension"]),
        "group": distinct(FILTER_COLUMN["group"]),
        "period": period,
        "gbucket": distinct(FILTER_COLUMN["gbucket"]),
    }
