"""The recorded design-half false rejections of the first gate, replayed through the REAL engine on the real load with
the plan the translator emitted (or the closest equivalent; no model is called). Every one must now verify; the figures
come from the engine, so none is written here (`-m data`)."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import ask, data_access, make_engine, mention, q1, s

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")
M = lambda k, **kw: {"key": k, **kw}  # noqa: E731


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def test_s004_b2b_del_total_spp(eng):  # FR-1
    r = ask(eng, "b2b del total spp", q1(s(measures=[M("B2B")], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK


def test_s163_que_es_el_gilc(eng):  # FR-5: the recognizer's definition consumes the metric mention
    r = ask(eng, "que es el gilc exactamente?")
    assert r.meta["outcome"] in OK and r.meta["verifier"]["checks"]["VC-03"] == "pass"


@pytest.mark.parametrize("q", ["ls vs cgs en margen", "mm vs resto de spp: cci%"])
def test_s155_s162_comparar_of_a_percent_measure(eng, q):  # FR-1 + FR-2
    sides = [mention("m1"), mention("m3")]
    r = ask(eng, q, q1(s("comparar", measures=[M("CCI%")], sides={"perimeters": sides, "winner": "max"})))
    assert r.meta["outcome"] in OK and "pp" in r.answer_md


def test_s230_gilc_no_significativo_is_shown_not_rejected(eng):  # FR-3
    # FCC is a client AND a Sub-Ind: D-AMBIG 2 answers with the client (the usual reading) and declares it; «n/s» is still shown
    r = ask(eng, "gilc de FCC", q1(s(measures=[M("Rev GILC%")], perimeter=mention("m2"))))
    assert r.meta["outcome"] in OK and "n/s" in r.answer_md, r.answer_md
    assert "Leído como cliente FCC, S.A.;" in r.answer_md, r.answer_md


def test_c24_patch_of_a_comparar_keeps_its_sides(eng):  # FR-4
    p1 = q1(
        s(
            "comparar",
            measures=[M("Revenue")],
            sides={"perimeters": [mention("m1"), mention("m3")], "winner": "max"},
        )
    )
    r1 = ask(eng, "top clients vs mid market, revenue", p1)
    patch = {
        "type": "patch",
        "pop": 0,
        "ops": [{"op": "set_measures", "measures": [{"key": "Missing Revenues"}]}],
    }
    r2 = ask(eng, "cual tiene mas missing rev", patch, r1.meta["state_json"])
    assert r2.meta["outcome"] in OK and "Missing Revenues" in r2.answer_md


def test_multi_show_every_shown_step_is_rendered_and_verified(eng):
    """S027: the backlog of top clients AND its share of the total: both steps shown, both verified, ids unique."""
    plan = q1(
        s("valor", "s1", measures=[M("Total Backlog")], perimeter=mention("m3")),
        s("valor", "s2", measures=[M("Total Backlog")], perimeter=mention("m4")),
        show=["s1", "s2"],
    )
    r = ask(eng, "cual es el backlog de top clients y que % es del total spp", plan)
    assert r.meta["outcome"] in OK
    ids = [c["id"] for c in r.components]
    assert len(ids) == len(set(ids)) >= 2 and all(i.startswith(("s1.", "s2.")) for i in ids)
    assert r.answer_md.count("Perímetro") == 2 and all(f'"{i}"' in r.answer_md for i in ids)
    assert len(r.meta["state_json"]["results"]) >= 2


def test_vc11_uses_the_real_sibling_ranges_and_annotates_a_headline_outlier_without_rejecting(eng):
    """VC-11 on the real load: the biggest GILC% growth among the clients is odd but TRUE (a tiny base): marked, verified."""
    plan = q1(
        s(
            "ranking",
            measures=[M("Rev GILC%")],
            group_by=[{"kind": "dim", "name": "Master Client Level 1 Name"}],
            order={"by": M("Rev GILC%"), "dir": "desc"},
        )
    )
    r = ask(eng, "mayor Rev GILC% por cliente", plan)
    assert r.meta["outcome"] in OK and r.meta["verifier"]["checks"]["VC-11"] in ("pass", "annotated")
    rg = eng.ranges().range_of("Rev GILC%", ["Master Client Level 1 Name"])
    assert rg is not None and rg.n > 100 and rg.lo <= rg.p01 <= rg.p99 <= rg.hi


def test_vc11_ranges_of_a_sum_by_sub_cg_come_from_the_data(eng):
    rg = eng.ranges().range_of("Revenue", ["Sub-CG"])
    assert rg is not None and rg.n >= 5 and rg.hi > rg.lo
    assert (
        eng.ranges().range_of("Revenue", []) is None
        and eng.ranges().range_of("No existe", ["Sub-CG"]) is None
    )
