"""Lens-specific filters (ADR-0028) over a SYNTHETIC Book1 (invented labels and numbers).

perimeter: alerts are those of nodes inside the subtree; data (segment): the sums change; options come from the
view tree; identities: sum over blocks of alerts == all, perimeter alert values == unfiltered values.

TRACE: REQ FR-06, FR-12; ADR-0028
"""

from __future__ import annotations

from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.api import schemas as S
from app.api.main import create_app
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.synthetic import base_row, make_raw_book1

BLOCKS = ["NS", "JMP", "AM", "JC", "BP", "AG", "MO"]

# SYNTHETIC: (Sub-CG, Sub-Ind, Cluster, MM-Cluster, segment, client, revenue, plan). Sub-Inds are the real block
# members (LS/Grifols -> NS, I&S -> JC) so the Responsable views find them; gaps are big enough to breach the rules.
SPEC = [
    ("LS", "LS", "CL-A", "MM-1", "Accenture Edge", "C1", 2000.0, 3000.0),
    ("LS", "LS", "CL-B", "MM-2", "ELE", "C2", 1500.0, 2500.0),
    ("I&S", "I&S", "CL-C", "MM-1", "Accenture Edge", "C3", 2500.0, 3500.0),
    ("I&S", "I&S", "CL-D", "MM-2", "ELE", "C4", 1800.0, 2900.0),
    ("Top Client", "Grifols", "CL-E", "MM-3", "Accenture Edge", "T1", 3000.0, 4000.0),
    ("Top Client", "Grifols", "CL-E", "MM-3", "ELE", "T2", 2200.0, 3300.0),
]


def _rows() -> list[dict]:
    rows = []
    for i, (cg, ind, cl, mm, seg, client, rev, plan) in enumerate(SPEC):
        rows.append(
            base_row(
                **{
                    "Sub-CG": cg,
                    "Sub-Ind": ind,
                    "Cluster": cl,
                    "MM-Cluster": mm,
                    "Segment": "MM-PRD",
                    "Segment Classification-NEW": seg,
                    "Master Client Level 1 Name": client,
                    "Master Client Level 1#": f"M{i}",
                    "Revenue": rev,
                    "Revenue Plan": plan,
                    "Revenue B/(W) Plan": rev - plan,
                    "Revenue B/(W) Plan Operations": rev - plan,
                    "Revenue Restated": rev,
                    "Revenue Prior Year": rev,
                    "Contract CI": rev * (0.12 + 0.03 * i),
                    "Contract CI Plan": plan * 0.3,
                    "Sales": rev,
                    "Sales B/(W) Plan": rev - plan * 2,
                    "Sales B/(W) Plan Operations": rev - plan * 2,
                    "Sales Restated": rev,
                    "Sales Prior Year": rev,
                }
            )
        )
    return rows


