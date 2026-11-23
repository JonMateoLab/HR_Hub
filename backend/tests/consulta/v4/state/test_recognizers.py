"""§6.3 phrase -> patch: every row of the table, plus the v2 follow-up regressions rewritten for v3's contracts.

The recognisers read a `PatchInput` (text + the reader's mentions + numbers); the fakes in helpers.py have exactly those
fields. Each test names its row; the final tests check the cross-cutting rules of §4.5 (no guessing, ≤ 8 tokens, patch
material only) and the «volviendo a lo de antes» rules of §6.4."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan, validate
from app.agents.consulta.v4.qpl.patch import apply_patch
from app.agents.consulta.v4.qpl.schema import Query
from app.agents.consulta.v4.state.back import NO_PREVIOUS_TOPIC
from app.agents.consulta.v4.state.model import ConversationState
from app.agents.consulta.v4.state.patches import (
    is_bare_follow_up,
    norm,
    recognize_followup,
    recognize_patch,
)
from tests.consulta.v4.qpl.examples import E
from tests.consulta.v4.state.helpers import (
    CLIENT,
    REV,
    REV_LFY_ABS,
    REV_PLAN_ABS,
    Nm,
    atom_of,
    bound,
    convo,
    filt,
    m_axis,
    m_block,
    m_client,
    m_dim,
    m_metric,
    q,
    ranking_by_client,
    shown,
    state_with_ranking,
)

CAT = load_catalog()
BOUND = ValidationContext(level="bound")


def design(eid):
    """The patch the design writes for a §3.4 conversation step."""
    return parse_turn_plan(E[eid].plan)


def valor(perimeter=None, **kw):
    kw.setdefault("measures", [REV, REV_PLAN_ABS])
    return bound("valor", perimeter=perimeter or filt("Sub-CG", "LS"), **kw)


def ops_of(question, state, **kw):
    p = recognize_patch(question, state, **kw)
    assert p is not None, f"not recognised: {question.text!r}"
    return p


def row_of(question, state):
    r = recognize_followup(question, state)
    return r.row if r else None


def S(x):
    return x.steps[0]


def client_axis():
    return m_axis("m1", "cliente", dim=CLIENT)


def after(state, patch, **kw):
    """The focus a patch gives, validated at bound level (QV-27's second look)."""
    out = apply_patch(state.focus_for(patch.pop).query, patch, state=state, **kw)
    assert validate(out, CAT, BOUND) == [], validate(out, CAT, BOUND)
    return out


# ================================================================ «¿y X?»
def test_swap_a_block_is_c2_2_and_keeps_the_rest():
    st = convo(valor({"op": "set", "name": "responsable_block", "member": "NS"}))
    p = ops_of(q("¿y JMP?", m_block("m1", "JMP", "JMP")), st)
    assert p == design("C2.2")
    out = after(
        st,
        p,
        atoms={
            "m1": atom_of(
                None, {"op": "set", "name": "responsable_block", "member": "JMP"}, "set:responsable_block"
            )
        },
    )
    assert S(out).perimeter.member == "JMP" and S(out).measures == S(st.focus.query).measures


def test_sibling_swap_keeps_the_other_filters_g_r6():
    """v2 bank MM-18 / R6: «¿y ELE?» after a MM-PRD answer changes only Sub-Ind."""
    per = {"op": "intersect", "args": [filt("Sub-Ind", "ASSOCIATED"), filt("Segment", "MM-PRD")]}
    st = convo(valor(per))
    p = ops_of(q("¿y ELE?", m_dim("m1", "ELE", "Sub-Ind", "ELE")), st)
    assert [o.op for o in p.ops] == ["swap"]
    out = after(st, p, atoms={"m1": atom_of(None, filt("Sub-Ind", "ELE"), "filter:Sub-Ind")})
    assert {(a.dim, a.values) for a in S(out).perimeter.args} == {
        ("Sub-Ind", ("ELE",)),
        ("Segment", ("MM-PRD",)),
    }


@pytest.mark.parametrize(
    "text", ["¿y JMP?", "y el bloque JMP", "ahora JMP", "¿y en JMP?", "pero JMP", "¿y para el bloque JMP?"]
)
def test_swap_forms(text):
    st = convo(valor({"op": "set", "name": "responsable_block", "member": "NS"}))
    assert row_of(q(text, m_block("m1", "JMP", "JMP")), st) == "swap"


def test_the_same_value_again_is_not_a_swap():
    st = convo(valor({"op": "set", "name": "responsable_block", "member": "JMP"}))
    assert recognize_followup(q("¿y JMP?", m_block("m1", "JMP", "JMP")), st) is None


def test_mm_cluster_and_cluster_are_one_family_for_a_swap():
    """qset M30.T1: «¿y el cluster Transportation?» after an MM-Cluster answer is a swap of THAT atom."""
    per = {"op": "intersect", "args": [filt("MM-Cluster", "Transportation"), filt("Segment", "MM-PRD")]}
    st = convo(valor(per, measures=[{"key": "CCI%"}]))
    assert (
        row_of(
            q(
                "¿y el cluster Transportation?",
                m_dim("m1", "cluster Transportation", "Cluster", "Transportation"),
            ),
            st,
        )
        == "swap"
    )


def test_a_different_dimension_narrows():
    st = convo(valor(filt("Sub-CG", "LS")))
    p = ops_of(q("¿y en Portugal?", m_dim("m1", "Portugal", "Country/ Location", "Portugal")), st)
    assert p.ops[0].op == "narrow" and p.ops[0].perimeter.id == "m1"


def test_from_the_whole_close_a_new_entity_is_the_perimeter():
    st = convo(valor({"op": "all"}))
    p = ops_of(q("¿y Airbus?", m_client("m1", "Airbus", "AIRBUS")), st)
    assert p.ops[0].op == "narrow"
    out = after(st, p, atoms={"m1": atom_of(None, filt(CLIENT, "AIRBUS"), "filter:" + CLIENT)})
    assert S(out).perimeter.values == ("AIRBUS",)


def test_a_block_against_other_atoms_is_not_compatible_and_goes_to_the_translator():
    st = convo(valor(filt("Sub-CG", "LS")))
    assert recognize_followup(q("¿y JMP?", m_block("m1", "JMP", "JMP")), st) is None


def test_swap_on_a_comparison_is_ambiguous():
    cmp_q = parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "comparar", "measures": [REV_PLAN_ABS],
        "sides": {"perimeters": [filt(CLIENT, "A"), filt(CLIENT, "B")], "winner": "none"}}]})  # fmt: skip
    assert recognize_followup(q("¿y Sonae?", m_client("m1", "Sonae", "SONAE")), convo(cmp_q)) is None


