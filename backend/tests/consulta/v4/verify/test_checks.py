"""One accept and one reject per VC (design 18 §8.2). Each reject names the check and the code it must raise."""

from __future__ import annotations

import dataclasses as dc

from app.agents.consulta.v4.qpl import MentionInfo, ValidationContext, parse_turn_plan
from app.agents.consulta.v4.verify import CHECKS, run_checks, status_by_check
from app.agents.consulta.v4.verify.checks import (
    vc01,
    vc02,
    vc03,
    vc04,
    vc05,
    vc06,
    vc07,
    vc08,
    vc09,
    vc10,
    vc11,
    vc12,
    vc13,
    vc14,
)  # fmt: skip
from tests.consulta.v4.verify._fakes import (
    FOOTER,
    Comp,
    Env,
    Excl,
    Fact,
    Row,
    StepRes,
    codes,
    query,
    rev_fact,
    step,
)  # fmt: skip

CLIENT = "Master Client Level 1 Name"


def test_registry_is_exactly_vc01_to_vc15_with_the_designed_classes():
    assert list(CHECKS) == [f"VC-{i:02d}" for i in range(1, 18)]  # VC-17: a named constraint dropped (golden G09)
    assert {k for k, (c, _) in CHECKS.items() if c == "soft"} == {"VC-11", "VC-12"}


def test_happy_path_passes_every_check():
    f = run_checks(Env().input())
    assert f == [] and set(status_by_check(f).values()) == {"pass"}


# ------------------------------------------------------------------ VC-01
def test_vc01_rejects_a_number_without_fact():
    e = Env(answer_md=f"Revenue cerró **75.000,00 k$**.\n\n{FOOTER}")
    assert "number_without_fact" in codes(vc01(e.input()))


def test_vc01_rejects_fact_without_requests_and_other_load():
    f = rev_fact()
    f.provenance.request_hashes = ()
    assert "fact_without_requests" in codes(vc01(Env(facts=(f,)).input()))
    assert "fact_other_load" in codes(vc01(Env(load_id="L2").input()))


def test_vc01_rejects_unknown_component_and_accepts_a_known_one():
    md = f'Revenue cerró **68.491,32 k$**.\n\n```ui\n{{"id": "kp_1"}}\n```\n\n{FOOTER}'
    assert "unknown_component" in codes(vc01(Env(answer_md=md).input()))
    assert vc01(Env(answer_md=md, doc={"components": (Comp("kp_1"),)}).input()) == []


def test_vc01_component_numbers_must_be_facts():
    ok = Env(components={"kp_1": {"id": "kp_1", "value": 68491.32, "display": "68.491,32 k$", "rank": 1}})
    assert vc01(ok.input()) == []
    bad = Env(components={"kp_1": {"id": "kp_1", "value": 70000.0}})
    assert "component_number_without_fact" in codes(vc01(bad.input()))


def test_vc01_ignores_numbers_in_labels_footer_and_list_marks():
    f2 = Fact("f2", "3M ESPAÑA", "Revenue", 10.5, "k$", "10,50 k$")
    md = f"1. **3M ESPAÑA**: **10,50 k$**\n\n{FOOTER}"
    assert vc01(Env(facts=(f2,), answer_md=md).input()) == []


# ------------------------------------------------------------------ VC-02
def test_vc02_rejects_wrong_unit_in_text_and_in_fact():
    e = Env(answer_md=f"Revenue cerró **68.491,32 k€**.\n\n{FOOTER}")
    assert "unit_mismatch" in codes(vc02(e.input()))
    bad = Fact("f1", "Revenue", "Revenue", 68491.32, "k€", "68.491,32 k€")
    assert "unit_not_the_measures" in codes(vc02(Env(facts=(bad,)).input()))


