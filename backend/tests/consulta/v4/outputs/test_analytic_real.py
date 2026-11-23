"""P3 analytic outputs on the real Sep FY27 load (`-m data`): every identity (Σ = gap) against an independent pandas
oracle (no compiler, no request contract), the default axis of a bridge / drivers, the measure axes, and the design
questions through `answer_v3` with a `ReplayTranslator` ending `verified`."""

from __future__ import annotations

import pytest

from tests.consulta.v4 import oracle as O
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s
from tests.consulta.v4.exec_support import CLIENT, VS, answer, flt, query, step

pytestmark = pytest.mark.data
TOL = 0.005
OK = ("verified", "verified_with_assumption")


@pytest.fixture(scope="module")
def df(real_repo):
    return O.pnl(real_repo.get_fact())


def perim(df, dim, vals):
    return O.isin(df, dim, vals)


def figures(od):
    return {f.id: f for f in od.facts}


# ---------------------------------------------------------------- drivers
def test_drivers_cci_in_a_sub_cg_reconciles_to_the_gap_and_matches_pandas(real_repo, df):
    k = {"key": "CCI%", "vs": VS("plan", "pp")}
    od, res = answer(
        real_repo, query(step(output="drivers", measures=[k], perimeter=flt("Sub-CG", "MOBILITY")))
    )
    m = perim(df, "Sub-CG", ["MOBILITY"])
    sub = df[m]
    N, D, Np, Dp = (O.total(df, m, c) for c in ("Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"))
    d = od.data
    assert d["delta"] == pytest.approx(N / D - Np / Dp, abs=1e-12)
    assert sum(c["c"] for c in d["contributions"]) == pytest.approx(d["delta"], abs=1e-12)
    # volume / rate of the Contract CI gap add to the gap
    assert d["ci"]["gap"] == pytest.approx(N - Np, abs=1e-6)
    assert d["ci"]["volume"] + d["ci"]["rate"] == pytest.approx(d["ci"]["gap"], abs=1e-9)
    assert d["ci"]["volume"] == pytest.approx((D - Dp) * Np / Dp, abs=1e-6)
    # rate + mix of the pp gap add to the pp gap
    assert d["mix"]["rate"] + d["mix"]["mix"] == pytest.approx(d["mix"]["delta"], abs=1e-12)
    # per-client contribution against pandas
    g = O.by_group(sub, CLIENT, ["Contract CI", "Revenue", "Contract CI Plan", "Revenue Plan"])
    by = {c["label"].casefold(): c["c"] for c in d["contributions"]}
    for lab, v in g.items():
        if lab in by:
            assert by[lab] == pytest.approx(v["Contract CI"] / D - v["Contract CI Plan"] / Dp, abs=1e-12)
    # on screen: listed + small + resto = delta at displayed precision (pp)
    assert sum(d["parts_display"]) == pytest.approx(round(d["delta"] * 100, 2), abs=1e-9)
    assert od.body[0].template.startswith("drivers.volumen") and od.body[-1].template == "drivers.rest"


def test_drivers_revenue_pct_for_a_block_matches_pandas(real_repo, df):
    k = {"key": "Revenue", "vs": VS("plan", "pct")}
    p = {"op": "set", "name": "responsable_block", "member": "JC"}
    od, res = answer(real_repo, query(step(output="drivers", measures=[k], perimeter=p)))
    m = perim(df, "Sub-Ind", O.BLOCKS["JC"])
    rev, plan, bw = (O.total(df, m, c) for c in ("Revenue", "Revenue Plan", "Revenue B/(W) Plan"))
    d = od.data
    assert d["delta"] == pytest.approx(bw / plan, abs=1e-9)
    assert sum(c["c"] for c in d["contributions"]) == pytest.approx(bw / plan, abs=1e-9)
    assert sum(d["parts_display"]) == pytest.approx(round(d["delta"] * 100, 2), abs=1e-9)
    f = figures(od)
    shown = {x.display for x in f.values()}
    assert any("−16,01 %" in x or "-16,01 %" in x for x in shown)  # the «−16 % vs plan» of the question
    assert rev - plan == pytest.approx(bw, abs=0.5)


def test_drivers_amount_whole_portfolio_matches_the_prd(real_repo, df):
    od, _ = answer(
        real_repo, query(step(output="drivers", measures=[{"key": "Revenue", "vs": VS("plan", "abs")}]))
    )
    d = od.data
    assert d["delta"] == pytest.approx(-5372.28, abs=TOL)
    assert sum(d["parts_display"]) == pytest.approx(round(d["delta"], 2), abs=1e-9)
    assert next(p for p in d["parts"] if p["label"].startswith("Pequeñas"))["c"] == pytest.approx(
        -5072.19, abs=TOL
    )


