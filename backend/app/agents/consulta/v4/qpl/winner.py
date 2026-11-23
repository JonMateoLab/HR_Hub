"""«¿quién cumple mejor?» is decided by the % against the plan, never by size (decisión del controller 2026-11-04, ISSUE-062 / 081).

A `comparar` names its winner by its FIRST measure. Whatever produced the plan (a recogniser, the translator, a patch, a
fallback option the user clicks), when the question asks who meets / does better against the plan the first measure must be
the variation against the plan in a relative form: a level (or an absolute gap) would crown the bigger side. This is the
ONE place that rule is applied (`lead_by_variation`); VC-03 `cumple_not_by_variation` is the net behind it.
"""

from __future__ import annotations

import re

from app.agents.consulta.semantic import fold
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import MeasureSpec, Order, Query, Step, Vs

_CUMPLE = re.compile(r"\bcumpl\w*")
_BETTER = re.compile(r"\b(?:mejor|peor)\b")
_PLAN = re.compile(r"\b(?:plan|presupuesto|objetivo|budget)\b")
_CUMPLIMIENTO = re.compile(r"\bcumplimiento\b")
RELATIVE_FORMS = ("pct", "pp", "attainment")


def asks_cumple(question: str | None) -> bool:
    """«cumple / cumplimiento», or «mejor / peor» said about the plan."""
    if not question:
        return False
    f = fold(question)
    return bool(_CUMPLE.search(f) or (_BETTER.search(f) and _PLAN.search(f)))


def asks_cumplimiento(question: str | None) -> bool:
    """«cumple / cumplimiento» said outright (not «mejor / peor» about the plan): the list asked is ordered by the % against the plan."""
    return bool(question) and bool(_CUMPLE.search(fold(str(question))))


def _plan_relative(m: MeasureSpec) -> bool:
    return m.vs is not None and m.vs.base == "plan" and m.vs.form in RELATIVE_FORMS


def _lead(step: Step, question: str, cat: Catalog) -> Step:
    ms = list(step.measures)
    said_attainment = bool(_CUMPLIMIENTO.search(fold(question)))
    rel = next((m for m in ms if m.vs is not None and m.vs.base == "plan" and m.vs.form in ("pct", "pp")), None)
    if rel is None:
        att = next((m for m in ms if _plan_relative(m)), None)  # attainment: only when the user said «cumplimiento»
        if att is not None and said_attainment:
            rel = att
        else:
            src = att or ms[0]
            rel = next(
                (
                    MeasureSpec(key=src.key, variant=src.variant, vs=Vs(base="plan", form=f))  # type: ignore[arg-type]
                    for f in ("pct", "pp")
                    if cat.has_measure(src.key) and cat.comparison_target(src.key, "plan", f)
                ),
                att,
            )
    if rel is None:
        return step  # no plan comparison exists for this measure: nothing to decide by (VC-03 says so)
    out = [rel, *[m for m in ms if m != rel and not (_plan_relative(m) and m.vs.form == "attainment" and not said_attainment)]]  # type: ignore[union-attr]
    upd: dict = {"measures": tuple(out[:6])}
    if step.order is not None and not isinstance(step.order.by, str):
        upd["order"] = Order(by=rel, dir=step.order.dir)
    return step.model_copy(update=upd)


def lead_by_variation(query: Query, question: str | None, cat: Catalog) -> Query:
    """`query` with every winner-bearing `comparar` led by the variation against the plan, when `question` asks who meets
    the plan / does better against it. Anything else is returned as it came."""
    if not asks_cumple(question):
        return query
    steps = []
    changed = False
    for s in query.steps:
        if s.output in ("ranking", "composicion") and s.group_by and s.order is None and s.condition is None and s.measures and asks_cumplimiento(question):
            # «cumplimiento del plan por MM-Cluster» with no order is the list by that %, worst first: a plan that led with the level
            # (Revenue) ordered the groups by size under a headline that says «mayor Revenue» (bank MM-06, ISSUE-159)
            lead = s.measures[0]
            if not _plan_relative(lead):
                n = _lead(s, str(question), cat)
                changed = changed or n != s
                s = n
            steps.append(s)
            continue
        if s.output == "comparar" and s.sides is not None and s.sides.winner != "none" and s.measures:
            lead, said = s.measures[0], bool(_CUMPLIMIENTO.search(fold(str(question))))
            if not (_plan_relative(lead) and (lead.vs.form != "attainment" or said)):  # type: ignore[union-attr]
                n = _lead(s, str(question), cat)
                changed = changed or n != s
                s = n
        steps.append(s)
    return query.model_copy(update={"steps": tuple(steps)}) if changed else query
