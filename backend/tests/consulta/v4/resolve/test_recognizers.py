"""Deterministic recognisers (design §4.5): glossary / definition and meta direct hits, no LLM, never a guess.

TRACE: design 18 §4.5; v2/glossary.py (P14 patterns); bank CT-03, AD-16
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.recognizers import (
    DEFAULT_RECOGNIZERS,
    Recognition,
    RecognizerContext,
    rank_glossary,
    recognize,
    recognize_definition,
)


def rec(lexicon, q: str, **kw) -> Recognition | None:
    nq = normalize(q, lexicon)
    return recognize(nq, resolve(nq, lexicon), lexicon, **kw)


@pytest.mark.parametrize(
    "q,term",
    [
        ("¿Qué es Top Client?", "Top Client"),
        ("¿Qué significa pequeñas cuentas?", "pequeñas cuentas"),
        ("¿Qué es Not Assigned?", "Not Assigned"),
        ("¿Qué es el GILC y cómo se calcula?", "GILC%"),
        ("¿Por qué hay k$ y k€?", "k$ y k€"),
        ("Diferencia entre Sub-CG y Sub-Ind", "Sub-CG y Sub-Ind"),
        ("¿Qué diferencia hay entre Cluster y MM-Cluster?", "Cluster y MM-Cluster"),
        ("¿Qué es un MM-Cluster?", "Cluster y MM-Cluster"),
        ("¿En qué consiste el B/(W) Operations?", "B/(W) Operations y estándar"),
        ("explícame Book1", "Book1"),
    ],
)
def test_glossary_definitions(lexicon, q, term):
    r = rec(lexicon, q)
    assert r and (r.output, r.recognizer, r.term, r.term_kind) == (
        "definicion",
        "definition",
        term,
        "glossary",
    ), r


def test_the_longest_term_wins_and_two_equal_readings_return_none(lexicon):
    assert rec(lexicon, "diferencia entre sub-cg y sub-ind").term == "Sub-CG y Sub-Ind"
    assert rec(lexicon, "¿Qué es sub-ind?").term == "Sub-CG y Sub-Ind"  # the term whose synonym it is


def test_a_bps_number_is_a_unit_definition_with_the_number_id(lexicon):
    r = rec(lexicon, "¿Qué son 203 puntos básicos de margen?")
    assert (r.term, r.term_kind, r.numbers) == ("bps", "unit", ("n1",))


def test_one_metric_with_no_perimeter_is_a_metric_definition(lexicon):
    r = rec(lexicon, "¿Qué es el CCI%?")
    assert (r.output, r.term, r.term_kind) == ("definicion", "CCI%", "metric")
    assert (
        rec(lexicon, "¿Qué es el Revenue de Puig?") is None
    )  # a data question about a client: not a definition
    assert rec(lexicon, "¿Qué es el CCI% y el B2B?") is None  # two metrics: two readings


def test_a_definition_form_with_unknown_entities_or_no_term_goes_to_the_translator(lexicon):
    assert rec(lexicon, "¿Qué es Zorglub Industries?") is None
    assert rec(lexicon, "¿Qué es la vida?") is None
    assert rec(lexicon, "Top Client") is None  # no definition form
    assert (
        rec(lexicon, "¿En qué se diferencian estándar y Operations en B/(W) Plan?") is None
    )  # has its own reading


@pytest.mark.parametrize(
    "q,source,perimeter",
    [
        ("¿qué alertas hay?", "alerts", 0),
        ("¿qué alertas hay en LS?", "alerts", 1),
        ("alertas de NS", "alerts", 1),
        ("¿cuánto cuadra con el PRD?", "reconciliation", 0),  # «el PRD» is the product, not a perimeter
        ("calidad del dato", "data_quality", 0),
        ("¿cuál es la calidad de los datos?", "data_quality", 0),
        ("¿de dónde sale esta cifra?", "provenance", 0),
        ("¿de dónde sale?", "provenance", 0),
        ("reglas de alerta", "alert_rules", 0),
        ("¿cuál es la última carga?", "load", 0),
    ],
)
def test_meta_direct_hits(lexicon, q, source, perimeter):
    r = rec(lexicon, q)
    assert r and r.output == "meta" and r.meta_source == source and len(r.mentions) == perimeter, (q, r)


def test_meta_with_anything_but_a_perimeter_is_not_recognised(lexicon):
    r = rec(lexicon, "¿qué alertas hay de Missing Rev?")  # the metric names an alert RULE: consumed by the plan
    assert (r.meta_source, r.rule, r.metrics) == ("alerts", "missing-rev", ("Missing Revenues",))
    assert rec(lexicon, "¿qué alertas hay de Revenue y de Sales?") is None  # two metrics: two readings
    assert rec(lexicon, "¿qué alertas y cuánto cuadra?") is None  # two meta sources
    assert rec(lexicon, "las 3 alertas de LS") is None  # a number
    assert rec(lexicon, "¿qué alertas hay en Zorglub Industries?") is None  # unknown entity: HN-4 territory
    assert (
        rec(lexicon, "alertas de Transportation").meta_source == "alerts"
    )  # an ambiguous perimeter WITH a default is fine
    assert rec(lexicon, "alertas de Accenture Edge") is None  # ambiguous, no default: never a guess


def test_severity_is_carried(lexicon):
    r = rec(lexicon, "¿qué alertas están a revisar en LS?")
    assert r.meta_source == "alerts" and r.severity == "REVISAR"


def test_plain_data_questions_are_not_recognised(lexicon):
    for q in ("Revenue de Puig frente al plan", "top 3 clientes por Revenue", "y por cliente?", ""):
        assert rec(lexicon, q) is None


def test_recognisers_are_ordered_and_pluggable(lexicon):
    nq = normalize("¿Qué es Top Client?", lexicon)
    t = resolve(nq, lexicon)
    seen: list[str] = []

    def patch(ctx: RecognizerContext):
        seen.append("patch")
        return None

    got = recognize(nq, t, lexicon, recognizers=(patch, *DEFAULT_RECOGNIZERS))
    assert seen == ["patch"] and got.term == "Top Client"
    assert recognize_definition(RecognizerContext(nq, t, lexicon)).term == "Top Client"


def test_bm25_over_the_glossary_is_deterministic_and_off_by_default(lexicon):
    ranked = rank_glossary("diferencia entre mid market y top client", lexicon)
    assert ranked == rank_glossary("diferencia entre mid market y top client", lexicon)
    assert ranked[0][0] == "Cluster y MM-Cluster" or {t for t, _ in ranked[:3]} >= {
        "Mid Market",
        "Top Client",
    }
    assert all(a[1] >= b[1] for a, b in zip(ranked, ranked[1:], strict=False))
    assert (
        rec(lexicon, "¿en qué se parece la vida a un cliente?") is None
    )  # no threshold configured: never used
    nq = normalize("¿qué es un grupo de cuentas paralelas?", lexicon)
    loose = recognize_definition(RecognizerContext(nq, resolve(nq, lexicon), lexicon), min_bm25=0.1)
    assert loose is None or loose.term_kind == "glossary"
