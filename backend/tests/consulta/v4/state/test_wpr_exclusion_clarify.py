"""Product decision (controller, 2026-11-03): when a follow-up could keep or drop the exclusions the user already made, the tool
ASKS, with both readings as options (each answered by the engine); it never picks one silently. Recogniser lane: typed states
and reader-shaped mentions, SYNTHETIC names and values (cset K41#3, K52#1-2 shapes).

Case A: a value threshold («quitando los clientes de menos de 100 k$») over a focus that already carries an exclusion.
Case B: a regroup (including «No, por Sub-CG») to the dimension an excluded member belongs to, or any regroup while that
very question is still open."""

from __future__ import annotations

from app.agents.consulta.v4.qpl import load_catalog
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import PAll, PNot, PRef, Query
from app.agents.consulta.v4.state.model import PendingClarification, shown_step
from app.agents.consulta.v4.state.patches import PatchQuestion, recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    Nm,
    bound,
    convo,
    filt,
    m_axis,
    m_metric,
)

CAT = load_catalog()
CCI = {"key": "CCI%"}
TEXT = "¿Y quitando los clientes de menos de 100 k$ de revenue?"

BASE = filt("Cluster", "Alfa")  # invented cluster
WITH_EXCL = {"op": "intersect", "args": [BASE, {"op": "not", "arg": {"op": "union",
             "args": [filt(CLIENT, "ACME"), filt(CLIENT, "BETA")]}}]}  # fmt: skip
NESTED = {"op": "not", "arg": filt(CLIENT, "BETA"),
          "within": {"op": "not", "arg": filt(CLIENT, "ACME"), "within": BASE}}  # fmt: skip


def rec(text, state, *ms, numbers=()):
    return recognize_followup(PatchQuestion(text=text, mentions=tuple(ms), numbers=tuple(numbers)), state)


def threshold(perimeter, text=TEXT, unit="k$"):
    st = convo(bound("valor", measures=[CCI], perimeter=perimeter))
    return st, rec(text, st, m_metric("m1", "revenue", "Revenue"), numbers=(Nm("n1", 100.0, unit),))


# ---------------------------------------------------------------- case A: stacked exclusion
def test_a_threshold_over_a_focus_with_exclusions_is_asked_with_both_readings():
    _st, r = threshold(WITH_EXCL)
    assert r is not None and r.row == "exclude_below" and r.ask and len(r.clarify) == 2
    assert r.note_es == (
        "¿Quito los clientes de menos de 100 k$ manteniendo fuera a ACME y BETA (como en tu pregunta anterior), "
        "o sobre Cluster Alfa completo?"
    )
    assert [o[0] for o in r.clarify] == ["acumulado", "completo"]


def test_option_1_is_the_cumulative_two_step_query_and_option_2_the_same_over_the_base_perimeter():
    st, r = threshold(WITH_EXCL)
    (_i1, _l1, cum), (_i2, _l2, base) = r.clarify
    for q in (cum, base):
        assert isinstance(q, Query) and q.show == ("s2",)
        first, second = q.steps
        assert first.output == "ranking" and first.group_by[0].name == CLIENT
        c = first.condition  # the threshold travels with its VALUE (the number id of this turn is gone on the pick turn)
        assert (c.measure.key, c.cmp, c.threshold.number, c.threshold.value, c.threshold.unit) == (
            "Revenue", ">=", None, 100.0, "k$")  # fmt: skip
        assert second.output == "valor" and [m.key for m in second.measures] == ["CCI%"]
        inside, ref = second.perimeter.args
        assert inside == first.perimeter and isinstance(ref, PRef)
    assert cum.steps[0].perimeter == st.focus.query.steps[0].perimeter
    assert base.steps[0].perimeter.dim == "Cluster"
    assert not any(isinstance(n, PNot) for n in _walk(base.steps[0].perimeter))


def _walk(p):
    yield p
    for a in getattr(p, "args", ()) or ():
        yield from _walk(a)
    for k in ("arg", "within"):
        if getattr(p, k, None) is not None:
            yield from _walk(getattr(p, k))


def test_the_nested_not_chain_of_two_separate_exclusions_is_read_too():
    _st, r = threshold(NESTED)
    assert r is not None and r.ask
    assert "manteniendo fuera a ACME y BETA" in r.note_es and "sobre Cluster Alfa completo" in r.note_es


def test_the_exclusions_of_a_whole_close_say_the_whole_close_not_complete_whole_close():
    _st, r = threshold({"op": "not", "arg": {"op": "set", "name": "top_client"}})
    assert r is not None and r.ask
    assert "manteniendo fuera a Top Client" in r.note_es and r.note_es.endswith("o sobre todo el cierre?")
    base = r.clarify[1][2].steps[0].perimeter
    assert isinstance(base, PAll)


def test_more_than_a_value_asks_the_same_question_with_the_other_direction():
    _st, r = threshold(WITH_EXCL, "¿Y quitando los clientes de más de 100 k$ de revenue?")
    assert r.ask and r.note_es.startswith("¿Quito los clientes de más de 100 k$")
    assert r.clarify[0][2].steps[0].condition.cmp == "<="


