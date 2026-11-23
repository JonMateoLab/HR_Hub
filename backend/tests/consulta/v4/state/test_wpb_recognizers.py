"""WP-B (design 20): the follow-ups the recognisers did not read — roll-up, list operations, «ese cliente», top-N without
«de esos», «¿mejor o peor que X?», format, and «¿por qué?» over a comparison (D-1)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, validate
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import PAll, PFilter, Query
from app.agents.consulta.v4.state.model import shown_step
from app.agents.consulta.v4.state.patches import recognize_followup
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    bound,
    convo,
    filt,
    m_client,
    m_metric,
    q,
    shown,
    state_with_ranking,
)

CAT = load_catalog()


def rec(text, state, *ms):
    return recognize_followup(q(text, *ms), state)


def applied(r, state):
    return apply_patch(state.focus.query, r.plan, state=state, catalog=CAT)


def _atoms(label):
    from tests.consulta.v4.state.helpers import atom_of

    return {"m1": atom_of(None, filt(CLIENT, label), f"filter:{CLIENT}")}


def valor_state(perimeter):
    return convo(bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=perimeter))


# ---------------------------------------------------------------- roll-up
@pytest.mark.parametrize(
    "text", ["¿Y en total?", "¿Y en todo SPP?", "¿Y SPP entero?", "¿Y en total, con todos los clusters?"]
)
def test_rollup_of_one_figure_climbs_to_the_whole_close(text):
    st = valor_state(filt("Sub-CG", "I&S"))
    r = rec(text, st)
    assert r is not None and r.row == "rollup"
    out = applied(r, st).steps[0]
    assert isinstance(out.perimeter, PAll) and out.output == "valor" and not out.group_by


def test_rollup_over_a_grouped_answer_with_bare_total_sums_the_rows_not_the_close():
    st = state_with_ranking()
    r = rec("¿y en total?", st)
    assert r is not None and r.row == "rollup"
    out = applied(r, st).steps[0]
    assert (
        out.perimeter == shown_step(st.focus.query).perimeter and not out.group_by and out.output == "valor"
    )
    r2 = rec("¿y en todo SPP?", st)
    out2 = applied(r2, st).steps[0]
    assert isinstance(out2.perimeter, PAll) and not out2.group_by


def test_rollup_of_the_whole_close_is_not_a_patch():
    assert rec("¿y en total?", valor_state({"op": "all"})) is None


# ---------------------------------------------------------------- list operations
def test_sum_of_the_rows_shown_is_one_value_over_exactly_those_rows():
    st = state_with_ranking()
    r = rec("¿Cuánto suman de desviación?", st)
    assert r is not None and r.row == "sum"
    out = applied(r, st).steps[0]
    assert out.output == "valor" and not out.group_by and out.condition is None
    assert isinstance(out.perimeter, object)
    atoms = [
        a
        for a in getattr(out.perimeter, "args", [out.perimeter])
        if isinstance(a, PFilter) and a.dim == CLIENT
    ]
    assert atoms and set(atoms[0].values) == {"A", "B", "C", "D", "E"}
    assert out.measures[0].vs is not None and out.measures[0].vs.form == "abs"


def test_sum_refuses_a_ratio():
    pct = bound(
        "ranking",
        measures=[{"key": "CCI%"}],
        perimeter=filt("Sub-CG", "LS"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": {"key": "CCI%"}, "dir": "desc"},
        limit=5,
    )
    st = convo(pct, (pct, [shown(2, ["A", "B"])]))
    assert rec("suma?", st) is None


def test_count_of_a_complete_list_is_a_conteo_and_of_a_cut_list_is_not_guessed():
    cond = {"op": "cmp", "measure": REV_PLAN_ABS, "cmp": "<", "threshold": {"value": 0, "unit": "k$"}}
    neg = bound(
        "ranking",
        measures=[REV_PLAN_ABS],
        perimeter=filt("Sub-CG", "LS"),
        condition=cond,
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV_PLAN_ABS, "dir": "asc"},
    )
    st = convo(neg, (neg, [shown(2, ["A", "B", "C"])]))
    r = rec("¿Cuántos son?", st)
    assert r is not None and r.row == "count" and isinstance(r.plan, Query)
    s = r.plan.steps[0]
    assert s.output == "conteo" and s.population.name == CLIENT and s.condition == neg.steps[0].condition
    assert not validate(r.plan, CAT, ValidationContext(level="bound"))
    assert rec("¿Cuántos son?", state_with_ranking()) is None  # five shown, limit five: the list was cut


def test_which_of_those_has_the_best_margin_ranks_those_rows():
    st = state_with_ranking()
    r = rec("¿Cuál de esos tiene mejor margen?", st, m_metric("m1", "margen", "CCI%"))
    assert r is not None and r.row == "which_of"
    out = applied(r, st).steps[0]
    assert out.measures[0].key == "CCI%" and out.order.by.key == "CCI%" and out.order.dir == "desc"
    assert out.limit is None


def test_order_them_by_another_metric_keeps_the_same_rows():
    st = state_with_ranking()
    r = rec("Ordénalos por Sales", st, m_metric("m1", "Sales", "Sales"))
    assert r is not None and r.row == "order_by_metric"
    out = applied(r, st).steps[0]
    assert out.order.by.key == "Sales" and out.limit is None
    assert "A" in str(out.perimeter)


def test_top_n_without_of_those_keeps_the_direction_of_the_ranking():
    st = state_with_ranking()
    r = rec("dame solo el top 3", st)
    assert r is not None and r.row == "topn"
    out = applied(r, st).steps[0]
    assert out.limit == 3 and out.order.dir == "asc"
    r2 = rec("los 3 primeros", st)
    assert r2 is not None and r2.row == "topn"


# ---------------------------------------------------------------- pronouns
def one_row_state():
    rk = bound(
        "ranking",
        measures=[REV],
        perimeter=filt("Sub-CG", "LS"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV, "dir": "desc"},
        limit=1,
    )
    return convo(rk, (rk, [shown(2, ["ACME"], order_dir="desc")]))


def test_that_client_in_sales_is_the_one_row_shown_as_a_value():
    st = one_row_state()
    r = rec("¿Y ese cliente en Sales?", st, m_metric("m1", "Sales", "Sales"))
    assert r is not None and r.row == "that_one"
    out = applied(r, st).steps[0]
    assert out.output == "valor" and out.measures[0].key == "Sales" and not out.group_by
    assert "ACME" in str(out.perimeter)


def test_that_client_with_several_rows_shown_is_not_guessed():
    assert rec("¿Y ese cliente en Sales?", state_with_ranking(), m_metric("m1", "Sales", "Sales")) is None


def test_its_missing_rev_after_a_single_value_is_a_metric_swap():
    st = valor_state(filt(CLIENT, "ACME"))
    r = rec("¿Y cuánto missing rev tiene?", st, m_metric("m1", "missing rev", "Missing Revenues"))
    assert r is not None and r.row == "measure"
    r2 = rec("¿Y su backlog?", st, m_metric("m1", "backlog", "Total Backlog"))
    assert r2 is not None and r2.row == "measure"


# ---------------------------------------------------------------- compare
def test_better_or_worse_than_x_is_a_comparison_with_a_verdict():
    st = valor_state(filt(CLIENT, "AIRBUS GROUP"))
    r = rec("¿Mejor o peor que Amadeus?", st, m_client("m1", "Amadeus", "AMADEUS"))
    assert r is not None and r.row == "compare" and isinstance(r.plan, Query)
    s = r.plan.steps[0]
    assert s.output == "comparar" and len(s.sides.perimeters) == 2 and s.sides.winner == "max"


def test_compare_with_after_a_comparison_adds_a_side():
    st = valor_state(filt(CLIENT, "A"))
    r = rec("compáralo con B", st, m_client("m1", "B", "B"))
    cmp_state = convo(
        r.plan
        if False
        else bound(
            "comparar",
            measures=[REV_PLAN_ABS],
            sides={"perimeters": [filt(CLIENT, "A"), filt(CLIENT, "B")], "winner": "none"},
        )
    )
    r2 = rec("compáralo con C", cmp_state, m_client("m1", "C", "C"))
    assert r2 is not None and r2.plan.ops[0].op == "compare_with"
    out = apply_patch(cmp_state.focus.query, r2.plan, state=cmp_state, atoms=_atoms("C"), catalog=CAT)
    assert len(out.steps[0].sides.perimeters) == 3


# ---------------------------------------------------------------- format
def test_format_requests_keep_the_plan_and_say_so():
    st = state_with_ranking()
    for text in (
        "En gráfico de barras.",
        "Pásalo a gráfico",
        "en tabla",
        "Resúmelo en una frase para el comité",
    ):
        r = rec(text, st)
        assert r is not None and r.row == "format", text
        out = applied(r, st)
        assert out == st.focus.query, text
    assert rec("Resúmelo en una frase para el comité", st).assumptions  # the shape's clause is the answer's (ADR-0043)
    for text in ("Ahora en tarta", "¿Y en barras?", "pásalo a línea", "mejor en tabla", "ponlo en tabla"):
        r = rec(text, st)
        assert r is not None and r.row == "format" and applied(r, st) == st.focus.query, text
    # a single figure: still the same plan; the answer says it is not drawn as bars (answer/presentation.py)
    r = rec("En gráfico de barras.", valor_state({"op": "all"}))
    assert r is not None and r.row == "format"


# ---------------------------------------------------------------- why over a comparison (D-1)
def test_why_over_a_comparison_shows_each_sides_drivers():
    cmp_state = convo(
        bound(
            "comparar",
            measures=[REV, REV_PLAN_ABS],
            sides={"perimeters": [filt("Sub-CG", "LS"), filt("Sub-CG", "CGS")], "winner": "none"},
        )
    )
    r = rec("¿Y por qué gana CGS?", cmp_state)
    assert r is not None and r.row == "why" and isinstance(r.plan, Query)
    assert [s.output for s in r.plan.steps] == ["drivers", "drivers"]
    assert r.plan.show == ("s1", "s2")
    assert {str(s.perimeter) for s in r.plan.steps} == {
        str(p) for p in cmp_state.focus.query.steps[0].sides.perimeters
    }


def test_why_with_a_referent_before_the_verb():
    st = state_with_ranking()
    r = rec("el peor, ¿por qué?", st)
    assert r is not None and r.row == "why"


def test_a_new_restriction_on_a_word_with_two_readings_is_asked_not_narrowed_by_default():
    from tests.consulta.v4.state.helpers import Bd, Mn, Rd

    industrial = Mn(
        "m1",
        "dim_value",
        "industrial",
        (
            Rd("r1", Bd("filter", dim="Sub-CG", values=("IE", "I&S"))),
            Rd("r2", Bd("filter", dim="Ind", values=("Industrial",))),
        ),
        "r1",
    )
    st = valor_state(filt(CLIENT, "AIRBUS GROUP"))
    r = rec("¿Y ahora el industrial?", st, industrial)
    assert r is not None and r.ask and r.row == "referent"  # trait 5: asked, with the readings as options


def test_rollup_consumes_the_spp_mention_that_binds_to_all():
    from tests.consulta.v4.state.helpers import Bd, Mn, Rd

    spp = Mn("m1", "set", "todo SPP", (Rd("r1", Bd("all")),), "r1")
    st = valor_state(filt("Sub-CG", "I&S"))
    r = rec("¿Y en todo SPP?", st, spp)
    assert r is not None and r.row == "rollup"
    assert r.plan.ops[0].perimeter.op == "mention" and r.plan.ops[0].perimeter.id == "m1"


def test_keep_only_the_negatives_of_a_cut_list_scopes_to_the_rows_shown():
    st = state_with_ranking()  # five shown, limit five: the list was cut
    r = rec("Quédate solo con los negativos.", st)
    assert r is not None and r.row == "sign"
    out = applied(r, st).steps[0]
    assert out.condition is not None and out.limit is None
    assert "A" in str(out.perimeter) and "E" in str(out.perimeter)  # the rows shown, not the whole Sub-CG
    plain = rec(
        "solo los negativos", st
    )  # without «quédate» the design's meaning stays: every one that meets it
    assert "A" not in str(applied(plain, st).steps[0].perimeter)


def test_why_with_the_plan_named_is_still_a_why():
    from tests.consulta.v4.state.helpers import Bd, Mn, Rd

    plan_cue = Mn("m2", "vs_cue", "por encima del plan", (Rd("r1", Bd("vs", key="plan")),), "r1")
    st = valor_state(filt(CLIENT, "ACME"))
    r = rec("¿Por qué va tan por encima del plan?", st, plan_cue)
    assert r is not None and r.row == "why"


def test_compared_with_x_is_a_comparison_without_a_verdict():
    st = valor_state(filt(CLIENT, "MID"))
    r = rec("¿Y comparado con Top Client?", st, m_client("m1", "Top Client", "TOP"))
    assert r is not None and r.row == "compare" and r.plan.ops[0].op == "compare_with"
    out = apply_patch(st.focus.query, r.plan, state=st, atoms=_atoms("TOP"), catalog=CAT)
    assert out.steps[0].sides.winner == "none"
    assert rec("¿Y comparado con el plan?", st) is None  # a base, not a perimeter: the vs recogniser's


def test_the_last_row_in_k_dollars_switches_a_percentage_variation_to_its_absolute():
    pct = {"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}
    rk = bound(
        "ranking",
        measures=[pct],
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": pct, "dir": "desc"},
        limit=5,
    )
    st = convo(rk, (rk, [shown(2, ["A", "B", "C", "D", "E"], perimeter={"op": "all"}, order_dir="desc")]))
    r = rec("El último, ¿cuánto es en k$?", st)
    assert r is not None and r.row == "ordinal"
    out = applied(r, st).steps[0]
    assert out.output == "valor" and out.measures[0].vs.form == "abs" and "E" in str(out.perimeter)


def test_also_without_not_assigned_is_an_exclusion_row():
    st = state_with_ranking()
    r = rec("¿Y también sin Not Assigned?", st)
    assert r is not None and r.row == "exclude"


def test_sum_over_a_list_ordered_by_a_percentage_adds_the_absolute_deviation_shown():
    """Production smoke test 2026-11-03: «¿Qué clientes de Portugal van peor frente al plan?» (5 clients, ordered by
    vs plan %) then «¿cuánto suman?» answered Portugal's whole total, verified. The % does not add up; the abs
    deviation shown on the same rows does."""
    from tests.consulta.v4.state.helpers import REV_PLAN_PCT

    rk = bound(
        "ranking",
        measures=[REV_PLAN_ABS, REV_PLAN_PCT],
        perimeter=filt("Sub-CG", "PORTUGAL"),
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV_PLAN_PCT, "dir": "asc"},
        limit=5,
    )
    st = convo(rk, (rk, [shown(2, ["A", "B", "C", "D", "E"])]))
    r = rec("¿cuánto suman?", st)
    assert r is not None and r.row == "sum"
    out = applied(r, st).steps[0]
    assert out.output == "valor" and out.measures[0].vs is not None and out.measures[0].vs.form == "abs"
    atoms = [
        a
        for a in getattr(out.perimeter, "args", [out.perimeter])
        if isinstance(a, PFilter) and a.dim == CLIENT
    ]
    assert atoms and set(atoms[0].values) == {"A", "B", "C", "D", "E"}
