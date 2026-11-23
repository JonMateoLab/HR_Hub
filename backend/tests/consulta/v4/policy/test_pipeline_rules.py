"""H5-6: every policy rule through a WHOLE turn (real engine on the Sep FY27 close, ReplayTranslator, no model called),
asserting the rule id the turn carries (`meta["rule"]`).

Two lanes per rule that produces figures (CL-2 with a lens, CL-4, CL-6, CL-7, HN-5, CL-8 after a clarification):
  * behaviour + `policy.rules.data_rule(...)` evaluated on the turn's executed query: the rule the turn SHOULD carry;
  * the `meta["rule"]` assertion itself, `xfail(strict)` until the pipeline diff of the H5 report (H2 owns `pipeline.py`)
    puts `data_rule` in `_closing`. When that diff lands the strict xfail turns into a failure: remove the marker then.
Text answers (CL-2 without lens, CL-3, HN-1/2/3/6, RF-*) already carry their rule and are asserted directly.
"""

from __future__ import annotations

import shutil

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.policy import rules as PR
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, ask, make_engine, mention, q1, s
from tests.consulta.v4.exec_support import run

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def eng(real_tools):
    from app.paths import REPORTS_DIR
    from tests.consulta.v4.e2e_support import data_access

    d = data_access(real_tools)
    d.state.reports_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(REPORTS_DIR / "reconciliation.json", d.state.reports_dir / "reconciliation.json")
    return make_engine(d)


def no_llm(eng, q, plan=None, **kw):
    r = ask(eng, q, plan, **kw)
    return r


def rule_of(eng, repo, r, question, **kw):
    """The rule `data_rule` derives from what the turn executed (its persisted focus) and what the reader saw."""
    focus = Query.model_validate(r.meta["state_json"]["focus"]["query"])
    _ep, res = run(repo, focus.model_dump(mode="json"))
    lex = eng.lexicon()
    return PR.data_rule(focus, res, table=resolve(normalize(question, lex), lex), **kw)


# ---------------------------------------------------------------- text answers: the rule is already in meta
def test_cl2_without_a_lens_asks_with_three_options(eng):
    r = no_llm(eng, "¿Qué me cuentas?")
    assert (r.meta["outcome"], r.meta["rule"]) == ("clarify", "CL-2") and len(r.meta["clarify_options"]) == 3


def test_cl8_a_follow_up_with_nothing_to_follow_asks_once(eng):
    r = no_llm(eng, "¿y el año pasado?")
    assert (r.meta["outcome"], r.meta["rule"]) == ("clarify", "CL-8")


def test_hn3_a_comparison_the_catalog_has_no_source_for(eng):
    plan = q1(
        s(
            "sin_fuente",
            no_source={"reason": "measure_combo"},
            measures=[{"key": "Total Backlog", "vs": {"base": "plan", "form": "abs"}}],
        )
    )
    r = ask(eng, "backlog frente a plan", plan)
    assert (r.meta["outcome"], r.meta["rule"]) == ("honest_no", "HN-3")


@pytest.mark.parametrize("q", ["contract ci forecast", "sales forecast de airbus"])
def test_hn6_a_column_without_documented_unit(eng, q):
    r = ask(eng, q, q1(s("sin_fuente", no_source={"reason": "metric", "mention": "m1"})))
    assert (r.meta["outcome"], r.meta["rule"]) == ("honest_no", "HN-6")


@pytest.mark.parametrize(
    ("q", "rule"),
    [
        ("estima el revenue del próximo trimestre", "RF-3"),
        ("dame una receta de paella", "RF-5"),
        ("lista todos los contratos de Airbus", "RF-6"),
        ("marca como recuperable el missing rev de Airbus", "RF-7"),
    ],
)
def test_refusals_carry_their_rf_id(eng, q, rule):
    r = no_llm(eng, q)
    assert (r.meta["outcome"], r.meta["rule"], r.meta["path"]) == ("refused", rule, "guard")


def test_hn7_every_sin_fuente_text_carries_its_hn_id(eng):
    """HN-7 end to end: a `sin_fuente` / honest-no answer is never rule-less, and no rule-less answer denies data."""
    cases = [
        ("cuanto pipeline tenemos para Q4?", None),
        ("revenue de octubre", None),
        (
            "backlog frente a plan",
            q1(
                s(
                    "sin_fuente",
                    no_source={"reason": "measure_combo"},
                    measures=[{"key": "Total Backlog", "vs": {"base": "plan", "form": "abs"}}],
                )
            ),
        ),
        ("contract ci forecast", q1(s("sin_fuente", no_source={"reason": "metric", "mention": "m1"}))),
        ("¿Cómo va el cliente Zorglub?", None),
    ]
    seen = set()
    for q, plan in cases:
        r = ask(eng, q, plan)
        assert r.meta["outcome"] == "honest_no", (q, r.meta["outcome"])
        assert r.meta["rule"] and r.meta["rule"].startswith("HN-"), (q, r.meta["rule"])
        assert PR.hn7_no_denial(r.answer_md, r.meta["rule"]) is None
        seen.add(r.meta["rule"])
    assert {"HN-1", "HN-2", "HN-3", "HN-6"} <= seen
    # a data answer with no rule never says «no hay» / «el extracto no trae»
    ok = ask(eng, "revenue de Grifols", q1(s(measures=[REV], perimeter=mention("m2"))))
    assert PR.hn7_no_denial(ok.answer_md, ok.meta["rule"]) is None