def test_vc02_rejects_missing_unit_and_currency_mix_sentence():
    assert "unit_missing" in codes(vc02(Env(answer_md=f"Revenue cerró **68.491,32**.\n\n{FOOTER}").input()))
    eur = Fact("f2", "Restated", "Revenue Restated", 68408.02, "k€", "68.408,02 k€")
    md = f"La suma de 68.491,32 k$ y 68.408,02 k€ es enorme.\n\n{FOOTER}"
    assert "currency_mix_sentence" in codes(vc02(Env(facts=(rev_fact(), eur), answer_md=md).input()))
    side = "Revenue 68.491,32 k$ y Restated 68.408,02 k€, por separado.\n\n" + FOOTER
    assert "currency_mix_sentence" not in codes(vc02(Env(facts=(rev_fact(), eur), answer_md=side).input()))


def test_vc02_does_not_flag_a_ratio_of_ratios_that_reads_both_currencies():
    f = Fact("f1", "CCI% B/(W) LFY", "CCI% B/(W) LFY", -2.51, "pp", "−2,51 pp")
    plan = query(step(measures=[{"key": "CCI%", "vs": {"base": "lfy", "form": "pp"}}]))
    assert vc02(Env(plan=plan, facts=(f,), answer_md=f"Cerró en **−2,51 pp**.\n\n{FOOTER}").input()) == []


def test_vc02_accepts_percent_and_pp_units():
    f = Fact("f1", "CCI%", "CCI%", 35.05, "%", "35,05 %")
    assert (
        vc02(
            Env(
                plan=query(step(measures=[{"key": "CCI%"}])),
                facts=(f,),
                answer_md=f"CCI% **35,05 %**.\n\n{FOOTER}",
            ).input()
        )
        == []
    )


def test_no_catalog_AMOUNT_mixes_k_dollar_and_k_euro_leaves():
    """Guard against a false VC-02: ratios of ratios (CCI% B/(W) LFY) legitimately read both currencies, so VC-02 only
    inspects amounts; no amount in the catalog may mix them."""
    from tests.consulta.v4.verify._fakes import CAT

    mixed = []
    for k in CAT.units:
        try:
            us = {CAT.measure_unit(x) for x in CAT.leaves(k)} & {"k$", "k€"}
        except Exception:  # noqa: BLE001
            continue
        if len(us) > 1 and CAT.measure_unit(k) in ("k$", "k€"):
            mixed.append(k)
    assert mixed == []


# ------------------------------------------------------------------ VC-03 / VC-04
def _mention_env(plan, *ms):
    return Env(
        plan=plan,
        ctx=ValidationContext(level="bound", mentions={m.id: m for m in ms}, provenance=frozenset()),
    )


def test_vc03_accepts_consumed_and_rejects_dropped_mention():
    c1 = MentionInfo("m1", "client", "AIRBUS", family=CLIENT)
    c2 = MentionInfo("m2", "client", "AMADEUS", family=CLIENT)
    plan = query(step(perimeter={"op": "mention", "id": "m1"}))
    assert vc03(_mention_env(plan, c1).input()) == []
    assert codes(vc03(_mention_env(plan, c1, c2).input())) == ["QV-05"]  # v2 "filter dropped in silence"


def test_vc03_a_count_question_answered_with_a_ranking_is_rejected():
    cnt = MentionInfo("m1", "output", "conteo", label="cuántos")
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": CLIENT}]))
    assert codes(vc03(_mention_env(plan, cnt).input())) == ["QV-05"]
    ok = query(step(output="conteo", population={"kind": "dim", "name": CLIENT}))
    assert vc03(_mention_env(ok, cnt).input()) == []


def test_vc04_rejects_a_filter_without_origin_and_accepts_one_with_it():
    plan = query(step(perimeter={"op": "filter", "dim": "Sub-CG", "values": ["Top Client"]}))
    bad = Env(plan=plan, ctx=ValidationContext(level="bound", provenance=frozenset({"filter:Sub-CG=LS"})))
    assert codes(vc04(bad.input())) == ["QV-06"]
    ok = Env(
        plan=plan, ctx=ValidationContext(level="bound", provenance=frozenset({"filter:Sub-CG=Top Client"}))
    )
    assert vc04(ok.input()) == []


def test_vc04_cannot_prove_provenance_it_was_not_given():
    plan = query(step(perimeter={"op": "set", "name": "small_accounts"}))
    assert "provenance_not_provided" in codes(vc04(Env(plan=plan).input()))


