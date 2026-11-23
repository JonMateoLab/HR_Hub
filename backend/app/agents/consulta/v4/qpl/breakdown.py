"""An UNLIMITED breakdown shows every row when its dimension is small (decision of the controller 2026-11-05, quinta tanda, ISSUE-170).

«¿y por cluster?», «desglose por Sub-CG», «Revenue por país»: the user asks for the whole split. When the dimension has `MAX_ALL` or fewer values
every group is shown; above that the default top 5 with «el resto suma X» stays (ISSUE-116). A ranking with a stated or implied N (top, los
peores, el mejor, los 3…) or with a condition is NOT a breakdown and keeps its cut. The rule is in the plan (an explicit `limit`), so the
answer cache keeps one answer per plan.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from app.agents.consulta.semantic import fold
from app.agents.consulta.v4.qpl.schema import Query

MAX_ALL = 15
_N_CUE = re.compile(
    r"\b(?:top|ranking|primer\w*|ultim\w*|peor(?:es)?|mejor(?:es)?|mayor(?:es)?|menor(?:es)?|mas|menos|maxim\w*|minim\w*|\d+"
    r"|un|uno|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|cuales|quienes?|que\s+\w+\s+(?:es|tiene|esta|va))\b"
)
_SPLIT_CUE = re.compile(r"\bpor\s+\w+|\bdesglos\w*|\breparto\b|\bdistribucion\b|\bcomposicion\b")


def asks_whole_split(question: str | None) -> bool:
    """True when the words ask for the split and name no N or superlative."""
    if not question:
        return False
    f = fold(question)
    return bool(_SPLIT_CUE.search(f)) and not _N_CUE.search(f)


def full_breakdown(query: Query, question: str | None, size_of: Callable[[object], int | None]) -> Query:
    """`query` with the shown step's limit lifted to MAX_ALL when it is an unlimited breakdown of a dimension of at most MAX_ALL values.
    `size_of(axis)` = the number of values of the axis, or None when unknown (then nothing changes)."""
    if not asks_whole_split(question):
        return query
    steps, changed = [], False
    for s in query.steps:
        if s.output == "ranking" and s.limit is None and s.condition is None and len(s.group_by) == 1:
            n = size_of(s.group_by[0])
            if n is not None and 0 < n <= MAX_ALL:
                s = s.model_copy(update={"limit": MAX_ALL})
                changed = True
        steps.append(s)
    return query.model_copy(update={"steps": tuple(steps)}) if changed else query
