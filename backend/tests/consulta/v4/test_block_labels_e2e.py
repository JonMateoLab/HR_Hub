"""Demo glitch: a by-bloque answer must never show set / axis ids («responsable_block», «fuera_de_portfolio») in visible text
(answer, chart title / categories / legend, table headers, notes). Block codes (NS, JMP…) stay; ids become human labels."""

from __future__ import annotations

import json

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s

OK = ("verified", "verified_with_assumption")
BLOCK = {"kind": "set", "name": "responsable_block"}
SPLIT = q1(s("composicion", measures=[REV], group_by=[BLOCK]))
RAW = ("responsable_block", "fuera_de_portfolio")


def _visible(r) -> str:
    return r.answer_md + "\n" + json.dumps(r.components, ensure_ascii=False)


def test_by_block_composition_and_pie_show_no_raw_ids(tools):
    eng = make_engine(data_access(tools))
    for q in ("¿Cómo se reparte el Revenue por bloque?", "¿Cómo se reparte el Revenue por bloque? En tarta"):
        r = ask(eng, q, SPLIT)
        assert r.meta["outcome"] in OK, r.answer_md
        text = _visible(r)
        for raw in RAW:
            assert raw not in text, (raw, text)
        assert "por bloque" in r.answer_md, r.answer_md


def test_other_by_block_outputs_show_no_raw_ids(tools):
    eng = make_engine(data_access(tools))
    plain = {"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}
    for out, m in (("ranking", REV), ("contribucion", plain), ("puente", plain)):
        r = ask(eng, f"Revenue por bloque ({out})", q1(s(out, measures=[m], group_by=[BLOCK])))
        text = _visible(r)
        for raw in RAW:
            assert raw not in text, (out, raw, text)