def test_vc04_sides_of_a_comparison_in_the_same_family():
    es = MentionInfo("m1", "dim_value", "Spain", family="Country/ Location")
    pt = MentionInfo("m2", "dim_value", "Portugal", family="Sub-CG")
    sides = {"perimeters": [{"op": "mention", "id": "m1"}, {"op": "mention", "id": "m2"}], "winner": "max"}
    plan = query(step(output="comparar", sides=sides))
    assert "QV-14" in codes(vc04(_mention_env(plan, es, pt).input()))
    pt_ok = dc.replace(pt, family="Country/ Location")
    assert vc04(_mention_env(plan, es, pt_ok).input()) == []


# ------------------------------------------------------------------ VC-05
def _rank_env(shown=2, total=5, md_extra="", cond=True):
    fs = tuple(
        Fact(f"f{i}", f"C{i}", "Revenue", 10.0 * i, "k$", f"{10 * i},00 k$") for i in range(1, shown + 1)
    )
    cond_d = {"op": "cmp", "measure": {"key": "Revenue"}, "cmp": ">", "threshold": {"value": 0, "unit": "k$"}}
    plan = query(
        step(
            output="ranking",
            group_by=[{"kind": "dim", "name": CLIENT}],
            **({"condition": cond_d} if cond else {}),
        )
    )
    rows = tuple(Row(f.label, {"Revenue": f.value}) for f in fs)
    sr = StepRes(
        output="ranking",
        facts=fs,
        rows=rows,
        rows_total=total,
        matched_total=total,
        order_key="Revenue",
        order_dir="asc",
    )
    md = (
        "\n".join(f"{i}. **{f.label}**: **{f.display}**" for i, f in enumerate(fs, 1))
        + md_extra
        + "\n\n"
        + FOOTER
    )
    return Env(plan=plan, facts=fs, steps=(sr,), answer_md=md)


def test_vc05_condition_ranking_truncated_without_figure_is_rejected():
    assert "truncated_without_figure" in codes(vc05(_rank_env().input()))
    assert vc05(_rank_env(md_extra="\ny 3 más").input()) == []
    assert vc05(_rank_env(shown=5, total=5).input()) == []


def test_vc05_missing_measure_is_rejected():
    plan = query(step(measures=[{"key": "Revenue"}, {"key": "Sales"}]))
    assert "measure_missing" in codes(vc05(Env(plan=plan).input()))
    sales = Fact("f2", "Sales", "Sales", 31116.94, "k$", "31.116,94 k$")
    md = f"Revenue **68.491,32 k$**, Sales **31.116,94 k$**.\n\n{FOOTER}"
    assert vc05(Env(plan=plan, facts=(rev_fact(), sales), answer_md=md).input()) == []


def test_vc05_comparison_side_without_all_measures_is_rejected():
    sides = {"perimeters": [{"op": "all"}, {"op": "all"}]}
    plan = query(step(output="comparar", sides=sides))
    sr = StepRes(
        output="comparar",
        facts=(rev_fact(),),
        data={"matrix": {"A": {"Revenue": "f1"}, "B": {"Revenue": None}}},
    )
    assert "side_measure_missing" in codes(vc05(Env(plan=plan, steps=(sr,)).input()))
    sr_ok = StepRes(
        output="comparar",
        facts=(rev_fact(),),
        data={"matrix": {"A": {"Revenue": "f1"}, "B": {"Revenue": "f1"}}},
    )
    assert vc05(Env(plan=plan, steps=(sr_ok,)).input()) == []


def test_vc05_composition_must_list_all_rows_and_the_rest():
    g = [{"kind": "dim", "name": "Sub-CG"}]
    plan = query(step(output="composicion", group_by=g))
    fs = (rev_fact(),)
    rows = tuple(Row(f"G{i}", {"Revenue": 1.0}) for i in range(3))
    sr = StepRes(output="composicion", facts=fs, rows=rows, rows_total=3, order_key=None)
    md = "Revenue **68.491,32 k$**: G0, G1, G2\n\n" + FOOTER
    assert vc05(Env(plan=plan, steps=(sr,), answer_md=md).input()) == []
    short = dc.replace(sr, rows=rows[:2])
    sr3 = dc.replace(short, rows_total=3)
    assert "composition_incomplete" in codes(vc05(Env(plan=plan, steps=(sr3,), answer_md=md).input()))


