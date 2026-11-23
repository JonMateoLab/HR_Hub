"""`RangeProvider` of VC-11 over the real load (design 18 §8.2): the observed range of a measure among its SIBLINGS of
one level (every Sub-CG, every client…), in the DISPLAY scale of the facts, with p1 and p99 and the number of siblings.

Why computed from the data and never from a constant: v2's fixed plausibility bounds rejected true answers (Grifols B2B
22x). Here a value is only «atípico» relative to the load it comes from, and it is annotated, never rejected.

The siblings come from the engine itself (a `composicion` of the measure by the level, no limit), so they follow the
same perimeter algebra, units and `n/s` rules as the figures they are compared with. Each (measure, level) is computed
once per load and cached; anything the engine cannot group returns None (= no annotation, never an error).

TRACE: design 18 §8.2 VC-11; ADR-0038
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from typing import Any

import numpy as np

from app.agents.consulta.v4.compile import compile_query
from app.agents.consulta.v4.execute.executor import Executor
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, Query, Step
from app.agents.consulta.v4.verify._contract import Range

log = logging.getLogger(__name__)
MIN_SIBLINGS = 5  # fewer siblings say nothing about what is usual


class LoadRanges:
    """Sibling ranges of one load. Thread-safe; `range_of` is `None` when there is nothing to compare with."""

    def __init__(self, repo: Any, cat: Catalog, load_id: str | None = None):
        self._repo, self._cat, self._load_id = repo, cat, load_id
        self._cache: dict[tuple[str, tuple[str, ...]], Range | None] = {}
        self._lock = threading.Lock()
        self.unavailable: list[str] = []  # `measure|level` pairs whose siblings could not be computed (trace: ranges_unavailable)

    def range_of(self, measure: str, level: Sequence[str]) -> Range | None:
        key = (measure, tuple(level))
        with self._lock:
            if key not in self._cache:
                self._cache[key] = self._compute(measure, tuple(level))
            return self._cache[key]

    def _compute(self, measure: str, level: tuple[str, ...]) -> Range | None:
        if not level or not self._cat.has_measure(measure):
            return None
        try:
            from app.agents.consulta.v4.outputs.base import format_cell

            q = Query(
                steps=(
                    Step(
                        id="s1",
                        output="composicion",
                        measures=(MeasureSpec(key=measure),),
                        group_by=tuple(Axis(kind="dim", name=n) for n in level),
                    ),
                )
            )
            res = Executor(self._repo, self._cat, load_id=self._load_id).run(compile_query(q, self._cat))
            sr = res.result("s1")
            m = (
                next(x for x in sr.compiled.measures if x.id in sr.compiled.shown)
                if sr.compiled.shown
                else None
            )
            m = m or sr.compiled.measures[0]
            vals = [
                shown
                for r in sr.rows
                if (c := r.cells.get(m.id)) is not None
                and not c.ns
                and (shown := format_cell(m, c)[0]) is not None
            ]
        except Exception:  # noqa: BLE001 - a missing range is "no annotation", never a failed answer
            log.warning("VC-11 ranges unavailable for %s by %s", measure, level, exc_info=True)
            self.unavailable.append(f"{measure}|{'/'.join(level)}")
            return None
        if len(vals) < MIN_SIBLINGS:
            return None
        a = np.asarray(vals, dtype=float)
        return Range(
            float(a.min()), float(a.max()), float(np.percentile(a, 1)), float(np.percentile(a, 99)), len(a)
        )