# ---------------------------------------------------------------- figure answers: behaviour + rule they must carry
def test_cl2_with_a_lens_answers_the_lens_overview(eng, real_repo):
    r = ask(eng, "¿Qué me cuentas?", lens="cg-lead")
    assert r.meta["outcome"] == "verified_with_assumption" and "lente cg-lead" in " ".join(
        r.meta["assumptions"]
    )
    assert rule_of(eng, real_repo, r, "¿Qué me cuentas?", lens="cg-lead") == "CL-2"
    assert (
        rule_of(eng, real_repo, r, "¿Qué me cuentas?", lens=None) != "CL-2"
    )  # without a lens it is a question, not this


def test_cl2_with_a_lens_meta_rule(eng):
    assert ask(eng, "¿Qué me cuentas?", lens="cg-lead").meta["rule"] == "CL-2"


def test_cl4_no_metric_named_assumes_revenue(eng, real_repo):
    r = ask(eng, "¿Qué me dices de Airbus?", q1(s(measures=[REV], perimeter=mention("m1"))))
    assert "Asumo Revenue." in r.meta["assumptions"]
    assert rule_of(eng, real_repo, r, "¿Qué me dices de Airbus?") == "CL-4"


def test_cl4_meta_rule(eng):
    r = ask(eng, "¿Qué me dices de Airbus?", q1(s(measures=[REV], perimeter=mention("m1"))))
    assert r.meta["rule"] == "CL-4"


CL6_Q = "¿Qué clientes del bloque AG tienen menos de 6 meses de backlog?"
CL6_PLAN = q1(
    s(
        "ranking",
        measures=[{"key": "Backlog Months"}],
        perimeter=mention("m1"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        condition={
            "op": "cmp",
            "measure": {"key": "Backlog Months"},
            "cmp": "<",
            "threshold": {"number": "n1"},
        },
        order={"by": {"key": "Backlog Months"}, "dir": "asc"},
    )
)


def test_cl6_a_condition_without_top_n_lists_every_member(eng, real_repo):
    r = ask(eng, CL6_Q, CL6_PLAN)
    assert (
        r.meta["outcome"] == "verified" and "cumplen" in r.answer_md
    )  # «2 de 23 clientes cumplen …», all listed
    focus = Query.model_validate(r.meta["state_json"]["focus"]["query"])
    _ep, res = run(real_repo, focus.model_dump(mode="json"))
    sr = res.result(res.shown[-1])
    assert len(sr.rows) == len(sr.matched) == sr.matched_total  # not truncated to the default top 5
    assert rule_of(eng, real_repo, r, CL6_Q) == "CL-6"


def test_cl6_meta_rule(eng):
    assert ask(eng, CL6_Q, CL6_PLAN).meta["rule"] == "CL-6"


CL7_Q = "reparto de la desviación por sub-cg"
CL7_PLAN = q1(
    s(
        "composicion",
        measures=[REV_PLAN_ABS],
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        perimeter={"op": "all"},
        time={"period": "loaded"},
    )
)


def test_cl7_mixed_signs_answer_without_shares_and_without_asking(eng, real_repo):
    r = ask(eng, CL7_Q, CL7_PLAN)
    assert r.meta["outcome"] in ("verified", "verified_with_assumption") and "Sin cuotas" in r.answer_md
    assert r.meta["clarify_options"] is None
    assert rule_of(eng, real_repo, r, CL7_Q) == "CL-7"


def test_cl7_meta_rule(eng):
    assert ask(eng, CL7_Q, CL7_PLAN).meta["rule"] == "CL-7"


def test_hn5_existing_entity_with_every_sum_zero_is_a_zero_not_sin_fuente(eng, real_repo):
    q, plan = "revenue de ACCOR", q1(s(measures=[REV], perimeter=mention("m2")))
    r = ask(eng, q, plan)
    assert r.meta["outcome"] == "verified" and "0,00 k$" in r.answer_md and "Sin fuente" not in r.answer_md
    # ISSUE-033: the 0 never comes bare. This client has other base measures booked (plan, backlog...), so the
    # true sentence is the narrow one; «no tiene actividad» is only for a perimeter with every base measure at 0.
    assert "no tiene Revenue en" in r.answer_md and "no tiene actividad" not in r.answer_md
    assert rule_of(eng, real_repo, r, q) == "HN-5"


def test_hn5_meta_rule(eng):
    assert ask(eng, "revenue de ACCOR", q1(s(measures=[REV], perimeter=mention("m2")))).meta["rule"] == "HN-5"


def test_cl8_meta_rule_and_outcome(eng):
    first = ask(eng, "¿Cuál es el mejor cliente?")
    r = ask(eng, "da igual", state=first.meta["state_json"])
    assert r.meta["outcome"] != "clarify" and r.meta["rule"] == "CL-8"
