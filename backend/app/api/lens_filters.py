"""Lens-specific filters: options from the real view tree, value validation, query-param parsing.

`GET /api/lenses/{lens}/filters` -> [{key, label, kind, options:[{value, label}]}]. Options are the distinct
labels of the filter's level in the lens' own view tree (the tree the lens is built from, with the global filters
applied, never an invented list). Dependent filters narrow each other: Sub-Ind lists the Sub-Inds of the chosen
Responsable block, Cluster those of the chosen Sub-Ind. Semantics (perimeter / data) are in app.api.filters.

TRACE: REQ FR-06, FR-12; ADR-0028
"""

from __future__ import annotations

from collections.abc import Mapping

from app.api import filters as F
from app.api import lenses as L
from app.api import nodes as N
from app.api import schemas as S
from app.api.state import AppState
from app.engine.views import resolve, walk
from app.lenses.common import lab


def parse(lens: str, params: Mapping[str, str | None]) -> dict[str, str]:
    return F.pick_lens_filters(lens, params)


def _blocks(lens: str, state: AppState) -> list[str]:
    ld = L.load_lenses()[lens]
    have = [p.label for p in ld.parts]
    return [b for b in ld.block_order if b in have] + [b for b in have if b not in ld.block_order]


def _values(
    state: AppState, lens: str, spec: F.LensFilterSpec, selected: dict[str, str], gfilters: dict[str, str]
) -> list[str]:
    """Distinct raw labels at the filter's level, narrowed by the already selected filters of upper levels."""
    ld = L.load_lenses()[lens]
    seen: dict[str, str] = {}
    for part in ld.parts:
        if spec.key != F.BLOCK_KEY and selected.get(F.BLOCK_KEY) not in (None, part.label):
            continue
        rv = resolve(state.defs[part.view], state.defs)
        if spec.column not in rv.rows:
            continue
        root = N.find_node(state.view(part.view, gfilters), tuple(part.base_path))
        if root is None:
            continue
        base = len(part.base_path)
        idx = rv.rows.index(spec.column) - base
        if idx < 0:
            continue
        upper = [
            (rv.rows.index(s.column) - base, selected[s.key].casefold())
            for s in F.lens_specs(lens)
            if s.column in rv.rows
            and s.key in selected
            and s.key != spec.key
            and rv.rows.index(s.column) - base < idx
        ]
        for node in walk(root):
            rel = node.path[base:]
            if len(rel) != idx + 1 or rel[idx] is None:
                continue
            if all(str(rel[i]).casefold() == v for i, v in upper):
                seen.setdefault(str(rel[idx]).casefold(), str(rel[idx]))
    return sorted(seen.values(), key=lambda v: (v == "0", v.casefold()))


def options(
    state: AppState, lens: str, selected: dict[str, str], gfilters: dict[str, str]
) -> list[S.LensFilter]:
    """`selected` = lens filters already chosen (they narrow the dependent ones); `gfilters` = global filters."""
    out = []
    for spec in F.lens_specs(lens):
        if spec.key == F.BLOCK_KEY:
            vals = _blocks(lens, state)
        else:
            vals = _values(state, lens, spec, selected, gfilters)
        out.append(
            S.LensFilter(
                key=spec.key,
                label=spec.label,
                kind=spec.kind,
                options=[
                    S.LensFilterOption(value=v, label=v if spec.key == F.BLOCK_KEY else lab(v)) for v in vals
                ],
            )
        )
    return out


def validate(state: AppState, lens: str, lens_filters: dict[str, str], gfilters: dict[str, str]) -> None:
    """Every selected value must be an option of its filter (`block` is checked by the lens page itself)."""
    for f in options(state, lens, lens_filters, gfilters):
        v = lens_filters.get(f.key)
        if v is None or f.key == F.BLOCK_KEY:
            continue
        if v not in {o.value for o in f.options}:
            raise F.FilterError(f"{f.label}: valor desconocido '{v}' en {lens}")
