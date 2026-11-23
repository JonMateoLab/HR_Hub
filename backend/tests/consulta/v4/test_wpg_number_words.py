"""WP-G item 2: a number word where a count is expected is a count, never an unknown term (HN-1)."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.policy.rules import hn1_topic
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.translate.seeds import lexicon


def table(q):
    lex = lexicon()
    return resolve(normalize(q, lex), lex)


@pytest.mark.parametrize(
    "q, n",
    [
        ("¿Y sus tres mayores clientes?", 3),
        ("sus dos peores clientes", 2),
        ("mis cinco clientes más grandes", 5),
        ("los diez principales clientes", 10),
    ],
)
def test_a_number_word_before_a_ranking_noun_is_a_count_not_an_unknown_term(q, n):
    t = table(q)
    assert [(x.value, x.unit_hint) for x in t.numbers] == [(float(n), "count")]
    assert not [m for m in t.mentions if m.type == "unknown_term"]
    assert hn1_topic(t) is None


def test_a_number_word_that_is_no_count_is_still_no_unknown_term():
    assert hn1_topic(table("dame el tres")) is None


def test_a_counted_noun_of_another_axis_is_not_a_top_n_cut_of_the_rows_shown():
    """«¿Y sus tres mayores clientes?» after a ranking of Sub-CG asks for the entity's clients: never the top 3 Sub-CG."""
    from app.agents.consulta.v4.state.patches import recognize_followup
    from tests.consulta.v4.state.helpers import bound, convo, q

    sub_cg_ranking = bound(
        "ranking",
        measures=[{"key": "B2B"}],
        group_by=[{"kind": "dim", "name": "Sub-CG"}],
        order={"by": {"key": "B2B"}, "dir": "desc"},
        limit=10,
    )
    st = convo(sub_cg_ranking)
    assert recognize_followup(q("¿Y sus tres mayores clientes?"), st) is None
    assert recognize_followup(q("¿Y los tres mayores?"), st) is not None  # same axis: the cut it always was
    assert recognize_followup(q("los tres mayores Sub-CG"), st) is not None
