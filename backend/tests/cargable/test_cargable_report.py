"""The report page on the synthetic pivot (no confidential data): filters by country and Org Unit L3, the L3 -> L4 switch, the
trend following the filters and the rule-based summary. The synthetic pivot: one service ``A`` with L4 ``X`` (17 FTE) and ``Y``
(2 FTE); only the two Leadership leaves (1 FTE each) carry a country (Spain, Portugal)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable import report, views
from app.cargable.api import create_app
from app.cargable.ingest import value_rank


def run(load, loads=None, period="PTD", country=None, l3=None, l4=None, l5=None, l6=None, level=None, mgmt_level=None):
    return report.report(load, loads or [load], period, country, l3, l4, l5, l6, level, mgmt_level)


# ---------- no filter: the same numbers as the other views
def test_without_filters_it_is_exactly_the_service_view_and_the_summary(syn):
    r = run(syn)
    sv, sm = views.by_service(syn, "PTD"), views.summary(syn, "PTD")
    assert r["label"] == "Iberia" and r["main"]["kind"] == "l3" and r["main"]["title"] == "Org Unit L3 (services)"
    assert r["main"]["rows"] == sv["rows"]
    assert r["headline"]["PTD"] == sm["total"]
    assert r["levels"]["rows"] == views.by_level(syn, "PTD")["rows"]
    assert r["headline"]["PTD"]["goal_source"] == "official"  # the root keeps its official target
    assert set(r["headline"]) == {"PTD", "QTD"} and r["category_labels"] == ["BD", "MD&I", "M&O", "S&U", "PD&R"]


def test_the_filters_offer_countries_and_visible_services(syn):
    assert run(syn)["filters"]["options"] == {"countries": ["Portugal", "Spain"], "l3": ["A"], "l4": ["X", "Y"], "l5": [], "l6": [], "levels": options_levels(syn), "mgmt_levels": ["Managing Director"]}


# ---------- Org Unit L3 filter: the table switches to L4
def test_filtering_a_service_lists_its_l4_and_keeps_the_official_target(syn):
    r = run(syn, l3="A")
    assert r["label"] == "A" and r["main"]["kind"] == "l4" and r["main"]["title"] == "Org Unit L4 of A"
    assert [x["label"] for x in r["main"]["rows"]] == ["X", "Y"]  # biggest first
    assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"]) == pytest.approx(19)
    assert r["headline"]["PTD"]["goal_source"] == "official" and r["headline"]["PTD"]["goal"] == pytest.approx(0.85)
    assert all(x["goal_source"] != "official" for x in r["main"]["rows"])  # an L4 has no official target


def test_people_attached_to_the_service_itself_are_listed_as_direct(syn):
    fact = syn.fact.assign(l4=syn.fact["l4"].where(syn.fact["l4"] != "Y", None))  # the L4 «Y» becomes people of A itself
    r = run(type(syn)(syn.load_id, fact, syn.goals, syn.manifest, syn.dq), l3="A")
    assert [x["label"] for x in r["main"]["rows"]] == ["X", views.DIRECT]


# ---------- country filter: no official target any more
def test_filtering_a_country_uses_only_dynamic_goals(syn):
    r = run(syn, country="Spain")
    assert r["label"] == "Spain" and r["main"]["kind"] == "l3"
    assert r["headline"]["PTD"]["fte"] == pytest.approx(1)  # the Spanish Leadership leaf
    assert r["headline"]["PTD"]["goal_source"] == "dynamic" and r["headline"]["PTD"]["goal"] == pytest.approx(0.6)
    assert [x["label"] for x in r["main"]["rows"]] == ["A"] and r["main"]["rows"][0]["goal_source"] == "dynamic"


def test_both_filters_combine(syn):
    r = run(syn, country="Spain", l3="A")
    assert r["label"] == "A · Spain" and r["main"]["kind"] == "l4"
    assert [x["label"] for x in r["main"]["rows"]] == ["X"] and r["headline"]["PTD"]["fte"] == pytest.approx(1)
    assert r["headline"]["PTD"]["goal_source"] == "dynamic"


def test_the_country_table_ignores_the_country_filter_but_follows_the_service(syn):
    labels = [x["label"] for x in run(syn, country="Spain")["countries"]["rows"]]
    assert set(labels) == {"Spain", "Portugal", views.NO_DATA}  # the people with no country form «(no data)»
    only_a = run(syn, country="Spain", l3="A")["countries"]
    assert only_a["total"]["fte"] == pytest.approx(19) and sum(x["fte"] for x in only_a["rows"]) == pytest.approx(19)


# ---------- bad filters
@pytest.mark.parametrize("kw", [{"country": "Narnia"}, {"l3": "Nope"}])
def test_an_unknown_filter_is_refused(syn, kw):
    with pytest.raises(views.UnknownNode):
        run(syn, **kw)


def test_a_hidden_unit_cannot_be_chosen_nor_is_it_offered(syn, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - A\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    assert run(syn)["filters"]["options"]["l3"] == [] and run(syn)["main"]["rows"] == []
    with pytest.raises(views.UnknownNode):
        run(syn, l3="A")


# ---------- trend
def test_the_trend_has_one_point_per_cut_in_date_order(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    r = run(new, [new, old])
    pts = r["trend"]["points"]
    assert [p["as_of"] for p in pts] == ["2026-10-31", "2026-11-15"]  # not the order they were passed
    assert pts[0]["var_vs_prev_cut_pp"] is None and pts[1]["var_vs_prev_cut_pp"] is not None
    assert pts[-1]["chg"] == pytest.approx(r["headline"]["PTD"]["chg"])  # the last cut IS the headline


def test_the_trend_follows_the_filters(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    all_ = run(new, [new, old])["trend"]["points"]
    spain = run(new, [new, old], country="Spain")["trend"]["points"]
    assert [p["chg"] for p in spain] != [p["chg"] for p in all_]  # a different selection, a different line
    assert spain[-1]["chg"] == pytest.approx(run(new, [new, old], country="Spain")["headline"]["PTD"]["chg"])
    assert all(p["goal_source"] == "dynamic" for p in spain)


def test_a_cut_without_the_selection_is_a_gap_not_an_error(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    old_no_spain = type(old)(old.load_id, old.fact[old.fact["country"] != "Spain"], old.goals, old.manifest, old.dq)
    pts = run(new, [new, old_no_spain], country="Spain")["trend"]["points"]
    assert pts[0]["chg"] is None and pts[0]["fte"] is None and pts[1]["chg"] is not None
    assert pts[1]["var_vs_prev_cut_pp"] is None  # no previous reading to compare with


# ---------- rule-based summary
def test_the_summary_has_three_statements_built_from_the_page_figures(syn):
    r = run(syn)
    kinds = [s["kind"] for s in r["summary"]]
    assert kinds == ["position", "below", "above"]
    head = r["headline"]["PTD"]
    pos = r["summary"][0]["text"]
    assert "Iberia" in pos and "below the target" in pos
    assert views_pct(head["chg"]) in pos


def views_pct(x):
    from app.cargable.fmt import pct

    return pct(x)


def said(summary):
    """Everything a conclusion says: its lead sentence and its points (ADR-0053: one row per point, not a run-on line)."""
    return " ".join(" ".join([s["text"], *s["points"]]) for s in summary)


def test_the_conclusions_are_points_and_not_one_run_on_line(syn):
    r = run(syn)
    position, below = r["summary"][0], r["summary"][1]
    assert "Monetized impact" not in position["text"]  # the money is its own point, not glued to the position
    assert any(p.startswith("Monetized impact:") for p in position["points"])
    assert all(";" not in p for p in below["points"])  # one highlighted row per point


def test_small_rows_are_not_headlines(syn):
    text = said(run(syn, l3="A")["summary"])
    assert "X (17 FTE)" in text or "Ninguna fila" in text
    assert "Y (" not in text  # 2 FTE: in the table, not in the headlines


def test_a_dynamic_goal_is_called_an_estimate(syn):
    assert "estimate" in run(syn, country="Spain")["summary"][0]["text"]
    assert "estimate" not in run(syn)["summary"][0]["text"]  # the root has an official target


def test_the_period_changes_the_figures(syn):
    ptd, qtd = run(syn, period="PTD"), run(syn, period="QTD")
    assert ptd["period"] == "PTD" and qtd["period"] == "QTD" and ptd["trend"]["period"] != qtd["trend"]["period"]
    assert qtd["headline"]["QTD"]["mon_var_kusd"] == pytest.approx(ptd["headline"]["QTD"]["mon_var_kusd"])  # both periods always present


# ---------- API
def test_report_endpoint_filters_and_errors(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        ok = c.get("/api/cargable/report", params={"period": "PTD", "l3": "A", "country": "Spain"})
        assert ok.status_code == 200
        body = ok.json()
        assert body["label"] == "A · Spain" and body["filters"] == {"country": "Spain", "l3": "A", "l4": None, "l5": None, "l6": None, "level": None, "mgmt_level": None, "options": body["filters"]["options"]}
        assert len(body["trend"]["points"]) == 1 and body["summary"]
        assert c.get("/api/cargable/report").status_code == 200  # all defaults
        assert c.get("/api/cargable/report", params={"l3": "Nope"}).status_code == 404
        assert c.get("/api/cargable/report", params={"country": "Narnia"}).status_code == 404
        assert c.get("/api/cargable/report", params={"period": "MTD"}).status_code == 422  # a period that is nowhere
        ytd = c.get("/api/cargable/report", params={"period": "YTD"})  # chained here, and it says so (ADR-0052)
        assert ytd.status_code == 200 and ytd.json()["period_basis"]["chained_from"]
        assert c.get("/api/cargable/report", params={"as_of": "2001-01-01"}).status_code == 404


# ---------- Org Unit L4 > L5 > L6 filters: the table goes one level down each time
def deep(syn):
    """The synthetic cut with the L4 «X» split in two L5 («P», «Q») and «P» split again in L6 («P1»): one extra level per filter."""
    f = syn.fact.copy()
    x = f["l4"] == "X"
    idx = list(f[x].index)
    f.loc[idx[::2], "l5"] = "P"
    f.loc[idx[1::2], "l5"] = "Q"
    f.loc[f["l5"] == "P", "l6"] = "P1"
    return type(syn)(syn.load_id, f, syn.goals, syn.manifest, syn.dq)


def test_l4_lists_its_l5_and_l5_its_l6_and_l6_its_l7(syn):
    d = deep(syn)
    r4 = run(d, l3="A", l4="X")
    assert r4["main"]["kind"] == "l5" and r4["main"]["title"] == "Org Unit L5 of A > X" and r4["label"] == "A > X"
    assert {x["label"] for x in r4["main"]["rows"]} == {"P", "Q"}
    assert sum(x["fte"] for x in r4["main"]["rows"]) == pytest.approx(r4["headline"]["PTD"]["fte"]) == pytest.approx(17)
    r5 = run(d, l3="A", l4="X", l5="P")
    assert r5["main"]["kind"] == "l6" and {x["label"] for x in r5["main"]["rows"]} == {"P1"}
    r6 = run(d, l3="A", l4="X", l5="P", l6="P1")
    # nothing below L6 in the synthetic cut: it is listed among its siblings (the real cut has L7, see the data tests)
    assert r6["main"]["leaf"] and r6["main"]["kind"] == "l6" and r6["main"]["below"] == "l7" and r6["main"]["title"] == "Org Unit L6 of A > X > P"
    assert [x["label"] for x in r6["main"]["rows"]] == ["P1"]
    assert r6["headline"]["PTD"]["fte"] == pytest.approx(r5["headline"]["PTD"]["fte"])


def test_options_follow_the_selection_level_by_level(syn):
    d = deep(syn)
    o = run(d, l3="A", l4="X")["filters"]["options"]
    assert o["l4"] == ["X", "Y"] and o["l5"] == ["P", "Q"] and o["l6"] == []
    assert run(d, l3="A", l4="X", l5="P")["filters"]["options"]["l6"] == ["P1"]
    assert run(d, l3="A")["filters"]["options"]["l5"] == []  # L5 is offered only once L4 is chosen


def test_below_an_l3_there_is_no_official_target(syn):
    d = deep(syn)
    for kw in ({"l3": "A", "l4": "X"}, {"l3": "A", "l4": "X", "l5": "P"}):
        r = run(d, **kw)
        assert r["headline"]["PTD"]["goal_source"] == "dynamic", kw  # the official target exists only for Iberia and each L3


def test_an_l4_without_its_l3_lists_the_services_that_hold_it(syn):
    r = run(syn, l4="X")
    assert r["label"] == "X" and r["main"]["kind"] == "l3" and r["main"]["title"] == "Org Unit L3 (services) with X"
    assert [x["label"] for x in r["main"]["rows"]] == ["A"]
    assert r["headline"]["PTD"]["fte"] == pytest.approx(17) and r["headline"]["PTD"]["goal_source"] == "dynamic"
    assert all(x["goal_source"] != "official" for x in r["main"]["rows"])  # the L3 row holds only part of the service


def test_the_chain_is_enforced_l5_needs_l4_and_l6_needs_l5(syn):
    d = deep(syn)
    with pytest.raises(views.UnknownNode):
        run(d, l3="A", l5="P")
    with pytest.raises(views.UnknownNode):
        run(d, l3="A", l4="X", l6="P1")
    with pytest.raises(views.UnknownNode):
        run(d, l3="A", l4="X", l5="Nope")


def test_an_l4_on_its_own_never_includes_a_hidden_unit(syn, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - A\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    assert run(syn)["filters"]["options"]["l4"] == []  # X and Y live under the hidden A: not offered
    with pytest.raises(views.UnknownNode):
        run(syn, l4="X")


def test_the_trend_and_the_country_table_follow_the_deep_filters(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    r = run(new, [new, old], l3="A", l4="X")
    assert r["trend"]["points"][-1]["chg"] == pytest.approx(r["headline"]["PTD"]["chg"])
    assert r["countries"]["total"]["fte"] == pytest.approx(r["headline"]["PTD"]["fte"])


def test_the_endpoint_takes_the_deeper_filters(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        r = c.get("/api/cargable/report", params={"period": "PTD", "l3": "A", "l4": "X"})
        assert r.status_code == 200 and r.json()["main"]["kind"] == "l4" and r.json()["main"]["leaf"] and r.json()["filters"]["l4"] == "X"  # X has no L5 here
        alone = c.get("/api/cargable/report", params={"period": "PTD", "l4": "X"}).json()
        assert alone["main"]["kind"] == "l3" and alone["filters"]["l3"] is None
        assert c.get("/api/cargable/report", params={"period": "PTD", "l3": "A", "l5": "P"}).status_code == 404  # L5 needs L4
        assert c.get("/api/cargable/report", params={"period": "PTD", "l4": "Nope"}).status_code == 404


# ---------- a node with nothing below it: it is shown among its siblings, not as an empty «(direct)» table
def test_an_l5_with_no_l6_is_listed_among_its_siblings(syn):
    d = deep(syn)
    r = run(d, l3="A", l4="X", l5="Q")  # «Q» has nothing below it
    m = r["main"]
    assert m["leaf"] is True and m["selected"] == "Q" and m["below"] == "l6" and m["kind"] == "l5"
    assert m["title"] == "Org Unit L5 of A > X"
    assert {x["label"] for x in m["rows"]} == {"P", "Q"}
    assert sum(x["fte"] for x in m["rows"]) == pytest.approx(m["total"]["fte"]) == pytest.approx(17)  # the parent's total, not Q's
    assert r["headline"]["PTD"]["fte"] < m["total"]["fte"]  # the headline is still the selected node
    assert run(d, l3="A", l4="X", l5="P")["main"].get("leaf") is None  # «P» has an L6 below it: the normal table


def test_an_l4_with_no_l5_is_listed_among_its_siblings(syn):
    m = run(syn, l3="A", l4="Y")["main"]
    assert m["leaf"] and m["selected"] == "Y" and m["below"] == "l5" and m["title"] == "Org Unit L4 of A"
    assert [x["label"] for x in m["rows"]] == ["X", "Y"] and m["total"]["fte"] == pytest.approx(19)


def test_a_service_with_no_l4_is_listed_among_the_services(syn):
    f = syn.fact.assign(l4=None)
    m = run(type(syn)(syn.load_id, f, syn.goals, syn.manifest, syn.dq), l3="A")["main"]
    assert m["leaf"] and m["kind"] == "l3" and m["title"] == "Org Unit L3 (services)" and m["selected"] == "A"


def test_l5_and_l6_always_list_the_next_level_even_without_an_l3(syn):
    """An L4 on its own lists the services; but as soon as an L5 is chosen the table is the L6, with or without the L3."""
    d = deep(syn)
    for kw in ({"l3": "A", "l4": "X", "l5": "P"}, {"l4": "X", "l5": "P"}):
        m = run(d, **kw)["main"]
        assert m["kind"] == "l6" and {x["label"] for x in m["rows"]} == {"P1"}, kw
    m = run(d, l4="X", l5="P", l6="P1")["main"]
    assert m["kind"] == "l6" and m["leaf"] and m["below"] == "l7"  # nothing below L6 in the synthetic cut
    assert run(d, l4="X")["main"]["kind"] == "l3"  # the L4-alone case keeps its rule


def options_levels(syn):
    """The level groups of the synthetic cut, most senior first (what the filter offers).

    The order comes from the ladder itself (``ingest.value_rank``, ADR-0045); there is no hand-written list any more.
    """
    names = sorted({str(x) for x in syn.fact["level"].dropna().unique()}, key=lambda n: (value_rank("level", n), n))
    return names


# ---------- Management Level Group filter
def test_the_level_group_filter_narrows_everything_and_has_no_official_target(syn):
    levels = run(syn)["filters"]["options"]["levels"]
    assert levels == options_levels(syn) and len(levels) >= 1
    for lv in levels:
        r = run(syn, level=lv)
        want = syn.fact[(syn.fact["period_type"] == "PTD") & (syn.fact["level"] == lv)]["fte"].sum()
        assert r["headline"]["PTD"]["fte"] == pytest.approx(want), lv
        assert r["label"] == lv and r["filters"]["level"] == lv
        assert r["headline"]["PTD"]["goal_source"] != "official"  # the official target is for Iberia and each L3 only
        assert r["countries"]["total"]["fte"] == pytest.approx(want)  # the country table follows the level
        assert r["trend"]["points"][-1]["fte"] == pytest.approx(want)


def test_the_level_table_ignores_the_level_filter_and_adds_up_to_the_rest_of_the_selection(syn):
    lv = run(syn)["filters"]["options"]["levels"][0]
    r = run(syn, level=lv)
    assert {x["label"] for x in r["levels"]["rows"]} == {x["label"] for x in run(syn)["levels"]["rows"]}  # all levels stay visible
    assert sum(x["fte"] for x in r["levels"]["rows"]) == pytest.approx(r["levels"]["total"]["fte"]) == pytest.approx(run(syn)["headline"]["PTD"]["fte"])


def test_the_level_group_combines_with_country_and_service(syn):
    here = syn.fact[(syn.fact["period_type"] == "PTD") & (syn.fact["country"] == "Spain") & (syn.fact["l3"] == "A")]
    lv = str(here["level"].dropna().iloc[0])  # a level group that has people in Spain in service A
    r = run(syn, country="Spain", l3="A", level=lv)
    want = syn.fact[(syn.fact["period_type"] == "PTD") & (syn.fact["level"] == lv) & (syn.fact["country"] == "Spain") & (syn.fact["l3"] == "A")]["fte"].sum()
    assert r["label"] == f"A · Spain · {lv}" and r["headline"]["PTD"]["fte"] == pytest.approx(want)


def test_an_unknown_level_group_is_refused_and_the_endpoint_takes_it(syn_repo):
    with pytest.raises(views.UnknownNode):
        report.report(syn_repo.get(), [syn_repo.get()], "PTD", level="Nope")
    with TestClient(create_app(syn_repo)) as c:
        lv = c.get("/api/cargable/report", params={"period": "PTD"}).json()["filters"]["options"]["levels"][0]
        ok = c.get("/api/cargable/report", params={"period": "PTD", "level": lv})
        assert ok.status_code == 200 and ok.json()["filters"]["level"] == lv
        assert c.get("/api/cargable/report", params={"period": "PTD", "level": "Nope"}).status_code == 404


# ---------- Impact on the whole cut: the figure that CAN be added up (ADR-0057)
def test_impact_divides_by_the_whole_cut_and_the_rows_add_up_to_their_total(syn):
    r = run(syn)
    base = syn.fact[syn.fact["period_type"] == "PTD"]["std_hrs"].sum()
    assert r["impact_base_hrs"] == pytest.approx(base)
    head = r["head"]
    assert head["impact_pp"] == pytest.approx(head["deficit_h"] / base * 100.0)
    # cada tabla cuadra con su cabecera y dice lo que falta: filas + resto = total, siempre (eso var_pp no lo cumple)
    for table in (r["main"], r["levels"], r["countries"]):
        a = table["adds_up"]
        assert a["rows_sum_pp"] + a["residual_pp"] == pytest.approx(a["total_pp"])
        assert a["total_pp"] == pytest.approx(table["total"]["impact_pp"])
        # y el resto solo puede venir de los objetivos: donde todos miden contra el mismo, es cero
        if not a["mixed_goals"]:
            assert a["residual_pp"] == pytest.approx(0.0, abs=1e-9)


def test_a_filter_narrows_the_numerator_and_never_moves_the_yardstick(syn):
    whole, one = run(syn), run(syn, l3="A")
    assert one["impact_base_hrs"] == pytest.approx(whole["impact_base_hrs"])  # el patron de medida no se mueve
    # la fila del servicio en la pagina sin filtros dice lo mismo que su cabecera cuando se entra en el
    row = next(x for x in whole["main"]["rows"] if x["label"] == "A")
    assert one["head"]["impact_pp"] == pytest.approx(row["impact_pp"])
    # el gap contra el objetivo propio viaja igual, pero mide otra cosa: sobre las horas de la fila, no sobre las de Iberia
    assert one["head"]["var_pp_exact"] == pytest.approx(row["var_pp_exact"])
    assert row["impact_pp"] == pytest.approx(row["deficit_h"] / whole["impact_base_hrs"] * 100.0)


def test_without_a_target_there_is_no_impact_rather_than_a_zero(syn):
    rows = run(syn)["main"]["rows"]
    for x in rows:
        if x["goal_source"] == "none":
            assert x["deficit_h"] is None and x["impact_pp"] is None


# ---------- Foco, the filtered evolution and the shared filter options
def test_focus_deficit_hours_and_rankings_on_the_synthetic_cut(syn):
    f = report.focus(syn, [syn], "PTD")
    head = f["headline"]
    assert f["label"] == "Iberia" and f["table"]["kind"] == "l3"
    want = head["chg_hrs"] - head["goal"] * head["std_hrs"]  # charged hours minus target x available hours
    assert f["table"]["total"]["deficit_h"] == pytest.approx(want)
    for key in ("deficit_h", "gap_pp", "mon_var_kusd"):
        vals = [x["value"] for x in f["rankings"][key]]
        assert vals == sorted(vals), key  # most negative first
    gn = f["gross_net"]
    assert gn["net_h"] == pytest.approx(gn["below_h"] + gn["above_h"]) and gn["below_h"] <= 0 <= gn["above_h"]
    assert f["hours"]["absence_hrs"] >= 0 and f["hours"]["std_hrs"] == pytest.approx(syn.fact[syn.fact["period_type"] == "PTD"]["std_hrs"].sum())


@pytest.mark.parametrize("by", ["level", "country", "mgmt_level", "job_family", "industry"])
def test_focus_dimensions_add_up_to_the_selection(syn, by):
    f = report.focus(syn, [syn], "PTD", by=by)
    assert f["table"]["kind"] == by
    assert sum(r["fte"] for r in f["table"]["rows"]) == pytest.approx(f["headline"]["fte"])
    assert all("deficit_h" in r for r in f["table"]["rows"])


def test_focus_follows_the_filters_like_the_summary(syn):
    f = report.focus(syn, [syn], "PTD", l3="A", level=run(syn)["filters"]["options"]["levels"][0])
    r = run(syn, l3="A", level=f["filters"]["level"])
    assert f["headline"]["fte"] == pytest.approx(r["headline"]["PTD"]["fte"]) and f["table"]["kind"] == r["main"]["kind"]
    assert f["headline"]["goal_source"] != "official"
    with pytest.raises(views.UnknownNode):
        report.focus(syn, [syn], "PTD", by="nonsense")


def test_the_filtered_evolution_is_aligned_to_the_cuts_and_matches_the_report(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    e = report.evolution_for([new, old], "PTD", l3="A")
    assert e["cuts"] == ["2026-10-31", "2026-11-15"] and e["kind"] == "l4" and e["label"] == "A"
    assert set(e["services"]) == {"X", "Y"} and all(len(v) == 2 for v in e["services"].values())  # one point per cut, in cut order
    assert e["points"][-1]["chg"] == pytest.approx(run(new, [new, old], l3="A")["headline"]["PTD"]["chg"])
    unfiltered = report.evolution_for([new, old], "PTD", country="Spain")
    assert unfiltered["points"][-1]["goal_source"] == "dynamic" and unfiltered["kind"] == "l3"


def test_the_trend_carries_the_non_chargeable_mix(syn):
    pts = run(syn)["trend"]["points"]
    assert set(pts[-1]["categories"]) == {"BD", "MD&I", "M&O", "S&U", "PD&R"}
    assert pts[-1]["categories"]["BD"] == pytest.approx(run(syn)["headline"]["PTD"]["categories"]["BD"])


def test_the_new_endpoints(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        foco = c.get("/api/cargable/focus", params={"period": "PTD", "by": "level"})
        assert foco.status_code == 200 and foco.json()["table"]["kind"] == "level"
        assert c.get("/api/cargable/focus", params={"by": "bogus"}).status_code == 422
        assert c.get("/api/cargable/focus", params={"l3": "Nope"}).status_code == 404
        ev = c.get("/api/cargable/evolution", params={"period": "PTD", "l3": "A"})
        assert ev.status_code == 200 and ev.json()["kind"] == "l4"
        plain = c.get("/api/cargable/evolution", params={"period": "PTD"}).json()
        assert "kind" not in plain and "services" in plain  # no filter: the legacy answer, unchanged
        opts = c.get("/api/cargable/filter-options", params={"l3": "A"}).json()
        assert opts["l4"] == ["X", "Y"] and set(opts) == {"countries", "l3", "l4", "l5", "l6", "levels", "mgmt_levels"}


# ---------- Hours: where the hours of one non-chargeable category are
@pytest.mark.parametrize("cat", ["BD", "MD&I", "M&O", "S&U", "PD&R", "Absence"])
def test_hours_of_a_category_add_up_in_every_cut(syn, cat):
    col = report.HOURS_CATS[cat][0]
    h = report.hours(syn, [syn], "PTD", cat)
    d = syn.fact[syn.fact["period_type"] == "PTD"]
    assert h["hours"] == pytest.approx(d[col].fillna(0).sum()) and h["category"]["key"] == cat
    assert h["share"] == pytest.approx(h["hours"] / d["std_hrs"].sum())
    assert [t["key"] for t in h["tables"]] == ["org", "level", "mgmt_level", "country", "job_family", "industry"]
    for t in h["tables"]:
        assert sum(r["hours"] for r in t["rows"]) == pytest.approx(h["hours"]), t["key"]  # a cut never loses hours
        if h["hours"] > 0:
            assert sum(r["share"] for r in t["rows"]) == pytest.approx(1.0), t["key"]
        if t["key"] in ("level", "mgmt_level"):  # un escalafón se lee por senioridad, no por volumen (ADR-0045)
            ranks = [value_rank(t["key"], r["label"]) for r in t["rows"]]
            assert ranks == sorted(ranks), t["key"]
        else:
            assert [r["hours"] for r in t["rows"]] == sorted((r["hours"] for r in t["rows"]), reverse=True)
    assert h["trend"][-1]["share"] == pytest.approx(h["share"])


def test_hours_weight_is_the_rows_own_share_of_available_hours(syn):
    h = report.hours(syn, [syn], "PTD", "S&U")
    org = next(t for t in h["tables"] if t["key"] == "org")
    d = syn.fact[syn.fact["period_type"] == "PTD"]
    for r in org["rows"]:
        part = d[d["l3"] == r["label"]]
        assert r["weight"] == pytest.approx(part["susp_hrs"].sum() / part["std_hrs"].sum()) and r["fte"] == pytest.approx(part["fte"].sum())


def test_hours_follow_the_filters_and_name_the_next_level(syn):
    h = report.hours(syn, [syn], "PTD", "BD", l3="A")
    assert h["label"] == "A" and next(t for t in h["tables"] if t["key"] == "org")["kind"] == "l4"
    assert h["hours"] == pytest.approx(syn.fact[(syn.fact["period_type"] == "PTD") & (syn.fact["l3"] == "A")]["bd_hrs"].sum())
    with pytest.raises(views.UnknownNode):
        report.hours(syn, [syn], "PTD", "XX")


def test_hours_endpoint(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        ok = c.get("/api/cargable/hours", params={"cat": "M&O", "period": "PTD"})
        assert ok.status_code == 200 and ok.json()["category"]["key"] == "M&O"
        assert c.get("/api/cargable/hours", params={"cat": "Nope"}).status_code == 422
        assert c.get("/api/cargable/hours", params={"cat": "BD", "l3": "Nope"}).status_code == 404


# ---------- Analysis: what a single photo does not say
def test_analysis_nodes_are_the_report_rows_cut_by_cut(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    a = report.analysis([new, old], "PTD")
    assert a["cuts"] == ["2026-10-31", "2026-11-15"] and a["kind"] == {"first": "l3", "second": "l4"}
    rep = run(new, [new, old], l3="A")
    node_a = next(r for r in a["persistence"]["rows"] if r["label"] == "A") if any(r["label"] == "A" for r in a["persistence"]["rows"]) else None
    if node_a:  # (nodes under 30 FTE are left out: the synthetic service has 19)
        assert node_a["chg"] == pytest.approx(rep["headline"]["PTD"]["chg"])


def test_analysis_leaves_out_small_nodes_and_follows_the_filters(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    a = report.analysis([new, old], "PTD")
    assert all(r["fte"] >= report.MIN_FTE for r in a["persistence"]["rows"]) and a["persistence"]["counts"]["nodes"] == len(a["persistence"]["rows"])
    f = report.analysis([new, old], "PTD", l3="A")
    assert f["kind"] == {"first": "l4", "second": "l5"} and f["label"] == "A"
    with pytest.raises(views.UnknownNode):
        report.analysis([new, old], "PTD", l3="Nope")
    assert report.analysis([new, old], "PTD", country="Spain")["label"] == "Spain"


def test_the_analysis_endpoint(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        ok = c.get("/api/cargable/analysis", params={"period": "PTD"})
        assert ok.status_code == 200 and set(ok.json()) >= {"review", "persistence", "mix", "hidden", "cuts", "thresholds"}
        assert c.get("/api/cargable/analysis", params={"l3": "Nope"}).status_code == 404


# ---------- Management Level (CL) filter: the fine ladder, inside its group
def test_the_career_level_is_offered_inside_the_chosen_group(syn):
    """El CL solo existe DENTRO de un grupo: con «Leadership» puesto queda el suyo, y con «Analyst» no queda ninguno.

    En el corte sintetico el unico Management Level que traen los datos es «Managing Director», en las dos hojas de
    Leadership (Espana y Portugal, 1 FTE cada una); las demas hojas vienen sin CL, como en el fichero real.
    """
    assert run(syn)["filters"]["options"]["mgmt_levels"] == ["Managing Director"]
    assert run(syn, level="Leadership")["filters"]["options"]["mgmt_levels"] == ["Managing Director"]
    assert run(syn, level="Analyst")["filters"]["options"]["mgmt_levels"] == []


def test_the_career_level_filter_narrows_everything_and_has_no_official_target(syn):
    r = run(syn, mgmt_level="Managing Director")
    want = syn.fact[(syn.fact["period_type"] == "PTD") & (syn.fact["mgmt_level"] == "Managing Director")]["fte"].sum()
    assert r["headline"]["PTD"]["fte"] == pytest.approx(want) == pytest.approx(2)
    assert r["label"] == "Managing Director" and r["filters"]["mgmt_level"] == "Managing Director"
    assert r["headline"]["PTD"]["goal_source"] != "official"  # cualquier recorte usa el objetivo dinamico
    assert r["countries"]["total"]["fte"] == pytest.approx(want)  # la tabla de paises lo sigue
    assert r["trend"]["points"][-1]["fte"] == pytest.approx(want)


def test_the_level_group_table_keeps_the_career_level(syn):
    """La tabla de grupos ignora el filtro de GRUPO (es donde se escoge) pero no el de career level: es un corte mas fino
    dentro de ella, asi que sus filas tienen que sumar el total de la cabecera."""
    r = run(syn, mgmt_level="Managing Director")
    assert [x["label"] for x in r["levels"]["rows"]] == ["Leadership"]
    assert sum(x["fte"] for x in r["levels"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"])


def test_the_career_level_combines_with_its_group_and_with_a_country(syn):
    r = run(syn, country="Spain", level="Leadership", mgmt_level="Managing Director")
    assert r["label"] == "Spain · Leadership · Managing Director"
    assert r["headline"]["PTD"]["fte"] == pytest.approx(1)


def test_an_unknown_career_level_is_refused_and_the_endpoint_takes_it(syn_repo):
    with pytest.raises(views.UnknownNode):
        report.report(syn_repo.get(), [syn_repo.get()], "PTD", mgmt_level="Nope")
    with TestClient(create_app(syn_repo)) as c:
        ok = c.get("/api/cargable/report", params={"period": "PTD", "mgmt_level": "Managing Director"})
        assert ok.status_code == 200 and ok.json()["filters"]["mgmt_level"] == "Managing Director"
        assert c.get("/api/cargable/report", params={"period": "PTD", "mgmt_level": "Nope"}).status_code == 404
        # un CL que existe pero no dentro del grupo elegido tampoco vale
        assert c.get("/api/cargable/report", params={"period": "PTD", "level": "Analyst", "mgmt_level": "Managing Director"}).status_code == 404
        opts = c.get("/api/cargable/filter-options", params={"level": "Leadership"}).json()
        assert opts["mgmt_levels"] == ["Managing Director"]


def test_focus_by_career_level_stays_filtered_so_its_rows_add_up_to_the_header(syn):
    f = report.focus(syn, [syn], "PTD", by="mgmt_level", mgmt_level="Managing Director")
    assert [x["label"] for x in f["table"]["rows"]] == ["Managing Director"]
    assert sum(x["fte"] for x in f["table"]["rows"]) == pytest.approx(f["table"]["total"]["fte"]) == pytest.approx(2)
