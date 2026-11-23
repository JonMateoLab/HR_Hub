"""Hold-out FU-BIND on the real Sep FY27 close (`-m data`): structural assertions only (never a real figure).
The list that LED the answer is what «¿por qué?» explains; «los tres juntos» is the union of the three rows, and the ratio
asked of it is the engine's own over that union."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
ORDER = {"by": REV_PLAN_ABS, "dir": "asc"}


def _led(real_tools, n):
    e = make_engine(data_access(real_tools))
    plan = q1(s("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Sub-CG"}], order=ORDER, limit=n))
    r = ask(e, f"los {n} Sub-CG con peor revenue frente al plan", plan)
    assert r.meta["outcome"] in OK, r.answer_md
    return e, r


def test_why_after_a_cut_list_explains_the_row_that_led_it(real_tools):
    e, r1 = _led(real_tools, 3)
    head = r1.meta["state_json"]["results"][-1]["rows"][0][0]
    r2 = ask(e, "¿por qué?", state=r1.meta["state_json"])
    assert r2.meta["path"] == "recognizer" and r2.meta["outcome"] in OK, r2.answer_md
    assert head in r2.answer_md.split("se explica por")[0] and "primera fila" in r2.answer_md, r2.answer_md


def test_the_three_shown_rows_together_are_answered_over_their_union(real_tools):
    e, r1 = _led(real_tools, 3)
    calls = len(e.translator.calls)
    r2 = ask(e, "¿y el CCI% de los tres juntos?", state=r1.meta["state_json"])
    assert r2.meta["path"] == "recognizer" and r2.meta["outcome"] in OK and len(e.translator.calls) == calls, r2.answer_md
    assert "CCI%" in r2.answer_md and "%" in r2.answer_md
    bad = {k: v for k, v in r2.meta["verifier"]["checks"].items() if v == "fail"}
    assert not bad, bad


def test_the_worst_client_inside_the_head_row_is_one_client(real_tools):
    e, r1 = _led(real_tools, 3)
    r2 = ask(e, "¿y el peor cliente de ese Sub-CG?", state=r1.meta["state_json"])
    assert r2.meta["path"] == "recognizer" and r2.meta["outcome"] in OK, r2.answer_md
    assert "1 cliente" in r2.answer_md or "El cliente" in r2.answer_md or r2.answer_md.count("\n- ") <= 1, r2.answer_md
