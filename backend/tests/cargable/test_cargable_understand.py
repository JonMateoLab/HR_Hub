"""How a question is read (``understand``), on a small made-up organisation: names with «&»/«and», initials («HPS»), a name that
means two things, the same unit name under two services, and the dimension asked («por Job Family Group»). No numbers here."""

from __future__ import annotations

import pandas as pd
import pytest

from app.cargable import understand, views
from app.cargable.repo import StoredLoad

PATHS = [
    "Digital Core",
    "Digital Core > AI and Data",
    "Digital Core > AI and Data > Keepler",
    "Digital Core > Oracle",
    "Talent",
    "Talent > AI and Data",
    "Finance",
    "Song",
    "Song > Finance",
    "Industry and Enterprise",
    "Industry and Enterprise > Health & Public Service",
    "Oracle Partners > Oracle",  # a second «Oracle», at the same depth as Digital Core's
]


@pytest.fixture()
def load() -> StoredLoad:
    rows = [{"node_path": p, "country": c, "industry": i, "level": lv} for p in PATHS for c, i, lv in
            [("Spain", "Health & Public Service", "Manager"), ("Portugal", "Products", "Analyst")]]  # fmt: skip
    return StoredLoad("t", pd.DataFrame(rows), pd.DataFrame(), {"as_of": ["2026-11-15"]}, {})


def read(q, load):
    return understand.parse(q, load)


def test_a_name_is_compared_without_accents_case_or_ampersands():
    assert understand.key("AI&Data") == understand.key("AI and Data") == "ai and data"
    assert understand.key("Health & Public Service") == "health and public service"
    assert understand.key("España") == "espana"


def test_a_unit_inside_a_service_is_read_as_the_full_path(load):
    p = read("¿Dónde tengo los problemas de AI&Data de Digital Core?", load)
    assert p.intent == "problems" and p.scope.path == "Digital Core > AI and Data" and not p.clarify


def test_one_name_under_two_services_asks_which_and_the_answer_reads_back(load):
    p = read("¿Dónde tengo los problemas de AI&Data?", load)
    assert p.clarify and {o["label"] for o in p.clarify} == {"Digital Core > AI and Data", "Talent > AI and Data"}
    chosen = next(o for o in p.clarify if o["label"].startswith("Talent"))
    again = read(chosen["question"], load)
    assert not again.clarify and again.scope.path == "Talent > AI and Data" and again.intent == "problems"


def test_the_same_unit_name_at_the_same_depth_is_never_guessed(load):
    p = read("¿Dónde tengo los problemas de Oracle?", load)
    assert p.clarify and len(p.clarify) == 2


def test_a_name_that_exists_at_several_depths_means_the_service(load):
    assert read("¿Dónde se ha incrementado el cargable de Finance?", load).scope.path == "Finance"  # not «Song > Finance»
    assert read("¿Dónde se ha incrementado el cargable de Finance de Song?", load).scope.path == "Song > Finance"


def test_initials_name_the_industry_and_the_word_industria_decides(load):
    p = read("¿Por qué está tan bajo el cargable de HPS como industria?", load)
    assert p.intent == "why" and p.scope.industry == "Health & Public Service" and p.scope.path == "" and not p.clarify


def test_a_name_that_is_both_a_unit_and_an_industry_asks(load):
    p = read("¿Por qué está tan bajo el cargable de HPS?", load)
    assert p.clarify and sorted(o["label"] for o in p.clarify) == [
        "Health & Public Service (industry)",
        "Industry and Enterprise > Health & Public Service (organisation unit)",
    ]
    for o in p.clarify:  # each option, asked again, is understood without asking again
        back = read(o["question"], load)
        assert not back.clarify and back.intent == "why"
        assert (back.scope.industry == "Health & Public Service") == o["label"].endswith("(industry)")
        assert (back.scope.path != "") == o["label"].endswith("(organisation unit)")


def test_the_dimension_asked_is_found_and_a_scope_may_be_a_country(load):
    p = read("¿Me puedes pasar el cargable de Talent por Job Family Group?", load)
    assert p.intent is None and p.dim == "job_family" and p.scope.path == "Talent"
    q = read("¿Tengo algún problema de cargable por Job Family Group en Portugal?", load)
    assert q.intent == "problems" and q.dim == "job_family" and q.scope.country == "Portugal" and q.yes_no
    assert read("el cargable de Digital Core por país", load).dim == "country"
    assert read("el cargable de Digital Core por nivel de gestión", load).dim == "level"


