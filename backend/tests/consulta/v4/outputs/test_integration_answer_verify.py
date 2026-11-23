"""Joins with the neighbours of wave 2 when they are present in the tree: the template catalog / renderer (answer) and
the verifier. Skipped when a neighbour is not merged yet; at merge these are the proof the interfaces agree."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.answer.doc import build_answer_doc
from app.agents.consulta.v4.outputs.view import exec_view
from tests.consulta.v4.exec_support import answer, synthetic_repo
from tests.consulta.v4.outputs.test_outputs import PLANS

REPO = synthetic_repo()
# ids this part needs that the first catalog did not have: the renderer cannot print them until they are added
ADD_PLANS = ("valor", "ranking_multi", "comparar")  # use ids the first catalog lacks (ADDITIONS)
ADDITIONS = {
    "valor.plan_abs",
    "valor.plan_pct",
    "valor.lfy_abs",
    "valor.lfy_pct",
    "valor.measure",
    "ranking.row.also",
    "comparar.side",
}


@pytest.fixture(scope="module")
def tpl():
    return pytest.importorskip("app.agents.consulta.v4.answer.templates")


def sentences(od):
    return [
        od.headline,
        *od.body,
        *[type("N", (), {"template": n.template, "slots": n.slots}) for n in od.notes],
    ]


@pytest.mark.parametrize("name", list(PLANS))
def test_template_ids_and_slots_exist_in_the_catalog(tpl, name):
    od, _ = answer(REPO, PLANS[name])
    cat = tpl.load_catalog()
    for s in sentences(od):
        if s.template in ADDITIONS and s.template not in cat.templates:
            continue
        t = cat.get(s.template)
        assert set(t.slots) == set(s.slots), (s.template, t.slots, set(s.slots))


@pytest.mark.parametrize("name", [n for n in PLANS if n not in ADD_PLANS])
def test_render_has_no_unbacked_figure_and_is_stable(tpl, name):
    render = pytest.importorskip("app.agents.consulta.v4.answer.render")
    od, _ = answer(REPO, PLANS[name])
    built = build_answer_doc(od, period_label="Sep FY27")
    a = render.render_answer(built.doc, labels=built.labels, component_data=built.component_data)
    b = render.render_answer(built.doc, labels=built.labels, component_data=built.component_data)
    assert a.answer_md == b.answer_md and a.unbacked == []
    assert "Perímetro:" in a.answer_md


@pytest.mark.parametrize("name", list(PLANS))
def test_verifier_has_no_hard_failure_on_what_the_constructors_build(tpl, name):
    checks = pytest.importorskip("app.agents.consulta.v4.verify.checks")
    render = pytest.importorskip("app.agents.consulta.v4.answer.render")
    from app.agents.consulta.v4.compile import compile_query
    from app.agents.consulta.v4.execute.executor import Executor
    from app.agents.consulta.v4.outputs import OutputContext, build_output
    from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan

    cat = load_catalog()
    q = parse_turn_plan(PLANS[name])
    res = Executor(REPO, cat).run(compile_query(q, cat))
    od = build_output(res.result(res.shown[-1]), OutputContext(cat, res, "Sep FY27"))
    missing = {x.template for x in sentences(od)} & ADDITIONS - set(tpl.load_catalog().templates)
    if missing:
        pytest.skip(f"templates not in the catalog yet: {sorted(missing)}")
    built = build_answer_doc(od, period_label="Sep FY27")
    r = render.render_answer(built.doc, labels=built.labels, component_data=built.component_data)
    v = checks.VerifyInput(
        plan=q, ctx=ValidationContext(), exec=exec_view(res, {res.shown[-1]: od}), doc=built.doc,
        rendered=checks.Rendered(r.answer_md, {c["id"]: c for c in r.components}), catalog=cat,
    )  # fmt: skip
    hard = [
        f for f in checks.run_checks(v) if f.kind == "fail" and f.code != "provenance_not_provided"
    ]  # VC-04 needs the mention table: the pipeline
    assert hard == [], [(f.check, f.code, f.message_es) for f in hard]


def test_exec_view_has_the_attributes_the_verifier_reads():
    from app.agents.consulta.v4.outputs import OutputContext, build_output
    from tests.consulta.v4.exec_support import run

    ep, res = run(REPO, PLANS["puente"])
    od = build_output(res.result("s1"), OutputContext(ep.catalog, res))
    ev = exec_view(res, {"s1": od})
    sv = ev.steps[0]
    assert (
        {"start", "steps", "end"} <= sv.data.keys()
        and sv.rows_total == 4
        and all(hasattr(f, "flags") for f in sv.facts)
    )
