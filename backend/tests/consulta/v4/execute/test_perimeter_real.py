"""Perimeter algebra EXACT on the real Sep FY27 load (`-m data`): union, complement and intersection computed by the
compiler/executor (inclusion-exclusion over base sums, KPIs after) equal the direct row-level aggregate of an
independent pandas oracle within 0,005 (display precision) -- "todos menos LS", "NS + AG", Top Client ∩ Portugal."""

from __future__ import annotations

import pytest

from tests.consulta.v4 import oracle as O
from tests.consulta.v4.exec_support import CLIENT, VS, flt, query, run, step

pytestmark = pytest.mark.data
TOL = 0.005


@pytest.fixture(scope="module")
def df(real_repo):
    return O.pnl(real_repo.get_fact())


def totals(real_repo, perimeter, measures=("Revenue", "Revenue B/(W) Plan", "Contract CI")):
    ms = [{"key": m} for m in measures]
    _, res = run(real_repo, query(step(measures=ms, perimeter=perimeter)))
    return res.result("s1")


def oracle_sums(df, mask, cols=("Revenue", "Revenue B/(W) Plan", "Contract CI")):
    return {c: O.total(df, mask, c) for c in cols}


def assert_matches(s, want, n_rows):
    for c, v in want.items():
        assert s.total[c].value == pytest.approx(v, abs=TOL), c
    assert s.provenance.n_rows == n_rows


def test_all_matches_the_prd_total(real_repo):
    s = totals(real_repo, {"op": "all"})
    assert s.total["Revenue"].value == pytest.approx(68491.31996, abs=TOL)
    assert s.total["Revenue B/(W) Plan"].value == pytest.approx(
        -5372.27956, abs=TOL
    )  # -5.372,28 k$: the PRD figure


def test_everything_except_LS(real_repo, df):
    s = totals(real_repo, {"op": "not", "arg": flt("Sub-CG", "LS")})
    mask = ~O.isin(df, "Sub-CG", ["LS"])
    assert_matches(s, oracle_sums(df, mask), int(mask.sum()))
    ls = totals(real_repo, flt("Sub-CG", "LS"))
    whole = totals(real_repo, {"op": "all"})
    assert s.total["Revenue"].value + ls.total["Revenue"].value == pytest.approx(
        whole.total["Revenue"].value, abs=TOL
    )


def test_complement_by_two_independent_paths_agree(real_repo):
    """not(LS) as ONE exclude request vs all - LS as a two-term signed sum (arg with two conditions blocks the shortcut)."""
    one = totals(real_repo, {"op": "not", "arg": flt("Sub-CG", "LS")})
    both = {"op": "intersect", "args": [flt("Sub-CG", "LS"), {"op": "all"}]}
    two = totals(real_repo, {"op": "not", "arg": both, "within": {"op": "all"}})
    assert len(two.provenance.request_hashes) <= len(one.provenance.request_hashes) + 1
    for c in ("Revenue", "Revenue B/(W) Plan", "Contract CI"):
        assert one.total[c].value == pytest.approx(two.total[c].value, abs=TOL)


def test_two_blocks_NS_plus_AG(real_repo, df):
    p = {"op": "union", "args": [
        {"op": "set", "name": "responsable_block", "member": "NS"},
        {"op": "set", "name": "responsable_block", "member": "AG"}]}  # fmt: skip
    s = totals(real_repo, p)
    mask = O.isin(df, "Sub-Ind", O.BLOCKS["NS"] + O.BLOCKS["AG"])
    assert_matches(s, oracle_sums(df, mask), int(mask.sum()))
    ns = totals(real_repo, {"op": "set", "name": "responsable_block", "member": "NS"})
    ag = totals(real_repo, {"op": "set", "name": "responsable_block", "member": "AG"})
    assert s.total["Revenue"].value == pytest.approx(
        ns.total["Revenue"].value + ag.total["Revenue"].value, abs=TOL
    )


def test_top_client_intersect_portugal(real_repo, df):
    p = {
        "op": "intersect",
        "args": [{"op": "set", "name": "top_client"}, flt("Country/ Location", "Portugal")],
    }
    s = totals(real_repo, p)
    mask = O.isin(df, "Sub-CG", ["Top Client"]) & O.isin(df, "Country/ Location", ["Portugal"])
    assert 0 < mask.sum() < len(df)
    assert_matches(s, oracle_sums(df, mask), int(mask.sum()))


def test_union_with_real_overlap_counts_rows_once(real_repo, df):
    """Sub-CG PORTUGAL ∪ Country Portugal: Portugal-country rows are spread over several Sub-CG, the overlap is real."""
    a, b = flt("Sub-CG", "PORTUGAL"), flt("Country/ Location", "Portugal")
    s = totals(real_repo, {"op": "union", "args": [a, b]})
    ma, mb = O.isin(df, "Sub-CG", ["PORTUGAL"]), O.isin(df, "Country/ Location", ["Portugal"])
    assert (ma & mb).sum() > 0  # the overlap exists in the data: a plain sum would double count it
    assert_matches(s, oracle_sums(df, ma | mb), int((ma | mb).sum()))
    plain = totals(real_repo, a).total["Revenue"].value + totals(real_repo, b).total["Revenue"].value
    assert abs(plain - s.total["Revenue"].value) > 1.0