# ================================================================ «¿y por cliente / por Sub-CG?»
def test_by_client_after_a_value_is_c1_2_exactly():
    st = convo(valor())
    assert ops_of(q("¿y por cliente?", client_axis()), st) == design("C1.2")


@pytest.mark.parametrize(
    "text, dim, word",
    [
        ("¿y por Sub-CG?", "Sub-CG", "Sub-CG"),
        ("y por cluster", "Cluster", "cluster"),
        ("ahora por Service Group", "Service Group", "Service Group"),
        ("desglósalo por cluster", "Cluster", "cluster"),
        ("¿Y a nivel de Sub-CG?", "Sub-CG", "Sub-CG"),
    ],
)
def test_regroup_forms_v2(text, dim, word):
    """v2 test_regroup_forms: the same five phrasings."""
    p = ops_of(q(text, m_axis("m1", word, dim=dim)), convo(valor()))
    assert p.ops[0].op == "set_group_by" and p.ops[0].group_by[0].name == dim


@pytest.mark.parametrize(
    "text, mentions",
    [
        ("¿y el B2B?", [m_metric("m1", "B2B", "B2B")]),
        ("¿y JMP?", [m_block("m1", "JMP", "JMP")]),
        ("¿y el año pasado?", []),
        ("Revenue por Sub-CG", [m_metric("m1", "Revenue", "Revenue"), m_axis("m2", "Sub-CG", dim="Sub-CG")]),
    ],
)
def test_not_a_regroup_v2(text, mentions):
    r = recognize_followup(
        q(text, *mentions), convo(valor({"op": "set", "name": "responsable_block", "member": "NS"}))
    )
    assert r is None or r.row != "regroup"


def test_regroup_after_a_ranking_changes_only_the_dimension_and_keeps_order_limit_perimeter():
    """v2: «keeps intent + metrics + comparison + order + perimeter, change ONLY the group_by» (RS13, CL13)."""
    st = convo(ranking_by_client(filt("Sub-CG", "LS")))
    p = ops_of(q("¿y por cluster?", m_axis("m1", "cluster", dim="Cluster")), st)
    assert [o.op for o in p.ops] == ["set_group_by"]
    out = after(st, p)
    s, s0 = S(out), S(st.focus.query)
    assert (s.measures, s.order, s.limit, s.perimeter, s.output) == (
        s0.measures,
        s0.order,
        s0.limit,
        s0.perimeter,
        s0.output,
    )
    assert s.group_by[0].name == "Cluster"


def test_lfy_comparison_stays_lfy_after_a_regroup():
    lfy = bound("ranking", measures=[REV_LFY_ABS], group_by=[{"kind": "dim", "name": "Cluster"}],
                order={"by": REV_LFY_ABS, "dir": "abs"}, limit=3)  # fmt: skip
    st = convo(lfy)
    out = after(st, ops_of(q("¿y por Sub-CG?", m_axis("m1", "Sub-CG", dim="Sub-CG")), st))
    assert S(out).measures[0].vs.base == "lfy" and S(out).order.dir == "abs" and S(out).limit == 3


def test_a_single_value_becomes_the_same_metric_ranked_in_its_natural_order():
    asc = after(convo(valor()), ops_of(q("¿y por cliente?", client_axis()), convo(valor())))
    assert (
        S(asc).output == "ranking" and S(asc).order.dir == "asc" and S(asc).limit == 5
    )  # a variation: worst first
    level = convo(valor(measures=[REV]))
    desc = after(level, ops_of(q("¿y por cliente?", client_axis()), level))
    assert (
        S(desc).order.dir == "desc"
    )  # a level: biggest first (v2 _drill_order: never inherit blindly, CT-25)


def test_by_client_never_takes_a_row_as_the_perimeter_ct25():
    """v2 bank CT-25: «por cliente» after a portfolio breakdown became Portfolio = PTF.JMP (the first row)."""
    by_pf = bound("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Portfolio"}],
                  order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=5)  # fmt: skip
    st = convo(
        valor({"op": "all"}),
        (by_pf, [shown(2, ["PTF.JMP", "PTF.AG"], dims=("Portfolio",), perimeter={"op": "all"})]),
    )
    p = ops_of(q("¿y por cliente?", client_axis()), st)
    assert not any(o.op in ("focus", "set_perimeter", "narrow") for o in p.ops)
    out = after(st, p)
    assert S(out).perimeter == S(st.focus.query).perimeter