def test_the_spanish_name_of_a_country_is_understood(load):
    assert read("¿Dónde tengo los problemas en España?", load).scope.country == "Spain"


@pytest.mark.parametrize(
    ("q", "intent"),
    [
        ("¿Por qué está bajo Digital Core?", "why"),
        ("¿Dónde ha subido Finance?", "increase"),
        ("¿Dónde ha bajado el cargable de Finance?", "decrease"),
        ("¿Qué problemas hay en Talent?", "problems"),
    ],
)
def test_the_intent_is_what_is_asked_not_the_first_keyword(load, q, intent):
    assert read(q, load).intent == intent


@pytest.mark.parametrize("q", ["¿Qué servicios van peor frente al objetivo?", "¿Cómo va Digital Core?", "¿Cómo vamos?", "Cuéntame un chiste"])
def test_what_it_cannot_place_is_left_to_the_keyword_intents(load, q):
    assert read(q, load) is None


def test_a_hidden_unit_is_not_in_the_vocabulary(load, tmp_path, monkeypatch):
    cfg = tmp_path / "hidden_units.yaml"
    cfg.write_text("hidden_units:\n  - Song\nno_people_units: []\n", encoding="utf-8")
    monkeypatch.setattr(views, "HIDDEN_UNITS_PATH", cfg)
    assert read("¿Dónde tengo los problemas en Song?", load) is None
    assert all(not e.value.startswith("Song") for e in understand.vocabulary(load))


# ---------- English, Spanish and Portuguese are all read
THREE_LANGUAGES = [
    ("Where are the problems in AI&Data of Digital Core?", "problems"),
    ("¿Dónde tengo los problemas de AI&Data de Digital Core?", "problems"),
    ("Onde estão os problemas de AI&Data de Digital Core?", "problems"),
    ("Why is the chargeability of Finance so low?", "why"),
    ("¿Por qué está tan bajo el cargable de Finance?", "why"),
    ("Porque está tão baixo o cargable de Finance?", "why"),
    ("Where has the chargeability of Finance increased?", "increase"),
    ("¿Dónde se ha incrementado el cargable de Finance?", "increase"),
    ("Onde aumentou a chargeability de Finance?", "increase"),
    ("Where did the chargeability of Finance fall?", "decrease"),
    ("¿Dónde ha bajado el cargable de Finance?", "decrease"),
    ("Onde caiu a chargeability de Finance?", "decrease"),
]


@pytest.mark.parametrize(("question", "intent"), THREE_LANGUAGES)
def test_the_intent_is_the_same_in_english_spanish_and_portuguese(load, question, intent):
    p = read(question, load)
    assert p is not None and p.intent == intent and not p.clarify, question


@pytest.mark.parametrize(
    ("question", "dim"),
    [
        ("Give me the chargeability of Talent by Job Family Group", "job_family"),
        ("Dame el cargable de Talent por Job Family Group", "job_family"),
        ("Dá-me a chargeability de Talent por Job Family Group", "job_family"),
        ("the chargeability of Digital Core by country", "country"),
        ("o cargable de Digital Core por país", "country"),
        ("the chargeability of Digital Core by level group", "level"),
        ("the chargeability of Digital Core by industry", "industry"),
        ("the chargeability of Digital Core by service", "org"),
    ],
)
def test_the_dimension_is_found_in_the_three_languages(load, question, dim):
    p = read(question, load)
    assert p is not None and p.dim == dim and p.scope.path, question


def test_yes_no_questions_are_recognised_in_the_three_languages(load):
    for q in ("Do I have any problem in Talent?", "¿Tengo algún problema en Talent?", "Tenho algum problema em Talent?"):
        assert read(q, load).yes_no, q
    assert not read("Where are the problems in Talent?", load).yes_no


def test_the_industry_hint_works_in_the_three_languages(load):
    for q in ("Why is HPS low as an industry?", "¿Por qué está bajo HPS como industria?", "Porque está baixo HPS como indústria?"):
        p = read(q, load)
        assert p.scope.industry == "Health & Public Service" and not p.clarify, q
