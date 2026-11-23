"""«¿Cuál es el cliente más grande de JC?» asks for ONE client: the translator leaves `limit` empty (the prompt reserves it
for a stated count), the engine used to show the default five, and «¿y ese cliente en Sales?» then had no unique row to
follow (cset K29). Synthetic close; the plan is the one the translator emitted on the real run (a ranking, no limit)."""

from __future__ import annotations

from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from tests.consulta.v4.e2e_support import CLIENT, REV, ask, data_access, make_engine, mention, q1, s

OK = ("verified", "verified_with_assumption")


def block_id(eng, question):
    lex = eng.lexicon()
    return next(m.id for m in resolve(normalize(question, lex), lex).mentions if m.type == "block")


def ranking_no_limit(per):
    return q1(s("ranking", measures=[REV], perimeter=mention(per), group_by=[{"kind": "dim", "name": CLIENT}],
                order={"by": REV, "dir": "desc"}))  # fmt: skip


def test_a_singular_superlative_shows_one_row_and_that_client_is_then_unique(tools):
    eng = make_engine(data_access(tools))
    q = "¿Cuál es el cliente más grande de JC por revenue?"
    r = ask(eng, q, ranking_no_limit(block_id(eng, q)))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" not in r.answer_md.split("Perímetro")[0]
    calls = len(eng.translator.calls)
    r = ask(eng, "¿Y ese cliente en Sales?", state=r.meta["state_json"])
    assert r.meta["path"] == "recognizer" and len(eng.translator.calls) == calls, r.answer_md
    assert r.meta["outcome"] in OK and "Sales de" in r.answer_md and "CLIENT-A" in r.answer_md


def test_a_plural_or_a_count_keeps_the_default_list(tools):
    eng = make_engine(data_access(tools))
    q = "¿Cuáles son los clientes más grandes de JC por revenue?"
    r = ask(eng, q, ranking_no_limit(block_id(eng, q)))
    assert r.meta["outcome"] in OK, r.answer_md
    assert "CLIENT-A" in r.answer_md and "CLIENT-B" in r.answer_md
