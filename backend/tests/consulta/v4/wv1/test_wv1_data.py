"""Wrong-verified round 1 on the REAL Sep FY27 close (`-m data`, ReplayTranslator, no model called): structural
assertions only (no client names, no figures)."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.state.model import ConversationState, shown_step
from app.agents.consulta.v4.translate.backends import replay_key
from tests.consulta.v4.e2e_support import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def mid(eng, question: str, text: str) -> str:
    lex = eng.lexicon()
    return next(
        m.id for m in resolve(normalize(question, lex), lex).mentions if m.text.lower() == text.lower()
    )


def record_both(eng, question: str, plan: dict, state: dict | None = None) -> None:
    """The plan under the first-attempt key AND the retry key (a repair re-asks with the same delexicalised text)."""
    lex = eng.lexicon()
    st = ConversationState.from_json(state)
    shape = state_shape(
        shown_step(st.focus.query).output if st and st.focus else None,
        [a.name for a in shown_step(st.focus.query).group_by] if st and st.focus else (),
    )
    d = delexicalise(resolve(normalize(question, lex), lex), shape)
    for sig in (d.signature, d.signature + "|retry"):
        eng.translator.record(replay_key(d.delex, sig), plan)  # type: ignore[attr-defined]


# ---------------------------------------------------------------- «cuántos k$ de X» is an amount, not a count of clients
def test_how_many_k_dollars_is_answered_with_the_amount_not_a_count(eng):
    q = "cuantos k$ de revenue son top client y diamond?"
    plan = q1(
        s(
            measures=[REV],
            perimeter={
                "op": "intersect",
                "args": [mention(mid(eng, q, "top client")), mention(mid(eng, q, "diamond"))],
            },
        )
    )
    r = ask(eng, q, plan)
    assert r.meta["outcome"] in OK, r.answer_md
    focus = Query.model_validate(r.meta["state_json"]["focus"]["query"])
    assert focus.steps[0].output == "valor" and "clientes cumplen" not in r.answer_md and "k$" in r.answer_md


# ---------------------------------------------------------------- «cuántas filas» is never answered by counting clients
def test_counting_rows_does_not_end_as_a_verified_count_of_clients(eng):
    q = "en cuantas filas se compone el missing rev?"
    plan = q1(
        s(
            "conteo",
            measures=[{"key": "Missing Revenues"}],
            population={"kind": "dim", "name": CLIENT},
            condition={
                "op": "cmp",
                "measure": {"key": "Missing Revenues"},
                "cmp": "!=",
                "threshold": {"value": 0.0},
            },
        )
    )
    record_both(eng, q, plan)
    r = ask(eng, q, plan)
    assert r.meta["outcome"] == "failed" and not r.verified, r.answer_md
    assert not re.search(r"\d+ de \d+ clientes", r.answer_md)


# ---------------------------------------------------------------- a patch that swaps the measures re-orders the ranking
def test_missing_rev_after_a_client_ranking_is_ordered_and_headlined_by_missing_rev(eng):
    r1 = ask(eng, "Revenue frente al plan", q1(s(measures=[REV, REV_PLAN_ABS])))
    r2 = ask(eng, "¿y por cliente?", state=r1.meta["state_json"])
    q = "y missing rev?"
    patch = {
        "type": "patch",
        "pop": 0,
        "ops": [{"op": "set_measures", "measures": [{"key": "Missing Revenues"}]}],
    }
    record_both(eng, q, patch, r2.meta["state_json"])
    r3 = ask(eng, q, patch, state=r2.meta["state_json"])
    assert r3.meta["outcome"] in OK, r3.answer_md
    st = Query.model_validate(r3.meta["state_json"]["focus"]["query"]).steps[0]
    assert st.output == "ranking" and st.order.by.key == "Missing Revenues" and st.order.dir == "desc"
    assert "Missing Revenues" in r3.answer_md.split("\n")[0]  # the headline names what the rows are ranked by


# ---------------------------------------------------------------- an operation with nothing to operate on asks, it does not answer
def test_an_operation_after_a_clarification_with_no_result_is_not_answered_with_the_overview(eng):
    first = ask(eng, "¿Cuáles?")
    assert first.meta["outcome"] == "clarify"
    r = ask(eng, "suma?", state=first.meta["state_json"])
    assert r.meta["outcome"] == "clarify" and not r.verified
    assert "Revenue de todo el cierre" not in r.answer_md and "continúa una respuesta anterior" in r.answer_md


# ---------------------------------------------------------------- «X en k€» asks for a unit that does not exist: two answers, not a refusal
def test_a_measure_in_the_other_currency_offers_the_two_figures_it_can_give(eng):
    r = ask(eng, "revenue de LS en k€")
    assert r.meta["outcome"] == "clarify" and not r.verified and r.meta["rule"] == "RF-4"
    labels = [o["label"] for o in r.meta["clarify_options"]]
    assert (
        len(labels) == 2
        and any("k$" in x for x in labels)
        and any("k€" in x and "Restated" in x for x in labels)
    )
    assert "dime el perímetro" not in r.answer_md and "tipo de cambio" in r.answer_md
    for opt in r.meta["clarify_options"]:  # a click is an ordinary question: verified, with its own unit
        c = ask(eng, opt["label"], choice=opt["id"], state=r.meta["state_json"])
        assert c.meta["outcome"] in OK and ("k€" in c.answer_md) != ("k$" in c.answer_md), c.answer_md


@pytest.mark.parametrize("q", ["suma el revenue de LS en k$ con el de CGS en k€", "dame el revenue en euros"])
def test_an_operation_across_currencies_or_no_perimeter_stays_a_refusal(eng, q):
    r = ask(eng, q)
    assert r.meta["outcome"] == "refused" and r.meta["rule"] == "RF-4"


# ---------------------------------------------------------------- an elliptical follow-up never silently widens the perimeter
def test_a_follow_up_planned_as_a_new_query_over_the_whole_close_is_re_translated_in_the_focus(eng):
    r1 = ask(
        eng,
        "Revenue de Life Sciences Sub-CG frente al plan",
        q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))),
    )
    q = "¿quién tira más para abajo?"
    lex = eng.lexicon()
    st = ConversationState.from_json(r1.meta["state_json"])
    shape = state_shape(
        shown_step(st.focus.query).output, [a.name for a in shown_step(st.focus.query).group_by]
    )
    d = delexicalise(resolve(normalize(q, lex), lex), shape)
    widened = q1(
        s("ranking", measures=[REV_PLAN_ABS], group_by=[{"kind": "dim", "name": CLIENT}],
          order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=5)
    )  # fmt: skip
    in_focus = {"type": "patch", "ops": [{"op": "set_output", "output": "ranking"}, {"op": "set_group_by", "group_by": [{"kind": "dim", "name": CLIENT}]}, {"op": "set_order", "order": {"by": REV_PLAN_ABS, "dir": "asc"}, "limit": 5}]}  # fmt: skip
    eng.translator.record(replay_key(d.delex, d.signature), widened)  # type: ignore[attr-defined]
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), in_focus)  # type: ignore[attr-defined]
    r2 = ask(eng, q, state=r1.meta["state_json"])
    assert r2.meta["outcome"] in OK, r2.answer_md
    assert "todo el cierre" not in r2.answer_md and "Sub-CG = LS" in r2.answer_md, r2.answer_md


def test_which_after_a_clarification_with_nothing_to_list_is_not_answered_with_the_overview(eng):
    first = ask(
        eng, "¿Cuál es el mejor cliente?"
    )  # asks which metric: no data focus, a pending clarification
    assert first.meta["outcome"] == "clarify"
    r = ask(eng, "cuales?", state=first.meta["state_json"])
    assert r.meta["outcome"] == "clarify" and "continúa una respuesta anterior" in r.answer_md
    assert "Revenue de todo el cierre" not in r.answer_md
