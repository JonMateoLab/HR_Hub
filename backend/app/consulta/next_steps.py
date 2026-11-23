"""S6: the follow-up chips offered under a verified answer, computed deterministically from the plan that ran.

Why a table: a chip is a promise that the next question works. Each candidate follow-up belongs to a measured
conversation category of the Consulta evaluation (cset `by_category`, `pass_majority`), and a category is offered
only for the engine whose measured pass rate reaches `MIN_PASS`. After the next measurement, update `PASS_RATE`
(one table, no other code) and the chips follow.

Nothing here reads a figure or calls an LLM: the input is the list of context items (labels and dimension values,
`context_used.v2_items` / `v3_items`) plus the answer's shape; the output is `{id, label, question}`. A chip that
would carry a digit is dropped (a chip never states a number).

TRACE: CONVERSATION-UX-REVIEW §3.3 (S6); design 20 §4
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.consulta.semantic import fold

MIN_PASS = 80.0  # percent; a follow-up category below this is never suggested for that engine
MAX_CHIPS = 4

# Measured per-category pass rate (`pass_majority`, %) of the answering engine on the design half of cset
# (evals-local/gate/cset-v3-base and cset-v2-base, report.json, sets.cset-design.by_category), 2026-11-03.
# Update after the next measurement. Categories with no chip template are kept for completeness.
PASS_RATE: dict[str, dict[str, float]] = {
    "v3": {
        "chain": 88.89, "clarify": 57.14, "compare": 57.14, "correct": 80.0, "drill": 85.71, "exclude": 83.33,
        "format": 33.33, "listop": 33.33, "metric": 89.47, "oos": 75.0, "pronoun": 44.44, "reset": 100.0,
        "rollup": 14.29, "seed": 97.67, "sibling": 75.0, "variant": 80.0, "why": 20.0,
    },
    "v2": {
        "chain": 88.89, "clarify": 28.57, "compare": 71.43, "correct": 80.0, "drill": 85.71, "exclude": 16.67,
        "format": 33.33, "listop": 11.11, "metric": 89.47, "oos": 87.5, "pronoun": 22.22, "reset": 87.5,
        "rollup": 85.71, "seed": 90.7, "sibling": 91.67, "variant": 66.67, "why": 20.0,
    },
}  # fmt: skip

_BASES = ("revenue", "sales", "cci")  # plain measures that can be swapped / compared
_BASE_RE = re.compile(r"^(revenue|sales|cci)\b(?!%)")
_HAS_FIGURE = re.compile(r"\d")


def category_ok(engine: str, category: str, table: dict[str, dict[str, float]] | None = None) -> bool:
    """True when `engine` handles follow-ups of `category` at or above `MIN_PASS` (an unmeasured one is not offered)."""
    # v4 is ONE merged engine on the v3 core (ADR-0041 amended): the v3 row decides until the merged engine is
    # re-measured; the old v4 row measured the retired dual-engine policy.
    row = "v3"
    rates = (table if table is not None else PASS_RATE).get(row, {})
    return rates.get(category, 0.0) >= MIN_PASS


def _chip(cid: str, category: str, label: str, question: str | None = None) -> dict[str, str]:
    return {"id": cid, "category": category, "label": label, "question": question or label}


def _candidates(items: list[dict], *, shape: str, has_chart: bool) -> list[dict[str, str]]:
    """Every follow-up that makes sense for this answer, best first, before the pass-rate filter."""
    measures = [i for i in items if i["kind"] == "measure"]
    groups = [i for i in items if i["kind"] == "group_by"]
    perim = [i for i in items if i["kind"] == "perimeter"]
    has_condition = any(i["kind"] == "condition" for i in items)
    small_out = any("pequeñas cuentas" in fold(i["label"]) for i in perim)
    named = [i for i in perim if "pequeñas cuentas" not in fold(i["label"])]
    on_subcg = any(fold(str(i.get("dim") or "")).replace(" ", "-") == "sub-cg" for i in perim)
    out: list[dict[str, str]] = []

    single = measures[0]["label"] if len(measures) == 1 else None
    m = _BASE_RE.match(fold(single)) if single else None
    base = m.group(1) if m else None
    plain = bool(single) and fold(single) in _BASES  # no plan / LFY comparison in the answer yet
    if shape == "value" and not has_condition:
        if not groups:
            out.append(
                _chip(
                    "by_cliente" if on_subcg else "by_subcg",
                    "drill",
                    "¿Por cliente?" if on_subcg else "¿Por Sub-CG?",
                )
            )
        if plain:
            out.append(_chip("vs_plan", "variant", "¿Y frente al plan?"))
            out.append(_chip("vs_lfy", "variant", "¿Y frente al año pasado?"))
    if shape == "table" and plain:
        out.append(_chip("vs_plan", "variant", "¿Y frente al plan?"))
    if base in ("revenue", "sales"):
        other = "Sales" if base == "revenue" else "Revenue"
        out.append(_chip("metric_swap", "metric", f"¿Y en {other}?"))
    if shape == "table" and not has_chart:
        out.append(_chip("as_chart", "format", "Ponlo en gráfico"))
    if shape in ("value", "table") and not small_out and not has_condition:
        out.append(_chip("no_small", "exclude", "¿Y sin las pequeñas cuentas?"))
    if named:
        out.append(_chip("total", "rollup", "¿Y el total de SPP?"))
    if single and (fold(single) in _BASES or "b/(w)" in fold(single)):
        out.append(_chip("why", "why", "¿Por qué?"))
    return out


def next_steps(
    engine: str, items: list[dict], *, shape: str | None, has_chart: bool = False,
    table: dict[str, dict[str, float]] | None = None,
) -> list[dict[str, str]]:  # fmt: skip
    """2-4 chips `{id, label, question}` for a verified answer of `shape` ("value" | "table"; None = no chips).

    `engine`: "v3" or anything else (= v2). `table` overrides `PASS_RATE` (tests, what-if)."""
    if shape not in ("value", "table") or not items:
        return []
    chips: list[dict[str, str]] = []
    for c in _candidates(items, shape=shape, has_chart=has_chart):
        if not category_ok(engine, c["category"], table):
            continue
        if _HAS_FIGURE.search(c["label"]) or _HAS_FIGURE.search(c["question"]):
            continue
        chips.append({k: c[k] for k in ("id", "label", "question")})
    return chips[:MAX_CHIPS]


# -------------------------------------------------------------------------------- shape of a turn, per engine
_V2_VALUE = {"valor"}
_V2_TABLE = {"ranking_desviacion", "composicion", "detalle", "comparacion"}
_V3_VALUE = {"valor"}
_V3_TABLE = {"ranking", "composicion", "comparar"}


def v2_chips(plan: dict | None, *, has_chart: bool, table: dict | None = None) -> list[dict[str, str]]:
    from app.consulta.context_used import v2_items

    if not isinstance(plan, dict):
        return []
    intent = plan.get("intent")
    shape = "table" if intent in _V2_TABLE else ("value" if intent in _V2_VALUE else None)
    if shape == "value" and plan.get("group_by"):
        shape = "table"
    return next_steps("v2", v2_items(plan), shape=shape, has_chart=has_chart, table=table)


def v3_chips(query: Any, *, has_chart: bool, table: dict | None = None) -> list[dict[str, str]]:
    """`query`: the bound v3 `Query` of the turn's data focus (None = no data focus, no chips)."""
    from app.agents.consulta.v4.state.model import shown_step
    from app.consulta.context_used import v3_items

    if query is None:
        return []
    out = shown_step(query).output
    shape = "table" if out in _V3_TABLE else ("value" if out in _V3_VALUE else None)
    return next_steps("v3", v3_items(query), shape=shape, has_chart=has_chart, table=table)