def test_by_cluster_after_a_mid_market_answer_stays_mm_cluster():
    """v2 round 4 p7: «¿y por cluster?» after Mid Market is the MM-Cluster (QV-10)."""
    st = convo(valor({"op": "set", "name": "mid_market"}, measures=[REV]))
    p = ops_of(q("¿y por cluster?", m_axis("m1", "cluster", dim="Cluster")), st)
    assert p.ops[0].group_by[0].name == "MM-Cluster"
    after(st, p)
    plain = ops_of(q("¿y por cluster?", m_axis("m1", "cluster", dim="Cluster")), convo(valor(measures=[REV])))
    assert plain.ops[0].group_by[0].name == "Cluster"


def test_regroup_by_a_block_or_a_measure_axis():
    st = convo(valor())
    assert (
        ops_of(q("¿y por bloque?", m_axis("m1", "bloque", name="responsable_block")), st)
        .ops[0]
        .group_by[0]
        .kind
        == "set"
    )
    bk = convo(valor(measures=[{"key": "Current FY Backlog"}]))
    assert (
        ops_of(q("¿y por trimestre?", m_axis("m1", "trimestre", name="backlog_trimestre")), bk)
        .ops[0]
        .group_by[0]
        .kind
        == "measure_axis"
    )


def test_regroup_that_changes_nothing_or_on_a_count_is_none():
    st = convo(ranking_by_client())
    assert recognize_followup(q("¿y por cliente?", client_axis()), st) is None


def test_regroup_is_deterministic_and_chains():
    st = convo(valor())
    a = ops_of(q("¿y por cliente?", client_axis()), st)
    assert a == ops_of(q("¿y por cliente?", client_axis()), st)
    st2 = st.after_patch(a, after(st, a))
    b = ops_of(q("¿y por Sub-CG?", m_axis("m1", "Sub-CG", dim="Sub-CG")), st2)
    out = after(st2, b)
    assert S(out).group_by[0].name == "Sub-CG" and S(out).limit == 5


def test_which_clients_explain_it_takes_the_subject_of_the_previous_answer_one_level_down():
    """v2 R2: «¿qué clientes lo explican?» (a singular referent) = the first group of the previous answer, by client."""
    by_sub = bound("ranking", measures=[REV, REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Sub-CG"}],
                   order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=5)  # fmt: skip
    st = convo(
        valor({"op": "all"}),
        (by_sub, [shown(2, ["LS", "AG", "0"], dims=("Sub-CG",), perimeter={"op": "all"})]),
    )
    p = ops_of(q("¿qué clientes lo explican?"), st)
    assert p.ops[0].op == "focus" and p.ops[0].ref.select == "first" and p.ops[1].op == "set_group_by"
    out = after(st, p)
    assert (S(out).perimeter.dim, S(out).perimeter.values) == (
        "Sub-CG",
        ("LS",),
    )  # the first shown group, nothing else
    assert S(out).group_by[0].name == CLIENT and S(out).output == "ranking"
    # no groups in the previous answer: plain drill, nothing to take as subject
    plain = ops_of(q("¿qué clientes lo explican?"), convo(valor()))
    assert plain.ops[0].op == "set_group_by"


# ================================================================ vs / form
@pytest.mark.parametrize(
    "text",
    [
        "¿y el año pasado?",
        "¿y frente al año pasado?",
        "y vs LFY",
        "¿y respecto al año anterior?",
        "ahora con el año pasado",
        "compáralo con el año pasado",
    ],
)
def test_lfy_forms(text):
    st = convo(valor(measures=[REV]))
    p = ops_of(q(text), st)
    assert p.ops[0].op == "set_vs" and p.ops[0].vs.base == "lfy" and p.ops[0].vs.form == "abs"
    after(st, p)


def test_lfy_on_a_margin_is_pp_and_on_a_measure_without_ly_is_none():
    p = ops_of(q("¿y el año pasado?"), convo(valor(measures=[{"key": "CCI%"}])))
    assert p.ops[0].vs.form == "pp"
    assert (
        recognize_followup(q("¿y el año pasado?"), convo(valor(measures=[{"key": "Total Backlog"}]))) is None
    )  # no LFY in Book1


def test_vs_plan_and_already_there():
    p = ops_of(q("¿y vs plan?"), convo(valor(measures=[REV])))
    assert p.ops[0].vs.base == "plan"
    assert recognize_followup(q("¿y vs plan?"), convo(valor())) is None  # already compared with the plan


@pytest.mark.parametrize(
    "text, form", [("¿y en %?", "pct"), ("en porcentaje", "pct"), ("cumplimiento", "attainment")]
)
def test_form_follow_ups(text, form):
    st = convo(ranking_by_client())
    p = ops_of(q(text), st)
    assert p.ops[0].vs.form == form and p.ops[0].vs.base == "plan"
    after(st, p)


def test_form_pp_and_bps_only_where_the_catalog_has_them():
    margin = convo(valor(measures=[{"key": "CCI%"}, {"key": "CCI%", "vs": {"base": "plan", "form": "pp"}}]))
    assert ops_of(q("en bps"), margin).ops[0].vs.form == "bps"
    assert recognize_followup(q("en pp"), convo(ranking_by_client())) is None  # an amount has no pp
    in_bps = convo(valor(measures=[{"key": "CCI%"}, {"key": "CCI%", "vs": {"base": "plan", "form": "bps"}}]))
    assert ops_of(q("¿y en %?"), in_bps).ops[0].vs.form == "pp"  # a margin deviation in % is its pp form
    assert recognize_followup(q("¿y en %?"), margin) is None  # already in pp: nothing to change


# ================================================================ sign / top-n / order
def test_only_the_negatives_is_c1_3_exactly():
    st = convo(ranking_by_client())
    assert ops_of(q("solo los negativos"), st) == design("C1.3")


@pytest.mark.parametrize(
    "text, cmp_",
    [
        ("solo los negativos", "<"), ("¿solo los que van por debajo?", "<"), ("los que no llegan", "<"),
        ("solo los positivos", ">"), ("en verde", ">"), ("solo los que van por encima", ">"), ("only the negatives", "<"),
    ],
)  # fmt: skip
def test_sign_forms(text, cmp_):
    st = convo(ranking_by_client())
    p = ops_of(q(text), st)
    assert p.ops[0].condition.cmp == cmp_ and p.ops[1].limit is None
    assert p.ops[1].order.dir == ("asc" if cmp_ == "<" else "desc")
    out = after(st, p)
    assert (
        S(out).condition.threshold.unit == "k$" and S(out).limit is None
    )  # every row that meets it (qset2 C19)


def test_sign_filter_on_a_level_uses_that_measure_and_needs_a_listing():
    lv = convo(bound("ranking", measures=[{"key": "CCI%"}], group_by=[{"kind": "dim", "name": "Cluster"}],
                     order={"by": {"key": "CCI%"}, "dir": "desc"}, limit=5))  # fmt: skip
    p = ops_of(q("solo los negativos"), lv)
    assert p.ops[0].condition.measure.key == "CCI%" and p.ops[0].condition.measure.vs is None
    after(lv, p)
    assert recognize_followup(q("solo los negativos"), convo(valor())) is None  # a single figure has no rows


def test_sign_on_an_attainment_ranking_is_the_abs_gap():
    att = convo(bound("ranking", measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "attainment"}}],
                      group_by=[{"kind": "dim", "name": "Cluster"}],
                      order={"by": {"key": "Revenue", "vs": {"base": "plan", "form": "attainment"}}, "dir": "asc"}, limit=5))  # fmt: skip
    p = ops_of(q("los que no llegan"), att)
    assert (
        p.ops[0].condition.measure.vs.form == "abs"
    )  # attainment < 1 ≡ gap < 0; the LLM cannot write a 1 (QV-03)


