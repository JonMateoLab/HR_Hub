"""Trait 4: pronouns, possessives and top-N over the row shown. «ese cliente», «sus tres mayores clientes» bind the perimeter
to the subject of the previous answer; the seed's condition and measures do not leak in; a weight is the engine's share."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_PCT,
    Mn,
    bound,
    convo,
    filt,
    m_axis,
    m_metric,
    q,
    shown,
)

CAT = load_catalog()
BLOCK = "responsable_block"
PLAN_GE = {
    "op": "cmp",
    "measure": {"key": "Revenue Plan"},
    "cmp": ">=",
    "threshold": {"value": 50, "unit": "k$"},
}


def rec(text, st, *ms, numbers=()):
    return recognize_followup(q(text, *ms, numbers=numbers), st)


def plan_of(r, st) -> Query:
    return r.plan if isinstance(r.plan, Query) else apply_patch(st.focus.query, r.plan, state=st, catalog=CAT)


def anaphora(i, t="ese"):
    return Mn(i, "anaphora", t)


# ---------------------------------------------------------------- K29: «¿Y ese cliente en Sales?» (the noun is not an axis)
def biggest_client_of_a_block():
    rk = bound(
        "ranking",
        measures=[REV],
        perimeter={"op": "set", "name": BLOCK, "member": "JC"},
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV, "dir": "desc"},
        limit=1,
    )
    return convo(
        (
            rk,
            [
                shown(
                    1, ["CLIENT-A"], perimeter={"op": "set", "name": BLOCK, "member": "JC"}, order_dir="desc"
                )
            ],
        )
    )


def test_k29_that_client_in_sales_is_the_one_row_shown_as_a_value():
    st = biggest_client_of_a_block()
    r = rec(
        "¿Y ese cliente en Sales?",
        st,
        anaphora("m1"),
        m_axis("m2", "cliente", dim=CLIENT),
        m_metric("m3", "Sales", "Sales"),
    )
    assert r is not None and r.row == "that_one"
    s = plan_of(r, st).steps[0]
    assert s.output == "valor" and s.measures[0].key == "Sales" and "CLIENT-A" in str(s.perimeter)
    assert "JC" in str(s.perimeter)  # inside the block it was the biggest of


def test_k29_a_second_axis_in_the_question_is_still_not_that_one():
    st = biggest_client_of_a_block()
    assert (
        rec(
            "¿Y ese cliente en Sales por mes?",
            st,
            anaphora("m1"),
            m_axis("m2", "mes", dim="Month"),
            m_metric("m3", "Sales", "Sales"),
        )
        is None
    )


@pytest.mark.parametrize(
    "text,key", [("¿Y su backlog?", "Total Backlog"), ("¿Y cuánto missing rev tiene?", "Missing Revenues")]
)
def test_k29_the_possessive_after_that_client_keeps_the_client(text, key):
    st = biggest_client_of_a_block()
    first = rec(
        "¿Y ese cliente en Sales?",
        st,
        anaphora("m1"),
        m_axis("m2", "cliente", dim=CLIENT),
        m_metric("m3", "Sales", "Sales"),
    )
    st2 = st.after_patch(first.plan, plan_of(first, st))
    r = rec(text, st2, m_metric("m1", text, key))
    assert r is not None and r.row == "measure"
    assert "CLIENT-A" in str(plan_of(r, st2).steps[0].perimeter)


# ---------------------------------------------------------------- K31: «¿Y sus tres mayores clientes?»
def best_sub_cg():
    rk = bound(
        "ranking",
        measures=[REV_PLAN_PCT, {"key": "Revenue Plan"}],
        perimeter={"op": "all"},
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": REV_PLAN_PCT, "dir": "desc"},
        condition=PLAN_GE,
        limit=1,
    )
    return convo((rk, [shown(1, ["LS"], dims=("Sub-CG",), perimeter={"op": "all"}, order_dir="desc")]))


def test_k31_the_three_largest_clients_of_the_sub_cg_shown_without_the_seeds_condition():
    st = best_sub_cg()
    r = rec(
        "¿Y sus tres mayores clientes?",
        st,
        numbers=[type("N", (), {"id": "n1", "value": 3.0, "unit_hint": "count"})()],
    )
    assert r is not None and r.row == "drill_n"
    s = plan_of(r, st).steps[0]
    assert s.output == "ranking" and s.limit == 3 and s.condition is None
    assert (
        [m.key for m in s.measures] == ["Revenue"] and s.order.by.key == "Revenue" and s.order.dir == "desc"
    )
    assert [a.name for a in s.group_by] == [CLIENT]
    assert "LS" in str(s.perimeter)  # the possessive bound the perimeter to the row shown


def _two_rankings(lead_second):
    rk = bound(
        "ranking",
        measures=[REV_PLAN_PCT],
        perimeter={"op": "all"},
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": REV_PLAN_PCT, "dir": "desc"},
    )
    rk2 = bound(
        "ranking",
        measures=[REV],
        perimeter={"op": "all"},
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": REV, "dir": "desc"},
    )
    dims = ("Sub-CG",)
    return convo(
        (rk, [shown(1, ["LS", "IE"], dims=dims, perimeter={"op": "all"}, order_dir="desc")]),
        (rk2, [shown(2, [lead_second, "LS"], dims=dims, perimeter={"op": "all"}, order_dir="desc")]),
    )


def test_k31_a_list_whose_lead_row_changed_between_turns_is_asked_about_not_guessed():
    """Two rankings of the same groups led by different rows (a metric swap re-ordered them): «sus» has no single
    subject, so the engine asks instead of taking whichever row happens to be first."""
    st = _two_rankings("IE")
    r = rec("¿Y sus tres mayores clientes?", st, numbers=[type("N", (), {"id": "n1", "value": 3.0, "unit_hint": "count"})()])
    assert r is not None and r.row == "referent" and r.ask


def test_k31_a_list_whose_lead_row_is_stable_still_drills_into_it():
    st = _two_rankings("LS")
    r = rec("¿Y sus tres mayores clientes?", st, numbers=[type("N", (), {"id": "n1", "value": 3.0, "unit_hint": "count"})()])
    assert r is not None and r.row == "drill_n"


def test_k31_the_same_phrase_after_a_figure_of_one_perimeter_keeps_that_perimeter():
    st = convo(bound("valor", measures=[REV], perimeter=filt("Cluster", "Pharma")))
    r = rec("¿Y sus tres mayores clientes?", st)
    assert r is not None and r.row == "drill_n"
    s = plan_of(r, st).steps[0]
    assert s.limit == 3 and s.perimeter == st.focus.query.steps[0].perimeter


def test_the_worst_clients_are_ascending():
    r = rec(
        "¿Y sus dos peores clientes?",
        convo(bound("valor", measures=[REV], perimeter=filt("Cluster", "Pharma"))),
    )
    assert (
        r is not None
        and plan_of(r, convo(bound("valor", measures=[REV], perimeter=filt("Cluster", "Pharma"))))
        .steps[0]
        .order.dir
        == "asc"
    )


def test_a_list_that_is_already_of_clients_is_a_cut_not_a_drill():
    rk = bound(
        "ranking",
        measures=[REV],
        perimeter={"op": "all"},
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV, "dir": "desc"},
        limit=5,
    )
    st = convo((rk, [shown(1, ["A", "B", "C", "D", "E"], perimeter={"op": "all"}, order_dir="desc")]))
    assert (rec("¿Y sus tres mayores clientes?", st) or type("X", (), {"row": None})).row != "drill_n"


# ---------------------------------------------------------------- K48: «¿Y cuánto pesa el primero sobre el total del cluster?»
def test_k48_the_weight_of_the_first_row_is_the_engines_share_of_the_total_of_its_perimeter():
    pur = bound(
        "puente",
        measures=[{"key": "Sales", "vs": {"base": "plan", "form": "abs"}}],
        perimeter=filt("Cluster", "Pharma"),
    )
    st = convo(
        (
            pur,
            [
                shown(
                    1,
                    ["CLIENT-A", "CLIENT-B"],
                    perimeter=filt("Cluster", "Pharma"),
                    output="puente",
                    order_dir=None,
                )
            ],
        )
    )
    st = st.model_copy(
        update={
            "results": tuple(r.model_copy(update={"measures": pur.steps[0].measures}) for r in st.results)
        }
    )
    r = rec("¿Y cuánto pesa el primero sobre el total del cluster?", st)
    assert r is not None and r.row == "weight"
    s = plan_of(r, st).steps[0]
    assert s.output == "composicion" and s.perimeter == filt_cluster() and s.group_by[0].name == CLIENT
    assert s.measures[0].vs.form == "abs" and "CLIENT-A" in r.assumptions[0]


def filt_cluster():
    from tests.consulta.v4.state.helpers import parse_perimeter

    return parse_perimeter(filt("Cluster", "Pharma"))


def test_k31_the_clarification_is_worded_once_with_one_opening_mark():
    """K31#3 / K41#4: a question the recogniser worded in full («¿…?») is not wrapped in a second «¿…?»."""
    from app.agents.consulta.v4.answer.templates import line
    from app.agents.consulta.v4.policy import answers as PA
    from app.agents.consulta.v4.state import patches as P

    for note in (P._CLARIFY_WHOSE, P._CLARIFY_OTHER, P._CLARIFY_THEM):
        ta = PA.clarify_answer("perimeter", (), question=note, rule="CL-1")
        h = ta.od.headline
        rendered = line(h.template, **h.slots)
        assert rendered.count("¿") == 1 and "¿¿" not in rendered and not rendered.rstrip().endswith(".?")
