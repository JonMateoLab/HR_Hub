"""Golden G06 (v4j-nightly): «¿cómo está X en Y (Z)?» with no metric is the four headline KPIs, whatever the number of perimeters the question names
(`qpl/headline.py`; decision of the controller ISSUE-071/075). SYNTHETIC close: MM-Cluster MM-<x>, Segment MM-PRD, classification «Accenture Edge», Sub-CG Top Client / LS / I&S / 0."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import REV, REV_PLAN_ABS, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")
CCI = {"key": "CCI%"}


def _ids(eng, q, *types):
    lex = eng.lexicon()
    return [m.id for m in resolve(normalize(q, lex), lex).mentions if m.type in types and not m.weak]


# ------------------------------------------------------------------------------------ G06: three perimeters, no metric
@pytest.mark.parametrize(
    "q",
    [
        "¿Cómo está MM-I&S en Mid Market (Accenture Edge)?",
        "Cómo anda MM-I&S dentro de Mid Market y Accenture Edge",
        "¿Qué tal está MM-I&S en Mid Market, Accenture Edge?",
        "¿Cómo estamos en MM-I&S de Mid Market (Accenture Edge)?",
    ],
)
def test_how_is_x_in_several_perimeters_is_the_four_headline_kpis(tools, q):
    eng = make_engine(data_access(tools))
    ids = _ids(eng, q, "set", "dim_value")
    per = {"op": "intersect", "args": [mention(i) for i in ids]}
    r = ask(eng, q, q1(s(measures=[REV, REV_PLAN_ABS], perimeter=per)))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "Asumo Revenue" not in r.answer_md, r.answer_md
    for kpi in ("Revenue", "Sales", "CCI", "Missing"):
        assert kpi in r.answer_md, (kpi, r.answer_md)
    assert "500,00 k$" in r.answer_md, r.answer_md  # the perimeter is the translator's, untouched
    assert "pp" in r.answer_md, r.answer_md  # the CCI% deviation, in a second step over the same perimeter


def test_a_metric_named_in_how_is_it_is_not_replaced_by_the_headline(tools):
    eng = make_engine(data_access(tools))
    q = "¿Cómo está el CCI% de MM-I&S en Mid Market (Accenture Edge)?"
    ids = _ids(eng, q, "set", "dim_value")
    per = {"op": "intersect", "args": [mention(i) for i in ids]}
    r = ask(eng, q, q1(s(measures=[CCI], perimeter=per)))
    assert "Sales" not in r.answer_md and "Missing" not in r.answer_md, r.answer_md


def test_how_is_it_with_a_grouping_or_another_output_is_not_rewritten():
    from app.agents.consulta.v4.qpl.headline import headline_measures
    from app.agents.consulta.v4.qpl.schema import Axis, MeasureSpec, Query, Step

    rev = (MeasureSpec(key="Revenue"),)
    grouped = Query(
        steps=(
            Step(id="s1", output="ranking", measures=rev, group_by=(Axis(kind="dim", name="MM-Cluster"),)),
        )
    )
    plain = Query(steps=(Step(id="s1", output="valor", measures=rev),))
    assert headline_measures(grouped, "¿Cómo está Mid Market por cluster?", named_metric=False) is grouped
    assert headline_measures(plain, "¿Cómo está el Revenue de Mid Market?", named_metric=True) is plain
    assert headline_measures(plain, "Revenue de Mid Market", named_metric=False) is plain
    assert headline_measures(plain, "¿Cómo está Mid Market?", named_metric=False) is not plain


@pytest.mark.parametrize(
    "q",
    [
        "¿Cómo va MM-I&S en Mid Market (Accenture Edge) frente al plan?",
        "¿Cómo está MM-I&S en Mid Market frente al año pasado?",
    ],
)
def test_how_is_it_against_the_plan_is_a_comparison_not_the_headline(tools, q):
    eng = make_engine(data_access(tools))
    ids = _ids(eng, q, "set", "dim_value")
    per = {"op": "intersect", "args": [mention(i) for i in ids]}
    r = ask(eng, q, q1(s(measures=[REV, REV_PLAN_ABS], perimeter=per)))
    assert "Missing" not in r.answer_md and "CCI" not in r.answer_md, r.answer_md
