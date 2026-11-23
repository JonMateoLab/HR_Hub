"""«Su bloque»: which Responsable block(s) a client or a Sub-CG belongs to, read from the loaded close.

A block is a set of Sub-Ind (the lenses' view, D6); a client or a Sub-CG is not inside one block by definition, so the
mapping is DATA: the blocks that hold activity of the entity in the loaded close. It is never invented and never
guessed from a name: it is a ranking by block of the entity's own perimeter, run through the same compiler and executor
as every answer, and read back (WP-G item 4).

TRACE: docs/design/20-CONVERSATIONAL-LAYER.md §5 («¿y todo su bloque?»)
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, Perimeter, Query, Step

log = logging.getLogger(__name__)

BLOCK_SET = "responsable_block"
OUT_OF_PORTFOLIO = "fuera_de_portfolio"
# perimeter -> the blocks with activity (codes, in the catalog's spelling), or None when the lookup could not be made
BlockLookup = Callable[[Perimeter], "tuple[str, ...] | None"]


def engine_block_lookup(repo: Any, catalog: Catalog, load_id: str) -> BlockLookup:
    """A `BlockLookup` over the real repository: Revenue by block of the perimeter, the blocks with a non-zero figure.

    Any failure of the read is `None` (the caller does NOT answer from a guess), never an empty tuple."""
    from app.agents.consulta.v4.compile import CompileError, compile_query
    from app.agents.consulta.v4.execute.executor import ExecError, Executor

    def lookup(perimeter: Perimeter) -> tuple[str, ...] | None:
        step = Step(
            id="s1",
            output="ranking",
            measures=(MeasureSpec(key="Revenue"),),
            perimeter=perimeter,
            group_by=(Axis(kind="set", name=BLOCK_SET),),
        )
        try:
            q = Query(steps=(step,), show=("s1",))
            res = Executor(repo, catalog, load_id=load_id).run(compile_query(q, catalog))
        except (CompileError, ExecError):
            log.warning("block lookup failed", exc_info=True)
            return None
        sr = res.steps["s1"]
        mid = sr.compiled.measures[0].id
        out: list[str] = []
        for row in sr.universe or sr.rows:
            code = row.key[0] if row.key else None
            cell = row.cells.get(mid)
            if code is None or str(code) == OUT_OF_PORTFOLIO or cell is None or not cell.value:
                continue
            out.append(str(code))
        return tuple(dict.fromkeys(out))

    return lookup
