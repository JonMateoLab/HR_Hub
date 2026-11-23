"""ISSUE-084 (synthetic users, round 2): a threshold phrase maps deterministically to (comparator, value, unit) and the
answer must match it.

- «por debajo del plan en más de 100k» is a deviation under -100 k$ (the sign is the phrase's, not the digits'); it was
  read as «<0 y <100».
- «peor de −100k» is a threshold, not a figure the user quotes: it was a claim, the plan used 0 and the note said so.
- «cuantos clientes tengo con … peor de −100k» keeps the user's block (the possessive «tengo»).
- «sin los clientes de menos de 100 k$» keeps the clients that MEET the threshold (a client with plan and no revenue
  is under 100 and is out; the figure is over the ones left, never «all minus those listed»).
- VC-03: an executed plan whose condition does not match the question's threshold is rejected and re-translated once.

Synthetic close: Sub-CG LS (Life Sciences) gets four invented clients with Revenue / plan: BIG-LOSS 40 / 200 (-160),
SMALL-LOSS 90 / 150 (-60), BIG-GAIN 300 / 50 (+250), PLAN-ONLY (no revenue) / 120 (-120)."""

from __future__ import annotations

import pathlib
import tempfile
from functools import lru_cache

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend
from app.agents.consulta.v4.ingress.mine import rewrite_mine, says_mine
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.pipeline import V3Engine
from app.agents.consulta.v4.resolve.mentions import _mark_claims, resolve
from app.agents.consulta.v4.resolve.signature import delexicalise, state_shape
from app.agents.consulta.v4.resolve.thresholds import read_thresholds
from app.agents.consulta.v4.translate.backends import ReplayTranslator, replay_key
from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, ask, mention, q1, record, s
from tests.synthetic import base_row

OK = ("verified", "verified_with_assumption")
BIG_LOSS, SMALL_LOSS, BIG_GAIN, PLAN_ONLY = "CLIENT-BIG-LOSS", "CLIENT-SMALL-LOSS", "CLIENT-BIG-GAIN", "CLIENT-PLAN-ONLY"


def _row(client, rev, plan):
    r = base_row(**{
        "Sub-CG": "LS", "Sub-Ind": "LS", "Cluster": "CL-LS", "MM-Cluster": "MM-LS", "Segment": "MM-PRD",
        "Segment Classification-NEW": "Accenture Edge", "Master Client Level 1 Name": client,
        "Master Client Level 1#": f"X-{client}", "Revenue Plan": plan,
    })  # fmt: skip
    got = 0.0 if rev is None else rev
    r.update({"Revenue": got, "Revenue B/(W) Plan": got - plan, "Revenue B/(W) Plan Operations": got - plan})
    return r


@lru_cache(maxsize=1)
def _repo():
    from app.ingest.pipeline import build_load
    from app.repo.parquet import ParquetRepository
    from tests.api.conftest import synthetic_book1_rows
    from tests.synthetic import make_raw_book1

    rows = [*synthetic_book1_rows(), _row(BIG_LOSS, 40.0, 200.0), _row(SMALL_LOSS, 90.0, 150.0),
            _row(BIG_GAIN, 300.0, 50.0), _row(PLAN_ONLY, None, 120.0)]  # fmt: skip
    repo = ParquetRepository(pathlib.Path(tempfile.mkdtemp(prefix="v4r2i")))
    repo.save_load(build_load(make_raw_book1(rows), "ef" * 32, "synthetic-r2i.xlsx"))
    return repo


def _tools(tmp_path):
    from app.agents.consulta.session import SessionRecorder
    from app.agents.consulta.tools import ConsultaTools
    from app.api.state import AppState

    state = AppState(repo=_repo(), auto_book1=None, reports_dir=tmp_path / "reports", tracking_db=tmp_path / "t.sqlite",
                     conversations_db=tmp_path / "c.sqlite")  # fmt: skip
    rec = SessionRecorder(session_file=tmp_path / "s.jsonl", question_id="q-r2i", log_path=tmp_path / "log.jsonl")
    return ConsultaTools(state, rec)


@pytest.fixture()
def eng(tmp_path):
    return V3Engine(EngineDataAccess(_tools(tmp_path)), ReplayTranslator(None), CacheStore(MemoryBackend()), None)


# ---------------------------------------------------------------- the reader: phrase -> (comparator, value, unit)
def _reads(text):
    return [(r.cmp, r.value, r.unit, r.deviation, r.excludes) for r in read_thresholds(normalize(text))]


