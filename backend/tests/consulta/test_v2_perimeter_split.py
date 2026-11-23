"""Golden Q12 regression: asking to SEPARATE small accounts must not filter by the "0" bucket (SYNTHETIC)."""

from app.agents.consulta.v2.perimeter import drop_small_accounts_split_filter


def test_separa_drops_bucket_filter():
    q = "¿Qué explica la desviación de Sales vs plan? Separa las pequeñas cuentas."
    assert drop_small_accounts_split_filter({"Sub-CG": "0"}, q) == {}


def test_bucket_question_keeps_filter():
    q = "¿Cuánto plan tienen las pequeñas cuentas?"
    assert drop_small_accounts_split_filter({"Sub-CG": "0"}, q) == {"Sub-CG": "0"}


def test_other_filters_untouched():
    q = "Revenue de LS sin las pequeñas cuentas"
    assert drop_small_accounts_split_filter({"Sub-CG": "LS"}, q) == {"Sub-CG": "LS"}