def test_with_no_prior_exclusion_nothing_changes_it_answers_directly():
    st, r = threshold(BASE)
    assert r is not None and r.row == "exclude_below" and not r.ask and not r.clarify
    first, second = r.plan.steps
    assert first.condition.threshold.number == "n1" and first.perimeter == st.focus.query.steps[0].perimeter
    assert r.assumptions and "100" in r.assumptions[0]


def test_a_unit_the_measure_cannot_take_is_not_turned_into_a_question():
    _st, r = threshold(WITH_EXCL, unit="k€")  # k€ against a k$ measure: the binder refuses it, as today
    assert r is not None and not r.ask and isinstance(r.plan, Query)


# ---------------------------------------------------------------- case B: regroup over an excluded member's dimension
def ranking(perimeter, dim="Cluster"):
    return bound("ranking", measures=[REV], perimeter=perimeter, group_by=[{"kind": "dim", "name": dim}],
                 order={"by": REV, "dir": "desc"}, limit=3)  # fmt: skip


NO_TOP = {"op": "not", "arg": {"op": "set", "name": "top_client", "member": None}}


def regroup(text, state, axis_text, dim=None, name=None):
    return rec(text, state, m_axis("m1", axis_text, dim=dim, name=name))


def test_k52_1_a_correction_to_the_dimension_of_the_excluded_member_is_asked():
    st = convo(ranking(NO_TOP))
    r = regroup("No, por Sub-CG.", st, "Sub-CG", dim="Sub-CG")
    assert r is not None and r.ask and len(r.clarify) == 2
    assert r.note_es == "Por Sub-CG, ¿sigo sin contar Top Client?"
    assert [o[0] for o in r.clarify] == ["mantener", "todos"]


def test_both_options_group_by_the_new_axis_and_only_the_second_drops_the_exclusion():
    st = convo(ranking(NO_TOP))
    r = regroup("¿Y por Sub-CG?", st, "Sub-CG", dim="Sub-CG")
    (_i1, l1, keep), (_i2, l2, drop) = r.clarify
    assert shown_step(keep).group_by[0].name == "Sub-CG" and shown_step(drop).group_by[0].name == "Sub-CG"
    assert shown_step(keep).perimeter == st.focus.query.steps[0].perimeter  # still without Top Client
    assert isinstance(shown_step(drop).perimeter, PAll)
    assert shown_step(keep).limit == shown_step(drop).limit == 3 and shown_step(keep).order == shown_step(drop).order
    assert "Top Client" in l1 and l1 != l2


def test_an_unrelated_axis_keeps_todays_behaviour_a_plain_regroup_that_keeps_the_exclusion():
    st = convo(ranking(NO_TOP))
    r = regroup("¿Y por Service Group?", st, "Service Group", dim="Service Group")
    assert r is not None and r.row == "regroup" and not r.ask
    out = apply_patch(st.focus.query, r.plan, state=st, catalog=CAT)
    assert shown_step(out).perimeter == st.focus.query.steps[0].perimeter


def test_with_no_exclusion_a_regroup_is_never_asked():
    st = convo(ranking({"op": "all"}))
    r = regroup("No, por Sub-CG.", st, "Sub-CG", dim="Sub-CG")
    assert r is None or not r.ask  # as before (the translator reads «No, …» corrections)
    r = regroup("¿Y por Sub-CG?", st, "Sub-CG", dim="Sub-CG")
    assert r is not None and r.row == "regroup" and not r.ask


def test_a_client_exclusion_asks_when_the_new_axis_is_the_client_dimension():
    st = convo(ranking({"op": "not", "arg": filt(CLIENT, "ACME"), "within": BASE}))
    r = regroup("¿Y por cliente?", st, "cliente", dim=CLIENT)
    assert r is not None and r.ask and r.note_es == "Por cliente, ¿sigo sin contar ACME?"


def pending_exclusion(st):
    ask = regroup("No, por Sub-CG.", st, "Sub-CG", dim="Sub-CG")
    return st.after_clarify(PendingClarification(slot="perimeter", options=tuple((i, q) for i, _l, q in ask.clarify)))


def test_k52_2_another_regroup_while_the_question_is_open_asks_afresh_for_the_new_axis():
    st = pending_exclusion(convo(ranking(NO_TOP)))
    assert st.pending is not None
    r = rec("¿Y por bloque?", st, m_axis("m1", "bloque", name="responsable_block"))
    assert r is not None and r.ask and len(r.clarify) == 2
    assert r.note_es == "Por bloque, ¿sigo sin contar Top Client?"
    assert all(shown_step(o[2]).group_by[0].name == "responsable_block" for o in r.clarify)
    assert shown_step(r.clarify[0][2]).perimeter == st.focus.query.steps[0].perimeter
    assert isinstance(shown_step(r.clarify[1][2]).perimeter, PAll)


def test_a_regroup_the_translator_planned_while_the_question_is_open_is_asked_afresh():
    from app.agents.consulta.v4.qpl.schema import Axis, Patch, SetGroupBy
    from app.agents.consulta.v4.state.patches import ask_open_regroup

    st = pending_exclusion(convo(ranking(NO_TOP)))
    patch = Patch(ops=(SetGroupBy(group_by=(Axis(kind="set", name="responsable_block"),)),))
    r = ask_open_regroup(st, patch)
    assert r is not None and r.note_es == "Por bloque, ¿sigo sin contar Top Client?"
    assert ask_open_regroup(convo(ranking(NO_TOP)), patch) is None  # no open question: the translator's plan stands