@pytest.mark.parametrize(
    "text, want",
    [
        ("clientes por debajo del plan en más de 100k", [("<", -100.0, "k$", True, False)]),
        ("clientes por debajo del plan por más de 100 k$", [("<", -100.0, "k$", True, False)]),
        ("clientes con más de 100k por debajo del plan", [("<", -100.0, "k$", True, False)]),
        ("clientes con Sales peor de −100k", [("<", -100.0, "k$", True, False)]),
        ("clientes con Sales peor de 100k", [("<", -100.0, "k$", True, False)]),
        ("clientes por encima del plan en más de 50k", [(">", 50.0, "k$", True, False)]),
        ("clientes con Sales mejor de +50k", [(">", 50.0, "k$", True, False)]),
        ("clientes de menos de 100 k$", [("<", 100.0, "k$", False, False)]),
        ("clientes con Sales de más de 100 k$", [(">", 100.0, "k$", False, False)]),
        ("clientes por encima de 100 k$", [(">", 100.0, "k$", False, False)]),
        ("clientes por debajo de 100 k$", [("<", 100.0, "k$", False, False)]),
        ("clientes con Sales ≥ 100 k$", [(">=", 100.0, "k$", False, False)]),
        ("clientes con CCI% < 5 %", [("<", 5.0, "%", False, False)]),
        ("y sin los clientes de menos de 100 k$", [("<", 100.0, "k$", False, True)]),
        ("quitando los clientes por debajo de 100 k€", [("<", 100.0, "k€", False, True)]),
        ("los 5 mayores clientes en 2026", []),
        ("top 3 clientes por revenue", []),
    ],
)
def test_a_threshold_phrase_maps_to_comparator_value_unit(text, want):
    assert _reads(text) == want


def test_a_number_in_a_threshold_phrase_is_a_threshold_and_never_a_claim():
    for text in ("cuantos clientes tengo con sales vs plan peor de -100k?", "clientes por debajo del plan en más de 100k"):
        nq = normalize(text)
        (n,) = _mark_claims(nq, nq.numbers)
        assert not n.claim, text
        assert n.value == -100.0, text  # the phrase gives the sign: «peor de», «por debajo del plan en más de»


def test_an_unsigned_level_threshold_keeps_its_value():
    nq = normalize("clientes de menos de 100 k$")
    (n,) = _mark_claims(nq, nq.numbers)
    assert n.value == 100.0 and not n.claim


# ---------------------------------------------------------------- «tengo»: the user's own block
def test_tengo_is_the_possessive_when_it_follows_the_thing_owned():
    assert says_mine("cuantos clientes tengo con sales vs plan peor de -100k?")
    assert says_mine("¿qué alertas tengo?")
    assert not says_mine("cuantos clientes hay con sales peor de -100k")
    assert (rewrite_mine("cuantos clientes tengo con sales vs plan peor de -100k?", "NS")
            == "cuantos clientes hay en el bloque NS con sales vs plan peor de -100k?")  # fmt: skip
    assert rewrite_mine("¿Cuánto revenue tengo en mis clientes?", "NS") == "¿Cuánto revenue tengo en los clientes del bloque NS?"


# ---------------------------------------------------------------- e2e: the condition the answer used is the question's
DEV = REV_PLAN_ABS


def _count(cond):
    return q1(s("conteo", measures=[DEV], population={"kind": "dim", "name": CLIENT}, perimeter=mention("m2"), condition=cond))


def _cmp(op, measure=DEV, number="n1"):
    return {"op": "cmp", "measure": measure, "cmp": op, "threshold": {"number": number}}


Q_BELOW = "¿cuántos clientes de Life Sciences están por debajo del plan en más de 100k?"


def test_below_the_plan_by_more_than_x_counts_the_deviation_under_minus_x(eng):
    """The plan the translator emitted («<0 y <100») is conformed to «< −100 k$» by the engine; two clients (-160, -120)."""
    bad = _count({"op": "and", "args": [_cmp("<"), {**_cmp("<"), "threshold": {"value": 0}}]})
    n = len(eng.translator.calls)
    r = ask(eng, Q_BELOW, bad)
    assert r.meta["outcome"] in OK, r.answer_md
    assert "< −100,00 k$" in r.answer_md, r.answer_md
    assert BIG_LOSS in r.answer_md and PLAN_ONLY in r.answer_md and SMALL_LOSS not in r.answer_md, r.answer_md
    assert len(eng.translator.calls) == n + 1, "conformed, not re-translated"


def test_the_right_plan_is_answered_as_it_is(eng):
    r = ask(eng, Q_BELOW, _count(_cmp("<")))
    assert r.meta["outcome"] in OK and "< −100,00 k$" in r.answer_md, r.answer_md
    assert r.meta["verifier"]["checks"]["VC-03"] == "pass"


