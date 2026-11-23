"""«¿Por qué?» / «¿es normal?» right after a META answer (decisión del controller 2026-11-05; ISSUE-135): the question has no object of
its own, so it is asked «¿Por qué de cuál?» with the items just shown as options, and each option is the query that explains it:

  - an alert of Revenue or Sales B/(W) Plan -> the drivers (one group) or the bridge by Sub-CG (several) of that deviation;
  - any other alert                         -> the definition of the alert rule behind it (its threshold and bands);
  - a reconciliation sheet                  -> that sheet only (its figures and the causes of its differences);
  - the owner of an item                    -> the owner of that one item.

Pure functions over the items `MetaData.items` carries; no data access.

TRACE: hold-out v4p-promotion WHY; ISSUE-135
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, MetaSpec, Perimeter, PFilter, Query, Step, Vs
from app.agents.diagnostico.engine import fmt_num

QUESTION = "¿Por qué de cuál?"
SOURCES = frozenset({"alerts", "reconciliation", "owners"})
RULE_KPI = {"rev-vs-plan": "Revenue", "sales-vs-plan": "Sales"}  # the alert rules whose deviation has a bridge of amounts


def rule_id(alert_id: str) -> str:
    """`cg-lead:missing-rev:Sub CG` -> `missing-rev` (the portal's alert id: lens:rule:path)."""
    parts = alert_id.split(":")
    return parts[1] if len(parts) > 1 else alert_id


def option_id(prefix: str, raw: str) -> str:
    return re.sub(r"\W+", "_", f"{prefix}:{raw}").strip("_").lower()


def _meta(source: str, **kw: Any) -> Query:
    return Query(steps=(Step(id="s1", output="meta", meta=MetaSpec(source=source, **kw)),))  # type: ignore[arg-type]


def explain_alert(alert_id: str, perimeter: Perimeter, *, single_group: bool, known_rules: Iterable[str]) -> Query:
    rid = rule_id(alert_id)
    kpi = RULE_KPI.get(rid)
    if kpi is not None:
        ms = (MeasureSpec(key=kpi, vs=Vs(base="plan", form="abs")),)
        if single_group:
            return Query(steps=(Step(id="s1", output="drivers", perimeter=perimeter, measures=ms),))
        return Query(steps=(Step(id="s1", output="puente", perimeter=perimeter, measures=ms, group_by=(Axis(kind="dim", name="Sub-CG"),)),))
    return _meta("alert_rules", rule=rid if rid in set(known_rules) else None)


def explain_sheet(sheet: str) -> Query:
    return _meta("reconciliation", sheet=sheet)


def explain_owner(dim: str, raw: str) -> Query:
    return Query(steps=(Step(id="s1", output="meta", perimeter=PFilter(dim=dim, values=(raw,)), meta=MetaSpec(source="owners")),))


def options_of(source: str, items: tuple[Any, ...], labels: tuple[str, ...], perimeter: Perimeter, *, single_group: bool,
               known_rules: Iterable[str]) -> list[tuple[str, str, Query]]:  # fmt: skip
    """(option id, label, query) per shown item, in the order shown. Reconciliation: only the sheets BELOW the gate (a sheet that
    meets it has no differences to explain)."""
    out: list[tuple[str, str, Query]] = []
    for i, it in enumerate(items):
        label = labels[i] if i < len(labels) else str(it)
        if source == "alerts":
            out.append((option_id("a", it.id), label, explain_alert(it.id, perimeter, single_group=single_group, known_rules=known_rules)))
        elif source == "reconciliation":
            if getattr(it, "meets_target", False):
                continue
            said = f"{it.sheet}: cuadra {fmt_num(it.match_pct * 100, 2)} %" if it.match_pct is not None else it.sheet
            out.append((option_id("s", it.sheet), said, explain_sheet(it.sheet)))
        elif source == "owners":
            dim, raw, shown = it
            out.append((option_id("o", raw), shown, explain_owner(dim, raw)))
    return out
