"""Threshold phrases -> (comparator, value, unit), deterministic (ISSUE-084).

«por debajo del plan en más de 100k», «peor de −100k», «de menos de 100 k$», «por encima de 50 k$»: the words around a
number say the comparator and, for a deviation against the plan, the SIGN (a deviation under the plan is negative whatever
digits the user wrote). The resolver gives the number that sign (`resolve.mentions._mark_claims`), the verifier checks the
executed plan against it (VC-03) and the pipeline conforms a plan whose condition contradicts it. «k» is k$.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass
from typing import Any, Literal

from app.agents.consulta.v4.ingress.normalize import NormQuestion, NumberMention
from app.agents.consulta.v4.qpl.schema import (
    And,
    Cmp,
    PAll,
    PIntersect,
    PNot,
    PRef,
    Query,
    Step,
    Threshold,
    Vs,
)
from app.agents.consulta.v4.qpl.units import UnitError, to_engine
from app.agents.consulta.v4.qpl.validate import walk

Cmpop = Literal["<", "<=", ">", ">="]
COMPLEMENT: dict[str, str] = {"<": ">=", "<=": ">", ">": "<=", ">=": "<"}

_PLAN = r"(?:del\s+)?(?:plan|budget|presupuesto)"
# deviation against the plan, before the number (folded text, the number excluded)
_DEV_BELOW = re.compile(
    rf"(?:por\s+debajo\s+{_PLAN}\s+(?:en|por)\s+(?:mas|mucho\s+mas)\s+de|peor(?:es)?\s+(?:de|que|a)|"
    rf"pierd\w+\s+mas\s+de|caen?\s+mas\s+de|a\s+mas\s+de)\s*$"
)
_DEV_ABOVE = re.compile(
    rf"(?:por\s+encima\s+{_PLAN}\s+(?:en|por)\s+(?:mas|mucho\s+mas)\s+de|mejor(?:es)?\s+(?:de|que|a)|"
    rf"supera\w*\s+(?:el\s+)?plan\s+en\s+mas\s+de|ganan?\s+mas\s+de)\s*$"
)
# «por debajo del plan en MENOS de 100k»: a RANGE on the deviation, -100 < dev < 0 (decisión del controller 2026-11-04)
_RNG_BELOW = re.compile(rf"por\s+debajo\s+{_PLAN}\s+(?:en|por)\s+menos\s+de\s*$")
_RNG_ABOVE = re.compile(rf"por\s+encima\s+{_PLAN}\s+(?:en|por)\s+menos\s+de\s*$")
_A_MENOS = re.compile(r"\ba\s+menos\s+de\s*$")
_AFTER_PLAN = re.compile(r"^\s*del\s+(?:plan|budget|presupuesto)")
# «más de 100k por debajo del plan» (the plan comes AFTER the number)
_MORE_THAN = re.compile(r"mas\s+de\s*$")
_LESS_THAN = re.compile(r"menos\s+de\s*$")
_AFTER_BELOW = re.compile(rf"^\s*(?:de\s+)?(?:por\s+debajo|bajo)\s+{_PLAN}")
_AFTER_ABOVE = re.compile(rf"^\s*(?:de\s+)?(?:por\s+encima|sobre)\s+{_PLAN}")
# level comparators, before the number
_LEVEL: tuple[tuple[re.Pattern[str], Cmpop], ...] = tuple(
    (re.compile(rx), op)
    for rx, op in (
        (r"(?:<=|≤)\s*$", "<="),
        (r"(?:>=|≥)\s*$", ">="),
        (r"<\s*$", "<"),
        (r">\s*$", ">"),
        (r"(?:menos\s+de|menor(?:es)?\s+(?:de|que|a)|inferior(?:es)?\s+a|por\s+debajo\s+de|bajo)\s*$", "<"),
        (r"(?:mas\s+de|mayor(?:es)?\s+(?:de|que|a)|superior(?:es)?\s+a|por\s+encima\s+de|sobre)\s*$", ">"),
    )
)
_EXCLUDING = re.compile(r"\b(?:sin|quitando|excluyendo|quita(?:me)?|excluye|saca)\b[^,;.?]*$")
_MONEY_OR_PCT = ("k$", "k€", "M$", "%", "pp", "x", "none")


@dataclass(frozen=True)
class ThresholdRead:
    number_id: str
    cmp: Cmpop
    value: float  # signed as the phrase says (a deviation under the plan is negative)
    unit: str | None  # k$ | k€ | % | pp | None (a bare number)
    deviation: bool  # the phrase speaks of the deviation against the plan
    excludes: bool  # «sin los clientes de …»: the clients that meet it are LEFT OUT
    span: tuple[int, int]
    other: tuple[Cmpop, float] | None = None  # a RANGE: the second side, always 0 («entre −100 y 0 frente a plan»)
    ambiguous: bool = False  # «a menos de X del plan»: no direction, two readings (the tool asks, ISSUE-090)


def _read_one(folded: str, nm: NumberMention) -> ThresholdRead | None:
    if nm.year_like or nm.unit_hint not in _MONEY_OR_PCT:
        return None
    a, b = nm.span
    before, after = folded[:a].rstrip("+ ") + " ", folded[b:]
    mag = abs(nm.value)
    cmp: Cmpop | None = None
    other: tuple[Cmpop, float] | None = None
    ambiguous = False
    value, dev, start = nm.value, False, a
    for rx, op, sign, oth in ((_RNG_BELOW, ">", -1.0, ("<", 0.0)), (_RNG_ABOVE, "<", 1.0, (">", 0.0))):
        m = rx.search(before)
        if m:
            cmp, value, dev, start, other = op, sign * mag, True, m.start(), oth  # type: ignore[assignment]
            break
    for rx, op, sign in ((_DEV_BELOW, "<", -1.0), (_DEV_ABOVE, ">", 1.0)):
        m = None if cmp is not None else rx.search(before)
        if m:
            cmp, value, dev, start = op, sign * mag, True, m.start()  # type: ignore[assignment]
            break
    if cmp is None and _MORE_THAN.search(before):
        for rx, op, sign in ((_AFTER_BELOW, "<", -1.0), (_AFTER_ABOVE, ">", 1.0)):
            if rx.match(after):
                cmp, value, dev, start = op, sign * mag, True, _MORE_THAN.search(before).start()  # type: ignore[union-attr,assignment]
                break
    if cmp is None and (lt := _LESS_THAN.search(before)):  # «menos de 100k por debajo del plan» / «a menos de 100k del plan»
        below, above = _AFTER_BELOW.match(after) or (_A_MENOS.search(before) and _AFTER_PLAN.match(after)), _AFTER_ABOVE.match(after)
        if below:
            cmp, value, dev, start, other = ">", -mag, True, lt.start(), ("<", 0.0)
            ambiguous = not _AFTER_BELOW.match(after)  # «a menos de X del plan», no direction word
        elif above:
            cmp, value, dev, start, other = "<", mag, True, lt.start(), (">", 0.0)
    if cmp is None:
        for rx, op in _LEVEL:
            m = rx.search(before)
            if m:
                cmp, start = op, m.start()
                break
    if cmp is None:
        return None
    ex = _EXCLUDING.search(before[:start])
    return ThresholdRead(nm.id, cmp, value, None if nm.unit_hint == "none" else nm.unit_hint, dev, ex is not None,
                         nm.span, other, ambiguous)  # fmt: skip


def both_sides(read: ThresholdRead) -> ThresholdRead:
    """The second reading of an ambiguous «a menos de X del plan»: −X < deviation < X (the first is −X < deviation < 0)."""
    mag = abs(read.value)
    return dataclasses.replace(read, cmp=">", value=-mag, other=("<", mag), ambiguous=False)


def read_thresholds(nq: NormQuestion) -> tuple[ThresholdRead, ...]:
    """One read per number that a comparator phrase introduces; counts, years and plain figures are not thresholds."""
    out = (_read_one(nq.folded, nm) for nm in nq.numbers)
    return tuple(r for r in out if r is not None)


# ================================================================ the plan against the phrase (ISSUE-084)
def _es(x: float) -> str:
    return f"{x:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def _unit_of(cmp_node: Any, cat: Any) -> str | None:
    m = cmp_node.measure
    return cat.effective_unit(m.key, (m.vs.base, m.vs.form) if m.vs else None)


def expected_value(read: ThresholdRead, cmp_node: Any, cat: Any) -> float | None:
    """The phrase's value in the unit the condition's measure is calculated in; None when the units do not meet (the
    binder refuses those: a k$ threshold is never applied to a k€ or % measure)."""
    unit = _unit_of(cmp_node, cat)
    if unit is None:
        return None
    m = cmp_node.measure
    kind = cat.threshold_kind(m.key, (m.vs.base, m.vs.form) if m.vs else None, unit)
    try:
        return to_engine(read.value, read.unit, unit, kind)
    except UnitError:
        return None


def sides(read: ThresholdRead) -> tuple[ThresholdRead, ...]:
    """The one-sided reads a read is made of: a RANGE («por debajo del plan en menos de 100k») is its own side and 0."""
    if read.other is None:
        return (read,)
    cmp, val = read.other
    return (dataclasses.replace(read, other=None), dataclasses.replace(read, cmp=cmp, value=val, other=None))


def matches(read: ThresholdRead, node: Any, cat: Any) -> bool:
    """A bound condition leaf says what the phrase says. An excluding phrase («sin los de menos de X») may carry the
    complement (the clients that MEET the threshold are kept)."""
    ops = {read.cmp, COMPLEMENT[read.cmp]} if read.excludes else {read.cmp}
    val = expected_value(read, node, cat)
    t = node.threshold.value
    return val is not None and t is not None and node.cmp in ops and abs(t - val) <= 1e-9 * max(1.0, abs(val))


def cmp_leaves(cond: Any) -> list[Any] | None:
    """The comparisons of a condition made only of comparisons and ANDs; None when it has anything else."""
    if isinstance(cond, Cmp):
        return [cond]
    if isinstance(cond, And):
        out: list[Any] = []
        for a in cond.args:
            sub = cmp_leaves(a)
            if sub is None:
                return None
            out += sub
        return out
    return None


def unmatched(plan: Any, reads: tuple[ThresholdRead, ...], cat: Any) -> list[tuple[ThresholdRead, list[Any]]]:
    """Reads that no condition of the plan carries, with the comparisons the plan has instead (empty plans of conditions
    are not judged: a number nobody used is QV-05's)."""
    leaves = [n for _p, n, _s in walk(plan) if isinstance(n, Cmp)]
    if not leaves:
        return []
    return [(r, leaves) for r in reads if not all(any(matches(sd, n, cat) for n in leaves) for sd in sides(r))]


def _measure_key(m: Any) -> tuple[Any, ...]:
    return (m.key, m.variant, None if m.vs is None else (m.vs.base, m.vs.form))


def conform(plan: Any, reads: tuple[ThresholdRead, ...], cat: Any) -> tuple[Any, tuple[str, ...]]:
    """Deterministic repair of the two shapes the translator got wrong in the field:
    1. ONE threshold phrase and a condition on ONE measure that does not carry it («<0 y <100» for «por debajo del plan en
       más de 100k»): the condition is that phrase («< −100 k$» on the deviation).
    2. «sin los clientes de menos de X» planned as «all minus the clients under X»: a client with plan and no revenue is
       under X yet absent from that list and stays in the figure. The figure is over the clients that MEET the threshold.
    Anything else is left to VC-03 (reject and re-translate once). Returns the plan and the lines that say what was read."""
    if not isinstance(plan, Query) or len(reads) != 1:
        return plan, ()
    r = reads[0]
    steps, notes = list(plan.steps), []
    for i, st in enumerate(steps):
        if st.condition is None:
            continue
        leaves = cmp_leaves(st.condition)
        if not leaves or len({_measure_key(n.measure) for n in leaves}) != 1:
            continue
        lead = leaves[0]
        ex = _exclusion_pair(steps, i, r, cat)
        if ex is not None:
            steps, note = ex
            notes.append(note)
            break
        want = sides(r)
        if r.excludes or (len(leaves) == len(want) and all(any(matches(sd, n, cat) for n in leaves) for sd in want)):
            continue
        meas = lead.measure
        if r.deviation and meas.vs is None:
            meas = meas.model_copy(update={"vs": Vs(base="plan", form="abs")})
        conds = []
        for sd in want:
            probe = Cmp(measure=meas, cmp=sd.cmp, threshold=Threshold(value=0))
            val, unit = expected_value(sd, probe, cat), _unit_of(probe, cat)
            if val is not None and unit is not None:
                conds.append(Cmp(measure=meas, cmp=sd.cmp, threshold=Threshold(value=val, unit=unit)))  # type: ignore[arg-type]
        if len(conds) != len(want):
            continue
        steps[i] = st.model_copy(update={"condition": conds[0] if len(conds) == 1 else And(args=tuple(conds))})
    if tuple(steps) == plan.steps:
        return plan, ()
    return plan.model_copy(update={"steps": tuple(steps)}), tuple(notes)


def _exclusion_pair(steps: list[Step], i: int, r: ThresholdRead, cat: Any) -> tuple[list[Step], str] | None:
    s1 = steps[i]
    if not r.excludes or not isinstance(s1.condition, Cmp) or s1.output != "ranking" or len(s1.group_by) != 1:
        return None
    for j, s2 in enumerate(steps):
        p = s2.perimeter
        if j == i or not isinstance(p, PNot) or not isinstance(p.arg, PRef):
            continue
        ref = p.arg.ref
        if ref.step != s1.id or ref.select != "all" or ref.turn != 0 or not matches(r, s1.condition, cat):
            continue
        c = s1.condition
        keep_op = COMPLEMENT[r.cmp]
        if c.cmp != r.cmp:
            return None  # already the clients that meet it
        kept = c.model_copy(update={"cmp": keep_op})
        within = p.within
        per = p.arg if isinstance(within, PAll) else PIntersect(args=(within, p.arg))
        out = list(steps)
        out[i] = s1.model_copy(update={"condition": kept})
        out[j] = s2.model_copy(update={"perimeter": per})
        sym = {">=": "≥", ">": ">", "<=": "≤", "<": "<"}[keep_op]
        unit = c.threshold.unit or ""
        note = (f"Sobre los clientes con {c.measure.key} {sym} {_es(c.threshold.value or 0.0)} {unit}".rstrip()
                + ": un cliente sin importe también está por debajo del umbral y queda fuera.")  # fmt: skip
        return out, note
    return None