def test_worse_than_minus_x_keeps_the_value_it_was_given(eng):
    r = ask(eng, "¿cuántos clientes de Life Sciences con revenue vs plan peor de -100k?", _count(_cmp("<")))
    assert r.meta["outcome"] in OK and "< −100,00 k$" in r.answer_md, r.answer_md
    assert BIG_LOSS in r.answer_md and SMALL_LOSS not in r.answer_md, r.answer_md


def _wrong():  # two measures in the condition and the WRONG sign: the engine cannot conform it, VC-03 must reject it
    return _count({"op": "and", "args": [_cmp(">"), _cmp(">", measure={"key": "Revenue"})]})


def test_a_threshold_the_plan_got_wrong_is_rejected_by_the_verifier_and_retranslated_once(eng):
    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(Q_BELOW, lex), lex), state_shape(None, ()))
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), _count(_cmp("<")))
    n = len(eng.translator.calls)
    r = ask(eng, Q_BELOW, _wrong())
    assert len(eng.translator.calls) == n + 2, "rejected by VC-03 and re-translated once"
    assert r.meta["outcome"] in OK and "< −100,00 k$" in r.answer_md, r.answer_md


def test_a_wrong_threshold_that_stays_wrong_is_never_a_verified_answer(eng):
    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(Q_BELOW, lex), lex), state_shape(None, ()))
    eng.translator.record(replay_key(d.delex, d.signature + "|retry"), _wrong())
    r = ask(eng, Q_BELOW, _wrong())
    assert r.meta["outcome"] not in OK and not r.verified, r.answer_md
    assert BIG_LOSS not in r.answer_md


def test_a_k_euro_threshold_is_never_applied_to_a_k_dollar_measure(eng):
    r = ask(eng, "¿cuántos clientes de Life Sciences están por debajo del plan en más de 100 k€?", _count(_cmp("<")))
    assert r.meta["outcome"] not in OK, r.answer_md
    assert BIG_LOSS not in r.answer_md


def test_the_block_is_kept_for_a_question_in_the_first_person(eng):
    """«cuantos clientes tengo …» is the user's block (NS = Sub-Ind LS): the block stays and the threshold is −100 k$."""
    rewritten = "cuantos clientes hay en el bloque NS con revenue vs plan peor de -100k?"
    plan = q1(s("conteo", measures=[DEV], population={"kind": "dim", "name": CLIENT}, perimeter=mention("m2"),
                condition=_cmp("<")))  # fmt: skip
    record(eng, rewritten, plan, None)
    r = ask(eng, "cuantos clientes tengo con revenue vs plan peor de -100k?", _user_blocks=["NS"])
    assert r.meta["outcome"] in OK, r.answer_md
    assert "En tu bloque NS" in r.answer_md.splitlines()[0], r.answer_md
    assert "< −100,00 k$" in r.answer_md and BIG_LOSS in r.answer_md and SMALL_LOSS not in r.answer_md, r.answer_md


# ---------------------------------------------------------------- «sin los clientes de menos de 100 k$» (translator path)
Q_EXCL = "Life Sciences sin los clientes de menos de 100 k$ de revenue, cuánto queda vs plan?"


def _excl_plan():
    """What the translator emitted in the field: the clients under the threshold, then ALL MINUS those."""
    cond = {"op": "cmp", "measure": REV, "cmp": "<", "threshold": {"number": "n1"}}
    first = s("ranking", "s1", measures=[REV], group_by=[{"kind": "dim", "name": CLIENT}], perimeter=mention("m1"),
              condition=cond, order={"by": REV, "dir": "desc"})  # fmt: skip
    ref = {"op": "ref", "ref": {"turn": 0, "step": "s1", "select": "all"}}
    second = s("valor", "s2", measures=[REV, DEV], perimeter={"op": "not", "arg": ref, "within": mention("m1")})
    return q1(first, second, show=["s2"])


def test_without_the_clients_under_a_value_the_figure_is_over_the_clients_that_meet_it(eng):
    """BIG-LOSS (40), SMALL-LOSS (90) and PLAN-ONLY (no revenue) are under 100: out. BIG-GAIN (+250) and the 800 client of the base (-200) are left: +50."""
    r = ask(eng, Q_EXCL, _excl_plan())
    assert r.meta["outcome"] in OK, r.answer_md
    assert "1.100,00 k$ frente a plan 1.050,00 k$ (+50,00 k$" in r.answer_md.splitlines()[0], r.answer_md  # not the plan of those with no revenue
    assert "clientes con Revenue ≥ 100,00 k$" in r.answer_md, r.answer_md  # the measure the threshold applies to, said
    assert r.meta["verifier"]["checks"]["VC-03"] == "pass"