def test_n_of_those_keeps_the_condition_and_limits():
    st = convo(ranking_by_client())
    st = st.after_patch(ops_of(q("solo los negativos"), st), after(st, ops_of(q("solo los negativos"), st)))
    p = ops_of(q("¿cuáles son los 3 mayores de esos?", numbers=[Nm("n1", 3)]), st)
    assert p.ops[0].order.dir == "desc" and p.ops[0].limit == 3 and len(p.ops) == 1
    out = after(st, p)
    assert (
        S(out).condition is not None and S(out).limit == 3
    )  # the set stays: re-ranked, not re-defined (qset M13.T2)


def test_n_of_those_after_a_plain_top_n_is_only_what_the_patch_can_do_exactly():
    st = convo(ranking_by_client())  # top 5, worst first (asc)
    assert ops_of(q("los 3 menores de esos", numbers=[Nm("n1", 3)]), st).ops[0].limit == 3
    assert (
        recognize_followup(q("los 3 mayores de esos", numbers=[Nm("n1", 3)]), st) is None
    )  # not derivable from the 5 rows
    assert recognize_followup(q("los 8 menores de esos", numbers=[Nm("n1", 8)]), st) is None


def test_order_them_of_a_listing_keeps_the_limit():
    st = convo(ranking_by_client())
    p = ops_of(q("ordénalos de mejor a peor"), st)
    assert p.ops[0].order.dir == "desc" and p.ops[0].limit == 5
    assert recognize_followup(q("ordénalos"), st) is None  # no direction: not guessed


def test_order_them_over_several_single_answers_is_one_comparison_m33_t4():
    """v2 qset M33.T4: «ordénalos de peor a mejor» after Puig, Acciona, Sonae answered one by one."""
    one = lambda c: valor(filt(CLIENT, c))  # noqa: E731
    st = convo(one("PUIG"), one("ACCIONA"), one("SONAE"))
    r = recognize_followup(q("ordénalos de peor a mejor"), st)
    assert r.row == "order" and isinstance(r.plan, Query)
    s = S(r.plan)
    assert s.output == "comparar" and [p.values for p in s.sides.perimeters] == [
        ("PUIG",),
        ("ACCIONA",),
        ("SONAE",),
    ]
    assert s.order.dir == "asc" and s.order.by == s.measures[1]
    # the dimension is recomputed, not the whole close: validated as a bound plan
    assert validate(r.plan, CAT, BOUND) == []
    assert recognize_patch(q("ordénalos de peor a mejor"), st) is None  # a Query is not a Patch


def test_order_them_needs_two_distinct_entities_of_one_shape():
    one = lambda c: valor(filt(CLIENT, c))  # noqa: E731
    assert recognize_followup(q("ordénalos de peor a mejor"), convo(one("PUIG"))) is None
    assert (
        recognize_followup(q("ordénalos de peor a mejor"), convo(one("PUIG"), valor(filt("Sub-CG", "LS"))))
        is None
    )


# ================================================================ ordinals
@pytest.mark.parametrize(
    "text, n",
    [
        ("¿y el segundo?", 2),
        ("el tercero", 3),
        ("¿y la quinta?", 5),
        ("¿cuál es el segundo?", 2),
        ("el primero", 1),
    ],
)
def test_ordinal_shapes_v2(text, n):
    st = state_with_ranking()
    p = ops_of(q(text), st)
    assert p.ops[0].op == "focus" and p.ops[0].ref.select == "nth" and p.ops[0].ref.n == n
    assert [o.op for o in p.ops[1:]] == ["set_output", "set_group_by", "set_condition"]


