"""The report page on the REAL 15/11 cut. The reference numbers are the official report's (``email_productivity_iberia_261115.html``):
Spain 8,831 FTE 85.4 %, Portugal 970 FTE 87.7 %, Andorra 26 FTE 89.6 % (PTD). Skipped when the confidential sources are not present."""

from __future__ import annotations

import pytest

from app.cargable import report, views


@pytest.fixture(scope="module")
def loads(real_cuts):
    from tests.cargable.conftest import stored

    return [stored(c) for c in real_cuts]


@pytest.fixture(scope="module")
def cur(loads):
    return next(ld for ld in loads if ld.manifest["as_of"][0] == "2026-11-15")


def test_no_filter_matches_the_service_view_and_the_summary(cur, loads):
    r = report.report(cur, loads, "PTD")
    assert r["main"]["rows"] == views.by_service(cur, "PTD")["rows"]
    assert r["headline"]["PTD"] == views.summary(cur, "PTD")["total"]
    assert r["trend"]["points"][-1]["chg"] == pytest.approx(r["headline"]["PTD"]["chg"])


def test_the_country_table_matches_the_official_report(cur, loads):
    rows = {x["label"]: x for x in report.report(cur, loads, "PTD")["countries"]["rows"]}
    for name, fte, chg in (("Spain", 8831, 0.854), ("Portugal", 970, 0.877), ("Andorra", 26, 0.896)):
        assert rows[name]["fte"] == pytest.approx(fte, abs=0.6) and rows[name]["chg"] == pytest.approx(chg, abs=0.0006), name


def test_filtering_one_country_gives_its_official_headline(cur, loads):
    for name, fte, chg in (("Spain", 8831, 0.854), ("Portugal", 970, 0.877)):
        h = report.report(cur, loads, "PTD", country=name)["headline"]["PTD"]
        assert h["fte"] == pytest.approx(fte, abs=0.6) and h["chg"] == pytest.approx(chg, abs=0.0006) and h["goal_source"] == "dynamic", name


def test_a_service_lists_its_l4_and_matches_the_service_row(cur, loads):
    r = report.report(cur, loads, "PTD", l3="Digital Core")
    svc = next(x for x in views.by_service(cur, "PTD")["rows"] if x["label"] == "Digital Core")
    assert r["main"]["kind"] == "l4" and r["main"]["title"] == "Org Unit L4 of Digital Core" and len(r["main"]["rows"]) > 5
    assert r["headline"]["PTD"]["chg"] == pytest.approx(svc["chg"]) and r["headline"]["PTD"]["goal"] == pytest.approx(svc["goal"])
    assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(svc["fte"])  # the L4 add up to the service


