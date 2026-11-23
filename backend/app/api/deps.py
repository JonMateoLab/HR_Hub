"""Request helpers: state access, filters parsing, error mapping, view/lens target resolution.

TRACE: REQ FR-06, FR-07, FR-12 (TDS §8)
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Query, Request

from app.api import filters as F
from app.api import lenses as L
from app.api import nodes as N
from app.api import schemas as S
from app.api.state import AppState, LoadedData, NoLoadError
from app.engine.views import ViewDef, ViewNode


def get_state(request: Request) -> AppState:
    return request.app.state.spp


def current_load(request: Request) -> LoadedData:
    try:
        return get_state(request).current()
    except NoLoadError as e:
        raise HTTPException(404, str(e)) from e


def parse_filters(filters: str | None = Query(None, description="compact JSON object")) -> dict[str, str]:
    try:
        return F.parse_filters(filters)
    except F.FilterError as e:
        raise HTTPException(422, str(e)) from e


@dataclass
class Target:
    node: ViewNode | None  # None = composite lens root (no single engine node)
    view: ViewDef | None
    cols: list[N.Column]
    prefix: tuple[str, ...]
    base_depth: int
    level_offset: int
    root_label: str | None
    built: L.BuiltLens | None


def resolve_target(state: AppState, view_id: str, path: str | None, filters: dict[str, str]) -> Target:
    labels = N.decode_path(path)
    try:
        if view_id in L.load_lenses():
            built = L.build_lens(state, view_id, filters)
            ld = built.d
            if ld.composite:
                if not labels:
                    return Target(None, None, built.card_cols, (), 0, 0, ld.root_label, built)
                part = built.part(str(labels[0]))
                if part is None:
                    raise HTTPException(404, f"Parte desconocida: {labels[0]}")
                rest, prefix, off = labels[1:], (str(labels[0]),), 1
            else:
                part, rest, prefix, off = built.parts[0], labels, (), 0
            node = N.find_node(part.root, rest)
            if node is None:
                raise HTTPException(404, f"Ruta no encontrada: {path}")
            return Target(
                node,
                part.view,
                part.cols,
                prefix,
                len(part.base),
                off,
                part.d.label if ld.composite else ld.root_label,
                built,
            )
        root = state.view(view_id, filters)
    except KeyError as e:
        raise HTTPException(404, f"Vista desconocida: {view_id}") from e
    except LookupError as e:
        if isinstance(e, NoLoadError):
            raise HTTPException(404, str(e)) from e
        raise HTTPException(404, str(e)) from e
    node = N.find_node(root, labels)
    if node is None:
        raise HTTPException(404, f"Ruta no encontrada: {path}")
    vd = state.defs[view_id]
    return Target(node, vd, N.display_columns(vd, state.defs), (), 0, 0, vd.block, None)


def api_node(t: Target, depth: int) -> S.ViewNode:
    assert t.node is not None
    return N.to_api(
        t.node,
        t.cols,
        prefix=t.prefix,
        base_depth=t.base_depth,
        level_offset=t.level_offset,
        depth=depth,
        root_label=t.root_label if t.node.path[t.base_depth :] == () else None,
    )
