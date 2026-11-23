"""Trait 3 end to end: K01's sibling chain on the synthetic close, and K60 #2's internal fault."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def test_k01_the_sibling_chain_keeps_the_plan_comparison(tools):
    eng = make_engine(data_access(tools))
    r = ask(eng, "Revenue de LS frente al plan", q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))))
    calls = len(eng.translator.calls)
    r = ask(eng, "¿y I&S?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and r.meta["outcome"] in OK and len(eng.translator.calls) == calls
    assert "Sub-CG = I&S" in r.answer_md and "frente a plan" in r.answer_md and "Asumo" not in r.answer_md


def test_k60_a_correction_that_cannot_be_applied_is_not_an_internal_fault(tools):
    """«Me refiero al cluster …» after «el industrial» (a narrowing by Sub-CG values): the model's swap has no atom of the
    cluster family to replace. That is a finding of the plan (QV-27, one repair), never `fallo interno`."""
    eng = make_engine(data_access(tools))
    r = ask(eng, "Backlog de CLIENT-A", q1(s(measures=[{"key": "Total Backlog"}], perimeter=mention("m2"))))
    r = ask(eng, "¿Y ahora el industrial?", state=r.meta["state_json"])
    swap = {"type": "patch", "ops": [{"op": "swap", "new": "m2"}]}
    r = ask(eng, "Me refiero al cluster CL-I&S.", swap, state=r.meta["state_json"])
    assert "fallo interno" not in r.answer_md and r.meta["outcome"] != "verified"