def test_countries_partition_every_service(cur, loads):
    for l3 in report.options(cur)["l3"]:
        r = report.report(cur, loads, "PTD", l3=l3)
        assert sum(x["fte"] for x in r["countries"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"]), l3


def test_both_filters_and_the_trend_over_the_five_cuts(cur, loads):
    r = report.report(cur, loads, "PTD", country="Portugal", l3="Digital Core")
    assert r["label"] == "Digital Core · Portugal" and 500 < r["headline"]["PTD"]["fte"] < 560
    assert [p["as_of"] for p in r["trend"]["points"]][0] == "2026-09-15" and len(r["trend"]["points"]) == 5
    assert all(p["chg"] is not None for p in r["trend"]["points"])


def test_a_combination_with_no_data_is_refused_clearly(cur, loads):
    with pytest.raises(views.UnknownNode, match="No data"):
        report.report(cur, loads, "PTD", country="Andorra", l3="Song")


def test_commercial_and_strategy_never_appear(cur, loads):
    r = report.report(cur, loads, "QTD")
    text = str([r["main"], r["levels"], r["countries"], r["filters"], r["summary"]])
    assert "Commercial" not in text and "Strategy & Consulting" not in text


def test_consulta_hours_evolution_matches_the_summary_and_the_official_report(cur, loads):
    """«¿Cómo ha evolucionado las horas de M&O?» on the real cuts: the last cut's hours are the summary's, and the share is the
    report's 0.4 % (PTD)."""
    from app.cargable import ask

    class Repo:
        def get_all(self):
            return loads

    a = ask.answer("¿Cómo ha evolucionado las horas de M&O?", cur, "PTD", Repo())
    rows = a["components"][0]["rows"]
    assert [r["label"] for r in rows][0] == "2026-09-15" and len(rows) == 5
    last = rows[-1]["values"]
    summary = views.summary(cur, "PTD")["categories"]["M&O"]
    assert last["M&O hours"]["value"] == pytest.approx(summary["hours"]) and last["% of SAH"]["value"] == pytest.approx(summary["pct"])
    assert last["% of SAH"]["value"] == pytest.approx(0.004, abs=0.0006)


# ---- the Org Unit L4 > L5 > L6 filters on the real cut ------------------------------------------------------------------
def test_each_filter_level_lists_the_next_one_and_the_rows_add_up(cur, loads):
    org: dict[str, str] = {}
    r = report.report(cur, loads, "PTD")
    for level, below in (("l3", "l4"), ("l4", "l5"), ("l5", "l6"), ("l6", "l7")):
        pick = next(x["label"] for x in r["main"]["rows"] if not x["label"].startswith("("))
        org[level] = pick
        r = report.report(cur, loads, "PTD", **org)
        assert r["main"]["kind"] == below, level
        assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"]), level  # a node is the sum of its children
        assert r["headline"]["PTD"]["goal_source"] == ("official" if level == "l3" else "dynamic"), level
    assert r["label"] == " > ".join(org.values())


def test_an_l4_on_its_own_lists_the_services_that_hold_it(cur, loads):
    f = cur.fact.dropna(subset=["l4"])
    shared = f.groupby("l4")["l3"].nunique()
    name = shared[shared > 1].index[0]  # an L4 name that sits under more than one service
    r = report.report(cur, loads, "PTD", l4=name)
    assert r["main"]["kind"] == "l3" and len(r["main"]["rows"]) > 1
    assert sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"])
    assert not set(x["label"] for x in r["main"]["rows"]) & views.hidden_units()
    one_service = report.report(cur, loads, "PTD", l3=r["main"]["rows"][0]["label"], l4=name)
    assert one_service["headline"]["PTD"]["fte"] == pytest.approx(r["main"]["rows"][0]["fte"])  # choosing that L3 gives its slice


def test_hidden_units_are_never_offered_below_an_l3(cur):
    hidden = views.hidden_units()
    opts = report.options(cur)
    assert opts["l4"] and not set(opts["l3"]) & hidden
    under_hidden = set(cur.fact[cur.fact["l3"].isin(hidden)]["l4"].dropna()) - set(cur.fact[~cur.fact["l3"].isin(hidden)]["l4"].dropna())
    assert not under_hidden & set(opts["l4"])


def test_real_nodes_with_nothing_below_show_their_siblings(cur, loads):
    """89 of the 143 L5 of the real cut have no L6: choosing one must still show figures (the node among its siblings)."""
    f = cur.fact[cur.fact["l3"].notna() & ~cur.fact["l3"].isin(views.hidden_units())]
    f = f[f["period_type"] == "PTD"].dropna(subset=["l5"])
    nodes = f.groupby(["l3", "l4", "l5"])["l6"].agg(lambda s: s.dropna().nunique())
    # un nodo sin nadie ya no se ofrece ni se lista (ADR-0053): aqui se mira la FORMA del arbol, no el vacio
    people = f.groupby(["l3", "l4", "l5"])["fte"].sum(min_count=1)
    leaves = [k for k, n in nodes.items() if n == 0 and (people.get(k) or 0) > 0]
    assert len(leaves) > 50
    for l3, l4, l5 in leaves[:20]:
        r = report.report(cur, loads, "PTD", l3=l3, l4=l4, l5=l5)
        m = r["main"]
        assert m["leaf"] and m["selected"] == l5 and m["kind"] == "l5" and m["below"] == "l6"
        assert l5 in {x["label"] for x in m["rows"]}
        assert sum(x["fte"] for x in m["rows"]) == pytest.approx(m["total"]["fte"])
        assert r["headline"]["PTD"]["fte"] >= 0  # (a few nodes carry hours but no people: still a valid answer)


def test_real_l5_and_l6_list_the_next_level_with_or_without_an_l3(cur, loads):
    f = cur.fact[cur.fact["l3"].notna() & ~cur.fact["l3"].isin(views.hidden_units())]
    f = f[f["period_type"] == "PTD"]
    with_l6 = f[f["l6"].notna() & (f["fte"].fillna(0) > 0)].iloc[0]  # con gente: un L6 vacio no se lista (ADR-0053)
    for kw in ({"l3": with_l6.l3, "l4": with_l6.l4, "l5": with_l6.l5}, {"l4": with_l6.l4, "l5": with_l6.l5}):
        r = report.report(cur, loads, "PTD", **kw)
        assert r["main"]["kind"] == "l6" and not r["main"].get("leaf"), kw
        assert any(x["label"] == with_l6.l6 for x in r["main"]["rows"]), kw
    with_l7 = f.dropna(subset=["l7"]).iloc[0]
    for kw in ({"l3": with_l7.l3, "l4": with_l7.l4, "l5": with_l7.l5, "l6": with_l7.l6}, {"l4": with_l7.l4, "l5": with_l7.l5, "l6": with_l7.l6}):
        r = report.report(cur, loads, "PTD", **kw)
        assert r["main"]["kind"] == "l7" and any(x["label"] == with_l7.l7 for x in r["main"]["rows"]), kw


def test_real_level_group_filter(cur, loads):
    """Every level group of the real cut: the headline is exactly that group's people, and the groups add up to Iberia."""
    r0 = report.report(cur, loads, "PTD")
    levels = r0["filters"]["options"]["levels"]
    assert levels[0] == "Accenture Leadership" and "Consultant" in levels and levels.index("Manager") < levels.index("Consultant")  # seniority order
    total = 0.0
    for lv in levels:
        r = report.report(cur, loads, "PTD", level=lv)
        want = cur.fact[(cur.fact["period_type"] == "PTD") & (cur.fact["level"] == lv)]["fte"].sum()
        assert r["headline"]["PTD"]["fte"] == pytest.approx(want), lv
        assert r["headline"]["PTD"]["goal_source"] == "dynamic", lv
        total += r["headline"]["PTD"]["fte"]
    assert total <= r0["headline"]["PTD"]["fte"] + 1e-6  # (people with no level group are the rest)
    r = report.report(cur, loads, "PTD", l3="Digital Core", level="Consultant")
    assert r["main"]["kind"] == "l4" and sum(x["fte"] for x in r["main"]["rows"]) == pytest.approx(r["headline"]["PTD"]["fte"])


# ---- Focus on the real cut: the figures of the demo Focus screen
def test_real_focus_total_iberia(cur, loads):
    f = report.focus(cur, loads, "PTD")
    assert round(f["table"]["total"]["deficit_h"]) == -2738  # hours short of the official target
    assert [x["label"] for x in f["rankings"]["deficit_h"]][:3] == ["Supply Chain and Engineering", "Industry and Enterprise", "Client Groups"]
    assert [x["label"] for x in f["rankings"]["gap_pp"]][:2] == ["Client Groups", "Finance"]
    assert [x["label"] for x in f["rankings"]["mon_var_kusd"]][:2] == ["Industry and Enterprise", "Client Groups"]
    gn = f["gross_net"]
    assert round(gn["below_h"]) == -5637 and round(gn["above_h"]) == 1816 and round(gn["net_h"]) == -3821
    assert gn["hidden_share"] == pytest.approx(0.322, abs=0.001)
    assert round(f["hours"]["unassigned_fte"]) == 617 and f["hours"]["absence_share"] == pytest.approx(0.269, abs=0.0005)
    levels = {r["label"]: round(r["deficit_h"]) for r in f["levels"]["rows"]}
    assert levels["Consultant"] == -2254 and levels["Manager"] == -1341 and levels["Senior Manager"] == 583


def test_real_focus_every_dimension_adds_up(cur, loads):
    for by in ("level", "country", "mgmt_level", "job_family", "industry"):
        f = report.focus(cur, loads, "PTD", by=by)
        assert sum(r["fte"] for r in f["table"]["rows"]) == pytest.approx(f["headline"]["fte"]), by


def test_real_filtered_evolution(cur, loads):
    e = report.evolution_for(loads, "PTD", l3="Digital Core")
    assert e["kind"] == "l4" and len(e["cuts"]) == len(loads) and all(len(v) == len(loads) for v in e["services"].values())
    r = report.report(cur, loads, "PTD", l3="Digital Core")
    assert e["points"][-1]["chg"] == pytest.approx(r["headline"]["PTD"]["chg"])


# ---- Hours on the real cut: the figures of the demo's «dónde están esas horas» screen
def test_real_hours_of_s_and_u(cur, loads):
    h = report.hours(cur, loads, "PTD", "S&U")
    assert round(h["hours"]) == 39373 and h["share"] == pytest.approx(0.0628, abs=0.0001)
    assert [round(t["hours"]) for t in (h["trend"][0], h["trend"][-1])] == [54329, 39373]  # 15 Sep -> 15 Nov
    org = next(t for t in h["tables"] if t["key"] == "org")
    top = org["rows"][0]
    assert top["label"] == "Digital Core" and round(top["hours"]) == 15998 and top["share"] == pytest.approx(0.406, abs=0.001) and top["weight"] == pytest.approx(0.059, abs=0.001)
    levels = {r["label"]: round(r["hours"]) for r in next(t for t in h["tables"] if t["key"] == "level")["rows"]}
    assert levels["Consultant"] == 15234 and levels["Analyst"] == 15207
    country = {r["label"]: round(r["hours"]) for r in next(t for t in h["tables"] if t["key"] == "country")["rows"]}
    assert country["Spain"] == 36804 and country["Portugal"] == 2569


def test_real_hours_of_absence_and_every_category_reconciles(cur, loads):
    a = report.hours(cur, loads, "PTD", "Absence")
    assert a["share"] == pytest.approx(0.269, abs=0.0005)
    d = cur.fact[cur.fact["period_type"] == "PTD"]
    for cat, (col, _) in report.HOURS_CATS.items():
        h = report.hours(cur, loads, "PTD", cat)
        assert h["hours"] == pytest.approx(d[col].fillna(0).sum()), cat
        assert all(sum(r["hours"] for r in t["rows"]) == pytest.approx(h["hours"]) for t in h["tables"]), cat


# ---- Analysis on the real cuts: the figures of the demo's «Análisis» screen
@pytest.fixture(scope="module")
def analysis(loads):
    return report.analysis(loads, "PTD")


def test_real_analysis_review_list(analysis):
    rows = analysis["review"]["rows"]
    assert [r["label"] for r in rows][:4] == ["Digital Core > AI and Data", "Song > Marketing", "Supply Chain and Engineering", "Supply Chain and Engineering > Manufacturing & Operations"]
    first = rows[0]
    assert round(first["sustained_h"]) == -4508 and round(first["deficit_h"]) == -4508 and (first["cuts_below"], first["cuts_present"]) == (5, 5)
    assert first["chronic"] and first["trend"] == "worsens" and first["made_of"]["key"] == "S&U"
    assert round(first["made_of"]["excess_pp"], 1) == 4.3 and round(first["made_of"]["unassigned_fte"]) == 89
    ie = next(r for r in rows if r["label"] == "Industry and Enterprise")  # four cuts of five below: the deficit is discounted
    assert round(ie["sustained_h"]) == -1134 and round(ie["deficit_h"]) == -1417 and (ie["cuts_below"], ie["cuts_present"]) == (4, 5) and not ie["chronic"]
    assert all(r["sustained_h"] < 0 for r in rows) and [r["sustained_h"] for r in rows] == sorted(r["sustained_h"] for r in rows)


def test_real_analysis_persistence_counts_noise_and_trend(analysis):
    assert analysis["persistence"]["counts"] == {"chronic": 14, "improves": 26, "worsens": 6, "nodes": 42}
    by = {r["label"]: r for r in analysis["persistence"]["rows"]}
    marketing = by["Song > Marketing"]
    assert round(marketing["trend_pp"], 1) == 3.2 and round(marketing["noise_pp"], 1) == 4.5 and round(marketing["worst"], 1) == -28.6
    assert by["Client Groups"]["last_jump_unusual"] and not by["Supply Chain and Engineering > Manufacturing & Operations"]["last_jump_unusual"]
    assert [round(g, 1) for g in marketing["gaps"]] == [-28.6, -21.4, -25.5, -24.0, -19.6]


def test_real_analysis_rate_and_mix_add_up_to_the_real_total(analysis):
    m = analysis["mix"]
    assert (m["from"], m["to"]) == ("2026-10-31", "2026-11-15") and round(m["total_pp"], 1) == 0.8 and round(m["mix_pp"], 1) == 0.1
    assert m["rate_pp"] + m["mix_pp"] + m["unassigned_pp"] == pytest.approx(m["total_pp"])  # nothing is spread out of sight
    assert abs(m["unassigned_pp"]) < 0.05 and m["dominant"] == "rate"
    song = next(r for r in m["rows"] if r["label"] == "Song")
    assert round(song["contribution_pp"], 1) == -0.2 and round(song["rate_pp"], 1) == 0.3 and round(song["mix_pp"], 1) == -0.5
    assert round(song["chg_from"], 3) == 0.795 and round(song["chg_to"], 3) == 0.824


def test_real_analysis_what_a_healthy_aggregate_hides(analysis):
    rows = analysis["hidden"]["rows"]
    assert [r["label"] for r in rows][:4] == ["Digital Core", "Song", "Supply Chain and Engineering", "Industry and Enterprise"]
    dc = rows[0]
    assert dc["looks_healthy"] and round(dc["internal_deficit_h"]) == -4750 and (dc["units_below"], dc["units"]) == (2, 9) and dc["worst"]["label"] == "AI and Data"
    song = rows[1]
    assert not song["looks_healthy"] and round(song["internal_deficit_h"]) == -2660 and (song["units_below"], song["units"]) == (3, 7)
    assert next(r for r in rows if r["label"] == "Industry and Enterprise")["looks_healthy"]  # -0.9 pp is not below -1.0


def test_real_analysis_follows_the_filters(loads):
    a = report.analysis(loads, "PTD", l3="Digital Core")
    assert a["kind"] == {"first": "l4", "second": "l5"} and a["label"] == "Digital Core"
    assert all(r["path"][0] in {x["path"][0] for x in a["persistence"]["rows"]} for r in a["review"]["rows"])
    assert all(r["label"] != "Song > Marketing" for r in a["review"]["rows"])  # the alarms are the selection's, not Iberia's
    spain = report.analysis(loads, "PTD", country="Spain")
    assert spain["label"] == "Spain" and spain["review"]["rows"][0]["label"] != ""
