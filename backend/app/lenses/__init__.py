"""Persona lens pages (ADR-0026): one module per layout, a registry of builders and the page assembler.

`build_page(state, lens_id, filters, block)` -> LensPage: the previous contract (cards / view / alerts /
thresholds / provisional) untouched, plus `layout`, `title`, `question` and `sections[]` built from the engine.
"""

from __future__ import annotations

from collections.abc import Callable

from app.agents.diagnostico.rules import load_rulebook
from app.api import filters as F
from app.api import lenses as L
from app.api import schemas as S
from app.api.state import AppState
from app.lenses import cg_lead, clusters, mid_market, responsable, so_what, top_clients
from app.lenses.common import LensCtx

Builder = Callable[[LensCtx], list[S.Section]]
BUILDERS: dict[str, Builder] = {
    "cg-lead": cg_lead.build,
    "top-clients": top_clients.build,
    "clusters": clusters.build,
    "mid-market": mid_market.build,
    "responsable": responsable.build,
}


class BadBlock(ValueError):
    """`?block=` is not one of the lens' blocks (HTTP 422)."""


def resolve_block(built: L.BuiltLens, block: str | None) -> tuple[str | None, list[str] | None]:
    if built.lens_id != "responsable":
        return None, None
    have = [p.d.label for p in built.parts]
    order = [b for b in built.d.block_order if b in have] + [b for b in have if b not in built.d.block_order]
    if block is None:
        return order[0], order
    if block.upper() not in order:
        raise BadBlock(f"Bloque desconocido: {block}. Bloques: {', '.join(order)}")
    return block.upper(), order


def build_page(
    state: AppState,
    lens_id: str,
    filters: dict[str, str],
    block: str | None = None,
    lens_filters: dict[str, str] | None = None,
) -> S.LensPage:
    """`filters` = global filters; `lens_filters` = the lens-specific ones ({block, sub_ind, segment, ...}, see
    app.api.filters). `block` is the same filter as `lens_filters["block"]` (the explicit argument wins)."""
    lf = dict(lens_filters or {})
    block = block or lf.get("block")
    built = L.build_lens(state, lens_id, F.with_lens_filters(filters, lens_id, lf))
    blk, blocks = resolve_block(built, block)
    if blk is not None:
        lf["block"] = blk
    elif "block" in lf:
        del lf["block"]

    # not cached: Missing Rev tracking (my_actions, chase_list) is editable between requests; the expensive
    # parts (view trees, alerts) are cached by build_lens
    ctx = LensCtx(state, built, built.filters, blk)
    ld = built.d
    # Responsable: the 7 blocks overlap, so a sum of them is nobody's figure. cards / view are the SELECTED block's
    # (same card objects as its headline); the 7-block sum only exists in Explore (/views/responsable).
    shown = built
    if blk is not None and (part := built.part(blk)) is not None:
        shown = responsable.scoped_lens(built, part, responsable.block_alerts(built, blk))
    return S.LensPage(
        cards=L.build_cards(shown),
        view=L.lens_view(shown),
        alerts=shown.alerts,  # one block = one page
        thresholds=L.lens_thresholds(),
        provisional=load_rulebook().status != "active",
        reclassified_nodes=L.reclassified_count(built),
        layout=ld.layout,  # type: ignore[arg-type]
        title=ld.title,
        question=ld.question,
        sections=so_what.attach(lens_id, BUILDERS[lens_id](ctx)),
        block=blk,
        blocks=blocks,
        lens_filters=lf,
    )