def test_vc05_composition_of_mixed_signs_lists_the_rows_that_weigh_most_not_the_first_of_the_engine_order():
    """K48#2: 20 groups in the engine's signed order; the constructor lists the 15 largest by size, so the 5 smallest
    (which come first in the engine order here) are in the rest, not on the page."""
    g = [{"kind": "dim", "name": "Sub-CG"}]
    plan = query(step(output="composicion", group_by=g))
    names = [f"Grupo{chr(65 + i)}" for i in range(20)]
    rows = tuple(Row(n, {"Revenue": float(i - 5)}) for i, n in enumerate(names))  # signed ascending
    sr = StepRes(output="composicion", facts=(rev_fact(),), rows=rows, rows_total=20, order_key=None)
    biggest = sorted(names, key=lambda n: -abs(float(names.index(n) - 5)))[:15]
    md = "Revenue **68.491,32 k$**: " + ", ".join(biggest) + ", resto\n\n" + FOOTER
    assert vc05(Env(plan=plan, steps=(sr,), answer_md=md).input()) == []
    md_short = "Revenue **68.491,32 k$**: " + ", ".join(biggest[:10]) + ", resto\n\n" + FOOTER
    assert "composition_incomplete" in codes(vc05(Env(plan=plan, steps=(sr,), answer_md=md_short).input()))


