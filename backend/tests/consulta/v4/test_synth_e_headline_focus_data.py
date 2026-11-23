"""Qset2 C06 on the real close (`-m data`): «como va mi cartera JC» -> «que clientes la explican» -> «y missing rev?» stays in the
block of the headline and never falls to the generic menu or to «la respuesta se había salido de su perímetro»."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


def test_the_c06_chain_keeps_the_block_and_never_asks_the_generic_menu(real_tools):
    eng = make_engine(data_access(real_tools))
    h = ask(eng, "como va mi cartera JC")
    assert h.meta["outcome"] in OK and "Missing Rev:" in h.answer_md and "JC" in h.answer_md, h.answer_md
    n = len(eng.translator.calls)

    who = ask(eng, "que clientes la explican", state=h.meta["state_json"])
    assert who.meta["outcome"] in OK and who.meta["path"] == "recognizer", (who.meta["outcome"], who.answer_md)
    assert "¿Qué quieres ver?" not in who.answer_md and "Explico la desviación de Revenue" in who.answer_md, who.answer_md
    assert "JC" in who.answer_md, who.answer_md

    mr = ask(eng, "y missing rev?", state=who.meta["state_json"])
    assert mr.meta["outcome"] in OK and "salido de su perímetro" not in mr.answer_md, (mr.meta["outcome"], mr.answer_md)
    assert "Missing Rev" in mr.answer_md and "JC" in mr.answer_md, mr.answer_md
    assert len(eng.translator.calls) == n, "the LLM was called"


def test_a_metric_swap_right_after_the_headline_keeps_the_block(real_tools):
    eng = make_engine(data_access(real_tools))
    h = ask(eng, "como va mi cartera JC")
    mr = ask(eng, "y missing rev?", state=h.meta["state_json"])
    assert mr.meta["outcome"] in OK and "Missing Rev" in mr.answer_md and "JC" in mr.answer_md, mr.answer_md
