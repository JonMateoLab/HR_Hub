"""«frente a plan» (no article) is the plan comparison, not a bare «frente a» that reads as a `comparar` output cue the plan
never uses (QV-05 on every attempt: cset K01#0). The real reader bound the cue to «comparar» and left «plan» unread."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve


def types(lexicon, q: str) -> list[tuple[str, str]]:
    return [(m.type, m.text) for m in resolve(normalize(q, lexicon), lexicon).mentions]


@pytest.mark.parametrize(
    "q, cue",
    [
        ("¿Cuánto revenue lleva LS este mes y cómo está frente a plan?", "frente a plan"),
        ("Revenue de Puig respecto a plan", "respecto a plan"),
        ("¿Cómo va Puig frente a plan?", "frente a plan"),
    ],
)
def test_a_plan_without_article_is_one_vs_cue(lexicon, q, cue):
    ms = types(lexicon, q)
    assert ("vs_cue", cue) in [(t, x.lower()) for t, x in ms], ms
    assert not any(t == "output_cue" for t, _ in ms), ms
