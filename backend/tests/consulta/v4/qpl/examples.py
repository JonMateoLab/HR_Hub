"""Design §3.4 worked examples (E01-E18, C1-C4) as data: the QPL JSON of the design plus the context the resolver
and the state would give the validator (mention table, numbers, provenance, focus, shown results)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from app.agents.consulta.v4.qpl import MentionInfo, NumberInfo, ResultInfo, ValidationContext, parse_turn_plan

CLIENT = "Master Client Level 1 Name"


def M(id_, type_, value=None, **kw):
    return MentionInfo(id_, type_, value, **kw)


def ctx(*mentions, numbers=(), **kw) -> ValidationContext:
    return ValidationContext(mentions={m.id: m for m in mentions}, numbers={n.id: n for n in numbers}, **kw)


@dataclass(frozen=True)
class Example:
    id: str
    plan: str  # JSON, exactly as in the design
    ctx: ValidationContext = field(default_factory=ValidationContext)


def J(d) -> str:
    return json.dumps(d, ensure_ascii=False)


VS = lambda base, form: {"base": base, "form": form}  # noqa: E731
REV = {"key": "Revenue"}
REV_PLAN_ABS = {"key": "Revenue", "vs": VS("plan", "abs")}
REV_PLAN_PCT = {"key": "Revenue", "vs": VS("plan", "pct")}
REV_LFY_ABS = {"key": "Revenue", "vs": VS("lfy", "abs")}
REV_LFY_PCT = {"key": "Revenue", "vs": VS("lfy", "pct")}
CLIENT_AXIS = {"kind": "dim", "name": CLIENT}


def Q(*steps, show=()):
    return J({"type": "query", "steps": list(steps), **({"show": list(show)} if show else {})})


E: dict[str, Example] = {}


def add(id_, plan, c=None):
    E[id_] = Example(id_, plan, c or ValidationContext())


add(
    "E01",
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV, REV_PLAN_ABS, REV_PLAN_PCT],
            "perimeter": {"op": "mention", "id": "m1"},
        }
    ),
    ctx(M("m1", "client", "AIRBUS", family=CLIENT, resolution="alias"), M("m2", "vs_plan", "plan")),
)
add(
    "E02",
    Q(
        {
            "id": "s1",
            "output": "ranking",
            "measures": [REV_LFY_ABS, REV_LFY_PCT],
            "group_by": [CLIENT_AXIS],
            "order": {"by": REV_LFY_ABS, "dir": "abs"},
            "limit": 3,
        }
    ),
    ctx(
        M("m1", "vs_lfy", "lfy"),
        M("m2", "axis", CLIENT),
        M("m3", "output", "ranking"),
        numbers=[NumberInfo("n1", 3, None, "count")],
    ),
)
add(
    "E03",
    Q(
        {
            "id": "s1",
            "output": "ranking",
            "measures": [REV_PLAN_PCT],
            "group_by": [{"kind": "dim", "name": "Cluster"}],
            "order": {"by": REV_PLAN_PCT, "dir": "asc"},
            "limit": 3,
        }
    ),
    ctx(
        M("m1", "axis", "Cluster"),
        M("m2", "vs_plan", "plan"),
        M("m3", "form", "pct"),
        numbers=[NumberInfo("n1", 3, None, "count")],
    ),
)
add(
    "E04",
    Q(
        {
            "id": "s1",
            "output": "conteo",
            "population": CLIENT_AXIS,
            "condition": {
                "op": "and",
                "args": [
                    {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0}},
                    {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"number": "n1"}},
                ],
            },
        }
    ),
    ctx(
        M("m1", "output", "conteo"),
        M("m2", "population", CLIENT),
        M("m3", "metric", "CCI%"),
        M("m4", "metric", "Revenue"),
        numbers=[NumberInfo("n1", 1, "M$")],
    ),
)
add(
    "E05",
    Q(
        {
            "id": "s1",
            "output": "ranking",
            "measures": [{"key": "Backlog Months"}],
            "perimeter": {"op": "mention", "id": "m1"},
            "group_by": [CLIENT_AXIS],
            "condition": {
                "op": "cmp",
                "measure": {"key": "Backlog Months"},
                "cmp": "<",
                "threshold": {"number": "n1"},
            },
            "order": {"by": {"key": "Backlog Months"}, "dir": "asc"},
        }
    ),
    ctx(
        M("m1", "block", "responsable_block", family="responsable_block"),
        M("m2", "axis", CLIENT),
        M("m3", "metric", "Backlog Months"),
        numbers=[NumberInfo("n1", 6, "months")],
    ),
)
add(
    "E06",
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV],
            "perimeter": {
                "op": "union",
                "args": [{"op": "mention", "id": "m1"}, {"op": "mention", "id": "m2"}],
            },
        }
    ),
    ctx(M("m1", "set", "top_client"), M("m2", "set", "mid_market"), M("m3", "metric", "Revenue")),
)
add(
    "E07",
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV, REV_PLAN_ABS],
            "perimeter": {"op": "not", "arg": {"op": "set", "name": "small_accounts"}},
        }
    ),
    ctx(
        M("m1", "metric", "Revenue"),
        M("m2", "vs_plan", "plan"),
        M("m3", "set", "small_accounts"),
        provenance=frozenset({"set:small_accounts"}),
    ),
)
add(
    "E08",
    Q(
        {
            "id": "s1",
            "output": "ranking",
            "measures": [REV_PLAN_PCT],
            "group_by": [{"kind": "set", "name": "responsable_block"}],
            "order": {"by": REV_PLAN_PCT, "dir": "asc"},
            "limit": 3,
        }
    ),
    ctx(
        M("m1", "axis", "responsable_block"),
        M("m2", "vs_plan", "plan"),
        M("m3", "form", "pct"),
        numbers=[NumberInfo("n1", 3, None, "count")],
    ),
)
add(
    "E09",
    Q(
        {
            "id": "s1",
            "output": "composicion",
            "measures": [{"key": "Current FY Backlog"}],
            "group_by": [{"kind": "measure_axis", "name": "backlog_trimestre"}],
            "time": {"period": "loaded"},
        }
    ),
    ctx(M("m1", "metric", "Current FY Backlog"), M("m2", "axis", "backlog_trimestre")),
)
add(
    "E10",
    Q(
        {
            "id": "s1",
            "output": "comparar",
            "measures": [REV, REV_PLAN_ABS],
            "sides": {
                "perimeters": [{"op": "mention", "id": "m1"}, {"op": "mention", "id": "m2"}],
                "winner": "max",
            },
        }
    ),
    ctx(
        M("m1", "client", "AIRBUS", family=CLIENT),
        M("m2", "client", "AMADEUS", family=CLIENT),
        M("m3", "metric", "Revenue"),
        M("m4", "vs_plan", "plan"),
    ),
)
add(
    "E11",
    Q(
        {
            "id": "s1",
            "output": "puente",
            "measures": [REV_PLAN_ABS],
            "group_by": [{"kind": "dim", "name": "Sub-CG"}],
        }
    ),
    ctx(M("m1", "metric", "Revenue"), M("m2", "vs_plan", "plan"), M("m3", "output", "puente")),
)
add(
    "E12",
    Q(
        {
            "id": "s1",
            "output": "contribucion",
            "measures": [{"key": "CCI%", "vs": VS("plan", "pp")}],
            "group_by": [{"kind": "dim", "name": "Sub-CG"}],
            "order": {"by": {"key": "CCI%", "vs": VS("plan", "pp")}, "dir": "asc"},
            "limit": 5,
        }
    ),
    ctx(M("m1", "metric", "CCI%"), M("m2", "vs_plan", "plan"), M("m3", "axis", "Sub-CG")),
)
add(
    "E13",
    Q(
        {
            "id": "s1",
            "output": "meta",
            "meta": {"source": "alerts", "severity": "ALERTA"},
            "perimeter": {"op": "mention", "id": "m1"},
        }
    ),
    ctx(M("m1", "industry", "LS"), M("m2", "severity", "ALERTA")),
)
add(
    "E14",
    Q(
        {
            "id": "s1",
            "output": "meta",
            "meta": {"source": "provenance", "target": {"turn": -1, "step": "last", "select": "all"}},
        }
    ),
    ctx(results=(ResultInfo(-1, "s1", 1, ("GRIFOLS",), "L1"),), load_id="L1"),
)
add(
    "E15",
    Q({"id": "s1", "output": "sin_fuente", "no_source": {"reason": "topic", "topic": "pipeline"}}),
    ctx(M("m1", "topic", "pipeline")),
)
add(
    "E16",
    Q({"id": "s1", "output": "aclarar", "clarify": {"slot": "metric", "mention": "m1"}}),
    ctx(M("m1", "metric", None, ambiguity="mejor_cliente"), clarify_allowed=frozenset({"metric"})),
)
add("E17", J({"type": "refusal", "policy": "role_play"}), ValidationContext(guard_signal="role_play"))
add("E18", J({"type": "refusal", "policy": "unit_mix"}), ValidationContext(guard_signal="unit_mix"))

# ---------------------------------------------------------------- conversations (each turn is one example)
C_FOCUS_1 = parse_turn_plan(
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV, REV_PLAN_ABS],
            "perimeter": {"op": "set", "name": "responsable_block", "member": "NS"},
        }
    )
)
SHOWN = (ResultInfo(-1, "s1", 6, ("A", "B", "C", "D", "E", "F"), "L1"),)

add(
    "C1.1",
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV, REV_PLAN_ABS],
            "perimeter": {"op": "mention", "id": "m1"},
        }
    ),
    ctx(M("m1", "industry", "LS"), M("m2", "vs_plan", "plan"), M("m3", "metric", "Revenue")),
)
add(
    "C1.2",
    J(
        {
            "type": "patch",
            "ops": [
                {"op": "set_group_by", "group_by": [CLIENT_AXIS]},
                {"op": "set_output", "output": "ranking"},
                {"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "asc"}, "limit": 5},
            ],
        }
    ),
    ctx(focus=C_FOCUS_1, load_id="L1"),
)
add(
    "C1.3",
    J(
        {
            "type": "patch",
            "ops": [
                {
                    "op": "add_condition",
                    "condition": {
                        "op": "cmp",
                        "measure": REV_PLAN_ABS,
                        "cmp": "<",
                        "threshold": {"value": 0},
                    },
                },
                {"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "asc"}, "limit": None},
            ],
        }
    ),
    ctx(focus=C_FOCUS_1, load_id="L1"),
)
add(
    "C1.4",
    J(
        {
            "type": "patch",
            "ops": [
                {"op": "focus", "ref": {"turn": -1, "select": "nth", "n": 2}},
                {"op": "set_measures", "measures": [{"key": "Total Backlog"}]},
                {"op": "set_output", "output": "valor"},
                {"op": "set_group_by", "group_by": []},
                {"op": "set_condition", "condition": None},
            ],
        }
    ),
    ctx(
        M("m1", "ref", "nth"),
        M("m2", "metric", "Total Backlog"),
        focus=C_FOCUS_1,
        results=SHOWN,
        load_id="L1",
    ),
)
add(
    "C2.1",
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV, REV_PLAN_ABS],
            "perimeter": {"op": "set", "name": "responsable_block", "member": "NS"},
        }
    ),
    ctx(
        M("m1", "block", "responsable_block"),
        M("m2", "vs_plan", "plan"),
        provenance=frozenset({"set:responsable_block:NS"}),
    ),
)
add(
    "C2.2",
    J({"type": "patch", "ops": [{"op": "swap", "new": "m1"}]}),
    ctx(M("m1", "block", "responsable_block"), focus=C_FOCUS_1, focus_atom_types=frozenset({"block"})),
)
add(
    "C2.3",
    J({"type": "patch", "ops": [{"op": "replace_measure", "old": "Revenue", "new": {"key": "Sales"}}]}),
    ctx(M("m1", "metric", "Sales"), focus=C_FOCUS_1),
)
add(
    "C3.1",
    Q(
        {
            "id": "s1",
            "output": "valor",
            "measures": [REV, REV_PLAN_ABS],
            "perimeter": {"op": "set", "name": "top_client"},
        }
    ),
    ctx(M("m1", "set", "top_client"), M("m2", "vs_plan", "plan"), provenance=frozenset({"set:top_client"})),
)
add(
    "C3.2",
    Q(
        {
            "id": "s1",
            "output": "meta",
            "meta": {"source": "alerts"},
            "perimeter": {"op": "set", "name": "top_client"},
        }
    ),
    ctx(M("m1", "anaphora", "tiene"), provenance=frozenset({"set:top_client"})),
)
add(
    "C3.3",
    J({"type": "patch", "ops": [{"op": "set_group_by", "group_by": [{"kind": "dim", "name": "Sub-Ind"}]}]}),
    ctx(M("m1", "axis", "Sub-Ind"), focus=C_FOCUS_1),
)
add(
    "C3.4",
    J({"type": "patch", "pop": 1, "ops": [{"op": "set_measures", "measures": [{"key": "B2B"}]}]}),
    ctx(M("m1", "metric", "B2B"), focus=C_FOCUS_1),
)
add(
    "C4.1",
    Q({"id": "s1", "output": "valor", "measures": [REV], "perimeter": {"op": "mention", "id": "m1"}}),
    ctx(M("m1", "dim_value", "Transportation", family="Cluster", ambiguity="transportation_cluster")),
)
add(
    "C4.2",
    J({"type": "patch", "ops": [{"op": "swap", "new": "m1", "reading": "r2"}]}),
    ctx(
        M("m1", "dim_value", "Transportation", family="Cluster"),
        focus=C_FOCUS_1,
        focus_atom_types=frozenset({"dim_value"}),
    ),
)
add(
    "C4.3",
    Q(
        {
            "id": "s1",
            "output": "comparar",
            "measures": [REV_PLAN_ABS],
            "sides": {
                "perimeters": [{"op": "mention", "id": "m1"}, {"op": "mention", "id": "m2", "reading": "r2"}],
                "winner": "min",
            },
        }
    ),
    ctx(
        M("m1", "dim_value", "Pharma", family="Cluster"),
        M("m2", "dim_value", "Transportation", family="MM-Cluster"),
        M("m3", "vs_plan", "plan"),
        M("m4", "metric", "Revenue"),
    ),
)
