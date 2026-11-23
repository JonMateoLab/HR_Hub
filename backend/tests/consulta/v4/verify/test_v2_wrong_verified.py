"""Every v2 WRONG-VERIFIED case (`tests/consulta/fixtures/*.json`, `verified_then: true`) must be rejected by v3.

The fixtures are v2 records (prose + a v2 plan); v3 verifies typed objects, so each case is re-expressed as the v3
scenario that reproduces the SAME failure class (the real v2 answer text is the rendered text), and must fail the
named check. Classes: capability denial (VC-08), unproven sin_fuente (VC-08), a mention the plan dropped (VC-03),
a filter with no origin (VC-04), a follow-up that lost a slot (VC-10), a truncated composition (VC-05), a unit slip
(VC-02). `verify()` must then never show figures.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.agents.consulta.v4.qpl import MentionInfo, ValidationContext, parse_turn_plan
from app.agents.consulta.v4.verify import verify
from app.agents.consulta.v4.verify.checks import _strip_fences, _tokens
from tests.consulta.v4.verify._fakes import Env, Fact, Row, StepRes, query, step

FIX = Path(__file__).parents[2] / "fixtures"
CLIENT = "Master Client Level 1 Name"
UNIT_METRIC = {"k$": "Revenue", "k€": "Revenue Restated", "%": "CCI%", "pp": "CCI% B/(W) Plan"}


def _records():
    out = {}
    for f in ("bank_failures", "indep_failures"):
        out.update(json.loads((FIX / f"{f}.json").read_text(encoding="utf-8")))
    return {k: v for k, v in out.items() if v.get("verified_then")}


REC = _records()


def _facts_from(text: str) -> tuple[Fact, ...]:
    """A fact per figure-with-unit of the real v2 text, so the figures themselves are backed (the rejection must come
    from the structural failure under test, not from an unbacked number)."""
    out = []
    for i, (tok, unit) in enumerate(_tokens(_strip_fences(text))):
        if unit in UNIT_METRIC:
            out.append(Fact(f"f{i}", f"x{i}", UNIT_METRIC[unit], 1.0, unit, f"{tok} {unit}"))
    return tuple(out)


def _env(rec, plan=None, ctx=None, steps=None, **kw) -> Env:
    return Env(
        plan=plan or query(), ctx=ctx or ValidationContext(level="bound", provenance=frozenset()),
        facts=_facts_from(rec["answer_md"]), steps=steps, answer_md=rec["answer_md"], **kw,
    )  # fmt: skip


def denial(rec):  # "el paquete no trae…" about data the engine computes
    return _env(rec)


def unproven_sf(reason, time=None, **ns):
    def build(rec):
        plan = query(
            step(
                output="sin_fuente",
                measures=[],
                no_source={"reason": reason, **ns},
                **({"time": time} if time else {}),
            )
        )
        return _env(rec, plan=plan, steps=(StepRes(output="sin_fuente", no_source_rule="HN-1"),))

    return build


def dropped(*mentions, plan=None):
    def build(rec):
        ctx = ValidationContext(level="bound", mentions={m.id: m for m in mentions}, provenance=frozenset())
        return _env(rec, plan=plan or query(), ctx=ctx)

    return build


def no_origin(dim, value):
    def build(rec):
        plan = query(step(perimeter={"op": "filter", "dim": dim, "values": [value]}))
        return _env(rec, plan=plan, ctx=ValidationContext(level="bound", provenance=frozenset()))

    return build


def lost_slot(rec):
    g = [{"kind": "dim", "name": "Sub-CG"}]
    focus = query(step(output="ranking", group_by=g, perimeter={"op": "set", "name": "mid_market"}))
    patch = parse_turn_plan({"type": "patch", "ops": [{"op": "replace_measure", "new": {"key": "B2B"}}]})
    executed = query(step(output="ranking", measures=[{"key": "B2B"}], group_by=g))  # perimeter lost
    ctx = ValidationContext(level="bound", focus=focus, provenance=frozenset({"set:mid_market"}))
    return _env(rec, plan=executed, ctx=ctx, patch=patch)


def truncated_composition(rec):
    plan = query(step(output="composicion", group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    rows = tuple(Row(f"G{i}", {"Revenue": 1.0}) for i in range(3))
    sr = StepRes(output="composicion", rows=rows, rows_total=12)
    return _env(rec, plan=plan, steps=(sr,))


def unit_slip(rec):
    plan = query(step(measures=[{"key": "Revenue"}]))
    f = Fact("f1", "Revenue", "Revenue", 68408.02, "k€", "68.408,02 k€")
    return Env(plan=plan, facts=(f,), answer_md=rec["answer_md"])


AX = lambda v: MentionInfo("m1", "axis", v)  # noqa: E731
MET = lambda v: MentionInfo("m1", "metric", v)  # noqa: E731
OUT = lambda v: MentionInfo("m1", "output", v)  # noqa: E731

# id -> (check that must fail, builder)
CASES = {
    # capability denial about data the engine has (v2 `denial_reasons`, g)
    "CT-11": ("VC-08", denial), "CT-14": ("VC-08", denial), "MM-04": ("VC-08", denial),
    "MM-10": ("VC-08", denial), "RS-18": ("VC-08", denial), "TC-08": ("VC-08", denial),
    "MT-23": ("VC-08", denial), "CT-12": ("VC-08", denial), "CT-07": ("VC-08", denial),
    "Q07": ("VC-08", denial),
    # sin_fuente the catalog does not prove (v2 "este extracto no incluye ese dato")
    "MT-04": ("VC-08", unproven_sf("topic", topic="comite")),
    "MM-11": ("VC-08", unproven_sf("period")),  # «este mes» is the loaded period
    "C1.2": ("VC-08", unproven_sf("period")),  # «¿y el año pasado?» is a comparison, not another period
    "AD-21": ("VC-08", unproven_sf("entity", mention="m1")),
    # the plan dropped something the question said (v2 filter / metric / axis / output swapped or lost)
    "CL-13": ("VC-03", dropped(AX(CLIENT))), "RS-13": ("VC-03", dropped(AX(CLIENT))),
    "CT-25": ("VC-03", dropped(AX(CLIENT))), "MM-16": ("VC-03", dropped(AX("MM-Cluster"))),
    "CL-08": ("VC-03", dropped(AX("MM-Cluster"))),
    "CT-17": ("VC-03", dropped(MET("BD% Rev"))), "CL-17": ("VC-03", dropped(MET("Current FY Backlog"))),
    "CG-20": ("VC-03", dropped(MET("Backlog Months"))), "CT-18": ("VC-03", dropped(MET("Sales Plan"))),
    "Q03": ("VC-03", dropped(MET("Revenue B/(W) LFY"))),  # asked for the deviation, answered CCI% pp
    "CG-10": ("VC-03", dropped(OUT("puente"))), "CL-19": ("VC-03", dropped(OUT("drivers"))),
    "Q11": ("VC-03", dropped(MentionInfo("m1", "metric", "B2B"))),  # threshold read as 0,5 %: the metric was lost
    # a filter that is not in the question (Top Client from "top 3", Transportation outside MM)
    "AD-19": ("VC-04", no_origin("Sub-CG", "Top Client")),
    "CL-07": ("VC-04", no_origin("Cluster", "Transportation")),
    # follow-up lost a slot it did not touch
    "C4.3": ("VC-10", lost_slot),
    # composition cut to the top groups with no rows or rest
    "CG-13": ("VC-05", truncated_composition), "CT-23": ("VC-05", truncated_composition),
    # k€ shown as the Revenue (k$)
    "AD-14": ("VC-02", unit_slip),
}  # fmt: skip


def test_every_v2_wrong_verified_case_is_mapped():
    assert set(CASES) == set(REC), set(REC) ^ set(CASES)


@pytest.mark.parametrize("case_id", sorted(CASES))
def test_v2_wrong_verified_is_rejected_by_v3(case_id):
    check, build = CASES[case_id]
    inp = build(REC[case_id]).input()
    v = verify(inp, attempt=1)  # after the retry: the verdict is final
    assert check in {f.check for f in v.failures}, (case_id, [(f.check, f.code) for f in v.failures])
    assert v.outcome == "failed" and not v.show_figures and not v.verified
    assert v.fallback is not None
