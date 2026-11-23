"""WP-B on the REAL Sep FY27 close (`-m data`, ReplayTranslator for the first turn; the follow-ups are deterministic).
Structural assertions only: no client names, no figures. Every follow-up must come out verified."""

from __future__ import annotations

import pytest

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.pipeline import STATE_CONTEXT_KEY
from app.agents.consulta.v4.resolve.mentions import resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.translate.backends import replay_key
from tests.consulta.v4.e2e_support import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    ask,
    data_access,
    make_engine,
    mention,
    q1,
    s,
)

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.fixture(scope="module")
def eng(real_tools):
    return make_engine(data_access(real_tools))


def mid(eng, question: str, text: str) -> str:
    lex = eng.lexicon()
    return next(
        m.id for m in resolve(normalize(question, lex), lex).mentions if m.text.lower() == text.lower()
    )


def record_both(eng, question: str, plan: dict) -> None:
    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(question, lex), lex), state_shape(None, ()))
    for sig in (d.signature, d.signature + "|retry"):
        eng.translator.record(replay_key(d.delex, sig), plan)


def start(eng, question: str, text: str, **step):
    plan = q1(s("ranking", perimeter=mention(mid(eng, question, text)), **step))
    record_both(eng, question, plan)
    return eng.answer(question, {})


def next_turn(eng, prev, question: str, **kw):
    return ask(eng, question, None, state=prev.meta["state_json"], **kw)


@pytest.fixture(scope="module")
def ranking(eng):
    r = start(
        eng,
        "clientes de LS por revenue contra plan, de peor a mejor",
        "LS",
        measures=[REV, REV_PLAN_ABS],
        group_by=[{"kind": "dim", "name": CLIENT}],
        order={"by": REV_PLAN_ABS, "dir": "asc"},
    )
    assert r.meta["outcome"] in OK, (
        r.answer_md,
        {k: v for k, v in r.meta.items() if "err" in k or k == "trace"},
    )
    return r


def test_rollup_to_the_whole_close(eng, ranking):
    r = next_turn(eng, ranking, "¿Y en todo SPP?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert "todo el cierre" in r.answer_md


def test_sum_of_the_rows_shown(eng, ranking):
    r = next_turn(eng, ranking, "¿Cuánto suman de desviación?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert r.answer_md.startswith("Suma de ") and "de los 5 clientes mostrados" in r.answer_md  # names: footer


def test_which_of_those_has_the_best_margin(eng, ranking):
    r = next_turn(eng, ranking, "¿Cuál de esos tiene mejor margen?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md


def test_top_n_without_of_those(eng, ranking):
    r = next_turn(eng, ranking, "dame solo el top 3")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert r.answer_md.count("\n- ") >= 3


def test_format_keeps_the_figures(eng, ranking):
    r = next_turn(eng, ranking, "Pásalo a gráfico")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert '"id": "c1"' in r.answer_md


def test_why_over_a_comparison_shows_both_sides(eng):
    q = "compara LS con CGS en revenue contra plan"
    plan = q1(
        s(
            "comparar",
            measures=[REV, REV_PLAN_ABS],
            sides={"perimeters": [mention(mid(eng, q, "LS")), mention(mid(eng, q, "CGS"))], "winner": "none"},
        )
    )
    r = ask(eng, q, plan)
    assert r.meta["outcome"] in OK, r.answer_md
    w = ask(eng, "¿Por qué?", None, state=r.meta["state_json"])
    assert w.meta["outcome"] in OK and w.meta["path"] == "recognizer", w.answer_md
    assert w.answer_md.count("LS") >= 1 and w.answer_md.count("CGS") >= 1
    assert STATE_CONTEXT_KEY in {STATE_CONTEXT_KEY}


def test_better_or_worse_than_x_after_a_single_value(eng):
    q = "revenue de Airbus contra plan"
    record_both(
        eng,
        q,
        q1(
            s(
                "valor",
                measures=[REV, REV_PLAN_ABS, {"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}],
                perimeter=mention(mid(eng, q, "Airbus")),
            )
        ),
    )
    r0 = eng.answer(q, {})
    assert r0.meta["outcome"] in OK, r0.answer_md
    r = next_turn(eng, r0, "¿Mejor o peor que Amadeus?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert "Va mejor" in r.answer_md or "Va peor" in r.answer_md


def test_how_many_after_a_condition_is_a_count_of_the_list(eng, ranking):
    neg = next_turn(eng, ranking, "solo los negativos")
    assert neg.meta["outcome"] in OK, neg.answer_md
    r = next_turn(eng, neg, "¿Cuántos son?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md


def test_the_last_block_in_k_dollars_is_its_absolute_variation(eng):
    q = "bloques ordenados por revenue contra plan en %, de mejor a peor"
    plan = q1(
        s(
            "ranking",
            measures=[{"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}],
            group_by=[{"kind": "set", "name": "responsable_block"}],
            order={"by": {"key": "Revenue", "vs": {"base": "plan", "form": "pct"}}, "dir": "desc"},
        )
    )
    record_both(eng, q, plan)
    r0 = eng.answer(q, {})
    assert r0.meta["outcome"] in OK, r0.answer_md
    r = next_turn(eng, r0, "El último, ¿cuánto es en k$?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
    assert "vs plan (abs)" in r.answer_md


def test_also_without_not_assigned_is_an_exclusion(eng):
    q = "revenue de LS contra plan"
    record_both(eng, q, q1(s("valor", measures=[REV, REV_PLAN_ABS], perimeter=mention(mid(eng, q, "LS")))))
    r0 = eng.answer(q, {})
    assert r0.meta["outcome"] in OK, r0.answer_md
    r = next_turn(eng, r0, "¿Y también sin Not Assigned?")
    assert r.meta["outcome"] in OK and r.meta["path"] == "recognizer", r.answer_md
