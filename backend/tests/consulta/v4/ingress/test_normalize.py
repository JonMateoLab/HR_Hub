"""normalize(): es-ES numbers with units, typo folding that never touches proper nouns, case/accent folding.

TRACE: design 18 §4.2; v2 fold_typos regression («Top Clients» -> «Top Clientes»)
"""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import fold_text, normalize, to_float


def nums(q: str):
    return [(n.value, n.unit_hint) for n in normalize(q).numbers]


# ---------------------------------------------------------------- typo folding
def test_top_clients_plural_is_never_folded_to_clientes():
    """v2 bug: «Top Clients» became «Top Clientes», which no longer names the Sub-CG «Top Client»."""
    for q in ("Top Clients: Revenue contra plan", "top clients vs plan", "los Top Clients", "TOP CLIENTS"):
        nq = normalize(q)
        assert nq.text == q
        assert nq.typo_folds == ()
    assert "clients" in normalize("Revenue de los top clients").folded


def test_typos_of_product_words_are_folded_and_recorded():
    nq = normalize("top 3 cleintes por reveneu vs plna")
    assert nq.text == "top 3 clientes por revenue vs plan"
    assert [(f.raw, f.to) for f in nq.typo_folds] == [
        ("cleintes", "clientes"),
        ("reveneu", "revenue"),
        ("plna", "plan"),
    ]
    assert all(nq.text[f.span[0] : f.span[1]] == f.to for f in nq.typo_folds)


def test_a_missing_letter_in_a_long_product_word_is_folded():
    assert (
        normalize("dame los ingresos de los cliente").text == "dame los ingresos de los cliente"
    )  # singular is no typo
    assert normalize("mi bakclog actual").text == "mi backlog actual"
    assert normalize("la desviaciom").text == "la desviaciom"  # a substitution is never a typo (v2)
    assert normalize("el margne").text == "el margen"


@pytest.mark.parametrize(
    "q",
    [
        "Revenue de Ferovial",  # proper nouns are never corrected, whatever they look like
        "Revenue de Grifosl",
        "ventas de Plna Corp",
        "ventas de Cleintes SA",  # capitalised mid-sentence = proper noun
        "Revenue de FCC y ACS",
        "cuantas cuentas hay",  # «cuantas» is not a typo of «cuentas» (substitution)
        "la plana mayor",  # short words never change by one edit
        "revenue de ZORGLUB",
    ],
)
def test_proper_nouns_and_real_words_are_left_alone(q):
    assert normalize(q).text == q


# ---------------------------------------------------------------- case, accents, NFKC
def test_folded_keeps_the_length_of_text_so_spans_are_shared():
    q = "¿Cuál es el Revenue de España, Niño? ÁÉÍÓÚ ñ ü"
    nq = normalize(q)
    assert len(nq.folded) == len(nq.text)
    assert nq.folded.startswith("¿cual es el revenue de espana, nino?")
    assert fold_text("Ñandú") == "nandu"


def test_nfkc_and_whitespace():
    nq = normalize("  Ｒｅｖｅｎｕｅ   de\tPuig \n")
    assert nq.text == "Revenue de Puig" and nq.raw.startswith("  Ｒ")


def test_tokens_carry_spans_in_text():
    nq = normalize("Revenue vs plan, k$ y B/(W)")
    assert [nq.text[t.start : t.end] for t in nq.tokens] == [t.text for t in nq.tokens]
    assert "$" in [t.folded for t in nq.tokens]


# ---------------------------------------------------------------- numbers
def test_numbers_es_es_with_their_units():
    assert nums("Revenue mayor que 1.000 k$") == [(1000.0, "k$")]
    assert nums("CCI% menor que 0,5") == [(0.5, "none")]
    assert nums("más de 50 %") == [(50.0, "%")]
    assert nums("203 bps de margen") == [(203.0, "bps")]
    assert nums("25 pb") == [(25.0, "bps")]
    assert nums("2 pp") == [(2.0, "pp")]
    assert nums("1 M$") == [(1.0, "M$")]
    assert nums("1,5 millones") == [(1.5, "M$")]
    assert nums("6 meses de backlog") == [(6.0, "months")]
    assert nums("100 k€") == [(100.0, "k€")]
    assert nums("203 puntos básicos") == [(203.0, "bps")]
    assert nums("3 puntos porcentuales") == [(3.0, "pp")]


def test_k_dollar_and_k_euro_stay_distinct_and_m_euro_is_rewritten_to_k_euro():
    assert nums("500 k$ y 500 k€") == [(500.0, "k$"), (500.0, "k€")]
    n = normalize("1,5 M€").numbers[0]
    assert (n.value, n.unit_hint) == (1500.0, "k€") and n.notes
    assert nums("2 millones de euros") == [(2000.0, "k€")]
    assert nums("2 millones de dólares") == [(2.0, "M$")]


def test_notes_say_what_was_assumed():
    assert "millones" in normalize("2 millones").numbers[0].notes[0]
    assert normalize("500 €").numbers[0].unit_hint == "k€" and normalize("500 €").numbers[0].notes


@pytest.mark.parametrize(
    "raw,value",
    [("1.234,5", 1234.5), ("1.000", 1000.0), ("0,5", 0.5), ("0.5", 0.5), ("12.5", 12.5), ("1.234.567", 1234567.0),
     ("−2", -2.0), ("-2,5", -2.5)],
)  # fmt: skip
def test_to_float_es_es(raw, value):
    assert to_float(raw) == value


def test_signs_and_spans():
    nq = normalize("CCI% por debajo de -2 pp y de −1,5 pp")
    assert [(n.value, n.unit_hint) for n in nq.numbers] == [(-2.0, "pp"), (-1.5, "pp")]
    assert [nq.text[n.span[0] : n.span[1]] for n in nq.numbers] == ["-2 pp", "−1,5 pp"]
    assert [n.id for n in nq.numbers] == ["n1", "n2"]


def test_codes_periods_and_ordinals_are_not_numbers():
    for q in ("Sep FY27 Q1 B2B", "el 2º cliente", "el 3.º de la lista", "la 4ª", "ID27x"):
        assert normalize(q).numbers == (), q
    assert normalize("el 2º cliente").text == "el 2º cliente"  # NFKC must not turn «º» into «o»


def test_counts_need_a_ranking_cue_and_years_are_flagged():
    assert nums("top 3 clientes") == [(3.0, "count")]
    assert nums("los 5 peores") == [(5.0, "count")]
    assert nums("7 clientes con alerta") == [(7.0, "count")]
    assert nums("Revenue mayor que 5") == [(5.0, "none")]  # a bare threshold is not a count
    y = normalize("Revenue en 2025").numbers[0]
    assert y.year_like and y.unit_hint == "none"
    assert not normalize("Revenue mayor que 2.000").numbers[0].year_like  # 2.000 is two thousand


def test_numbers_inside_names_are_not_numbers():
    assert (
        normalize("Sub-CG 0 y Sub-Ind PTF.NS").numbers[0].text == "0"
    )  # the resolver drops it with its mention
    assert normalize("B2B 0,5").numbers[0].value == 0.5
