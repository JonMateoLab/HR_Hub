"""Ask of the HC Plan on the synthetic export: what it understands in three languages, what it refuses, what it shows."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable.api import create_app
from app.hcplan import ask
from app.hcplan.store import PlanStore


def table(a: dict, i: int = 0) -> dict:
    return [c for c in a["components"] if c["type"] == "table"][i]


def rows(a: dict) -> dict[str, dict]:
    return {r["label"]: {k: v["value"] for k, v in r["values"].items()} for r in table(a)["rows"]}


def seg(plan, key):
    return next(r for r in plan.segments()["rows"] if r["key"] == key)


def test_joiners_by_segment_match_the_engine(syn_plan):
    a = ask.answer("How many joiners are planned by segment?", syn_plan)
    assert a["verified"] and a["outcome"] == "verified"
    got = rows(a)
    for key, label in (("MU", "MU (SPP)"), ("ATC_ES", "ATC Spain"), ("GO_PT", "GO Portugal")):
        assert got[label]["FY27"] == pytest.approx(seg(syn_plan, key)["cur"]["tot_j"]), label
        assert got[label]["FY26"] == pytest.approx(seg(syn_plan, key)["prior"]["tot_j"]), label
    assert table(a)["total"]["FY27"]["value"] == pytest.approx(seg(syn_plan, "Total")["cur"]["tot_j"])


TRIOS = [
    ("How many joiners are planned by segment?", "¿Cuántas incorporaciones hay previstas por segmento?", "Quantas contratações estão previstas por segmento?"),
    ("What is the voluntary attrition of ATC Spain?", "¿Cuántas bajas voluntarias hay en ATC Spain?", "Quantas saídas voluntárias há em ATC Spain?"),
    ("How many promotions in Portugal?", "¿Cuántas promociones hay en Portugal?", "Quantas promoções há em Portugal?"),
    ("Where are the involuntary exits by country?", "¿Dónde están las bajas involuntarias por país?", "Onde estão as saídas involuntárias por país?"),
    ("How has headcount evolved by month?", "¿Cómo ha evolucionado la plantilla por mes?", "Como evoluiu o headcount por mês?"),
]


@pytest.mark.parametrize("trio", TRIOS, ids=[f"q{i + 1}" for i in range(len(TRIOS))])
def test_the_same_question_in_english_spanish_and_portuguese_gets_the_same_answer(syn_plan, trio):
    en, es, pt = (ask.answer(q, syn_plan) for q in trio)
    for a in (es, pt):
        assert a["outcome"] == en["outcome"] == "verified"
        assert a["answer_md"] == en["answer_md"]
        assert [r["label"] for r in table(a)["rows"]] == [r["label"] for r in table(en)["rows"]]


def test_a_unit_question_is_about_that_unit_not_the_whole_mu(syn_plan):
    a = ask.answer("How many joiners in Alpha?", syn_plan)
    assert a["answer_md"].startswith("Alpha:")
    assert set(rows(a)) == {"Alpha"}
    alpha = syn_plan.fy_metrics(2027, l3="Alpha")
    assert rows(a)["Alpha"]["FY27"] == pytest.approx(alpha["tot_j"])


def test_ampersand_and_and_are_the_same_in_a_name(syn_plan):
    # «&» and «and» alike: the names of the data come with either
    assert ask._plain("Supply Chain & Engineering") == ask._plain("Supply Chain and Engineering")


def test_a_hidden_unit_is_refused_and_never_named_with_figures(syn_plan):
    a = ask.answer("What is the attrition of Commercial?", syn_plan)
    assert a["outcome"] == "unsupported" and a["components"] == []
    assert "not shown" in a["answer_md"] and not any(ch.isdigit() for ch in a["answer_md"])


def test_ranking_names_the_highest_rate_among_units_of_enough_size(syn_plan):
    a = ask.answer("Which unit has the highest attrition rate?", syn_plan)
    assert "The highest attrition rate is" in a["answer_md"]
    first = table(a)["rows"][0]["label"]
    assert first in {"Alpha", "Beta"}
    rates = [r["values"]["Rate FY27"]["value"] for r in table(a)["rows"]]
    assert rates == sorted(rates, reverse=True)


def test_by_quarter_gives_four_rows_that_add_up(syn_plan):
    a = ask.answer("headcount of Alpha by quarter", syn_plan)
    t = table(a)
    assert [r["label"] for r in t["rows"]] == ["Q1", "Q2", "Q3", "Q4"]
    j = [r["values"]["Joiners"]["value"] for r in t["rows"]]
    assert sum(j) == pytest.approx(syn_plan.fy_metrics(2027, l3="Alpha")["tot_j"])


def test_a_quarter_filter_changes_the_figures_and_says_so(syn_plan):
    a = ask.answer("How many exits in Q1?", syn_plan)
    assert "in Q1" in a["answer_md"]
    assert any("Q1" in x for x in a["assumptions"])
    q1 = sum(seg(syn_plan, k)["cur"]["tot_a"] for k in ("MU",))  # the whole year is more than the quarter
    assert rows(a)["MU (SPP)"]["FY27"] < q1


def test_what_it_does_not_understand_is_said_with_suggestions(syn_plan):
    a = ask.answer("hello", syn_plan)
    assert a["outcome"] == "unsupported" and a["components"] == [] and a["next_steps"]
    b = ask.answer("How many joiners in FY26?", syn_plan)
    assert b["outcome"] == "unsupported" and "FY27" in b["answer_md"]


def test_every_answer_carries_the_actuals_versus_plan_caveat(syn_plan):
    a = ask.answer("How many people do we have?", syn_plan)
    assert "actuals through Oct 2026" in a["assumptions"][0]


def test_ask_over_the_api(syn_plan):
    c = TestClient(create_app(hcplan=PlanStore(plan=syn_plan)))
    r = c.post("/api/hcplan/ask", json={"question": "Which unit has the highest attrition rate?"})
    assert r.status_code == 200 and r.json()["verified"]
    assert c.post("/api/hcplan/ask", json={"question": ""}).status_code == 422


# ---- questions that once failed: each one is kept here with the answer it must give ------------------------------
def test_a_unit_and_a_level_give_that_level_of_that_unit(syn_plan):
    a = ask.answer("How many Analysts are there in Alpha?", syn_plan)  # the plural names the level, the unit names the unit
    assert [r["label"] for r in table(a)["rows"]] == ["Analyst · Alpha"]
    assert a["answer_md"].startswith("Analyst · Alpha:") and "The whole Alpha" in a["answer_md"]
    alpha = syn_plan.fy_metrics(2027, l3="Alpha", mlg="Analyst")
    assert rows(a)["Analyst · Alpha"]["End FY27 (plan)"] == pytest.approx(alpha["end"])


def test_by_level_inside_a_unit_breaks_that_unit_down(syn_plan):
    for q in ("joiners in Alpha by level", "¿Cuántos joiners hay en Alpha por level?"):
        a = ask.answer(q, syn_plan)
        assert table(a)["title"].startswith("Joiners by level"), q
        assert [r["label"] for r in table(a)["rows"]] == ["Analyst"], q
        assert table(a)["total"]["FY27"]["value"] == pytest.approx(syn_plan.fy_metrics(2027, l3="Alpha")["tot_j"])


def test_a_name_the_export_does_not_have_is_refused_not_ignored(syn_plan):
    a = ask.answer("joiners of Keepler", syn_plan)
    assert a["outcome"] == "unsupported" and a["components"] == []
    assert "«Keepler»" in a["answer_md"] and "Alpha" in a["answer_md"]  # it says what it did not find and what it has
    for ok in ("joiners of Alpha in October", "How many Managers in Alpha?", "joiners ATC Spain Q2", "exits FY27 Portugal"):
        assert ask.answer(ok, syn_plan)["outcome"] != "unsupported" or "«" not in ask.answer(ok, syn_plan)["answer_md"], ok


def test_va_joiners_are_the_inorganic_ones(syn_plan):
    for q in ("Show me the V&A joiners", "Dime los V&A joiners", "Mostre os joiners V&A"):
        a = ask.answer(q, syn_plan)
        assert "V&A" in table(a)["title"], q
        assert rows(a)["MU (SPP)"]["FY27"] == pytest.approx(seg(syn_plan, "MU")["cur"]["inorg_j"]), q


def test_colloquial_ways_of_saying_exits(syn_plan):
    for q in ("How many people leave Alpha?", "¿Cuánta gente se va de Alpha?", "Quantas pessoas saem de Alpha?"):
        a = ask.answer(q, syn_plan)
        assert "exits" in table(a)["title"].lower(), q
        assert rows(a)["Alpha"]["FY27"] == pytest.approx(syn_plan.fy_metrics(2027, l3="Alpha")["tot_a"]), q


def test_comparing_two_units_speaks_about_both(syn_plan):
    a = ask.answer("Compare headcount of Alpha and Beta", syn_plan)
    assert set(rows(a)) == {"Alpha", "Beta"}
    assert "Alpha:" in a["answer_md"] and "Beta:" in a["answer_md"]


def test_a_month_gives_that_month_and_says_actual_or_plan(syn_plan):
    for q in ("exits in October", "¿Cuántas bajas hubo en octubre?", "Quantas saídas em outubro?"):
        a = ask.answer(q, syn_plan)
        assert [r["label"] for r in table(a)["rows"]] == ["Oct 2026"], q
        assert "(actual)" in a["answer_md"], q
        oct_ = next(p for p in syn_plan.evolution("MU")["points"] if p["label"] == "Oct 2026")
        assert oct_["tot_a"] > 0
    nov = ask.answer("exits in November", syn_plan)
    assert "(plan)" in nov["answer_md"]


def test_a_month_inside_a_quarter_total_is_refused_with_what_exists(syn_plan):
    a = ask.answer("joiners in March", syn_plan)
    assert a["outcome"] == "unsupported" and "Feb 2027" in a["answer_md"] and "Q3" in a["answer_md"]


def test_a_series_that_asks_about_one_metric_speaks_about_it(syn_plan):
    a = ask.answer("joiners of Alpha by quarter", syn_plan)
    assert "joiners in FY27. By quarter: Q1" in a["answer_md"]


# ---- «why»: what explains a change ---------------------------------------------------------------------------------
def bridge_values(a: dict, col: str) -> list[float]:
    return [r["values"][col]["value"] for r in table(a, 0)["rows"]]


def test_why_headcount_gives_a_bridge_that_closes(syn_plan):
    a = ask.answer("Why does the headcount change in Alpha?", syn_plan)
    assert "why headcount changes in Alpha" in a["understood"]
    labels = [r["label"] for r in table(a, 0)["rows"]]
    assert labels[0] == "Start of the year" and labels[-1].startswith("End of the year")
    for col in ("FY27", "FY26"):
        v = bridge_values(a, col)
        assert v[0] + sum(v[1:-1]) == pytest.approx(v[-1]), col  # start + every flow (the rest included) = end
    alpha = syn_plan.fy_metrics(2027, l3="Alpha")
    assert bridge_values(a, "FY27")[0] == pytest.approx(alpha["beg"]) and bridge_values(a, "FY27")[-1] == pytest.approx(alpha["end"])


def test_why_in_spanish_with_a_typo_and_a_level_word(syn_plan):
    a = ask.answer("Por que incrementa mucho los analistas de Alpha?", syn_plan)
    assert "Analyst · Alpha" in a["understood"]
    assert a["answer_md"].startswith("It does not increase:")  # it falls: the answer says so instead of explaining a rise
    b = ask.answer("Por que incrementa mucho los analystt de Alpha?", syn_plan)
    assert "Analyst · Alpha" in b["understood"]  # a slip of the keyboard is mended


def test_baja_as_a_verb_is_not_exits(syn_plan):
    a = ask.answer("¿Por qué baja la plantilla de Alpha?", syn_plan)
    assert "why headcount changes" in a["understood"]
    b = ask.answer("¿Por qué aumentan las bajas de Alpha?", syn_plan)
    assert "why exits change" in b["understood"]


def test_why_exits_says_who_contributes(syn_plan):
    a = ask.answer("Why do the exits grow in the MU?", syn_plan)
    t = table(a, 0)
    assert t["title"].startswith("Exits by unit")
    got = {r["label"]: r["values"] for r in t["rows"]}
    assert set(got) == {"Alpha", "Beta"}  # the hidden unit is not listed
    for u in ("Alpha", "Beta"):
        change = syn_plan.fy_metrics(2027, l3=u)["tot_a"] - syn_plan.fy_metrics(2026, l3=u)["tot_a"]
        assert got[u]["Change"]["value"] == pytest.approx(change), u
    total = syn_plan.fy_metrics(2027)["tot_a"] - syn_plan.fy_metrics(2026)["tot_a"]
    assert got["Beta"]["Share of the change"]["value"] == pytest.approx((syn_plan.fy_metrics(2027, l3="Beta")["tot_a"] - syn_plan.fy_metrics(2026, l3="Beta")["tot_a"]) / total * 100)


def test_why_with_one_row_to_break_down_still_answers(syn_plan):
    a = ask.answer("Why do the exits grow in Alpha?", syn_plan)  # Alpha has a single level: there is nothing to split
    assert a["verified"] and "exits" in a["answer_md"] and "Voluntary exits change by" in a["answer_md"]