def test_the_last_is_the_last_shown_row():
    p = ops_of(q("¿y el último?"), state_with_ranking())
    assert p.ops[0].ref.select == "last"


@pytest.mark.parametrize("text", ["¿y el segundo trimestre?", "segundo cliente por Revenue", "¿y el mejor?"])
def test_ordinal_is_only_the_bare_pick_v2(text):
    assert row_of(q(text), state_with_ranking()) not in ("ordinal",)


def test_the_second_with_its_metric_is_c1_4_exactly_and_means_that_client_alone_m03():
    """C1.4 + v2 qset M03.T2/R6 C10#1: the position is the list's; the answer is THAT client, never the top N again."""
    st = state_with_ranking(rows=("AIRBUS", "CORTE INGLES", "SONAE", "PUIG", "ACCIONA"))
    p = ops_of(q("el segundo, ¿cuánto backlog tiene?", m_metric("m1", "backlog", "Total Backlog")), st)
    assert p == design("C1.4")
    out = after(st, p)
    s = S(out)
    assert s.output == "valor" and s.group_by == () and s.condition is None
    assert {(a.dim, a.values) for a in s.perimeter.args} == {("Sub-CG", ("LS",)), (CLIENT, ("CORTE INGLES",))}
    assert s.measures[0].key == "Total Backlog"
    # the next turn keeps THAT client: the focus is now the client, not the list
    assert st.after_patch(p, out).focus.query == out


def test_an_ordinal_beyond_the_shown_rows_or_without_rows_is_none():
    assert recognize_followup(q("el quinto"), state_with_ranking(rows=("A", "B"))) is None
    assert recognize_followup(q("el segundo"), convo(valor())) is None


def test_the_ordinal_still_means_the_ranking_after_a_meta_aside():
    st = state_with_ranking().after_meta(
        parse_turn_plan(
            {"type": "query", "steps": [{"id": "s1", "output": "meta", "meta": {"source": "alerts"}}]}
        )
    )
    p = ops_of(q("el segundo"), st)
    assert p.ops[0].ref.turn == -2
    assert after(st, p)


def test_that_one_named():
    st = state_with_ranking(rows=("AIRBUS", "SONAE"))
    mm = m_client("m1", "Sonae", "SONAE")
    p = ops_of(q("ese, Sonae", mm), st)
    assert p.ops[0].ref.select == "named" and p.ops[0].ref.mention == "m1"
    out = after(st, p, atoms={"m1": atom_of(None, filt(CLIENT, "SONAE"), "filter:" + CLIENT)})
    assert S(out).output == "valor"
    assert (
        recognize_followup(q("ese, Puig", m_client("m1", "Puig", "PUIG")), st) is None
    )  # not among the rows shown


# ================================================================ small accounts / not assigned
@pytest.mark.parametrize(
    "text",
    [
        "quítame las pequeñas cuentas",
        "¿y sin las pequeñas cuentas?",
        "excluye las pequeñas cuentas",
        "sin pequeñas cuentas",
    ],
)
def test_small_account_shapes_v2(text):
    st = convo(valor())
    p = ops_of(q(text), st)
    assert p.ops[0].op == "exclude" and p.ops[0].perimeter.name == "small_accounts"
    after(st, p)


@pytest.mark.parametrize(
    "text",
    [
        "Revenue total sin pequeñas cuentas",
        "Separa las pequeñas cuentas",
        "¿Qué son las pequeñas cuentas?",
        "Revenue de las pequeñas cuentas",
    ],
)
def test_other_small_account_questions_are_not_that_follow_up_v2(text):
    assert row_of(q(text), convo(valor())) != "exclude"


def test_not_assigned():
    p = ops_of(q("quítame el Not Assigned"), convo(valor()))
    assert p.ops[0].perimeter.name == "not_assigned"


def test_small_accounts_after_a_rate_keeps_the_rate_m37_t3():
    """v2 qset M37.T3: «¿y sin pequeñas cuentas?» after Sales GILC% is Sales GILC% without them, never the Sales gap."""
    gilc = convo(valor(measures=[{"key": "Sales GILC%"}]))
    p = ops_of(q("¿y sin pequeñas cuentas?"), gilc)
    out = after(gilc, p)
    assert S(out).measures == S(gilc.focus.query).measures and S(out).output == "valor"


def test_small_accounts_on_a_client_ranking_is_the_same_ranking_m29_t3():
    st = convo(ranking_by_client())
    out = after(st, ops_of(q("¿y sin contar pequeñas cuentas?"), st))
    assert (
        S(out).perimeter == S(st.focus.query).perimeter and S(out).materiality.exclude_small_accounts == "yes"
    )


# ================================================================ por qué
def test_why_on_one_group_is_drivers_and_on_several_the_bridge():
    one = convo(valor())
    assert [o.op for o in ops_of(q("¿por qué?"), one).ops] == ["set_output"] and ops_of(
        q("¿por qué?"), one
    ).ops[0].output == "drivers"
    many = convo(ranking_by_client())
    assert ops_of(q("¿por qué?"), many).ops[-1].output == "puente"  # (+ the ONE amount against plan the bridge explains, ho3)
    whole = convo(valor({"op": "all"}))
    w = ops_of(q("¿por qué?"), whole).ops  # a TOTAL has no axis: the bridge by Sub-CG, the default one (controller 2026-11-04)
    assert w[-1].output == "puente" and [o.op for o in w][-2] == "set_group_by" and w[-2].group_by[0].name == "Sub-CG"
    after(one, ops_of(q("¿por qué?"), one))


