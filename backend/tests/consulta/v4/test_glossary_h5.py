"""H5-5: the glossary of `v2/glossary.py` (code wins) and `config/semantic_layer.yaml` (v3 lexicon) say the same thing,
and the five domain corrections plus the four missing entries of DOMAIN-CHECK §12 are in (open points marked)."""

from __future__ import annotations

import pytest

from app.agents.consulta.semantic import fold, load_semantic_layer
from app.agents.consulta.v2.glossary import DEFAULT_GLOSSARY, glossary_answer

PENDING = "pendiente de validar con el controller"
CODE = {e["term"]: e for e in DEFAULT_GLOSSARY}
YAML = {e.term: e for e in load_semantic_layer().glossary}


def test_code_and_yaml_agree_term_by_term():
    assert set(CODE) == set(YAML)
    for t, e in CODE.items():
        assert (list(e["synonyms"]), e["answer"]) == (list(YAML[t].synonyms), YAML[t].answer), t


def test_no_synonym_belongs_to_two_terms():
    seen: dict[str, str] = {}
    for t, e in CODE.items():
        for s in e["synonyms"]:
            assert seen.setdefault(fold(str(s)), t) == t, s


def text(t: str) -> str:
    return str(CODE[t]["answer"]).lower()


def test_missing_rev_does_not_mix_billing_with_recognition():
    a = text("Missing Rev")
    assert "facturar" not in a and "no está reconocido" in a and "no forma parte del revenue" in a
    assert "margen de missing cci" in a


def test_contract_ci_is_not_expanded():
    assert "contribution income" not in text("Contract CI")


def test_gilc_says_both_n_s_rules_and_the_open_one():
    a = text("GILC%")
    assert "prior year es diminuto" in a and "valor absoluto" in a and "k€" in a and PENDING in a


def test_bw_has_sign_default_and_what_operations_is():
    a = text("B/(W) Operations y estándar")
    assert "real menos plan" in a and "positivo" in a and "por defecto" in a
    assert (
        "columna propia de book1" in a and "sin elegir" not in a and "ligeramente" not in a and PENDING in a
    )


def test_small_accounts_and_not_assigned_are_distinct_and_soft():
    s, n = text("pequeñas cuentas"), text("Not Assigned")
    assert "no es rendimiento de ningún cliente" not in s and "sin realizar" not in s and PENDING in s
    assert "no es lo mismo que las pequeñas cuentas" in n and PENDING in n


@pytest.mark.parametrize(
    "term,marks",
    [
        ("B2B (definición)", ("un número", "book to bill", "0,45")),
        ("Backlog Months (definición)", ("current fy backlog / revenue", "numerador", PENDING)),
        ("CCI% incl. MR", ("missing cci", "missing revenues", PENDING)),
        ("Restated", ("k€", "prior year", "tipo de cambio", PENDING)),
    ],
)
def test_new_entries(term, marks):
    a = text(term)
    assert all(m.lower() in a for m in marks), a


def test_b2b_decision_is_made_nothing_pending():
    """controller 2026-11-16 (ISSUE-181): B2B is a number («0,45»), not a percentage nor «x»: no open point left in its entry."""
    a = text("B2B (definición)")
    assert PENDING not in a and "%" not in a.replace("no un porcentaje", "") and "x)" not in a and "(x" not in a, a


def test_v2_reads_restated():
    assert glossary_answer("¿Qué es el Restated?") == CODE["Restated"]["answer"]


@pytest.mark.parametrize("metric", ["B2B", "Backlog Months"])
def test_v3_defines_a_metric_with_its_glossary_text_not_the_bare_formula(metric):
    """The lexicon must not see a second reading of the metric word, so the entry is `<metric> (definición)`."""
    from app.agents.consulta.v4.policy.answers import definition_answer
    from app.agents.consulta.v4.qpl import load_catalog

    lex_glossary = {e.term: e for e in load_semantic_layer().glossary}
    ta = definition_answer(metric, load_catalog(), lex_glossary)
    assert ta is not None and ta.od.headline.slots["texto"] == CODE[f"{metric} (definición)"]["answer"]
