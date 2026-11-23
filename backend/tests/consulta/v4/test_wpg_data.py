"""WP-G on the REAL Sep FY27 close (`-m data`): «su bloque» is read from the data, structural assertions only."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl.schema import PAll
from tests.consulta.v4.test_wpb_data import OK, eng, next_turn, ranking  # noqa: F401  (fixtures)

pytestmark = pytest.mark.data


def test_su_bloque_after_a_sub_cg_is_looked_up_in_the_data(eng, ranking):  # noqa: F811
    r = next_turn(eng, ranking, "¿Y todo su bloque?")
    assert r.meta["path"] == "recognizer", r.answer_md
    assert r.meta["outcome"] in (*OK, "clarify"), (r.answer_md, r.meta["outcome"])
    if r.meta["outcome"] != "clarify":
        assert "bloque" in r.answer_md.lower()


def test_several_blocks_ask_and_the_click_is_answered_verified(eng, ranking, monkeypatch):  # noqa: F811
    real = eng._block_lookup()
    blocks = real(PAll())
    assert blocks is not None and len(blocks) >= 2  # the whole close spans several blocks
    monkeypatch.setattr(eng, "_block_lookup", lambda: lambda _p: tuple(blocks[:2]))
    r = next_turn(eng, ranking, "¿Y todo su bloque?")
    assert r.meta["outcome"] == "clarify", r.answer_md
    assert all(b in r.answer_md for b in blocks[:2])
    r2 = next_turn(eng, r, "la segunda")
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert f"Responsable {blocks[1]}" in r2.answer_md


def test_a_typed_ordinal_pick_of_a_clarification_is_verified_not_hidden(real_tools):
    """Latent bug found by the block question: «la segunda» chose the option but its ordinal mention stayed unused."""
    from tests.consulta.v4.e2e_support import ask, data_access, make_engine, q1, s

    e = make_engine(data_access(real_tools))
    r1 = ask(e, "¿Cuál es el mejor cliente?", q1(s("aclarar", clarify={"slot": "metric"})))
    r = ask(e, "la segunda", state=r1.meta["state_json"])
    assert r.meta["path"] == "pending" and r.meta["outcome"] in OK, r.answer_md
