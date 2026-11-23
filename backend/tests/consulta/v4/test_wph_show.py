"""WP-H ISSUE-047: every `show` step is rendered or the plan is refused; an answer never has fewer step bodies than
`show` while it is «Verificada». No model is called."""

from __future__ import annotations

import pytest

from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, s
from tests.consulta.v4.test_wpf_sides import _set_ids  # noqa: PLC2701


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def ask_no_retry(eng, q, plan):
    """The plan is recorded once; the engine's re-translation after a plan fault finds no model: honest fallback."""
    from app.agents.consulta.v4.translate.backends import LlmUnavailable

    real = eng.translator.translate
    n = []

    def once(*a, **k):
        n.append(1)
        if len(n) > 1:
            raise LlmUnavailable("test")
        return real(*a, **k)

    eng.translator.translate = once
    try:
        return ask(eng, q, plan)
    finally:
        del eng.translator.translate


def _check(eng, q, kinds):
    a, b = _set_ids(eng, q)[:2]
    steps = []
    for k, (kind, m) in enumerate(zip(kinds, (a, b), strict=False), 1):
        if kind == "valor":
            steps.append(s("valor", sid=f"s{k}", measures=[REV], perimeter={"op": "mention", "id": m}))
        else:
            steps.append(
                s("meta", sid=f"s{k}", meta={"source": "alerts"}, perimeter={"op": "mention", "id": m})
            )
    plan = {"type": "query", "steps": steps, "show": [x["id"] for x in steps]}
    return ask_no_retry(eng, q, plan)


@pytest.mark.data
@pytest.mark.parametrize("kinds", [("valor", "meta"), ("meta", "valor"), ("meta", "meta")])
def test_a_mixed_or_repeated_meta_show_is_never_a_verified_partial_answer(eng, kinds):
    r = _check(eng, "revenue de top clients y alertas de mid market", kinds)
    assert r.meta["outcome"] != "verified", (kinds, r.answer_md)


@pytest.mark.data
def test_two_data_steps_show_two_bodies(eng):
    r = _check(eng, "revenue de top clients y de mid market", ("valor", "valor"))
    assert r.meta["outcome"] == "verified"
    assert r.answer_md.count("Revenue de ") >= 2  # one body per shown step