def test_drivers_for_one_client_goes_by_service_group_and_reconciles(real_repo, df):
    od, res = answer(
        real_repo,
        query(
            step(
                output="drivers",
                measures=[{"key": "Revenue", "vs": VS("plan", "abs")}],
                perimeter=flt(CLIENT, "AIRBUS GROUP"),
            )
        ),
    )
    assert res.result("s1").group_dims == ("Service Group",)
    m = perim(df, CLIENT, ["AIRBUS GROUP"])
    assert od.data["delta"] == pytest.approx(O.total(df, m, "Revenue B/(W) Plan"), abs=TOL)
    assert sum(od.data["parts_display"]) == pytest.approx(round(od.data["delta"], 2), abs=1e-9)


# ---------------------------------------------------------------- contribucion as a % of the base
def test_contribution_as_pct_of_plan_sums_to_the_pct(real_repo, df):
    k = {"key": "Revenue", "vs": VS("plan", "pct")}
    od, _ = answer(
        real_repo,
        query(step(output="contribucion", measures=[k], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
    )
    allm = df.index == df.index
    plan, bw = O.total(df, allm, "Revenue Plan"), O.total(df, allm, "Revenue B/(W) Plan")
    d = od.data
    assert d["delta"] == pytest.approx(bw / plan, abs=1e-12)
    assert sum(c["c"] for c in d["contributions"]) == pytest.approx(bw / plan, abs=1e-12)
    g = O.by_group(df, "Sub-CG", ["Revenue B/(W) Plan"])
    for c in d["contributions"]:
        key = "0" if c["label"].startswith("Pequeñas") else c["label"].casefold()
        assert c["c"] == pytest.approx(g[key]["Revenue B/(W) Plan"] / plan, abs=1e-12)


def test_contribution_lfy_pct_uses_the_prior_year_base(real_repo, df):
    k = {"key": "Revenue", "vs": VS("lfy", "pct")}
    od, _ = answer(
        real_repo,
        query(step(output="contribucion", measures=[k], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
    )
    allm = df.index == df.index
    py, rs = O.total(df, allm, "Revenue Prior Year"), O.total(df, allm, "Revenue Restated")
    assert sum(c["c"] for c in od.data["contributions"]) == pytest.approx((rs - py) / py, abs=1e-12)


# ---------------------------------------------------------------- bridge default axis
@pytest.mark.parametrize(
    "perimeter, axis",
    [
        (None, ("Sub-CG",)),
        (flt("Sub-CG", "MOBILITY"), (CLIENT,)),
        (flt("Cluster", "Transportation"), (CLIENT,)),
        (flt(CLIENT, "AIRBUS GROUP"), ("Service Group",)),
        ({"op": "set", "name": "responsable_block", "member": "JC"}, (CLIENT,)),
    ],
)
def test_puente_default_axis_gives_several_groups(real_repo, df, perimeter, axis):
    kw = {} if perimeter is None else {"perimeter": perimeter}
    od, res = answer(
        real_repo, query(step(output="puente", measures=[{"key": "Revenue", "vs": VS("plan", "abs")}], **kw))
    )
    assert res.result("s1").group_dims == axis
    d = od.data
    assert d["start"] + sum(d["steps"]) == pytest.approx(d["end"], abs=TOL)
    assert len(res.result("s1").universe) >= 2


# ---------------------------------------------------------------- composicion and measure axes
def test_composicion_horizon_total_is_the_sum_of_the_members(real_repo, df):
    k = {"key": "Total Backlog"}
    od, res = answer(
        real_repo,
        query(
            step(
                output="composicion",
                measures=[k],
                group_by=[{"kind": "measure_axis", "name": "backlog_horizonte"}],
            )
        ),
    )
    tot = df["Total Backlog"].fillna(0).sum()
    assert od.data["total"] == pytest.approx(tot, abs=TOL)
    assert sum(od.data["rows"]) + od.data["rest"] == pytest.approx(od.data["total"], abs=TOL)
    assert not any(b.template == "composicion.rest" for b in od.body)
    # the axis defines the whole: asking the measure «Current FY Backlog» by horizon gives the same whole
    od2, _ = answer(
        real_repo,
        query(
            step(
                output="composicion",
                measures=[{"key": "Current FY Backlog"}],
                group_by=[{"kind": "measure_axis", "name": "backlog_horizonte"}],
            )
        ),
    )
    assert od2.data["total"] == pytest.approx(tot, abs=TOL)


def test_composicion_quarters_and_shares(real_repo, df):
    od, res = answer(
        real_repo,
        query(
            step(
                output="composicion",
                measures=[{"key": "Current FY Backlog"}],
                group_by=[{"kind": "measure_axis", "name": "backlog_trimestre"}],
            )
        ),
    )
    assert [b.template for b in od.body] == ["composicion.row"] * 4 + ["composicion.total"]  # the base of the shares (G13)
    shares = [f for f in od.facts if f.unit == "%"]
    assert sum(f.value for f in shares) == pytest.approx(100.0, abs=0.05)


def test_composicion_cap_of_15_and_rest_with_mixed_signs(real_repo, df):
    od, res = answer(
        real_repo,
        query(
            step(
                output="composicion",
                measures=[{"key": "Revenue", "vs": VS("plan", "abs")}],
                group_by=[{"kind": "dim", "name": CLIENT}],
            )
        ),
    )
    n = len(res.result("s1").universe)
    assert n > 15
    rows = [b for b in od.body if b.template == "composicion.row.nocuota"]
    assert (
        len(rows) == 15
        and od.body[-2].template == "composicion.rest"
        and od.body[-1].template == "composicion.mixed"
    )
    assert sum(od.data["rows"]) + od.data["rest"] == pytest.approx(od.data["total"], abs=TOL)
    # the 15 listed are the 15 that weigh most, whatever the sign
    g = O.by_group(df, CLIENT, ["Revenue B/(W) Plan"])
    top = sorted((abs(v["Revenue B/(W) Plan"]) for k, v in g.items()), reverse=True)[:15]
    assert sorted((abs(x) for x in od.data["rows"]), reverse=True) == pytest.approx(top, abs=TOL)
    assert od.visual.shares is False


# ---------------------------------------------------------------- through answer_v3 (ReplayTranslator): verified
@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def passes(r):
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert not bad, (r.meta["outcome"], bad, r.answer_md)


BLOCKS = {"op": "set", "name": "responsable_block"}
CASES = {
    # the design-half triage turns that died on «La salida 'drivers' no está construida» (TRIAGE.md class d)
    "S108": (
        "xq cae el cci% en mobility?",
        q1(s("drivers", measures=[{"key": "CCI%", "vs": VS("plan", "pp")}], perimeter=mention("m2"))),
    ),
    # S109 as written carries a user-quoted figure («-16%») that QV-05 makes the plan consume: no claim role exists yet
    # (triage F12, reader / policy: not this part). Same question without the figure:
    "S109": (
        "soy JC, por que voy asi vs plan?",
        q1(s("drivers", measures=[{"key": "Revenue", "vs": VS("plan", "pct")}], perimeter=mention("m1"))),
    ),
    "S111": (
        "por que el revenue de cgs va tan bien vs plan?",
        q1(s("drivers", measures=[{"key": "Revenue", "vs": VS("plan", "abs")}], perimeter=mention("m3"))),
    ),
    "S214": (
        "por que todos los bloques de responsable estan por debajo de plan?",
        q1(
            s(
                "drivers",
                measures=[{"key": "Revenue", "vs": VS("plan", "abs")}],
                perimeter=mention("m2"),
                group_by=[{"kind": "set", "name": "responsable_block"}],
            )
        ),
    ),
    # design examples of the other P3 outputs
    "bridge_no_axis": (
        "¿Por qué estamos por debajo del plan de Revenue?",
        q1(s("puente", measures=[{"key": "Revenue", "vs": VS("plan", "abs")}])),
    ),
    "contrib_pct": (
        "¿Qué Sub-CG pesa más en el desvío de Revenue frente al plan?",
        q1(
            s(
                "contribucion",
                measures=[{"key": "Revenue", "vs": VS("plan", "pct")}],
                group_by=[{"kind": "dim", "name": "Sub-CG"}],
            )
        ),
    ),
    "horizon": (
        "Reparto del backlog por horizonte",
        q1(
            s(
                "composicion",
                measures=[{"key": "Total Backlog"}],
                group_by=[{"kind": "measure_axis", "name": "backlog_horizonte"}],
            )
        ),
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_design_questions_come_out_verified(eng, name):
    q, plan = CASES[name]
    r = ask(eng, q, plan)
    assert r.meta["outcome"] in OK, (r.meta["outcome"], r.answer_md, r.meta.get("verifier"), r.meta.get("qv"))
    passes(r)


def test_s109_as_written_quotes_a_claim_the_plan_need_not_consume(eng):
    q = "soy JC, por que voy -16% vs plan?"
    r = ask(
        eng,
        q,
        q1(s("drivers", measures=[{"key": "Revenue", "vs": VS("plan", "pct")}], perimeter=mention("m1"))),
    )
    assert r.meta["outcome"] in OK