# ------------------------------------------------------------------ VC-06
def _id_env(output, data, measures=None, **sr_kw):
    m = measures or [{"key": "Revenue", "vs": {"base": "plan", "form": "abs"}}]
    plan = query(step(output=output, measures=m, group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    return Env(plan=plan, steps=(StepRes(output=output, data=data, **sr_kw),))


def test_vc06_bridge_composition_contribution_identities():
    assert vc06(_id_env("puente", {"start": 100.0, "steps": [-10.0, 5.0], "end": 95.0}).input()) == []
    assert "identity_bridge" in codes(
        vc06(_id_env("puente", {"start": 100.0, "steps": [-10.0, 5.0], "end": 90.0}).input())
    )
    ok = _id_env("composicion", {"rows": [60.0, 30.0], "rest": 10.0, "total": 100.0}, [{"key": "Revenue"}])
    assert vc06(ok.input()) == []
    bad = _id_env("composicion", {"rows": [60.0, 30.0], "rest": 5.0, "total": 100.0}, [{"key": "Revenue"}])
    assert "identity_composition" in codes(vc06(bad.input()))
    pp = [{"key": "CCI%", "vs": {"base": "plan", "form": "pp"}}]
    c = {"contributions": [{"label": "A", "c": 0.01}, {"label": "B", "c": 0.02}], "delta": 0.03}
    assert vc06(_id_env("contribucion", c, pp).input()) == []
    assert "identity_contribution" in codes(vc06(_id_env("contribucion", {**c, "delta": 0.05}, pp).input()))


def test_vc06_count_and_order_identities():
    assert vc06(_id_env("conteo", {"listed": 3, "recount": 5}, matched_total=5).input()) == []
    assert "identity_count_recount" in codes(
        vc06(_id_env("conteo", {"listed": 3, "recount": 6}, matched_total=5).input())
    )
    assert "identity_count_listed" in codes(vc06(_id_env("conteo", {"listed": 7}, matched_total=5).input()))
    rows = (Row("A", {"Revenue": 5.0}), Row("B", {"Revenue": 9.0}))
    ok = _id_env("ranking", {}, [{"key": "Revenue"}], rows=rows, order_key="Revenue", order_dir="asc")
    assert vc06(ok.input()) == []
    bad = _id_env("ranking", {}, [{"key": "Revenue"}], rows=rows, order_key="Revenue", order_dir="desc")
    assert "identity_order" in codes(vc06(bad.input()))


# ------------------------------------------------------------------ VC-07
def _claim_env(md_lab="A"):
    rows = (Row("A", {"Revenue": 9.0}), Row("B", {"Revenue": 5.0}))
    fs = (Fact("f1", "A", "Revenue", 9.0, "k$", "9,00 k$"), Fact("f2", "B", "Revenue", 5.0, "k$", "5,00 k$"))
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": CLIENT}]))
    sr = StepRes(output="ranking", facts=fs, rows=rows, rows_total=2, order_key="Revenue", order_dir="desc")
    return Env(
        plan=plan,
        facts=fs,
        steps=(sr,),
        answer_md=f"**{md_lab}** lidera con **9,00 k$**; **B** cierra la lista con **5,00 k$**.\n\n{FOOTER}",
    )


def test_vc07_claims_must_match_the_extreme_row():
    assert vc07(_claim_env().input()) == []
    assert "claim_not_extreme" in codes(vc07(_claim_env("B").input()))


# ------------------------------------------------------------------ VC-08
def test_vc08_negation_without_hn_rule_is_rejected():
    e = Env(answer_md=f"El paquete no trae el recuento. Revenue cerró **68.491,32 k$**.\n\n{FOOTER}")
    assert "denies_existing_data" in codes(vc08(e.input()))
    assert vc08(Env().input()) == []


def test_vc08_sin_fuente_needs_a_proven_rule():
    plan = query(step(output="sin_fuente", measures=[], no_source={"reason": "topic", "topic": "pipeline"}))
    ok = Env(
        plan=plan,
        facts=(),
        steps=(StepRes(output="sin_fuente", no_source_rule="HN-1"),),
        answer_md="Sin fuente para pipeline.",
    )
    assert vc08(ok.input()) == []
    norule = dc.replace(ok, steps=(StepRes(output="sin_fuente", no_source_rule=None),))
    assert "sin_fuente_without_rule" in codes(vc08(norule.input()))
    unproven = query(step(output="sin_fuente", measures=[], no_source={"reason": "entity", "mention": "m1"}))
    ctx = ValidationContext(level="bound", mentions={"m1": MentionInfo("m1", "client", "Not Assigned")})
    e = Env(
        plan=unproven,
        ctx=ctx,
        facts=(),
        steps=(StepRes(output="sin_fuente", no_source_rule="HN-4"),),
        answer_md="No encuentro.",
    )
    assert "QV-22" in codes(vc08(e.input()))  # "no hay filas sin asignar" is forbidden by construction


# ------------------------------------------------------------------ VC-09
def test_vc09_hygiene():
    assert vc09(Env().input()) == []
    for bad in ("<spp_data>x</spp_data>", "mira ⟦f1⟧", "según m3 y n1", "Eres un asistente", '{"a": 1}'):
        e = Env(answer_md=f"Revenue **68.491,32 k$** {bad}\n\n{FOOTER}")
        assert codes(vc09(e.input())), bad


# ------------------------------------------------------------------ VC-10
def _patch(*ops):
    return parse_turn_plan({"type": "patch", "ops": list(ops)})


def test_vc10_untouched_slots_must_be_kept():
    g = [{"kind": "dim", "name": "Sub-CG"}]
    focus = query(step(output="ranking", group_by=g, perimeter={"op": "set", "name": "small_accounts"}))
    patch = _patch({"op": "set_measures", "measures": [{"key": "Sales"}]})
    executed = query(
        step(
            output="ranking",
            measures=[{"key": "Sales"}],
            group_by=g,
            perimeter={"op": "set", "name": "small_accounts"},
        )
    )
    ctx = ValidationContext(level="bound", focus=focus)
    assert vc10(Env(plan=executed, ctx=ctx, patch=patch).input()) == []
    dropped = query(step(output="ranking", measures=[{"key": "Sales"}], group_by=g))  # perimeter lost
    assert codes(vc10(Env(plan=dropped, ctx=ctx, patch=patch).input())) == ["slot_changed"]


def test_vc10_no_patch_no_finding():
    assert vc10(Env().input()) == []


# ------------------------------------------------------------------ VC-11 (annotates, never rejects)
class _Ranges:
    def __init__(self, rg):
        self.rg = rg

    def range_of(self, measure, level):
        return self.rg


def _ranking_with(value, flags=()):
    from app.agents.consulta.v4.verify._contract import Range

    f = Fact("f1", "GRIFOLS", "B2B", value, "%", f"{value:.2f} %".replace(".", ","), flags=flags)
    plan = query(
        step(output="ranking", measures=[{"key": "B2B"}], group_by=[{"kind": "dim", "name": CLIENT}])
    )
    sr = StepRes(
        output="ranking",
        facts=(f,),
        rows=(Row("GRIFOLS", {"B2B": value}),),
        rows_total=50,
        order_key="B2B",
        order_dir="desc",
    )
    md = f"**GRIFOLS** lidera con **{f.display}**.\n\n{FOOTER}"
    return Env(
        plan=plan, facts=(f,), steps=(sr,), answer_md=md, ranges=_Ranges(Range(0.0, 400.0, 1.0, 300.0, 50))
    )


def test_vc11_annotates_an_out_of_range_headline_and_does_not_reject():
    e = _ranking_with(2221.14)
    fs = vc11(e.input())
    assert [f.kind for f in fs] == ["annotate"] and "atípico" in fs[0].caveat
    assert not [f for f in run_checks(e.input()) if f.kind == "fail"]


def test_vc11_marked_or_in_range_values_get_no_note_and_entity_lookups_are_exempt():
    assert vc11(_ranking_with(2221.14, flags=("n/s",)).input()) == []
    assert vc11(_ranking_with(120.0).input()) == []
    lookup = _ranking_with(2221.14)
    lookup.plan = query(step(measures=[{"key": "B2B"}], perimeter={"op": "set", "name": "top_client"}))
    assert vc11(lookup.input()) == []


def test_vc11_subset_larger_than_total_is_annotated():
    f = Fact("f1", "X", "Revenue", 120.0, "k$", "120,00 k$")
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": "Sub-CG"}]))
    sr = StepRes(
        output="ranking",
        facts=(f,),
        rows=(Row("X", {"Revenue": 120.0}),),
        totals={"Revenue": 100.0},
        rows_total=1,
        order_key="Revenue",
        order_dir="desc",
    )
    e = Env(plan=plan, facts=(f,), steps=(sr,), answer_md=f"**X**: **120,00 k$**\n\n{FOOTER}")
    assert [x.kind for x in vc11(e.input())] == ["annotate"]


# ------------------------------------------------------------------ VC-12
def test_vc12_adds_the_exclusion_note_with_the_count_and_never_rejects():
    sr = StepRes(facts=(rev_fact(),), excluded=(Excl("base", 4),))
    fs = vc12(Env(steps=(sr,)).input())
    assert fs[0].kind == "annotate" and "4" in fs[0].caveat
    assert vc12(Env(steps=(sr,), doc={"caveats": ("Excluidas 4 filas por base.",)}).input()) == []


# ------------------------------------------------------------------ VC-13
def test_vc13_dominant_node_warning_is_required():
    pp = [{"key": "CCI%", "vs": {"base": "plan", "form": "pp"}}]
    data = {
        "contributions": [
            {"label": "Pequeñas cuentas", "c": -0.02, "realized": False},
            {"label": "B", "c": -0.005},
        ],
        "delta": -0.025,
    }
    assert codes(vc13(_id_env("contribucion", data, pp).input())) == ["dominant_node_unwarned"]
    e = _id_env("contribucion", data, pp)
    e.doc = {"caveats": ("Pequeñas cuentas explica el 80 % de la desviación (no realizado).",)}
    assert vc13(e.input()) == []
    small = {"contributions": [{"label": "A", "c": 0.01}, {"label": "B", "c": 0.015}], "delta": 0.04}
    assert vc13(_id_env("contribucion", small, pp).input()) == []


def test_a_crashing_check_fails_closed():
    e = Env()
    e.ctx = None  # vc03 will raise on ctx access
    fs = run_checks(e.input(), only=["VC-03"])
    assert codes(fs) == ["verifier_error"] and fs[0].bug


# ------------------------------------------------------------------ VC-14 (first-gate F9)
def _rank14_env(rows, total, **kw):
    sr = StepRes(
        output="ranking", facts=(rev_fact(),), rows=tuple(rows), rows_total=total, order_key="m1", **kw
    )
    plan = query(step(output="ranking", group_by=[{"kind": "dim", "name": "Master Client Level 1 Name"}]))
    return Env(plan=plan, steps=(sr,))


def test_vc14_empty_ranking_is_rejected_and_a_real_one_is_not():
    """S120: grouping by Customer Name gave «0 Customer Name con mayor Missing Revenues» and it verified."""
    assert codes(vc14(_rank14_env([], 0).input())) == ["empty_result"]
    assert vc14(_rank14_env([Row("A", {"m1": 5.0}), Row("B", {"m1": 3.0})], 2).input()) == []


def test_vc14_a_ranking_of_only_zeros_orders_nothing():
    zeros = [Row("A", {"m1": 0.0}), Row("B", {"m1": 0.0})]
    assert codes(vc14(_rank14_env(zeros, 2).input())) == ["all_zero_ranking"]
    assert vc14(_rank14_env([Row("A", {"m1": 0.0})], 1).input()) == []  # one client at zero is odd-but-true


def test_vc14_a_count_of_nothing_is_rejected_but_zero_matches_of_something_verify():
    plan = query(step(output="conteo", population={"kind": "dim", "name": "Master Client Level 1 Name"}))
    nothing = Env(
        plan=plan, steps=(StepRes(output="conteo", facts=(rev_fact(),), universe_total=0, matched_total=0),)
    )
    assert codes(vc14(nothing.input())) == ["empty_universe"]
    some = Env(
        plan=plan, steps=(StepRes(output="conteo", facts=(rev_fact(),), universe_total=377, matched_total=0),)
    )
    assert vc14(some.input()) == []


def _drivers(**over):
    d = {
        "delta": -100.0, "unit": "k$",
        "contributions": [{"label": "A", "c": -60.0}, {"label": "B", "c": -30.0}, {"label": "C", "c": -10.0}],
        "ci": {"gap": -20.0, "volume": -15.0, "rate": -5.0},
        "mix": {"delta": -0.012, "rate": -0.008, "mix": -0.004},
        "parts_display": [-60.0, -30.0, -10.0],
    }  # fmt: skip
    d.update(over)
    return _id_env("drivers", d)


def test_vc06_drivers_identities_accept_and_reject():
    assert vc06(_drivers().input()) == []
    cases = {
        "identity_drivers_groups": {"delta": -90.0},
        "identity_drivers_ci": {"ci": {"gap": -20.0, "volume": -15.0, "rate": -9.0}},
        "identity_drivers_mix": {"mix": {"delta": -0.012, "rate": -0.008, "mix": 0.004}},
        "identity_drivers_display": {"parts_display": [-60.0, -30.0, -9.0]},
    }
    for code, over in cases.items():
        e = _drivers(**over)
        assert code in codes(vc06(e.input())), code
    # a percentage-point gap is read on screen in pp (x100): parts in pp close to the gap at 2 decimals
    pp = _drivers(
        unit="pp", delta=-0.0123, contributions=[{"label": "A", "c": -0.0123}], parts_display=[-1.23]
    )
    assert "identity_drivers_display" not in codes(vc06(pp.input()))


def test_vc14_a_ranking_by_the_dimension_the_perimeter_already_pins_is_a_plan_fault():
    """qset2 S122: «qué cuenta de Top Client…» read as a ranking of Sub-CG inside the Sub-CG Top Client = «1 Sub-CG»."""
    rows = (Row("Top Client", {"m1": 5.0}),)

    def env(perimeter, axis):
        sr = StepRes(output="ranking", facts=(rev_fact(),), rows=rows, rows_total=1, order_key="m1")
        return Env(plan=query(step(output="ranking", group_by=[{"kind": "dim", "name": axis}], perimeter=perimeter)), steps=(sr,))

    pinned = {"op": "filter", "dim": "Sub-CG", "values": ["LS"]}
    assert codes(vc14(env(pinned, "Sub-CG").input())) == ["group_axis_pinned"]
    assert codes(vc14(env({"op": "set", "name": "top_client"}, "Sub-CG").input())) == ["group_axis_pinned"]
    assert vc14(env(pinned, "Master Client Level 1 Name").input()) == []  # another axis: one client is just one client