def test_why_without_a_variation_declares_the_assumption():
    st = convo(valor(measures=[REV]))
    r = recognize_followup(q("¿y por qué?"), st)
    assert [o.op for o in r.plan.ops] == ["set_vs", "set_output"] and r.plan.ops[0].vs.base == "plan"
    assert r.assumptions and "plan" in r.assumptions[0]
    after(st, r.plan)


def test_why_the_worst_takes_the_worst_shown_group_and_explains_it():
    st = state_with_ranking(rows=("A", "B", "C"))
    p = ops_of(q("¿por qué se desvía el peor?"), st)
    assert p.ops[0].op == "focus" and p.ops[0].ref.select == "worst"
    assert p.ops[-1].output == "drivers"
    out = after(st, p)
    assert S(out).output == "drivers" and S(out).group_by == ()
    best = ops_of(q("¿por qué los mejores?"), st)
    assert best.ops[0].ref.select == "best"


def test_why_do_they_differ_is_the_two_bw_variants():
    ops_st = convo(
        valor(
            measures=[{"key": "Revenue", "variant": "operations", "vs": {"base": "plan", "form": "abs"}}],
            perimeter={"op": "all"},
        )
    )
    p = ops_of(q("¿por qué difieren?"), ops_st)
    assert [m.variant for m in p.ops[0].measures] == ["estandar", "operations"]
    after(ops_st, p)
    assert (
        recognize_followup(q("¿por qué difieren?"), convo(valor())) is None
    )  # no Operations measure in view


def test_why_is_not_a_content_question():
    """v2 round 5 S108 / S117: «¿por qué hay tanto Missing Rev?» is a question of its own, not a follow-up."""
    st = convo(valor())
    assert (
        recognize_followup(
            q("¿por qué hay tanto Missing Rev?", m_metric("m1", "Missing Rev", "Missing Revenues")), st
        )
        is None
    )
    assert recognize_followup(q("¿por qué cae LS vs LFY?", m_dim("m1", "LS", "Sub-CG", "LS")), st) is None


def test_why_on_a_count_or_comparison_is_none():
    cnt = bound("conteo", population={"kind": "dim", "name": CLIENT})
    assert recognize_followup(q("¿por qué?"), convo(cnt)) is None


# ================================================================ meses / métrica / comparar
@pytest.mark.parametrize(
    "text",
    ["¿cuántos meses son?", "¿en meses?", "¿y cuántos meses de Revenue son?", "y en meses", "pásalo a meses"],
)
def test_months_shapes_v2(text):
    st = convo(valor(measures=[{"key": "Current FY Backlog"}]))
    p = ops_of(q(text), st)
    assert (
        p.ops[0].op == "replace_measure"
        and p.ops[0].new.key == "Backlog Months"
        and p.ops[0].old == "Current FY Backlog"
    )
    assert after(st, p)


@pytest.mark.parametrize("text", ["¿cuántos meses faltan para el cierre?", "meses de backlog de Airbus"])
def test_months_is_not_a_content_question_v2(text):
    assert row_of(q(text), convo(valor(measures=[{"key": "Current FY Backlog"}]))) != "months"


def test_months_only_for_the_backlog_the_catalog_has_months_for():
    assert recognize_followup(q("¿en meses?"), convo(valor(measures=[{"key": "Total Backlog"}]))) is None
    assert recognize_followup(q("¿en meses?"), convo(valor())) is None


def test_metric_swap_forms():
    st = convo(valor())
    for text, key in (
        ("¿y el B2B?", "B2B"),
        ("¿y el margen?", "CCI%"),
        ("¿y en Sales?", "Sales"),
        ("y en términos de margen", "CCI%"),
    ):
        p = ops_of(q(text, m_metric("m1", text.split()[-1], key)), st)
        assert (
            [o.op for o in p.ops] == ["replace_measure"] and p.ops[0].new.key == key and p.ops[0].old is None
        )


def test_metric_swap_keeps_the_ranking_and_changes_only_the_measure():
    st = convo(ranking_by_client())
    out = after(st, ops_of(q("¿y el margen?", m_metric("m1", "margen", "CCI%")), st))
    s, s0 = S(out), S(st.focus.query)
    assert (s.group_by, s.limit, s.perimeter) == (s0.group_by, s0.limit, s0.perimeter)
    assert {m.key for m in s.measures} == {"CCI%"} and s.order.by.key == "CCI%" and s.order.by.vs.form == "pp"


def test_metric_swap_is_not_taken_when_it_would_do_more_or_nothing():
    st = convo(valor())
    assert (
        recognize_followup(q("¿y el Revenue?", m_metric("m1", "Revenue", "Revenue")), st) is None
    )  # the same measure
    mixed = q("¿y el B2B de AG?", m_metric("m1", "B2B", "B2B"), m_block("m2", "AG", "AG"))
    assert (
        recognize_followup(mixed, st) is None
    )  # a metric AND a perimeter: two changes, the translator decides
    assert recognize_followup(q("¿y el B2B del año pasado?", m_metric("m1", "B2B", "B2B")), st) is None


