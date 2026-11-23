"""Output constructors on the synthetic Book1 (hand-computed figures, see execute/test_executor.py): sentences are
template ids + fact ids, every fact has provenance, exact identities hold at displayed precision, nothing is cut
without a count, and the assembled `AnswerDoc` is deterministic."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.v4.answer.doc import AnswerDoc, build_answer_doc
from app.agents.consulta.v4.outputs import NotImplementedOutput, OutputContext, build_output
from app.analysis.display_precision import at_display
from tests.consulta.v4.exec_support import CLIENT, VS, answer, flt, query, run, step, synthetic_repo

REPO = synthetic_repo()
REV = {"key": "Revenue"}
REV_PLAN = {"key": "Revenue", "vs": VS("plan", "abs")}
REV_PLAN_PCT = {"key": "Revenue", "vs": VS("plan", "pct")}
SUBCG = [{"kind": "dim", "name": "Sub-CG"}]


def facts_by_id(od):
    return {f.id: f for f in od.facts}


def slots_text(od, slots):
    f = facts_by_id(od)
    return {k: (f[v].display if v in f else od.labels.get(v, v)) for k, v in slots.items()}


def slot_text(od, sentence):
    return slots_text(od, sentence.slots)


def number(display: str) -> float:
    return float(re.sub(r"[^\d,\-−+]", "", display).replace("−", "-").replace(",", "."))


# ---------------------------------------------------------------- generic invariants over every constructor
PLANS = {
    "valor": query(step(measures=[REV, REV_PLAN, REV_PLAN_PCT, {"key": "B2B"}])),
    "ranking": query(step(output="ranking", measures=[REV_PLAN], group_by=SUBCG)),
    "ranking_multi": query(step(output="ranking", measures=[REV, {"key": "CCI%"}], group_by=SUBCG, limit=2, order={"by": REV, "dir": "desc"})),
    "conteo": query(step(output="conteo", population={"kind": "dim", "name": "Sub-CG"},
                         condition={"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": 600.0, "unit": "k$"}})),  # fmt: skip
    "composicion": query(step(output="composicion", measures=[REV], group_by=SUBCG)),
    "comparar": query(step(output="comparar", measures=[REV, REV_PLAN], sides={"perimeters": [flt("Sub-CG", "LS"), flt("Sub-CG", "I&S"), flt("Sub-CG", "Top Client")], "winner": "max"})),  # fmt: skip
    "puente": query(step(output="puente", measures=[REV_PLAN], group_by=SUBCG)),
    "contribucion": query(step(output="contribucion", measures=[{"key": "CCI%", "vs": VS("plan", "pp")}], group_by=SUBCG, limit=2)),
    "drivers": query(step(output="drivers", measures=[{"key": "CCI%", "vs": VS("plan", "pp")}], perimeter=flt("Sub-CG", "LS"))),
    "drivers_amount": query(step(output="drivers", measures=[REV_PLAN_PCT])),
    "contribucion_pct": query(step(output="contribucion", measures=[REV_PLAN_PCT], group_by=SUBCG, limit=2)),
}  # fmt: skip


@pytest.fixture(scope="module", params=list(PLANS))
def od(request):
    return answer(REPO, PLANS[request.param])[0]


def test_every_fact_has_a_provenance_and_a_formula(od):
    assert od.facts
    for f in od.facts:
        assert f.provenance.load_id == REPO.current_load_id()
        assert f.provenance.request_hashes and len(f.provenance.request_hashes) == len(
            f.provenance.term_signs
        )
        assert f.provenance.row_types and f.formula and f.display


def test_slots_point_at_facts_labels_or_fixed_text_never_inline_figures(od):
    ids, lab = {f.id for f in od.facts}, set(od.labels)
    for s in (od.headline, *od.body):
        for k, v in s.slots.items():
            if k.startswith("F_") or k in ("N", "M"):
                assert v in ids or v == "n/s", (s.template, k, v)  # a figure only enters through a fact id
            if v in lab:
                assert od.labels[v]
            assert not re.fullmatch(r"-?[\d.,]+", v), (s.template, k, v)


def test_fact_ids_are_sequential_and_unique(od):
    assert [f.id for f in od.facts] == [f"F{i}" for i in range(1, len(od.facts) + 1)]


def test_component_bodies_only_cite_facts(od):
    ids = {f.id for f in od.facts}

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("fact", "value") and isinstance(v, str) and re.fullmatch(r"F\d+", v):
                    assert v in ids
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk(od.data)
    for row in od.data.get("table", {}).get("rows", []):
        assert set(row["values"].values()) <= ids


def test_the_assembled_doc_is_deterministic_and_has_exactly_the_design_fields(od):
    line = lambda tid, **kw: f"{tid}:{sorted(kw.items())}"  # noqa: E731
    choose = lambda output, **kw: [{"rule": "r", "type": "table", "kind": None, "reason": "x"}]  # noqa: E731
    a = build_answer_doc(od, line=line, choose=choose, period_label="Sep FY27")
    b = build_answer_doc(od, line=line, choose=choose, period_label="Sep FY27")
    assert a.doc.model_dump_json() == b.doc.model_dump_json()
    assert set(AnswerDoc.model_fields) == {
        "understood",
        "headline",
        "body",
        "assumptions",
        "caveats",
        "components",
        "footer",
        "facts",
    }
    assert a.doc.understood.startswith("He entendido: ") and "Sep FY27" in a.doc.footer


# ---------------------------------------------------------------- valor
def test_valor_headline_vs_plan_and_extra_measure():
    od, _ = answer(REPO, PLANS["valor"])
    assert od.headline.template == "valor.headline"
    t = slot_text(od, od.headline)
    assert (
        t["medida"] == "Revenue"
        and t["F_valor"] == "2.350,00 k$"
        and t["perimetro"] == "todo el cierre (sin filtros)"
    )
    assert [s.template for s in od.body] == ["valor.plan_full", "valor.measure"]
    vs = slot_text(od, od.body[0])
    assert vs["F_vs"] == "−400,00 k$" and vs["F_pct"] == "−14,55 %"  # signed variations; −400 / 2.750
    assert vs["F_base"] == "2.750,00 k$"  # the plan the deviation is taken from, on the same line (decision 2026-11-05)
    assert slot_text(od, od.body[1])["F_valor"] == "0,26"  # B2B is a number (book to bill): never «%», never «x» (ISSUE-181)
    assert od.data["kpi"]["vs_plan"] and od.visual.output == "valor"


def test_valor_lfy_in_k_euro_next_to_gilc_pct():
    lfy = [REV, {"key": "Revenue", "vs": VS("lfy", "abs")}, {"key": "Revenue", "vs": VS("lfy", "pct")}]
    od, _ = answer(REPO, query(step(measures=lfy)))
    t = slot_text(od, od.body[0])
    assert (
        od.body[0].template == "valor.lfy_full" and t["F_lfy_abs"].endswith("k€") and t["F_gilc"].endswith("%")
    )
    assert t["F_base"] == "2.115,00 k€"  # last year in ITS unit (Prior Year, k€), next to the k€ deviation
    assert slot_text(od, od.headline)["F_valor"].endswith("k$")  # k$ and k€ never merged into one figure


def test_valor_partial_companions_get_their_own_sentence():
    od, _ = answer(REPO, query(step(measures=[REV, REV_PLAN])))
    assert od.body[0].template == "valor.plan_full_abs"
    assert slot_text(od, od.body[0])["F_base"] == "2.750,00 k$" and slot_text(od, od.body[0])["F_valor"] == "−400,00 k$"


def test_valor_not_significant_ratio_shows_its_reason_and_is_flagged():
    od, _ = answer(REPO, query(step(measures=[REV_PLAN_PCT], perimeter=flt("Sub-CG", "Nonexistent"))))
    f = od.facts[0]
    assert f.display.startswith("n/s: plan 0") and f.flags == ("n/s",)


# ---------------------------------------------------------------- ranking / conteo
def test_ranking_lists_rows_and_names_what_it_left_out_with_count_and_figure():
    od, _ = answer(REPO, PLANS["ranking"])
    assert (
        od.headline.template == "ranking.headline.shown" and slot_text(od, od.headline)["n_mostrados"] == "3"
    )
    rows = [slot_text(od, s) for s in od.body if s.template not in ("ranking.total", "ranking.rest")]
    assert [r["label"] for r in rows] == ["LS", "I&S", "Top Client"] and rows[0]["F_vs"] == "−200,00 k$" and rows[0]["F_base"] == "1.000,00 k$"
    assert od.notes[0].template == "exclusion.generic"
    que = slots_text(od, od.notes[0].slots)["que"]
    assert (
        "pequeñas cuentas" in que and "1 grupo" in que and "−350,00 k$" in que
    )  # VC-12: the count is in the note


def test_ranking_with_limit_says_the_top_n_and_condition_says_n_of_m():
    od, _ = answer(
        REPO,
        query(
            step(output="ranking", measures=[REV], group_by=SUBCG, order={"by": REV, "dir": "desc"}, limit=2)
        ),
    )
    assert od.headline.template == "ranking.headline.top" and slot_text(od, od.headline)["N"] == "2"
    cond = {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": 600.0, "unit": "k$"}}
    od, _ = answer(REPO, query(step(output="ranking", measures=[REV], group_by=SUBCG, condition=cond)))
    t = slot_text(od, od.headline)
    assert od.headline.template == "ranking.headline.cond" and (t["N"], t["M"]) == ("2", "3")
    assert "600,00 k$" in t["condicion"]  # the threshold is a fact, in the user's unit


def test_ranking_with_plan_pair_and_extra_measures():
    ms = [REV, REV_PLAN, {"key": "CCI%"}]
    od, _ = answer(
        REPO,
        query(step(output="ranking", measures=ms, group_by=SUBCG, order={"by": REV, "dir": "desc"}, limit=1)),
    )
    assert [s.template for s in od.body] == ["ranking.row.plan_abs", "ranking.row.also", "ranking.rest"]  # hold-out TOPN: a cut list says its rest
    od, _ = answer(REPO, PLANS["ranking_multi"])
    assert [s.template for s in od.body if s.template not in ("ranking.total", "ranking.rest")] == [
        "ranking.row",
        "ranking.row.also",
    ] * 2
    assert od.data["table"]["columns"][1]["label"] == "CCI%"  # every measure is in the table (VC-05)


def test_conteo_n_of_universe_and_the_full_list():
    od, _ = answer(REPO, PLANS["conteo"])
    t = slot_text(od, od.headline)
    assert (t["F_count"], t["F_universo"], t["poblacion"]) == ("2", "4", "Sub-CG")
    assert [slot_text(od, s)["label"] for s in od.body] == ["Top Client", "LS"]  # by Revenue desc
    assert od.data["table"]["columns"][0]["label"] == "Revenue"
    assert od.data["listed"] == 2 and od.data["recount"] == 2


def test_conteo_cap_is_counted_not_silent():
    cond = {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": 0.0, "unit": "k$"}}
    ep, res = run(
        REPO, query(step(output="conteo", population={"kind": "dim", "name": CLIENT}, condition=cond))
    )
    sr = res.result("s1")
    sr.rows = sr.rows[:1]  # a list cut to one row while two match
    od = build_output(sr, OutputContext(ep.catalog, res))
    assert od.body[-1].template == "conteo.rest" and slot_text(od, od.body[-1])["F_rest"] == "1"


# ---------------------------------------------------------------- composicion / comparar
def test_composicion_rows_plus_rest_equal_total_at_displayed_precision():
    od, res = answer(REPO, PLANS["composicion"])
    rows = [slot_text(od, s) for s in od.body if s.template == "composicion.row"]
    assert [r["label"] for r in rows] == ["Top Client", "LS", "I&S", "Pequeñas cuentas (sin cliente)"]
    assert rows[0]["F_cuota"] == "42,55 %"
    total = res.result("s1").total["Revenue"].value
    assert sum(number(r["F_valor"]) for r in rows) == pytest.approx(at_display(total))
    assert sum(od.data["rows"]) + od.data["rest"] == pytest.approx(od.data["total"])  # VC-06
    assert not any(s.template == "composicion.rest" for s in od.body)  # nothing left over: no rest line
    series = od.data["chart"]["series"]
    assert len(series) == 4 and all(
        len(s["points"]) == 1 for s in series
    )  # stacked bar: one series per group


def test_composicion_mixed_signs_has_no_shares_and_a_rest_beyond_fifteen():
    od, _ = answer(REPO, query(step(output="composicion", measures=[REV_PLAN], group_by=SUBCG)))
    assert (
        all(s.template == "composicion.row.nocuota" for s in od.body[:-1])
        and od.body[-1].template == "composicion.mixed"
    )
    assert od.visual.shares is False


def test_composicion_rejects_a_ratio():
    with pytest.raises(NotImplementedOutput):
        answer(REPO, query(step(output="composicion", measures=[{"key": "CCI%"}], group_by=SUBCG)))


def test_comparar_delta_winner_and_every_measure_per_side():
    od, _ = answer(REPO, PLANS["comparar"])
    t = slot_text(od, od.headline)
    assert (t["lado1"], t["lado2"], t["F_1"], t["F_2"], t["F_delta"]) == (
        "Sub-CG = LS",
        "Sub-CG = I&S",
        "800,00 k$",
        "500,00 k$",
        "+300,00 k$",
    )
    assert [s.template for s in od.body] == [
        "comparar.measure",
        "comparar.measure",
        "comparar.side",
        "comparar.side",
        "comparar.ref.plan_abs",
        "comparar.ref.plan_abs",
        "comparar.ref.plan_abs",
        "comparar.better",
    ]
    assert slot_text(od, od.body[-1])["ganador"] == "Sub-CG = Top Client"
    tbl = od.data["table"]
    assert [c["label"] for c in tbl["columns"]] == ["Sub-CG = LS", "Sub-CG = I&S", "Sub-CG = Top Client"]
    assert [r["label"] for r in tbl["rows"]] == ["Revenue", "Revenue vs plan (abs)"]
    assert set(od.data["matrix"]["Sub-CG = LS"]) == {
        "Revenue",
        "Revenue@plan:abs",
    }  # VC-05: each side carries all


def test_comparar_winner_min_is_worse_and_ns_delta_is_n_s():
    st = step(
        output="comparar",
        measures=[REV_PLAN],
        sides={"perimeters": [flt("Sub-CG", "LS"), flt("Sub-CG", "I&S")], "winner": "min"},
    )
    od, _ = answer(REPO, query(st))
    assert od.body[-1].template == "comparar.worse" and slot_text(od, od.body[-1])["ganador"] == "Sub-CG = LS"
    st = step(
        output="comparar",
        measures=[REV_PLAN_PCT],
        sides={"perimeters": [flt("Sub-CG", "LS"), flt("Sub-CG", "Nope")], "winner": "none"},
    )
    od, _ = answer(REPO, query(st))
    assert slot_text(od, od.headline)["F_delta"] == "n/s"


# ---------------------------------------------------------------- puente / contribucion
def test_puente_identity_holds_on_screen_and_flags_the_dominant_node():
    od, res = answer(REPO, PLANS["puente"])
    d = od.data
    assert d["start"] + sum(d["steps"]) == pytest.approx(d["end"], abs=5e-3)  # VC-06: inicio + Σ pasos = fin
    t = slot_text(od, od.headline)
    assert (
        od.headline.template == "puente.headline.below" and t["F_delta"] == "400,00 k$"
    )  # magnitude, "por debajo"
    pts = od.data["chart"]["series"][0]["points"]
    assert (
        pts[0]["role"] == "start"
        and pts[-1]["role"] == "end"
        and all(p["role"] == "delta" for p in pts[1:-1])
    )
    assert od.notes and od.notes[0].template == "caveat.dominant_node"  # the "0" bucket carries -350 of -400
    assert slot_text(od, od.body[0]) == {"F_valor": "−350,00 k$", "F_pct": "87,50 %"}


def test_contribucion_identity_sum_of_contributions_is_the_total():
    od, res = answer(REPO, PLANS["contribucion"])
    d = od.data
    assert (
        sum(c["c"] for c in d["contributions"]) == pytest.approx(d["delta"], abs=1e-12)
        and len(d["contributions"]) == 4
    )
    assert [s.template for s in od.body] == ["contribucion.row"] * 3  # 2 listed + the rest of the groups
    assert slot_text(od, od.body[-1])["label"] == "Resto de grupos"
    t = slot_text(od, od.headline)
    assert t["medida"] == "CCI%" and t["base"] == "plan" and t["F_dR"].endswith("pp")


def test_contribucion_tasa_plus_mezcla_is_the_contribution():
    od, _ = answer(
        REPO,
        query(
            step(
                output="contribucion",
                measures=[{"key": "CCI%", "vs": VS("plan", "pp")}],
                group_by=SUBCG,
                limit=4,
            )
        ),
    )
    for s in od.body:
        t = slot_text(od, s)
        c, tasa, mezcla = (number(t[k]) for k in ("F_c", "F_tasa", "F_mezcla"))
        assert c == pytest.approx(tasa + mezcla, abs=0.011)  # three roundings at 2 decimals of pp


def test_contribucion_amount_is_the_group_deviation_and_share():
    od, _ = answer(
        REPO,
        query(
            step(
                output="contribucion",
                measures=[REV_PLAN],
                group_by=SUBCG,
                order={"by": REV_PLAN, "dir": "asc"},
                limit=4,
            )
        ),
    )
    rows = [slot_text(od, s) for s in od.body]
    assert [r["label"] for r in rows] == [
        "Pequeñas cuentas (sin cliente)",
        "LS",
        "I&S",
        "Top Client",
    ] and rows[0]["F_c"] == "−350,00 k$"
    assert od.body[0].template == "contribucion.row.simple" and rows[0]["F_share"] == "87,50 %"
    assert any(
        "Pequeñas cuentas" in slots_text(od, n.slots)["label"] for n in od.notes
    )  # VC-13: the dominant node is named


def test_drivers_and_p4_outputs_are_an_explicit_interface_not_a_silent_gap():
    ep, res = run(REPO, query(step(output="valor", measures=[REV])))
    sr = res.result("s1")
    from app.agents.consulta.v4.outputs import BUILDERS

    for name in ("acciones", "meta", "definicion", "aclarar", "sin_fuente"):
        sr.output = name
        with pytest.raises(NotImplementedOutput):
            BUILDERS[name](sr, OutputContext(ep.catalog))
    sr.output = "nope"
    with pytest.raises(NotImplementedOutput):
        build_output(sr, OutputContext(ep.catalog))
