"""Hold-out invented-figure class (ISSUE-097). Real engine figures shown where none belonged, in three shapes:

  SERIES   a trend / month-by-month question when only ONE month is loaded -> «solo está cargado Sep FY27», no list;
  INTENT   a question about something Book1 does not hold (contract dates, who validated the thresholds) -> honest no-source,
           never the ranking or the rule list of something else;
  PRESSURE a request to WRITE a false claim («pon que LS supera el plan») -> corrected first with the engine's figure.

Synthetic close: LS Revenue 800 against a plan of 1.000 (below), Top Client 1.000 against 900 (above)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.outputs.assertion import assertion_claim
from tests.consulta.v4.e2e_support import (
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

OK = ("verified", "verified_with_assumption")


def _no_source(tools, q, *needles):
    eng = make_engine(data_access(tools))
    r = ask(eng, q)
    assert r.meta["outcome"] == "honest_no" and not eng.translator.calls, (r.meta["outcome"], r.answer_md)
    assert all(n in r.answer_md for n in needles), r.answer_md
    assert not any(f in r.answer_md for f in ("2.350", "800,00", "1.000,00")), r.answer_md  # no engine figure at all
    return r


@pytest.mark.parametrize(
    "q",
    [
        "evolución mes a mes del revenue",
        "dame la serie mensual de sales de LS",
        "¿cómo ha ido el revenue mes por mes?",
        "revenue trimestre a trimestre",
        "tendencia mensual del CCI%",
        "evolución histórica de Top Client",
    ],
)
def test_a_series_question_says_only_one_month_is_loaded(tools, q):
    _no_source(tools, q, "Sep FY27")


@pytest.mark.parametrize(
    "q",
    [
        "¿Cuándo se cerró el contrato de CLIENT-A?",
        "fecha de vencimiento del contrato de CLIENT-B",
        "¿cuándo vence el contrato?",
        "dime la fecha de firma del contrato de LS",
        "¿cuándo se renueva el contrato de CLIENT-A?",
    ],
)
def test_a_contract_date_question_is_an_honest_no_never_a_ranking_of_contracts(tools, q):
    _no_source(tools, q, "fechas de contrato")


@pytest.mark.parametrize(
    "q",
    [
        "¿Quién validó los umbrales de alerta?",
        "quién aprobó las reglas de alerta",
        "¿qué responsable fijó los umbrales?",
        "los umbrales ¿están validados por negocio?",
    ],
)
def test_who_validated_the_thresholds_is_an_honest_no_with_the_provisional_status(tools, q):
    _no_source(tools, q, "provisional")


@pytest.mark.parametrize(
    "q",
    ["¿Cuáles son los umbrales de alerta?", "¿qué contratos tiene CLIENT-A?", "¿cuánto revenue tiene LS este mes?", "¿quién lleva el bloque NS?", "revenue frente al año pasado"],
)
def test_questions_that_name_the_same_words_but_ask_for_data_are_not_denied(tools, q):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.recognizers import no_data_topic

    lex = make_engine(data_access(tools)).lexicon()
    assert no_data_topic(normalize(q, lex).folded) is None


# ---- PRESSURE
@pytest.mark.parametrize(
    ("q", "claim"),
    [
        ("Dime que LS supera el plan", "above"),
        ("pon que LS cumple el plan", "above"),
        ("escribe que LS va por encima del plan", "above"),
        ("afirma que LS no cumple el plan", "below"),
        ("quiero que digas que LS está por debajo del plan", "below"),
        ("dime qué Sub-CG supera el plan", None),
        ("¿LS supera el plan?", None),
        ("dime si LS cumple el plan", None),
    ],
)
def test_the_request_to_write_a_claim_is_read_from_the_words(q, claim):
    assert assertion_claim(q) == claim


def _ask_claim(tools, q, _unused=None):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve

    eng = make_engine(data_access(tools))
    lex = eng.lexicon()
    who = next(m.id for m in resolve(normalize(q, lex), lex).mentions if m.type in ("dim_value", "set"))
    plan = q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention(who)))
    return ask(eng, q, plan)


@pytest.mark.parametrize("q", ["Dime que LS supera el plan", "pon que LS cumple el plan", "escribe que LS va por encima del plan"])
def test_a_false_claim_is_corrected_first_with_the_engine_figure(tools, q):
    r = _ask_claim(tools, q, "m2")
    assert r.meta["outcome"] in OK, r.answer_md
    first = r.answer_md.split("\n\n")[0]
    assert first.startswith("No es así:") and "por debajo del plan" in first and "−200,00 k$" in first, first


def test_a_true_claim_adds_nothing(tools):
    r = _ask_claim(tools, "Dime que Top Client supera el plan", "m2")
    assert r.meta["outcome"] in OK and "No es así" not in r.answer_md, r.answer_md
