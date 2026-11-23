"""Golden G18 (v4j-nightly, flip since v4i): the translator wrote a bridge / drivers / contribution the engine cannot build and the answer was the honest «no puedo
desglosar» menu, with nothing in the trace saying which plan it was (the raw plan is kept only for failed turns). The trace now carries the output and the reason."""

from __future__ import annotations

from tests.consulta.v4.e2e_support import VS, ask, data_access, make_engine, q1, s


def test_the_no_breakdown_menu_records_which_plan_could_not_be_built(tools):
    eng = make_engine(data_access(tools))
    seen: list = []
    eng.trace_writer = type("W", (), {"write": lambda self, tr: seen.append(tr)})()
    q = "¿Qué Sub-CG explica el gap contra el año pasado?"
    m = {"key": "Revenue", "vs": VS("lfy", "abs")}
    r = ask(eng, q, q1(s("drivers", measures=[m], group_by=[{"kind": "dim", "name": "Sub-CG"}])))
    assert r.meta["outcome"] == "clarify", r.answer_md
    errs = [str(e) for tr in seen for e in tr.errors]
    assert "no_breakdown" in errs, errs
    assert any(e.startswith("no_breakdown_reason: drivers") for e in errs), errs