@pytest.fixture()
def client(tmp_path):
    load = build_load(make_raw_book1(_rows()), "cd" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    state = AppState(
        repo=repo,
        auto_book1=None,
        reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "consulta.sqlite",
    )
    with TestClient(create_app(state, autoload=False)) as c:
        yield c


def q(v: str) -> str:
    return quote(v, safe="")


def get(c, url, status=200):
    r = c.get(url)
    assert r.status_code == status, r.text
    return r.json()


def filt(c, lens, **q):
    qs = "&".join(f"{k}={v}" for k, v in q.items())
    return {f["key"]: f for f in get(c, f"/api/lenses/{lens}/filters" + (f"?{qs}" if qs else ""))}


def headline_revenue(page):
    return next(k for k in page["sections"][0]["data"]["kpis"] if k["key"] == "Revenue")["value"]["value"]


# ---------------------------------------------------------------- the options endpoint
EXPECTED = {
    "responsable": [("block", "perimeter"), ("sub_ind", "perimeter")],
    "mid-market": [("segment", "data"), ("mm_cluster", "perimeter")],
    "clusters": [("sub_ind", "perimeter"), ("cluster", "perimeter")],
    "top-clients": [("client", "perimeter")],
    "cg-lead": [("sub_cg", "perimeter")],
}


@pytest.mark.parametrize("lens", EXPECTED)
def test_options_endpoint_shape_and_kinds(client, lens):
    items = [S.LensFilter.model_validate(x) for x in get(client, f"/api/lenses/{lens}/filters")]
    assert [(f.key, f.kind) for f in items] == EXPECTED[lens]
    for f in items:
        assert f.label and f.options, f"{lens}.{f.key} has no options"
        assert len({o.value for o in f.options}) == len(f.options)


def test_options_unknown_lens_is_404(client):
    get(client, "/api/lenses/nope/filters", 404)


def test_options_come_from_the_tree(client):
    f = filt(client, "mid-market")
    assert [o["value"] for o in f["segment"]["options"]] == ["Accenture Edge", "ELE"]
    assert [o["value"] for o in f["mm_cluster"]["options"]] == ["MM-1", "MM-2", "MM-3"]
    assert [o["value"] for o in filt(client, "top-clients")["client"]["options"]] == ["T1", "T2"]
    assert [o["value"] for o in filt(client, "cg-lead")["sub_cg"]["options"]] == ["I&S", "LS", "Top Client"]


def test_responsable_block_options_follow_block_order_and_narrow_sub_ind(client):
    f = filt(client, "responsable")
    assert [o["value"] for o in f["block"]["options"]] == BLOCKS
    allsub = {o["value"] for o in f["sub_ind"]["options"]}
    for b in BLOCKS:
        sub = {o["value"] for o in filt(client, "responsable", block=b)["sub_ind"]["options"]}
        assert sub <= allsub


def test_clusters_cluster_options_narrow_with_sub_ind(client):
    both = {o["value"] for o in filt(client, "clusters")["cluster"]["options"]}
    one = {o["value"] for o in filt(client, "clusters", sub_ind="LS")["cluster"]["options"]}
    assert one and one < both


# ---------------------------------------------------------------- validation
def test_unknown_value_is_422_on_page_alerts_and_unknown_param_for_the_lens_is_ignored(client):
    get(client, "/api/lenses/mid-market?segment=Nope", 422)
    get(client, "/api/alerts?lens=clusters&cluster=Nope", 422)
    get(client, "/api/lenses/clusters?block=NS&segment=Accenture%20Edge")  # not clusters' filters: ignored
    get(client, "/api/lenses/responsable?block=XX", 422)


# ---------------------------------------------------------------- perimeter: alerts inside the subtree
def _path_parts(a):
    return [p.strip().casefold() for p in a["path"].split("›")]


def _is_slice_total(a):
    """A node ABOVE the filter's level: recomputed over the slice and labelled " · <filter> <value>"."""
    return " · " in a["location"]


def _split(cl, lens, **params):
    qs = "&".join(f"{k}={q(v)}" for k, v in params.items())
    part = get(cl, f"/api/alerts?lens={lens}&{qs}")["alerts"]
    full = {a["id"]: a for a in get(cl, f"/api/alerts?lens={lens}")["alerts"]}
    return part, full


def test_perimeter_inside_alerts_are_the_unfiltered_ones_and_ancestors_are_labelled_slices(client):
    for opt in filt(client, "clusters")["sub_ind"]["options"]:
        v = opt["value"]
        part, full = _split(client, "clusters", sub_ind=v)
        inside = [a for a in part if not _is_slice_total(a)]
        totals = [a for a in part if _is_slice_total(a)]
        assert inside and totals, v
        # clusters path = Sub-Ind › Cluster: inside = below the Sub-Ind; the rest is the slice total, said so
        assert all(_path_parts(a)[0] == v.casefold() for a in inside), (v, [a["path"] for a in inside])
        assert all(a["location"].endswith(f" · Sub-Ind {v}") for a in totals)
        assert {a["id"] for a in inside} == {
            i for i, a in full.items() if a["path"] != "total" and _path_parts(a)[0] == v.casefold()
        }
        for a in inside:  # an inside node's figures are exactly the unfiltered ones
            assert a["value"] == pytest.approx(full[a["id"]]["value"])
            assert a["gap_abs"] == pytest.approx(full[a["id"]]["gap_abs"])
        # a slice total is recomputed over the slice rows: it is not the whole-lens figure
        assert any(a["value"] != pytest.approx(full[a["id"]]["value"]) for a in totals)


def test_perimeter_at_a_deeper_level_keeps_the_cluster_and_labels_the_ancestors(client):
    cl = "CL-A"
    part, full = _split(client, "clusters", cluster=cl)
    inside = [a for a in part if not _is_slice_total(a)]
    assert inside and all(_path_parts(a)[1] == cl.casefold() for a in inside)
    assert {a["location"] for a in part if _is_slice_total(a)} == {"Total Clusters · Cluster CL-A"}


@pytest.mark.parametrize(
    ("lens", "key"),
    [("top-clients", "client"), ("cg-lead", "sub_cg"), ("mid-market", "mm_cluster"), ("clusters", "cluster")],
)
def test_every_perimeter_filter_only_lists_inside_nodes_or_labelled_slices(client, lens, key):
    for opt in filt(client, lens)[key]["options"]:
        part, full = _split(client, lens, **{key: opt["value"]})
        assert part, (lens, key, opt)
        for a in part:
            if _is_slice_total(a):
                assert a["location"].endswith(opt["label"]), a["location"]
            else:
                assert opt["value"].casefold() in _path_parts(a), (a["path"], opt)
                assert a["value"] == pytest.approx(full[a["id"]]["value"])
        assert not [
            a for a in part if a["level"] == "control"
        ]  # whole-PRD control alerts do not describe a slice


def test_perimeter_page_cards_and_sections_are_computed_for_the_slice(client):
    full = get(client, "/api/lenses/clusters")
    page = get(client, "/api/lenses/clusters?sub_ind=LS")
    assert page["lens_filters"] == {"sub_ind": "LS"}
    assert headline_revenue(page) == pytest.approx(3500.0) and headline_revenue(full) == pytest.approx(
        13000.0
    )
    tree = next(s for s in page["sections"] if s["id"] == "industry_tree")["data"]
    assert [r["label"] for r in tree["rows"]] == ["LS"]


# ---------------------------------------------------------------- responsable: block + Sub-Ind
def test_sum_over_blocks_of_alerts_is_the_unfiltered_list(client):
    full = get(client, "/api/alerts?lens=responsable")["alerts"]
    per = [a for b in BLOCKS for a in get(client, f"/api/alerts?lens=responsable&block={b}")["alerts"]]
    assert sorted(a["id"] for a in per) == sorted(a["id"] for a in full)
    assert len(per) == len(full) and len({a["id"] for a in per}) == len(per)
    assert {a["path"].split(" › ")[0] for a in per} == {"NS", "JC"}


def test_block_is_one_param_for_page_and_alerts(client):
    for b in BLOCKS:
        page = get(client, f"/api/lenses/responsable?block={b}")
        listed = get(client, f"/api/alerts?lens=responsable&block={b}")["alerts"]
        assert page["block"] == b and page["lens_filters"]["block"] == b
        assert sorted(a["id"] for a in page["alerts"]) == sorted(a["id"] for a in listed)
        mine = next(s for s in page["sections"] if s["id"] == "my_actions")["data"]["alerts_count"]
        assert mine == len(listed)


def test_block_headline_is_the_block_total_and_sub_ind_slices_it(client):
    ns = get(client, "/api/lenses/responsable?block=NS")
    assert headline_revenue(ns) == pytest.approx(2000 + 1500 + 3000 + 2200)
    ls = get(client, "/api/lenses/responsable?block=NS&sub_ind=LS")
    gr = get(client, "/api/lenses/responsable?block=NS&sub_ind=Grifols")
    assert headline_revenue(ls) == pytest.approx(3500.0) and headline_revenue(ls) + headline_revenue(
        gr
    ) == pytest.approx(headline_revenue(ns))
    assert {a["location"] for a in ls["alerts"]} == {"Total NS · Sub-Ind LS"}
    get(client, "/api/lenses/responsable?block=JC&sub_ind=LS", 422)  # LS is not a Sub-Ind of block JC


# ---------------------------------------------------------------- data filter: segment
def test_segment_data_filter_changes_sums_and_they_add_up(client):
    full = get(client, "/api/lenses/mid-market")
    edge = get(client, "/api/lenses/mid-market?segment=Accenture%20Edge")
    ele = get(client, "/api/lenses/mid-market?segment=ELE")
    assert headline_revenue(edge) < headline_revenue(full)
    assert headline_revenue(edge) + headline_revenue(ele) == pytest.approx(headline_revenue(full))
    seg = lambda p: next(s for s in p["sections"] if s["id"] == "segments")["data"]["rows"]  # noqa: E731
    assert [r["label"] for r in seg(edge)] == ["Accenture Edge"] and [r["label"] for r in seg(ele)] == ["ELE"]
    assert seg(edge)[0]["revenue"]["value"] == pytest.approx(headline_revenue(edge))


def test_segment_recomputes_every_alert_over_the_slice_rows(client):
    edge = get(client, "/api/alerts?lens=mid-market&segment=Accenture%20Edge")["alerts"]
    full = {a["id"]: a for a in get(client, "/api/alerts?lens=mid-market")["alerts"]}
    assert edge and all(a["id"] in full for a in edge)
    assert all(
        a["value"] != pytest.approx(full[a["id"]]["value"]) for a in edge if a["id"].endswith(":root")
    ), "a data filter recomputes the figures, it does not just hide alerts"
    assert all(a["location"].endswith("Segmento Accenture Edge") for a in edge if a["id"].endswith(":root"))


# ---------------------------------------------------------------- caches and drill links
def test_filters_do_not_leak_between_requests(client):
    a = headline_revenue(get(client, "/api/lenses/mid-market"))
    b = headline_revenue(get(client, "/api/lenses/mid-market?segment=ELE"))
    c = headline_revenue(get(client, "/api/lenses/mid-market"))
    assert a == c and b < a


def test_drill_links_carry_global_filters_only(client):
    page = get(client, "/api/lenses/mid-market?segment=ELE&filters=%7B%22country%22%3A%22Spain%22%7D")
    links = [a["drill_link"] for a in page["alerts"]]
    assert links and all("segment=" not in x and "country=Spain" in x for x in links)
