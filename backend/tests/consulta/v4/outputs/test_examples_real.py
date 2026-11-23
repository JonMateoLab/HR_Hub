"""Design §3.4 worked examples E01-E12 and the C1 conversation, EXECUTED end to end from their bound QPL JSON on the
real Sep FY27 load (`-m data`, no LLM, no bind step): compile -> execute -> output constructor, and every figure
compared with an independent pandas oracle (`tests/consulta/v4/oracle.py`). This is the walking-skeleton proof of
the compiler / executor / constructors. E13-E18 (meta, sin_fuente, aclarar, refusals) are P4 and not built here."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.execute.model import Shown, StaticPrior
from tests.consulta.v4 import oracle as O
from tests.consulta.v4.exec_support import CLIENT, VS, answer, flt, query, run, step
from tests.consulta.v4.outputs.test_outputs import slot_text, slots_text

pytestmark = pytest.mark.data
TOL = 0.005
MIN_BASE = 50.0  # params.rank_min_base
REV = {"key": "Revenue"}


@pytest.fixture(scope="module")
def df(real_repo):
    return O.pnl(real_repo.get_fact())


def S(res, sid="s1"):
    return res.result(sid)


def not_assigned(label):
    return label is None or label in ("", "0", "not assigned")


# ---------------------------------------------------------------- E01
def test_e01_value_vs_plan(real_repo, df):
    p = flt(CLIENT, "AIRBUS GROUP")
    od, res = answer(
        real_repo,
        query(
            step(
                measures=[
                    REV,
                    {"key": "Revenue", "vs": VS("plan", "abs")},
                    {"key": "Revenue", "vs": VS("plan", "pct")},
                ],
                perimeter=p,
            )
        ),
    )
    m = O.isin(df, CLIENT, ["AIRBUS GROUP"])
    rev, plan, bw = (O.total(df, m, c) for c in ("Revenue", "Revenue Plan", "Revenue B/(W) Plan"))
    t = S(res).total
    assert t["Revenue"].value == pytest.approx(rev, abs=TOL) and t["Revenue@plan:abs"].value == pytest.approx(
        bw, abs=TOL
    )
    assert t["Revenue@plan:pct"].value == pytest.approx(bw / plan, abs=1e-9)
    assert (
        od.headline.template == "valor.headline"
        and slot_text(od, od.headline)["perimetro"] == "Cliente AIRBUS GROUP en todos los Sub-CG"
    )
    assert od.body[0].template == "valor.plan_full"
    assert slot_text(od, od.body[0])["F_base"].endswith("k$")  # the plan next to actual and deviation (decision 2026-11-05)


# ---------------------------------------------------------------- E02
def test_e02_three_clients_with_most_deviation_vs_last_year(real_repo, df):
    lfy_abs, lfy_pct = {"key": "Revenue", "vs": VS("lfy", "abs")}, {"key": "Revenue", "vs": VS("lfy", "pct")}
    st = step(
        output="ranking",
        measures=[lfy_abs, lfy_pct],
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": lfy_abs, "dir": "abs"},
        limit=3,
    )
    od, res = answer(real_repo, query(st))
    g = O.by_group(df, CLIENT, ["Revenue Restated", "Revenue Prior Year"])
    want = sorted(
        (
            (k, v["Revenue Restated"] - v["Revenue Prior Year"], v)
            for k, v in g.items()
            if not not_assigned(k)
        ),
        key=lambda x: (-abs(x[1]), x[0]),
    )[:3]
    s = S(res)
    assert [r.key[0].casefold() for r in s.rows] == [w[0] for w in want]
    for r, (_, d, v) in zip(s.rows, want, strict=True):
        assert r.cells["Revenue@lfy:abs"].value == pytest.approx(d, abs=TOL)
        py = v["Revenue Prior Year"]
        gilc = r.cells["Revenue@lfy:pct"]
        if py < 50.0 or abs(v["Revenue Restated"] / py - 1 if py else 0) > 1.0:
            assert gilc.ns  # a GILC on a tiny base is shown n/s with its base, not quoted
        else:
            assert gilc.value == pytest.approx(v["Revenue Restated"] / py - 1, abs=1e-9)
    assert s.measure("Revenue@lfy:abs").unit == "k€"  # the absolute LFY move is k€, never pp
    assert od.headline.template == "ranking.headline.top" and any(
        n.template == "exclusion.generic" for n in od.notes
    )


# ---------------------------------------------------------------- E03
def test_e03_clusters_worst_to_best_vs_plan_pct(real_repo, df):
    pct = {"key": "Revenue", "vs": VS("plan", "pct")}
    st = step(
        output="ranking",
        measures=[pct],
        group_by=[{"kind": "dim", "name": "Cluster"}],
        order={"by": pct, "dir": "asc"},
        limit=3,
    )
    od, res = answer(real_repo, query(st))
    g = O.by_group(df, "Cluster", ["Revenue Plan", "Revenue B/(W) Plan"])
    ok = [
        (k, v["Revenue B/(W) Plan"] / v["Revenue Plan"])
        for k, v in g.items()
        if k not in (None, "", "0") and v["Revenue Plan"] >= MIN_BASE
    ]
    want = sorted(ok, key=lambda x: (x[1], x[0]))[:3]
    s = S(res)
    assert [r.key[0].casefold() for r in s.rows] == [w[0] for w in want]
    assert [r.cells["Revenue@plan:pct"].value for r in s.rows] == pytest.approx(
        [w[1] for w in want], abs=1e-9
    )
    small = [k for k, v in g.items() if k not in (None, "", "0") and v["Revenue Plan"] < MIN_BASE]
    assert sum(e.count for e in s.exclusions if e.kind == "base") == len(small)


# ---------------------------------------------------------------- E04
def test_e04_count_with_compound_condition_and_money_threshold(real_repo, df):
    cond = {"op": "and", "args": [
        {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0.0, "unit": "ratio"}},
        {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"value": 1000.0, "unit": "k$"}}]}  # fmt: skip
    od, res = answer(
        real_repo, query(step(output="conteo", population={"kind": "dim", "name": CLIENT}, condition=cond))
    )
    g = O.by_group(df, CLIENT, ["Revenue", "Contract CI"])
    universe = {k: v for k, v in g.items() if not not_assigned(k)}
    hit = {k for k, v in universe.items() if v["Revenue"] > 1000.0 and v["Contract CI"] < 0}
    s = S(res)
    assert s.matched_total == len(hit) and s.universe_total == len(universe)
    assert {r.key[0].casefold() for r in s.matched} == hit
    t = slot_text(od, od.headline)
    assert (
        t["F_count"] == str(len(hit))
        and t["F_universo"] == str(len(universe))
        and "1.000,00 k$" in t["condicion"]
    )


# ---------------------------------------------------------------- E05
def test_e05_derived_measure_with_condition_inside_a_block(real_repo, df):
    bm = {"key": "Backlog Months"}
    cond = {"op": "cmp", "measure": bm, "cmp": "<", "threshold": {"value": 6.0, "unit": "months"}}
    st = step(output="ranking", measures=[bm], perimeter={"op": "set", "name": "responsable_block", "member": "AG"},
              group_by=[{"kind": "dim", "name": CLIENT}], condition=cond, order={"by": bm, "dir": "asc"})  # fmt: skip
    od, res = answer(real_repo, query(st))
    ag = df[O.isin(df, "Sub-Ind", O.BLOCKS["AG"])]
    g = O.by_group(ag, CLIENT, ["Current FY Backlog", "Revenue"])
    ok = {
        k: v["Current FY Backlog"] / v["Revenue"]
        for k, v in g.items()
        if not not_assigned(k) and v["Revenue"] >= MIN_BASE
    }
    want = sorted(((k, m) for k, m in ok.items() if m < 6.0), key=lambda x: (x[1], x[0]))
    s = S(res)
    assert [r.key[0].casefold() for r in s.rows] == [w[0] for w in want][:50]
    assert [r.cells["Backlog Months"].value for r in s.rows] == pytest.approx(
        [w[1] for w in want][:50], abs=1e-9
    )
    assert s.matched_total == len(want) and s.limit == 50  # a condition lists ALL that meet it (up to 50)
    assert od.headline.template == "ranking.headline.cond"


# ---------------------------------------------------------------- E06 / E07
def test_e06_union_top_client_and_mid_market(real_repo, df):
    p = {"op": "union", "args": [{"op": "set", "name": "top_client"}, {"op": "set", "name": "mid_market"}]}
    od, res = answer(real_repo, query(step(measures=[REV], perimeter=p)))
    m = O.isin(df, "Sub-CG", ["Top Client"]) | O.isin(df, "Segment", ["MM-PRD"])
    assert S(res).total["Revenue"].value == pytest.approx(O.total(df, m, "Revenue"), abs=TOL)
    assert "sin contar dos veces el solape" in slot_text(od, od.headline)["perimetro"]


def test_e07_vs_plan_without_small_accounts(real_repo, df):
    p = {"op": "not", "arg": {"op": "set", "name": "small_accounts"}}
    _, res = answer(
        real_repo, query(step(measures=[REV, {"key": "Revenue", "vs": VS("plan", "abs")}], perimeter=p))
    )
    m = ~O.isin(df, "Sub-CG", ["0"])
    t = S(res).total
    assert t["Revenue"].value == pytest.approx(O.total(df, m, "Revenue"), abs=TOL)
    assert t["Revenue@plan:abs"].value == pytest.approx(O.total(df, m, "Revenue B/(W) Plan"), abs=TOL)
    assert t["Revenue@plan:abs"].value == pytest.approx(
        -5372.28 + 5072.19, abs=0.01
    )  # PRD: total -5.372,28 minus "0" -5.072,19


# ---------------------------------------------------------------- E08
def test_e08_three_weakest_blocks_vs_plan_pct(real_repo, df):
    pct = {"key": "Revenue", "vs": VS("plan", "pct")}
    st = step(
        output="ranking",
        measures=[pct],
        group_by=[{"kind": "set", "name": "responsable_block"}],
        order={"by": pct, "dir": "asc"},
        limit=3,
    )
    od, res = answer(real_repo, query(st))
    vals = {}
    for code, subs in O.BLOCKS.items():
        m = O.isin(df, "Sub-Ind", subs)
        plan = O.total(df, m, "Revenue Plan")
        if plan >= MIN_BASE:
            vals[code] = O.total(df, m, "Revenue B/(W) Plan") / plan
    want = sorted(vals.items(), key=lambda x: (x[1], x[0].casefold()))[:3]
    s = S(res)
    assert [r.key[0] for r in s.rows] == [w[0] for w in want]
    assert [r.cells["Revenue@plan:pct"].value for r in s.rows] == pytest.approx(
        [w[1] for w in want], abs=1e-9
    )
    assert any(
        e.kind == "extra_member" for e in s.exclusions
    )  # «Fuera de portfolio» is named in a note, not ranked


# ---------------------------------------------------------------- E09
def test_e09_backlog_by_quarter(real_repo, df):
    st = step(
        output="composicion",
        measures=[{"key": "Current FY Backlog"}],
        group_by=[{"kind": "measure_axis", "name": "backlog_trimestre"}],
    )
    od, res = answer(real_repo, query(st))
    s = S(res)
    got = {r.labels[0]: r.cells["Current FY Backlog"].value for r in s.universe}
    assert list(got) == ["Q1", "Q2", "Q3", "Q4"]
    for q in ("Q1", "Q2", "Q3", "Q4"):
        assert got[q] == pytest.approx(df[f"Current FY{q} Backlog"].fillna(0).sum(), abs=TOL)
    total = df["Current FY Backlog"].fillna(0).sum()
    assert s.total["Current FY Backlog"].value == pytest.approx(total, abs=TOL)
    assert sum(od.data["rows"]) + od.data["rest"] == pytest.approx(
        od.data["total"], abs=TOL
    )  # identity at displayed precision
    assert od.headline.template == "composicion.headline"


# ---------------------------------------------------------------- E10
def test_e10_airbus_vs_amadeus(real_repo, df):
    ms = [REV, {"key": "Revenue", "vs": VS("plan", "abs")}]
    st = step(
        output="comparar",
        measures=ms,
        sides={"perimeters": [flt(CLIENT, "AIRBUS GROUP"), flt(CLIENT, "AMADEUS")], "winner": "max"},
    )
    od, res = answer(real_repo, query(st))
    a, b = (O.isin(df, CLIENT, [x]) for x in ("AIRBUS GROUP", "AMADEUS"))
    s = S(res)
    assert [x.cells["Revenue"].value for x in s.sides] == pytest.approx(
        [O.total(df, a, "Revenue"), O.total(df, b, "Revenue")], abs=TOL
    )
    assert [x.cells["Revenue@plan:abs"].value for x in s.sides] == pytest.approx(
        [O.total(df, a, "Revenue B/(W) Plan"), O.total(df, b, "Revenue B/(W) Plan")], abs=TOL
    )
    assert len(od.body) == 5 and od.body[-1].template == "comparar.better"  # 2 measures, 2 side lines with the plan value, winner
    assert set(od.data["matrix"]["Cliente AIRBUS GROUP en todos los Sub-CG"]) == {
        "Revenue",
        "Revenue@plan:abs",
    }


# ---------------------------------------------------------------- E11 / E12
def test_e11_bridge_matches_the_prd_and_the_identity_holds(real_repo, df):
    st = step(
        output="puente",
        measures=[{"key": "Revenue", "vs": VS("plan", "abs")}],
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
    )
    od, res = answer(real_repo, query(st))
    d = od.data
    assert d["start"] + sum(d["steps"]) == pytest.approx(d["end"], abs=TOL)
    assert d["end"] - d["start"] == pytest.approx(
        -5372.28, abs=TOL
    )  # the PRD close: Revenue B/(W) Plan -5.372,28 k$
    assert d["steps"][0] == pytest.approx(-5072.19, abs=TOL)  # small accounts
    labels = [p["label"] for p in d["chart"]["series"][0]["points"]]
    assert (
        labels[:2] == ["Plan", "Pequeñas cuentas (sin cliente)"]
        and labels[2:5] == ["CGS", "LS", "Top Client"]
        and labels[-1] == "Real"
    )
    assert (
        od.notes and "Pequeñas cuentas" in slots_text(od, od.notes[0].slots)["label"]
    )  # VC-13: 94 % in the "0" bucket


def test_e12_contribution_to_the_cci_pp_deviation(real_repo, df):
    k = {"key": "CCI%", "vs": VS("plan", "pp")}
    st = step(
        output="contribucion",
        measures=[k],
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": k, "dir": "asc"},
        limit=5,
    )
    od, res = answer(real_repo, query(st))
    N, D, Np, Dp = (
        O.total(df, df.index == df.index, c)
        for c in ("Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan")
    )
    delta = N / D - Np / Dp
    d = od.data
    assert d["delta"] == pytest.approx(delta, abs=1e-12)
    assert sum(c["c"] for c in d["contributions"]) == pytest.approx(
        delta, abs=1e-12
    )  # Σ cᵢ = ΔR EXACTLY, all nodes
    g = O.by_group(df, "Sub-CG", ["Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"])
    for c in d["contributions"]:
        v = g[
            next(
                kk
                for kk in g
                if (kk or "").casefold() == c["label"].casefold()
                or (c["label"].startswith("Pequeñas") and kk == "0")
            )
        ]
        assert c["c"] == pytest.approx(v["Contract CI"] / D - v["Contract CI Plan"] / Dp, abs=1e-12)
    order = [slot_text(od, s)["label"] for s in od.body[:5]]
    assert order[0] == "Pequeñas cuentas (sin cliente)" and len(od.body) == 6  # 5 listed + the rest
    assert delta == pytest.approx(-0.0203159, abs=1e-6)


# ---------------------------------------------------------------- C1 conversation
def test_c1_exploration_with_references_to_what_was_shown(real_repo, df):
    ns = {"op": "set", "name": "responsable_block", "member": "NS"}
    plan_abs = {"key": "Revenue", "vs": VS("plan", "abs")}
    rank = step(
        output="ranking",
        measures=[plan_abs],
        perimeter=ns,
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": plan_abs, "dir": "asc"},
        limit=5,
    )
    _, r2 = run(real_repo, query(rank))
    shown = tuple(tuple(r.key) for r in S(r2).rows)
    assert len(shown) == 5
    cond = {"op": "cmp", "measure": plan_abs, "cmp": "<", "threshold": {"value": 0.0, "unit": "k$"}}
    neg = step(
        output="ranking",
        measures=[plan_abs],
        perimeter=ns,
        group_by=[{"kind": "dim", "name": CLIENT}],
        condition=cond,
        order={"by": plan_abs, "dir": "asc"},
    )
    _, r3 = run(real_repo, query(neg))
    assert all(r.cells["Revenue@plan:abs"].value < 0 for r in S(r3).rows) and S(r3).matched_total >= 5
    shown3 = tuple(tuple(r.key) for r in S(r3).rows)
    prior = StaticPrior({-1: {"s1": Shown("s1", (CLIENT,), shown3, real_repo.current_load_id())}})
    p = {"op": "ref", "ref": {"turn": -1, "step": "last", "select": "nth", "n": 2}}
    _, r4 = run(real_repo, query(step(measures=[{"key": "Total Backlog"}], perimeter=p)), prior=prior)
    second = shown3[1][0].casefold()
    assert S(r4).total["Total Backlog"].value == pytest.approx(
        O.total(df, O.isin(df, CLIENT, [second]), "Total Backlog"), abs=TOL
    )


# ---------------------------------------------------------------- render + verify the real answers (when the neighbours are merged)
def _plans():
    lfy_abs = {"key": "Revenue", "vs": VS("lfy", "abs")}
    k = {"key": "CCI%", "vs": VS("plan", "pp")}
    cond = {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0.0, "unit": "ratio"}}
    return {
        "E02": query(step(output="ranking", measures=[lfy_abs], group_by=[{"kind": "dim", "name": CLIENT}], order={"by": lfy_abs, "dir": "abs"}, limit=3)),
        "E04": query(step(output="conteo", population={"kind": "dim", "name": CLIENT}, condition=cond)),
        "E06": query(step(measures=[REV], perimeter={"op": "union", "args": [{"op": "set", "name": "top_client"}, {"op": "set", "name": "mid_market"}]})),
        "E08": query(step(output="composicion", measures=[REV], group_by=[{"kind": "set", "name": "responsable_block"}])),
        "E11": query(step(output="puente", measures=[{"key": "Revenue", "vs": VS("plan", "abs")}], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
        "E12": query(step(output="contribucion", measures=[k], group_by=[{"kind": "dim", "name": "Sub-CG"}], order={"by": k, "dir": "asc"}, limit=5)),
    }  # fmt: skip


@pytest.mark.parametrize("name", list(_plans()))
def test_real_answers_render_without_unbacked_figures_and_pass_the_hard_checks(real_repo, name):
    render = pytest.importorskip("app.agents.consulta.v4.answer.render")
    checks = pytest.importorskip("app.agents.consulta.v4.verify.checks")
    from app.agents.consulta.v4.answer.doc import build_answer_doc
    from app.agents.consulta.v4.compile import compile_query
    from app.agents.consulta.v4.execute.executor import Executor
    from app.agents.consulta.v4.outputs import OutputContext, build_output
    from app.agents.consulta.v4.outputs.view import exec_view
    from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan

    cat = load_catalog()
    q = parse_turn_plan(_plans()[name])
    res = Executor(real_repo, cat).run(compile_query(q, cat))
    sid = res.shown[-1]
    od = build_output(res.result(sid), OutputContext(cat, res, "Sep FY27"))
    built = build_answer_doc(od, period_label="Sep FY27")
    r = render.render_answer(built.doc, labels=built.labels, component_data=built.component_data)
    assert r.unbacked == []
    v = checks.VerifyInput(
        plan=q, ctx=ValidationContext(), exec=exec_view(res, {sid: od}), doc=built.doc,
        rendered=checks.Rendered(r.answer_md, {c["id"]: c for c in r.components}), catalog=cat,
    )  # fmt: skip
    hard = [f for f in checks.run_checks(v) if f.kind == "fail" and f.code != "provenance_not_provided"]
    assert hard == [], [(f.check, f.code, f.message_es) for f in hard]