def test_compare_with_builds_a_two_sided_comparison():
    st = convo(valor(filt(CLIENT, "AIRBUS")))
    r = recognize_followup(q("compáralo con MedTech", m_client("m1", "MedTech", "MEDTECH")), st)
    assert r.row == "compare" and r.plan.ops[0].op == "compare_with"
    atoms = {"m1": atom_of(None, filt(CLIENT, "MEDTECH"), f"filter:{CLIENT}")}
    s = S(after(st, r.plan, atoms=atoms))
    assert s.output == "comparar" and s.measures == S(st.focus.query).measures
    assert s.sides.perimeters[0].values == ("AIRBUS",) and s.sides.perimeters[1].values == ("MEDTECH",)
    assert (
        recognize_followup(
            q("compáralo con MedTech", m_client("m1", "MedTech", "MEDTECH")), convo(valor({"op": "all"}))
        )
        is None
    )


def test_which_of_two_over_a_comparison_moves_the_winner():
    cmp_q = parse_turn_plan({"type": "query", "steps": [{"id": "s1", "output": "comparar", "measures": [REV_PLAN_ABS],
        "sides": {"perimeters": [filt("Cluster", "Pharma"), filt("Cluster", "Retail")], "winner": "none"}}]})  # fmt: skip
    st = convo(cmp_q)
    p = ops_of(q("¿cuál de los dos va peor?"), st)
    assert p.ops[0].order.dir == "asc"
    assert S(after(st, p)).sides.winner == "min"
    assert S(after(st, ops_of(q("¿cuál de los dos va mejor?"), st))).sides.winner == "max"


def test_which_of_two_after_two_single_answers_is_their_comparison():
    one = lambda c: valor(filt(CLIENT, c))  # noqa: E731
    r = recognize_followup(q("¿cuál de los dos va peor?"), convo(one("A"), one("B")))
    assert (
        r.row == "which_of_two" and S(r.plan).sides.winner == "min" and len(S(r.plan).sides.perimeters) == 2
    )
    assert recognize_followup(q("¿cuál de los dos va peor?"), convo(one("A"), one("B"), one("C"))) is None


# ================================================================ corrections
def test_no_i_meant_sales_is_c2_3_and_a_correction():
    st = convo(valor({"op": "set", "name": "responsable_block", "member": "JMP"}))
    r = recognize_followup(q("no, quería Sales", m_metric("m1", "Sales", "Sales")), st)
    assert r.plan == design("C2.3") and r.correction is True
    assert [m.key for m in S(after(st, r.plan)).measures] == ["Sales", "Sales"]  # the vs is kept (C2.3)


def test_no_i_meant_mid_market_re_reads_the_mention_c4_2():
    st = convo(valor(filt("Cluster", "Transportation"), measures=[REV]))
    mention = type(m_dim("m1", "Mid Market", "Cluster", "Transportation"))(
        "m1", "dim_value", "Mid Market",
        (m_dim("x", "", "Cluster", "Transportation").candidates[0],
         type(m_dim("x", "", "Cluster", "Transportation").candidates[0])("r2", m_dim("x", "", "MM-Cluster", "Transportation").candidates[0].binding)),
        "r2",
    )  # fmt: skip
    r = recognize_followup(q("no, me refería a Mid Market", mention), st)
    assert r.plan == design("C4.2") and r.correction is True


def test_a_correction_to_the_same_thing_is_nothing():
    st = convo(valor())
    assert recognize_followup(q("no, quería Revenue", m_metric("m1", "Revenue", "Revenue")), st) is None


# ================================================================ «volviendo a lo de antes»
def c3_state():
    top = {"op": "set", "name": "top_client"}
    f1 = bound("valor", measures=[REV, REV_PLAN_ABS], perimeter=top)
    meta = parse_turn_plan(
        {
            "type": "query",
            "steps": [{"id": "s1", "output": "meta", "meta": {"source": "alerts"}, "perimeter": top}],
        }
    )
    f2 = bound("ranking", measures=[REV, REV_PLAN_ABS], perimeter=top, group_by=[{"kind": "dim", "name": "Sub-Ind"}],
               order={"by": REV_PLAN_ABS, "dir": "asc"}, limit=5)  # fmt: skip
    return convo(f1).after_meta(meta).after_patch(design("C3.3"), f2)


def test_c3_back_to_the_data_topic_not_to_the_meta_aside_nor_the_current_one():
    st = c3_state()
    assert [f.query.steps[0].output for f in st.stack] == ["valor"]  # the meta aside never entered the stack
    r = recognize_followup(q("volviendo a lo de antes, ¿y el B2B?", m_metric("m1", "B2B", "B2B")), st)
    assert r.plan.pop == 1 and [o.op for o in r.plan.ops] == ["replace_measure"]
    out = after(st, r.plan)  # applied to F1 (a single value of Top Client), not to the Sub-Ind ranking
    s = S(out)
    assert s.output == "valor" and s.group_by == () and s.perimeter == S(st.stack[-1].query).perimeter
    assert {m.key for m in s.measures} == {"B2B"}
    nxt = st.after_patch(r.plan, out)
    assert (
        nxt.focus.query == out and nxt.stack[-1].query == st.focus.query
    )  # the topic left is one step back: alternate


