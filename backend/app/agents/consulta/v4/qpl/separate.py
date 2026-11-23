"""«Separa las pequeñas cuentas»: the user asks for BOTH halves, the small accounts and the rest (golden G12, ISSUE-163).

A one-step explanation over the small accounts alone, or over everything but them, answers one half (v4j: the drivers of the small accounts only, verified, with
neither the total nor the rest). It becomes the bridge of the whole close and the bridge of the small accounts, side by side: the shape the translator itself
writes for «cuánto es rendimiento y cuánto pequeñas cuentas». The same object comes back when the question does not ask for it.
"""

from __future__ import annotations

import re

from app.agents.consulta.v4.ingress.normalize import fold_text as fold
from app.agents.consulta.v4.qpl.schema import (
    MeasureSpec,
    PAll,
    PIntersect,
    PNot,
    PSet,
    PUnion,
    Query,
    Step,
    Vs,
)

_PLAN = Vs(base="plan", form="abs")

_SEPARATE = re.compile(r"\b(?:separ\w+|aparte|por\s+separado|distingu\w+)\b")
_SMALL = re.compile(
    r"\bpequen[ao]s?\s+cuentas?\b|\bcuentas?\s+pequen[ao]s?\b|\bsmall\s+accounts?\b|\bsub-?\s?cg\s+0\b"
)
_BRIDGE_BASES = ("Revenue", "Sales", "Contract CI")
_SMALL_SET = PSet(name="small_accounts")


def asks_to_separate_small_accounts(question: str | None) -> bool:
    f = fold(question or "")
    return bool(_SEPARATE.search(f) and _SMALL.search(f))


def _sides(p: object, negated: bool = False) -> list[bool]:
    """The small-accounts atoms of a perimeter: True = it keeps them, False = it leaves them out."""
    if isinstance(p, PSet) and p.name == "small_accounts":
        return [not negated]
    if isinstance(p, PNot):
        return _sides(p.arg, not negated) + _sides(p.within, negated)
    if isinstance(p, (PIntersect, PUnion)):
        return [x for a in p.args for x in _sides(a, negated)]
    return []


def separate_small_accounts(query: Query, question: str | None) -> Query:
    """A one-step explanation (drivers, bridge, value or contribution) of a deviation over ONE side of the small accounts, asked to separate them:
    the bridge of the whole close and the bridge of the small accounts, side by side. Nothing else is touched."""
    if not asks_to_separate_small_accounts(question) or len(query.steps) != 1:
        return query
    st = query.steps[0]
    if st.output not in ("drivers", "puente", "valor", "contribucion") or st.group_by or not st.measures:
        return query
    sides = _sides(st.perimeter)
    if not sides:  # no small-accounts atom at all
        return query
    if (True in sides) and (False in sides):
        return query  # both halves already
    base = st.measures[0].key
    if base not in _BRIDGE_BASES:
        return query
    ms = (MeasureSpec(key=base, vs=_PLAN),)
    common = {"output": "puente", "measures": ms, "materiality": st.materiality, "time": st.time}
    whole = Step(id="s1", perimeter=PAll(), **common)  # type: ignore[arg-type]
    small = Step(id="s2", perimeter=_SMALL_SET, **common)  # type: ignore[arg-type]
    return query.model_copy(update={"steps": (whole, small), "show": ("s1", "s2")})
