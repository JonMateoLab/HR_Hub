"""Bank CT-18 (ISSUE-165): «¿cuánto Sales plan hay sin cliente?» had no reading for «sin cliente», so the translator read it as «por cliente» and answered a
top-5 of clients whose real figure (the plan of the rows with no client) sat in the footer, as the excluded group. «sin cliente» is «sin cliente
asignado» (the set Not Assigned, `sin <dimensión> asignado` is a named constraint: VC-17), and it is a perimeter, never a grouping.
SYNTHETIC close of ambig2_support has no Not Assigned client: a client row is relabelled in the fixture below."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.ambig2_support import amb2_tools  # noqa: F401  (fixture)
from tests.consulta.v4.e2e_support import data_access, make_engine


@pytest.mark.parametrize(
    "question",
    [
        "¿cuánto Sales plan hay sin cliente?",
        "Plan de pequeñas cuentas: cuánto plan hay sin cliente",
        "Revenue de las filas sin cliente",
        "dame el revenue sin clientes",
    ],
)
def test_sin_cliente_is_the_set_of_rows_with_no_client(amb2_tools, question):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    lex = eng.lexicon()
    table = resolve(normalize(question, lex), lex)
    named = [m for m in table.mentions if m.type == "set" and m.first.binding.name == "not_assigned"]
    assert len(named) == 1, [(m.text, m.type) for m in table.mentions]
    assert not [m for m in table.mentions if m.type == "axis" and m.first.binding.dim == "Master Client Level 1 Name" and not m.weak]


def test_small_accounts_without_client_keeps_its_own_set(amb2_tools):  # noqa: F811
    eng = make_engine(data_access(amb2_tools))
    lex = eng.lexicon()
    table = resolve(normalize("Revenue de pequeñas cuentas sin cliente", lex), lex)
    sets = [m.first.binding.name for m in table.mentions if m.type == "set"]
    assert sets == ["small_accounts"], sets
