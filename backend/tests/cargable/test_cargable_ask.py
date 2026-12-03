"""Consulta of the chargeability monitor on the synthetic pivot (no confidential data).

The contract: the answer is built ONLY from ``views`` / ``alerts`` (same figures as the other pages), a question it cannot map
is answered honestly with suggestions, and nothing is invented.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.cargable import ask, views
from app.cargable.api import create_app


def comp(a: dict, kind: str) -> dict:
    return next(c for c in a["components"] if c["type"] == kind)


# ---------- formatting (Spanish numbers, the report's minus sign)
def test_number_formats_are_spanish_and_never_show_minus_zero():
    assert ask._num(-1234.56) == "−1.234,6"
    assert ask._num(-0.04) == "0,0"
    assert ask._pct(0.857117) == "85,7 %"
    assert ask._pp(-0.4) == "−0,4 pp" and ask._pp(1.3) == "+1,3 pp" and ask._pp(0) == "0,0 pp"
    assert ask._kusd(-194.9) == "−194,9 $K"
    assert ask._pct(None) == "No data" and ask._pp(None) == "No data" and ask._kusd(None) == "No data"


# ---------- overall
def test_how_are_we_doing_quotes_the_summary_figures_and_nothing_else(syn, syn_repo):
    a = ask.answer("How are we doing?", syn, "PTD", syn_repo)
    t = views.summary(syn, "PTD")["total"]
    assert a["verified"] and a["outcome"] == "verified"
    assert comp(a, "kpi")["value"]["display"] == ask._pct(t["chg"])
    assert (
        ask._pct(t["chg"]) in a["answer_md"]
        and ask._pct(t["goal"]) in a["answer_md"]
        and ask._pp(t["var_pp"]) in a["answer_md"]
    )
    assert a["tool_calls"][0]["tool"].startswith("cargable.")
    assert a["next_steps"] and all(s["question"] == s["label"] for s in a["next_steps"])


def test_period_in_the_question_overrides_the_selected_one(syn, syn_repo):
    a = ask.answer("How are we doing this quarter?", syn, "PTD", syn_repo)
    assert a["tool_calls"][0]["args"]["period"] == "QTD" and "QTD" in a["understood"]
    b = ask.answer("How are we doing?", syn, "QTD", syn_repo)  # no mention: the selected period is kept
    assert b["tool_calls"][0]["args"]["period"] == "QTD"
    qtd = views.summary(syn, "QTD")["total"]
    assert comp(b, "kpi")["value"]["display"] == ask._pct(qtd["chg"])


# ---------- a named node
def test_a_named_level_answers_with_its_own_kpi(syn, syn_repo):
    a = ask.answer("How is Manager doing?", syn, "PTD", syn_repo)
    row = next(r for r in views.by_level(syn, "PTD")["rows"] if r["label"] == "Manager")
    k = comp(a, "kpi")
    assert k["label"] == "Manager" and k["value"]["display"] == ask._pct(row["chg"])
    assert any("Target" in n for n in k["notes"])


# ---------- breakdowns
def test_services_are_ranked_worst_first_and_the_table_matches_the_view(syn, syn_repo):
    a = ask.answer("Which services are furthest below target?", syn, "PTD", syn_repo)
    rows = views.by_service(syn, "PTD")["rows"]
    t = comp(a, "table")
    worst = min(rows, key=lambda r: r["var_pp_exact"])
    assert t["rows"][0]["label"] == worst["label"] and worst["label"] in a["answer_md"]
    assert t["rows_total"] == len(rows)
    assert t["rows"][0]["values"]["Chargeability"]["display"] == ask._pct(worst["chg"])


def test_by_country_lists_the_countries_of_the_cut(syn, syn_repo):
    a = ask.answer("And by country?", syn, "PTD", syn_repo)
    labels = {r["label"] for r in comp(a, "table")["rows"]}
    assert {"Spain", "Portugal"} <= labels
    assert a["tool_calls"][0]["args"]["dim"] == "country"


# ---------- alerts and evolution
def test_alerts_answer_comes_from_the_alert_engine(syn, syn_repo):
    a = ask.answer("What alerts are there and what explains them?", syn, "PTD", syn_repo)
    assert a["tool_calls"][0]["tool"] == "cargable.alerts"
    assert "business alerts" in a["answer_md"].lower()


def test_evolution_uses_every_cut_in_the_repository(syn_two_cuts):
    load = syn_two_cuts.get()
    a = ask.answer("How has chargeability evolved by cut?", load, "PTD", syn_two_cuts)
    t = comp(a, "table")
    assert [r["label"] for r in t["rows"]] == [
        "2026-10-31",
        "2026-11-15",
    ]  # ordered by date, not by save order
    assert "2 cuts" in a["answer_md"]


# ---------- honesty
@pytest.mark.parametrize(
    "q", ["What is the weather in Madrid?", "Tell me a joke", "Revenue against plan", "¿Cuál es el tiempo en Madrid?", "Conta-me uma piada"]
)
def test_an_unrelated_question_is_declined_with_suggestions_and_no_figures(syn, syn_repo, q):
    a = ask.answer(q, syn, "PTD", syn_repo)
    assert a["outcome"] == "clarify" and not a["verified"] and a["components"] == []
    assert len(a["next_steps"]) >= 3 and "I can't answer that yet" in a["answer_md"]
    assert not any(ch.isdigit() for ch in a["answer_md"])


def test_every_suggested_question_is_actually_answered(syn, syn_repo):
    for q in ask.SUGGESTIONS:
        assert ask.answer(q, syn, "PTD", syn_repo)["outcome"] == "verified", q


# ---------- API
def test_ask_endpoint_roundtrip_and_validation(syn_repo):
    with TestClient(create_app(syn_repo)) as c:
        r = c.post("/api/cargable/ask", json={"question": "How are we doing?", "period": "QTD"})
        assert r.status_code == 200
        body = r.json()
        assert body["verified"] and body["components"][0]["type"] == "kpi" and "QTD" in body["understood"]
        assert (
            c.post("/api/cargable/ask", json={"question": "How are we doing?", "period": "XXX"}).status_code == 422
        )
        assert c.post("/api/cargable/ask", json={"question": ""}).status_code == 422
        assert (
            c.post("/api/cargable/ask", json={"question": "How are we doing?", "as_of": "2001-01-01"}).status_code
            == 404
        )


# ---------- nodes with no target go last
def _row(label, var):
    return {
        "label": label, "chg": 0.8, "goal": None if var is None else 0.85, "var_pp": var, "var_pp_exact": var,
        "fte": 10.0, "mon_var_kusd": None if var is None else var * 10,
    }  # fmt: skip


def test_rows_without_a_target_are_ranked_last_not_as_if_on_target():
    rows = [_row("Sin objetivo A", None), _row("Mejor", 2.0), _row("Peor", -5.0), _row("En objetivo", 0.0), _row("Sin objetivo B", None)]
    ordered = [r["label"] for r in ask._worst_first(rows)]
    assert ordered == ["Peor", "En objetivo", "Mejor", "Sin objetivo A", "Sin objetivo B"]


def test_the_headline_ignores_nodes_without_target_and_says_where_they_went():
    s = ask._worst_sentence("service", ask._worst_first([_row("Sin objetivo", None), _row("Peor", -5.0), _row("Mejor", 2.0)]))
    assert "**Peor**" in s and "Sin objetivo" not in s.split("**Peor**")[0] and "come last" in s
    none = ask._worst_sentence("service", ask._worst_first([_row("X", None), _row("Y", None)]))
    assert "no node has a target" in none and "**X**" not in none


def test_the_services_answer_puts_the_one_without_target_at_the_end(syn, syn_repo, monkeypatch):
    fake = {"rows": [_row("Alfa", None), _row("Beta", 1.0), _row("Gamma", -3.0)]}
    monkeypatch.setattr(views, "by_service", lambda load, period: fake)
    a = ask.answer("Which services are furthest below target?", syn, "PTD", syn_repo)
    assert [r["label"] for r in comp(a, "table")["rows"]] == ["Gamma", "Beta", "Alfa"]
    assert "**Gamma**" in a["answer_md"] and "come last" in a["answer_md"]


# ---------- evolution of HOURS (a category's sum per cut and its share of the SAH), not of the chargeability
def _with_hours(load, **cols):
    import dataclasses

    return dataclasses.replace(load, fact=load.fact.assign(**cols))


def test_the_hours_of_a_category_are_answered_with_hours_and_share_of_sah_not_chargeability(syn_two_cuts):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    loads = [_with_hours(new, mo_hrs=10.0), _with_hours(old, mo_hrs=20.0)]

    class Repo:
        def get_all(self):
            return loads

    a = ask.answer("How have the hours of M&O evolved", loads[0], "PTD", Repo())
    t = comp(a, "table")
    assert t["title"] == "M&O hours by cut (PTD)" and t["columns"] == ["M&O hours", "SAH", "% of SAH", "vs previous cut"]
    assert [r["label"] for r in t["rows"]] == ["2026-10-31", "2026-11-15"]  # by date, not by the order they were given
    for r, ld, per_leaf in zip(t["rows"], [loads[1], loads[0]], (20.0, 10.0), strict=True):
        d = ld.fact[ld.fact["period_type"] == "PTD"]
        assert r["values"]["M&O hours"]["value"] == pytest.approx(per_leaf * len(d))
        assert r["values"]["SAH"]["value"] == pytest.approx(d["std_hrs"].sum())
        assert r["values"]["% of SAH"]["value"] == pytest.approx(per_leaf * len(d) / d["std_hrs"].sum())
    assert t["rows"][0]["values"]["vs previous cut"]["display"] == "—"  # nothing before the first cut
    assert "chargeability" not in a["answer_md"].lower() and "SAH" in a["answer_md"] and a["verified"]


def test_the_hours_follow_the_period_of_the_question(syn_two_cuts):
    new = syn_two_cuts.get()
    ptd = comp(ask.answer("How have the hours of S&U evolved?", _with_hours(new, susp_hrs=5.0), "PTD", None), "table")
    qtd = comp(ask.answer("How have the hours of S&U evolved?", _with_hours(new, susp_hrs=5.0), "QTD", None), "table")
    assert ptd["title"].endswith("(PTD)") and qtd["title"].endswith("(QTD)")
    assert qtd["rows"][0]["values"]["SAH"]["value"] > ptd["rows"][0]["values"]["SAH"]["value"]  # QTD hours accumulate


def test_chargeable_hours_are_a_measure_too_and_plain_chargeability_still_works(syn, syn_repo):
    h = ask.answer("How have the chargeable hours evolved?", syn, "PTD", syn_repo)
    assert comp(h, "table")["title"].startswith("Chargeable hours by cut")
    c = ask.answer("How has chargeability evolved by cut?", syn, "PTD", syn_repo)
    assert comp(c, "table")["title"] == "Evolution by cut"  # the old answer is untouched


def test_a_category_without_evolution_answers_about_that_category(syn, syn_repo):
    a = ask.answer("How many hours of M&O are there?", _with_hours(syn, mo_hrs=7.0), "PTD", syn_repo)
    assert a["answer_md"].startswith("The hours of **M&O**") and "SAH" in a["answer_md"]


# ---------- the same question in English, Spanish and Portuguese gets the same answer
SAME_QUESTION = [
    (["How are we doing?", "¿Cómo vamos?", "Como estamos?"], "kpi", "Chargeability Iberia"),
    (["Which services are furthest below target?", "¿Qué servicios van peor frente al objetivo?", "Quais serviços estão piores face ao objetivo?"], "table", "By service"),
    (["And by country?", "¿Y por país?", "E por país?"], "table", "By country"),
    (["What alerts are there and what explains them?", "¿Qué alertas hay y qué las explica?", "Que alertas existem e o que as explica?"], "none", "business alerts"),
    (["How has chargeability evolved by cut?", "¿Cómo ha evolucionado la chargeability por corte?", "Como evoluiu a chargeability por corte?"], "table", "Evolution by cut"),
    (["How have the hours of M&O evolved?", "¿Cómo han evolucionado las horas de M&O?", "Como evoluíram as horas de M&O?"], "table", "M&O hours by cut (PTD)"),
]


@pytest.mark.parametrize(("questions", "kind", "title"), SAME_QUESTION, ids=[g[2] for g in SAME_QUESTION])
def test_the_same_question_in_three_languages_gets_the_same_answer(syn, syn_repo, questions, kind, title):
    answers = [ask.answer(q, syn, "PTD", syn_repo) for q in questions]
    for q, a in zip(questions, answers, strict=True):
        assert a["outcome"] == "verified", q
        if kind == "none":  # the synthetic pivot has no alerts: only the sentence
            assert title in a["answer_md"].lower(), q
            continue
        c = comp(a, kind)
        assert (c.get("title") or c.get("label")) == title, q
    assert len({a["answer_md"] for a in answers}) == 1  # and the answer is written in English whatever the language asked
