"""ISSUE-086 (round 2, P1): «¿a quién le pido cuentas por el gap de Revenue?» after a Sub-CG ranking re-printed the
ranking (verified). The close has no people's names: the answer is the RESPONSIBLE BLOCK of each item in the focus,
said plainly, from the engine's owners function, never the previous ranking."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV_PLAN_ABS, ask, data_access, make_engine, q1, s

pytestmark = pytest.mark.data
SUBCG = "Sub-CG"


@pytest.fixture(scope="module")
def eng(real_tools):
    d = data_access(real_tools)
    e = make_engine(d)
    e._data = d  # noqa: SLF001
    return e


def _ranking(eng):
    plan = q1(s("ranking", measures=[REV_PLAN_ABS], group_by=[{"kind": "dim", "name": SUBCG}],
                order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=5))  # fmt: skip
    return ask(eng, "los 5 Sub-CG con peor Revenue frente a plan", plan)


def test_who_to_hold_accountable_answers_the_block_of_each_item_not_the_ranking(eng):
    first = _ranking(eng)
    assert first.meta["outcome"].startswith("verified"), first.answer_md
    n = len(eng.translator.calls)
    r = ask(eng, "¿a quién le pido cuentas por el gap de Revenue?", state=first.meta["state_json"])
    assert len(eng.translator.calls) == n and r.meta["path"] == "recognizer", (r.meta["path"], r.answer_md)
    assert r.meta["outcome"].startswith("verified"), {k: v for k, v in r.meta["verifier"]["checks"].items() if v != "pass"}
    md = r.answer_md
    assert "no trae nombres de personas" in md and "bloque" in md
    items = [row[0] for row in first.meta["state_json"]["results"][-1]["rows"]]
    assert len(items) == 5
    for it in items:
        assert it in md, (it, md)
    for it in items:  # each item carries ITS block, as the engine's owners function gives it
        want = eng._data.owners(None, {SUBCG: it}, missing=False)["rows"][0]["owner"]  # noqa: SLF001
        line = next(ln for ln in md.splitlines() if it in ln)
        assert want in line, (it, want, line)
    assert "k$" not in md  # not the ranking again


def test_without_a_focus_it_does_not_invent_items(eng):
    r = ask(make_engine(eng._data), "¿a quién le pido cuentas?")  # noqa: SLF001
    assert "no trae nombres" in r.answer_md or r.meta["outcome"] in {"clarify", "honest_no", "unavailable"}, r.answer_md
    assert "k$" not in r.answer_md
