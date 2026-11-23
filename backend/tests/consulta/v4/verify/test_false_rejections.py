"""One test per false-rejection cause found in the first gate's design half (ADR-0038 priority 2: false rejection <= 5 %).

Each is a TRUE answer the verifier used to block. The reject tests of `test_checks.py` and the v2 WRONG-VERIFIED
fixtures keep guarding the other direction; here every fix is also shown NOT to loosen the check beyond its cause.
"""

from __future__ import annotations

from app.agents.consulta.v4.qpl import MentionInfo, ValidationContext
from app.agents.consulta.v4.verify.checks import vc02, vc03
from tests.consulta.v4.verify._fakes import FOOTER, Env, Fact, query, step


def _codes(fs):
    return [f.code for f in fs]


def _env(plan, *ms):
    return Env(
        plan=plan,
        ctx=ValidationContext(level="bound", mentions={m.id: m for m in ms}, provenance=frozenset()),
    )


# ---- FR-1 (S004 «b2b del total spp», S162, S210): a «whole close» mention is gone once bind turns it into PAll
def test_fr1_whole_close_mention_counts_as_used_when_the_plan_reads_the_whole_close():
    spp = MentionInfo("m2", "set", None, label="todo el cierre")
    assert vc03(_env(query(step(perimeter={"op": "all"})), spp).input()) == []
    assert vc03(_env(query(step()), spp).input()) == []  # no perimeter at all IS the whole close


def test_fr1_still_rejects_when_the_plan_kept_another_perimeter():
    spp = MentionInfo("m2", "set", None, label="todo el cierre")
    plan = query(step(perimeter={"op": "set", "name": "top_client"}))
    assert _codes(vc03(_env(plan, spp).input())) == ["QV-05"]  # «y el total SPP?» that kept the focus filter


def test_fr1_an_entity_mention_with_a_value_is_never_excused():
    airbus = MentionInfo("m1", "client", "AIRBUS", label="airbus")
    assert _codes(vc03(_env(query(step()), airbus).input())) == ["QV-05"]


# ---- FR-2 (S155, S162, C08#1): the gap of two ratios is in pp
def test_fr2_a_derived_difference_of_a_ratio_may_be_in_pp_but_a_plain_fact_may_not():
    gap = Fact("f3", "Diferencia de CCI%", "CCI%", 3.2, "pp", "+3,20 pp", formula="lado 1 − lado 2")
    assert vc02(Env(facts=(gap,), answer_md=f"Diferencia **+3,20 pp**.\n\n{FOOTER}").input()) == []
    plain = Fact("f3", "CCI%", "CCI%", 3.2, "pp", "+3,20 pp")  # an executable measure keeps its catalog unit
    assert "unit_not_the_measures" in _codes(vc02(Env(facts=(plain,)).input()))


# ---- FR-3 (S230): a «n/s» fact's display is its reason, with figures in their own units
def test_fr3_ns_fact_reason_figures_keep_their_own_units():
    reason = "n/s: base PY 0,45 k€ < 50,00 k€"
    f = Fact("f1", "Rev GILC%", "Rev GILC%", None, "%", reason, flags=("n/s",))
    assert vc02(Env(facts=(f,), answer_md=f"Rev GILC% de FCC: {reason}.\n\n{FOOTER}").input()) == []


def test_fr3_a_wrong_unit_next_to_a_ns_reason_is_still_rejected():
    reason = "n/s: base PY 0,45 k€ < 50,00 k€"
    f = Fact("f1", "Rev GILC%", "Rev GILC%", None, "%", reason, flags=("n/s",))
    md = f"Rev GILC% de FCC: {reason}; la base es 0,45 k$.\n\n{FOOTER}"
    assert "unit_mismatch" in _codes(vc02(Env(facts=(f,), answer_md=md).input()))


# ---- the other direction (coordinator decision, S038 / S058 / S204): «vs plan %» is the deviation, not attainment
def _attainment_plan():
    return query(step(measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "attainment"}}]))


def test_attainment_needs_the_user_to_say_cumplimiento():
    vs = MentionInfo("m1", "vs_plan", "plan", label="vs plan")
    assert _codes(vc03(_env(_attainment_plan(), vs).input())) == ["attainment_not_asked"]
    form = MentionInfo("m2", "form", "attainment", label="cumplimiento")
    assert vc03(_env(_attainment_plan(), vs, form).input()) == []