def test_three_way_union_general_inclusion_exclusion(real_repo, df):
    parts = [
        flt("Sub-CG", "PORTUGAL"),
        flt("Country/ Location", "Portugal"),
        flt("Cluster", "Transportation"),
    ]
    s = totals(real_repo, {"op": "union", "args": parts})
    mask = (
        O.isin(df, "Sub-CG", ["PORTUGAL"])
        | O.isin(df, "Country/ Location", ["Portugal"])
        | O.isin(df, "Cluster", ["Transportation"])
    )
    assert_matches(s, oracle_sums(df, mask), int(mask.sum()))
    assert len(s.provenance.request_hashes) == 7  # 2^3 - 1 subsets, signs +,+,+,-,-,-,+


def test_not_within_a_perimeter(real_repo, df):
    p = {"op": "not", "arg": flt("Sub-CG", "LS"), "within": {"op": "set", "name": "top_client"}}
    s = totals(real_repo, p)
    mask = O.isin(df, "Sub-CG", ["Top Client"]) & ~O.isin(df, "Sub-CG", ["LS"])
    assert_matches(s, oracle_sums(df, mask), int(mask.sum()))


def test_kpi_after_combination_is_a_ratio_of_sums_not_a_mean_of_ratios(real_repo, df):
    p = {"op": "union", "args": [flt("Sub-CG", "LS"), flt("Sub-CG", "CGS")]}
    _, res = run(
        real_repo,
        query(step(measures=[{"key": "CCI%"}, {"key": "CCI%", "vs": VS("plan", "pp")}], perimeter=p)),
    )
    s = res.result("s1")
    mask = O.isin(df, "Sub-CG", ["LS", "CGS"])
    ci, rev = O.total(df, mask, "Contract CI"), O.total(df, mask, "Revenue")
    cip, revp = O.total(df, mask, "Contract CI Plan"), O.total(df, mask, "Revenue Plan")
    assert s.total["CCI%"].value == pytest.approx(ci / rev, abs=1e-9)
    assert s.total["CCI%@plan:pp"].value == pytest.approx(ci / rev - cip / revp, abs=1e-9)


def test_k_dollar_and_k_euro_are_never_added_in_the_real_close(real_repo):
    ms = [{"key": "Revenue", "vs": VS("plan", "abs")}, {"key": "Revenue", "vs": VS("lfy", "abs")}]
    _, res = run(real_repo, query(step(measures=ms)))
    s = res.result("s1")
    assert s.measure("Revenue@plan:abs").unit == "k$" and s.measure("Revenue@lfy:abs").unit == "k€"
    assert set(s.measure("Revenue@lfy:abs").leaves) == {"Revenue Restated", "Revenue Prior Year"}  # both k€


def test_block_axis_partitions_the_close(real_repo, df):
    st = step(
        output="composicion",
        measures=[{"key": "Revenue"}],
        group_by=[{"kind": "set", "name": "responsable_block"}],
    )
    _, res = run(real_repo, query(st))
    s = res.result("s1")
    got = {r.label: r.cells["Revenue"].value for r in s.universe}
    for code, subs in O.BLOCKS.items():
        assert got[code] == pytest.approx(O.total(df, O.isin(df, "Sub-Ind", subs), "Revenue"), abs=TOL)
    owned = [x for v in O.BLOCKS.values() for x in v]
    assert got["Fuera de portfolio"] == pytest.approx(
        O.total(df, ~O.isin(df, "Sub-Ind", owned), "Revenue"), abs=TOL
    )
    assert sum(got.values()) == pytest.approx(s.total["Revenue"].value, abs=TOL)


def test_blocks_of_the_oracle_agree_with_the_catalog(real_repo):
    from app.agents.consulta.v4.qpl import load_catalog

    info = load_catalog().named_set("responsable_block")
    assert {m: list(s) for m, s in info.sub_inds} == {m: list(v) for m, v in O.BLOCKS.items()}


def test_grouped_union_equals_group_by_pandas(real_repo, df):
    """Per-client figures under a union perimeter: every group's sum is the inclusion-exclusion of its own rows."""
    p = {"op": "union", "args": [flt("Sub-CG", "PORTUGAL"), flt("Country/ Location", "Portugal")]}
    st = step(
        output="composicion",
        measures=[{"key": "Revenue"}],
        perimeter=p,
        group_by=[{"kind": "dim", "name": CLIENT}],
    )
    _, res = run(real_repo, query(st))
    mask = O.isin(df, "Sub-CG", ["PORTUGAL"]) | O.isin(df, "Country/ Location", ["Portugal"])
    want = {k: v["Revenue"] for k, v in O.by_group(df, CLIENT, ["Revenue"], mask).items()}
    s = res.result("s1")
    got = {r.key[0].casefold() if r.key[0] else None: r.cells["Revenue"].value for r in s.universe}
    assert set(got) == set(want)
    for k, v in want.items():
        assert got[k] == pytest.approx(v, abs=TOL)