def test_back_after_an_aside_returns_to_the_data_answer_in_force_m07_t3():
    """v2 qset M07.T3: «por cierto, ¿qué es el GILC?» then «volviendo a lo de antes, ¿y el Sales?» keeps the LS perimeter."""
    st = convo(valor(measures=[REV])).after_meta(
        parse_turn_plan(
            {"type": "query", "steps": [{"id": "s1", "output": "definicion", "definition": {"term": "GILC"}}]}
        )
    )
    r = recognize_followup(q("volviendo a lo de antes, ¿y el Sales?", m_metric("m1", "Sales", "Sales")), st)
    assert r.plan.pop == 0
    out = after(st, r.plan)
    assert S(out).perimeter == S(st.focus.query).perimeter and S(out).measures[0].key == "Sales"
    total = convo(valor({"op": "all"}, measures=[REV])).after_meta(
        parse_turn_plan(
            {
                "type": "query",
                "steps": [
                    {
                        "id": "s1",
                        "output": "sin_fuente",
                        "no_source": {"reason": "topic", "topic": "pipeline"},
                    }
                ],
            }
        )
    )
    r2 = recognize_followup(
        q("volviendo a lo de antes, ¿y el Sales?", m_metric("m1", "Sales", "Sales")), total
    )
    assert S(after(total, r2.plan)).perimeter.op == "all"  # without a perimeter it is the whole close's Sales


def test_back_with_an_empty_stack_asks():
    st = convo(valor())
    r = recognize_followup(q("volviendo a lo de antes, ¿y el B2B?", m_metric("m1", "B2B", "B2B")), st)
    assert (
        r.row == "back"
        and isinstance(r.plan, Query)
        and r.plan.steps[0].output == "aclarar"
        and r.note_es == NO_PREVIOUS_TOPIC
    )


def test_bare_back_shows_the_previous_topic_unchanged():
    st = convo(valor(filt("Sub-CG", "LS")), valor(filt("Sub-CG", "AG")))
    p = ops_of(q("volviendo a lo de antes"), st)
    assert p.pop == 1 and p.ops[0].op == "set_materiality"
    assert after(st, p) == st.stack[-1].query


def test_back_twice_alternates():
    a, b = valor(filt("Sub-CG", "LS")), valor(filt("Sub-CG", "AG"))
    st = convo(a, b)
    p = ops_of(q("volviendo a lo de antes"), st)
    st2 = st.after_patch(p, after(st, p))
    p2 = ops_of(q("volviendo a lo de antes"), st2)
    st3 = st2.after_patch(p2, after(st2, p2))
    assert st3.focus.query == st.focus.query and st3.stack[-1].query == st.stack[0].query


# ================================================================ cross-cutting rules (§4.5)
def test_no_focus_no_patch():
    assert recognize_followup(q("¿y por cliente?", client_axis()), None) is None
    assert recognize_followup(q("¿y por cliente?", client_axis()), ConversationState.new("L1")) is None
    meta_only = ConversationState.new("L1").after_meta(
        parse_turn_plan(
            {"type": "query", "steps": [{"id": "s1", "output": "meta", "meta": {"source": "alerts"}}]}
        )
    )
    assert recognize_followup(q("¿y por cliente?", client_axis()), meta_only) is None


def test_more_than_eight_tokens_is_not_a_short_follow_up():
    long = "¿y por cliente en todos los meses del año de este cierre actual?"
    assert recognize_followup(q(long, client_axis()), convo(valor())) is None


def test_the_back_prefix_does_not_count_towards_the_eight_tokens():
    st = convo(valor(filt("Sub-CG", "LS")), valor(filt("Sub-CG", "AG")))
    assert recognize_followup(q("volviendo a lo de antes, ¿y por cliente?", client_axis()), st) is not None


@pytest.mark.parametrize("kind", ["glossary", "no_source_topic", "refusal_cue", "time"])
def test_mentions_a_patch_is_not_made_of_send_it_to_the_translator(kind):
    from tests.consulta.v4.state.helpers import Bd, Mn, Rd

    odd = Mn("m2", kind, "pipeline", (Rd("r1", Bd("glossary")),))
    assert recognize_followup(q("¿y por cliente?", client_axis(), odd), convo(valor())) is None


def test_it_never_guesses_between_two_readings():
    """Two recognisers that read the question differently -> None (§4.5: «si hay dos lecturas, devuelven None»)."""
    from app.agents.consulta.v4.state import patches as P

    st = convo(valor())
    a, b = ops_of(q("¿y por cliente?", client_axis()), st), ops_of(q("¿y el año pasado?"), st)
    both = [lambda c: P.Recognized("a", a), lambda c: P.Recognized("b", b)]
    orig = P._RECOGNISERS
    P._RECOGNISERS = tuple(both)
    try:
        assert recognize_followup(q("¿y por cliente?", client_axis()), st) is None
    finally:
        P._RECOGNISERS = orig


def test_every_recognised_patch_passes_qv27_with_the_hook_on_the_design_conversations():
    from app.agents.consulta.v4.qpl.patch import patch_hook

    st = convo(valor())
    p = ops_of(q("¿y por cliente?", client_axis()), st)
    ctx = ValidationContext(focus=st.focus.query, apply_patch=patch_hook(state=st))
    assert validate(p, CAT, ctx) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("¿Y el año pasado?", True), ("¿y por cliente?", True), ("quítame las pequeñas cuentas", True),
        ("el tercero", True), ("¿en meses?", True), ("sin pequeñas cuentas", True), ("desglósalo por clientes", True),
        ("Revenue de LS", False), ("¿Cómo va Airbus frente al plan?", False), ("¿qué es el GILC?", False), ("", False),
        ("¿en porcentaje?", True), ("¿y en %?", True), ("¿y el cumplimiento?", True),
    ],
)  # fmt: skip
def test_bare_follow_ups_as_the_first_turn_are_asked_about(text, expected):
    """v2 S267 / S259: a follow-up shape with no previous answer is asked about, never answered as another period."""
    assert is_bare_follow_up(text) is expected


def test_norm():
    assert norm("¿Y el AÑO pasado?") == "y el ano pasado"
    assert norm("Quítame, las  pequeñas cuentas.") == "quitame las pequenas cuentas"
