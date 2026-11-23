"""Industria > cluster tree: pure build over SYNTHETIC engine groups (invented labels and numbers).

TRACE: REQ FR-06; K-074; review g19-cluster-tree
"""

from __future__ import annotations

import pytest

from app.lenses.clusters import build_tree
from app.lenses.common import Grp


def g(labels, rev, gap, cci=0.2):
    return Grp(
        tuple(labels),
        {"Revenue": rev, "Revenue B/(W) Plan": gap},
        {"Revenue B/(W) Plan": gap, "CCI%": cci},
    )


def fixture_subs():
    return [
        (g(["AAA"], 300, -50), [g(["AAA", "Alfa"], 200, -80), g(["AAA", "Intl"], 100, 30)]),
        (g(["BBB"], 150, 10), [g(["BBB", "Beta"], 100, -5), g(["BBB", "Intl"], 50, 15)]),
        (g(["CCC"], 80, -90), [g(["CCC", "Intl"], 80, -90)]),
        (g(["0"], 40, -200), [g(["0", "0"], 40, -200)]),
        (g(["Cli1"], 60, -5), [g(["Cli1", "Top Client"], 60, -5)]),
        (g(["Cli2"], 40, 7), [g(["Cli2", "Top Client"], 40, 7)]),
    ]


def totals():
    return {
        "Alfa": g(["Alfa"], 200, -80),
        "Beta": g(["Beta"], 100, -5),
        "Intl": g(["Intl"], 230, -45),
        "Top Client": g(["Top Client"], 100, 2),
    }


@pytest.fixture()
def tree():
    return build_tree(fixture_subs(), totals(), total=g(["Total"], 670, -328))


def test_rows_are_worst_gap_first_with_small_and_top_client_group_last(tree):
    labels = [r["label"] for r in tree["rows"]]
    assert labels == ["CCC", "AAA", "BBB", "Cuentas Top Client (2)", "Pequeñas cuentas (sin cliente)"]
    inds = [r for r in tree["rows"] if r["kind"] == "industry"]
    assert [r["gap"]["value"] for r in inds] == sorted(r["gap"]["value"] for r in inds)
    assert [c["label"] for c in tree["rows"][1]["children"]] == ["Alfa", "Intl"]  # clusters worst first


def test_cross_cutting_cluster_is_derived_from_the_data(tree):
    intl = [c for r in tree["rows"] for c in r["children"] if c["label"] == "Intl"]
    assert len(intl) == 3 and {c["tag"] for c in intl} == {"transversal · en 3 Sub-Ind"}
    assert all(c["cross_in"] == 3 for c in intl)
    alfa = tree["rows"][1]["children"][0]
    assert alfa["tag"] is None and alfa["cross_in"] is None
    assert [r["label"] for r in tree["cross_totals"]] == ["Intl (total)"]
    assert tree["cross_totals"][0]["revenue"]["value"] == 230


def test_sub_ind_rows_add_up_to_the_total_and_children_to_their_parent(tree):
    assert sum(r["revenue"]["value"] for r in tree["rows"]) == pytest.approx(
        tree["total"]["revenue"]["value"]
    )
    assert sum(r["gap"]["value"] for r in tree["rows"]) == pytest.approx(tree["total"]["gap"]["value"])
    for r in tree["rows"]:
        if r["kind"] == "industry":
            assert sum(c["revenue"]["value"] for c in r["children"]) == pytest.approx(r["revenue"]["value"])


def test_top_client_group_collapses_client_sub_inds_with_merged_engine_figures(tree):
    grp = tree["rows"][3]
    assert grp["kind"] == "group" and [c["label"] for c in grp["children"]] == ["Cli1", "Cli2"]
    assert grp["revenue"]["value"] == 100 and grp["gap"]["value"] == pytest.approx(2)
    assert all(c["children"] == [] for c in grp["children"])


def test_small_accounts_row_is_apart_without_bar_or_children(tree):
    small = tree["rows"][-1]
    assert small["kind"] == "small" and small["children"] == [] and small["bar"] is None


def test_bars_are_signed_ratios_of_the_largest_gap_of_their_level(tree):
    inds = [r for r in tree["rows"] if r["kind"] == "industry"]
    assert inds[0]["bar"] == -1.0 and abs(inds[1]["bar"]) < 1  # CCC -90 is the largest
    assert -1 <= min(c["bar"] for r in inds for c in r["children"]) <= 0


def test_no_transversal_cluster_means_no_totals_and_no_tags():
    subs = [(g(["A"], 10, 1), [g(["A", "X"], 10, 1)]), (g(["B"], 10, -1), [g(["B", "Y"], 10, -1)])]
    t = build_tree(subs, {"X": g(["X"], 10, 1), "Y": g(["Y"], 10, -1)}, total=g(["T"], 20, 0))
    assert t["cross_totals"] == [] and all(c["tag"] is None for r in t["rows"] for c in r["children"])


def test_clients_are_attached_by_row_key_and_cross_total_key():
    cl = {"AAA\u203aAlfa": ["a"], "total:Intl": ["t"]}
    t = build_tree(fixture_subs(), totals(), total=g(["Total"], 670, -328), clients=cl)
    aaa = next(r for r in t["rows"] if r["label"] == "AAA")
    assert next(c for c in aaa["children"] if c["label"] == "Alfa")["clients"] == ["a"]
    assert t["cross_totals"][0]["clients"] == ["t"]
