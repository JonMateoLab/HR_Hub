"""«Revenue incluyendo Missing Rev» is the composite measure of the catalog (bank CT-09).

`Rev Total (Incl. Missing Rev)` / `CCI% (incl. Missing Rev)` have no synonym of their own: the translator found them in one run and left them out in the next,
listing Revenue and Missing Revenues apart. The shown step that carries Revenue (or CCI%) with no deviation and no composite gets the composite next to it.
A question about Missing Rev ALONE («clientes con Missing Rev») has no Revenue / CCI% measure and is not touched.
"""

from __future__ import annotations

import re

from app.agents.consulta.v4.qpl.headline import folded_question
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Query

_INCLUDING = re.compile(
    r"\b(?:incluyendo|incluido|incluida|incluye|incluyen|incl|con|mas|sumando|sumado|sumandole|contando)\s+(?:el\s+|los\s+|la\s+|las\s+)?"
    r"(?:missing\s+rev\w*|mr)\b"
)
_COMPOSITE = {"Revenue": "Rev Total (Incl. Missing Rev)", "CCI%": "CCI% (incl. Missing Rev)"}


def including_missing_rev(query: Query, question: str | None) -> Query:
    """The shown steps that carry Revenue (or CCI%) with no deviation and no composite get the composite
    measure next to it. A question about the Missing Rev ALONE («clientes con Missing Rev») has no Revenue / CCI% measure and is not touched."""
    if not _INCLUDING.search(folded_question(question)):
        return query
    steps, changed = [], False
    for st in query.steps:
        keys = {m.key for m in st.measures}
        if st.output in ("valor", "ranking", "composicion") and len(st.measures) < 6:
            for base, comp in _COMPOSITE.items():
                if (
                    base in keys
                    and comp not in keys
                    and any(m.key == base and m.vs is None for m in st.measures)
                ):
                    st = st.model_copy(update={"measures": (*st.measures, MeasureSpec(key=comp))})
                    changed = True
                    break
        steps.append(st)
    return query.model_copy(update={"steps": tuple(steps)}) if changed else query
