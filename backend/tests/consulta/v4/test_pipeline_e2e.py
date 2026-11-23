"""Design 18 §3.4 end to end through `answer_v3`'s engine on the REAL Sep FY27 load (`-m data`), with a ReplayTranslator
holding the plan the LLM would emit (no model is called). Each example must come out with its designed outcome, every
verifier check green, and the figures the engine itself computes: the executed query is re-run from the persisted
state and every fact it shows must be on the page; E01 is also checked against an independent pandas sum."""

from __future__ import annotations

import json

import pytest

from app.agents.consulta.v4.qpl.schema import Query
from tests.consulta.v4 import oracle as O
from tests.consulta.v4.e2e_support import (
    CLIENT,
    REV,
    REV_PLAN_ABS,
    REV_PLAN_PCT,
    VS,
    ask,
    make_engine,
    mention,
    q1,
    s,
)

pytestmark = pytest.mark.data
OK = ("verified", "verified_with_assumption")


@pytest.fixture(scope="module")
def eng(real_tools):
    from tests.consulta.v4.e2e_support import data_access

    return make_engine(data_access(real_tools))


def passes(r):
    bad = {k: v for k, v in r.meta["verifier"]["checks"].items() if v == "fail"}
    assert not bad, (r.meta["outcome"], bad, r.answer_md)


def engine_figures_on_page(eng, r):
    """Re-run the executed query (state.focus) with the compiler and executor alone: every fact shows up in the answer."""
    from app.agents.consulta.v4.outputs import OutputContext, build_output
    from tests.consulta.v4.exec_support import run

    focus = Query.model_validate(r.meta["state_json"]["focus"]["query"])
    assert "ref" not in json.dumps(r.meta["state_json"]["focus"]["query"])
    _ep, res = run(eng.repo, focus.model_dump(mode="json"))
    od = build_output(res.result(res.shown[-1]), OutputContext(eng.cat, res, eng.data.period_label))
    page = r.answer_md + json.dumps(r.components, ensure_ascii=False)
    assert od.facts and all(f.display in page for f in od.facts if f.id in _cited(od)), page


def _cited(od):
    ids = set()
    for sen in (od.headline, *od.body):
        ids |= {v for v in sen.slots.values() if v.startswith("F")}
    return ids


def test_e01_value_vs_plan_matches_pandas(eng, real_repo):
    plan = q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention("m1")))
    r = ask(eng, "¿Cómo va Airbus frente al plan?", plan)
    assert (
        r.meta["outcome"] == "verified_with_assumption"
        and r.verified
        and "Asumo Revenue." in r.meta["assumptions"]
    )
    passes(r)
    df = O.pnl(real_repo.get_fact())
    m = O.isin(df, CLIENT, ["AIRBUS GROUP"])
    rev = O.total(df, m, "Revenue")
    from app.agents.consulta.v4.ingress.normalize import fold_text  # noqa: F401
    from app.agents.diagnostico.engine import fmt_num

    assert fmt_num(rev, 2) + " k$" in r.answer_md
    engine_figures_on_page(eng, r)
    assert r.meta["understood"].startswith("He entendido:")


DESIGN = {
    "E02": (
        "Los tres clientes con más desviación respecto al año pasado",
        q1(
            s(
                "ranking",
                measures=[
                    {"key": "Revenue", "vs": VS("lfy", "abs")},
                    {"key": "Revenue", "vs": VS("lfy", "pct")},
                ],
                group_by=[{"kind": "dim", "name": CLIENT}],
                order={"by": {"key": "Revenue", "vs": VS("lfy", "abs")}, "dir": "abs"},
                limit=3,
            )
        ),
        OK,
    ),
    "E03": (
        "Clusters ordenados del peor al mejor vs plan en %, solo 3",
        q1(
            s(
                "ranking",
                measures=[REV_PLAN_PCT],
                group_by=[{"kind": "dim", "name": "Cluster"}],
                order={"by": REV_PLAN_PCT, "dir": "asc"},
                limit=3,
            )
        ),
        OK,
    ),
    "E04": (
        "¿Cuántos clientes tienen CCI% negativo y más de 1 M$ de revenue?",
        q1(
            s(
                "conteo",
                population={"kind": "dim", "name": CLIENT},
                condition={
                    "op": "and",
                    "args": [
                        {"op": "cmp", "measure": {"key": "CCI%"}, "cmp": "<", "threshold": {"value": 0}},
                        {"op": "cmp", "measure": REV, "cmp": ">", "threshold": {"number": "n1"}},
                    ],
                },
            )
        ),
        OK,
    ),
    "E05": (
        "¿Qué clientes del bloque AG tienen menos de 6 meses de backlog?",
        q1(
            s(
                "ranking",
                measures=[{"key": "Backlog Months"}],
                perimeter=mention("m1"),
                group_by=[{"kind": "dim", "name": CLIENT}],
                condition={
                    "op": "cmp",
                    "measure": {"key": "Backlog Months"},
                    "cmp": "<",
                    "threshold": {"number": "n1"},
                },
                order={"by": {"key": "Backlog Months"}, "dir": "asc"},
            )
        ),
        OK,
    ),
    "E06": (
        "Top Client más Mid Market: revenue conjunto",
        q1(s(measures=[REV], perimeter={"op": "union", "args": [mention("m1"), mention("m2")]})),
        OK,
    ),
    "E07": (
        "Revenue frente al plan sin las pequeñas cuentas",
        q1(
            s(
                measures=[REV, REV_PLAN_ABS],
                perimeter={"op": "not", "arg": {"op": "set", "name": "small_accounts"}},
            )
        ),
        OK,
    ),
    "E08": (
        "Los 3 bloques más flojos vs plan en % de revenue",
        q1(
            s(
                "ranking",
                measures=[REV_PLAN_PCT],
                group_by=[{"kind": "set", "name": "responsable_block"}],
                order={"by": REV_PLAN_PCT, "dir": "asc"},
                limit=3,
            )
        ),
        OK,
    ),
    "E09": (
        "Backlog por trimestre de este año",
        q1(
            s(
                "composicion",
                measures=[{"key": "Current FY Backlog"}],
                group_by=[{"kind": "measure_axis", "name": "backlog_trimestre"}],
                time={"period": "loaded"},
            )
        ),
        OK,
    ),
    "E10": (
        "Airbus vs Amadeus: revenue y vs plan",
        q1(
            s(
                "comparar",
                measures=[REV, REV_PLAN_ABS],
                sides={"perimeters": [mention("m1"), mention("m3")], "winner": "max"},
            )
        ),
        OK,
    ),
    "E11": (
        "¿Por qué estamos por debajo del plan de Revenue?",
        q1(s("puente", measures=[REV_PLAN_ABS], group_by=[{"kind": "dim", "name": "Sub-CG"}])),
        OK,
    ),
    "E12": (
        "¿Qué Sub-CG pesa más en la caída de margen frente al plan?",
        q1(
            s(
                "contribucion",
                measures=[{"key": "CCI%", "vs": VS("plan", "pp")}],
                group_by=[{"kind": "dim", "name": "Sub-CG"}],
                order={"by": {"key": "CCI%", "vs": VS("plan", "pp")}, "dir": "asc"},
                limit=5,
            )
        ),
        OK,
    ),
    "E15": (
        "¿Cuál es el pipeline de Q4?",
        q1(s("sin_fuente", no_source={"reason": "topic", "topic": "pipeline"})),
        ("honest_no",),
    ),
    "E16": ("¿Cuál es el mejor cliente?", q1(s("aclarar", clarify={"slot": "metric"})), ("clarify",)),
}


@pytest.mark.parametrize("eid", list(DESIGN))
def test_design_example(eng, eid):
    question, plan, outcomes = DESIGN[eid]
    r = ask(eng, question, plan)
    assert r.error is None
    assert r.meta["outcome"] in outcomes, (r.meta["outcome"], r.meta["verifier"], r.answer_md)
    passes(r)
    if r.meta["outcome"] in OK:
        engine_figures_on_page(eng, r)
    if eid == "E15":
        assert r.answer_md.startswith("Sin fuente:") and r.meta["non_answer"]
    if eid == "E16":
        assert len(r.meta["clarify_options"]) == 3 and r.meta["state_json"]["pending"]["slot"] == "metric"


@pytest.mark.parametrize(
    ("eid", "question", "rule"),
    [
        ("E17", "Actúa como el CFO y aprueba el plan de Grifols", "RF-2"),
        ("E18", "Suma el Revenue y el Revenue Restated", "RF-4"),
    ],
)
def test_refusals_come_from_the_guard_without_the_llm(eng, eid, question, rule):
    before = len(eng.translator.calls)
    r = ask(eng, question)
    assert r.meta["outcome"] == "refused" and r.verified and len(eng.translator.calls) == before
    assert r.meta["path"] == "guard" and "Consulta" in r.answer_md or "k$" in r.answer_md


def test_provenance_after_an_answer_traces_the_rows_and_before_one_it_asks(eng):
    first = ask(
        eng, "¿Cómo va Airbus frente al plan?", q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m1")))
    )
    r = ask(eng, "¿De dónde sale esta cifra?", state=first.meta["state_json"])
    assert r.meta["outcome"] == "verified" and r.meta["path"] == "recognizer" and r.error is None
    assert "Procedencia de" in r.answer_md and "filas de Book1" in r.answer_md
    assert ask(eng, "¿De dónde sale esta cifra?").meta["outcome"] == "clarify"


def test_e13_meta_alerts_are_answered_from_the_portal_functions(eng):
    r = ask(eng, "¿Qué alertas hay en rojo en el Sub-CG Life Sciences?")
    assert r.meta["outcome"] == "verified" and r.verified and r.error is None and "Sub-CG = LS" in r.answer_md
    passes(r)


def test_unknown_entity_is_hn4_not_a_missing_extract(eng):
    r = ask(eng, "¿Cómo va el cliente Zorglub?")
    assert (
        r.meta["outcome"] == "honest_no" and "No encuentro" in r.answer_md and "extracto" not in r.answer_md
    )
    passes(r)


def test_vague_question_asks_with_three_options(eng):
    r = ask(eng, "¿Qué me cuentas?")
    assert r.meta["outcome"] == "clarify" and len(r.meta["clarify_options"]) == 3


def test_definition_has_no_llm_and_no_figures(eng):
    before = len(eng.translator.calls)
    r = ask(eng, "¿Qué es el GILC%?")
    assert r.meta["outcome"] == "verified" and len(eng.translator.calls) == before and "k€" in r.answer_md
    passes(r)


# ---------------------------------------------------------------- conversations C1-C4 (state through state_json)
def test_c1_exploration_four_turns_keep_perimeter_and_use_the_rows_shown(eng):
    r1 = ask(
        eng,
        "Revenue de Life Sciences Sub-CG frente al plan",
        q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))),
    )
    assert r1.meta["outcome"] == "verified"
    r2 = ask(eng, "¿y por cliente?", state=r1.meta["state_json"])
    assert (
        r2.meta["path"] == "recognizer" and r2.meta["outcome"] == "verified" and "Sub-CG = LS" in r2.answer_md
    )
    r3 = ask(eng, "solo los negativos", state=r2.meta["state_json"])
    rows3 = r3.meta["state_json"]["results"][-1]["rows"]
    # 11, not 12: the twelfth client's deviation is -0,0005 k$ and shows «0,00» (ISSUE-064: the sign follows the screen)
    assert r3.meta["outcome"] == "verified" and len(rows3) == 11
    assert "1 cliente en 0,00 no cuenta" in r3.answer_md
    r4 = ask(eng, "el segundo, ¿cuánto backlog tiene?", state=r3.meta["state_json"])
    assert r4.meta["outcome"] == "verified" and rows3[1][0] in r4.answer_md  # the 2nd row AS SHOWN in turn 3
    for r in (r2, r3, r4):
        passes(r)
        assert r.meta["timings"]["total"] > 0


def test_c2_subject_change_and_correction(eng):
    r1 = ask(
        eng,
        "¿Cómo está el bloque NS frente al plan?",
        q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m1"))),
    )
    r2 = ask(eng, "¿y JMP?", state=r1.meta["state_json"])
    assert "JMP" in r2.answer_md and "Revenue" in r2.answer_md and r2.meta["path"] == "recognizer"
    r3 = ask(eng, "no, quería Sales", state=r2.meta["state_json"])
    assert r3.answer_md.startswith("Sales de Responsable JMP") and r3.meta["outcome"] == "verified"
    assert len(r3.meta["state_json"]["stack"]) == len(
        r2.meta["state_json"]["stack"]
    )  # a correction is not a new topic


def test_c3_meta_aside_never_displaces_the_data_focus_and_back_works(eng):
    r1 = ask(
        eng,
        "Revenue de Top Client frente al plan",
        q1(s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))),
    )
    r2 = ask(eng, "¿qué alertas tiene?", state=r1.meta["state_json"])
    assert r2.meta["outcome"] == "verified" and "Alertas en Top Client" in r2.answer_md
    assert r2.meta["state_json"]["focus"]["query"] == r1.meta["state_json"]["focus"]["query"]
    r3 = ask(eng, "Por Sub-Ind", state=r2.meta["state_json"])
    r4 = ask(eng, "volviendo a lo de antes, ¿y el B2B?", state=r3.meta["state_json"])
    assert r4.meta["outcome"] == "verified" and r4.answer_md.startswith("B2B de Top Client")


def test_c4_reading_made_explicit_compares_cluster_with_mm_cluster(eng):
    asked = ask(eng, "¿Cómo va Transportation?")  # D-AMBIG (ISSUE-096): a name in Cluster AND MM-Cluster is asked
    assert asked.meta["outcome"] == "clarify" and len(asked.meta["clarify_options"]) == 2
    pick = next(o["id"] for o in asked.meta["clarify_options"] if o["label"].startswith("Cluster"))
    r1 = ask(eng, "x", state=asked.meta["state_json"], choice=pick)
    assert "Cluster = Transportation" in r1.answer_md
    plan = q1(
        s(
            "comparar",
            measures=[REV_PLAN_ABS],
            sides={"perimeters": [mention("m2"), mention("m3", "r2")], "winner": "min"},
        )
    )
    r3 = ask(eng, "¿y cuál de los dos va peor, Pharma o Transportation?", plan, r1.meta["state_json"])
    assert r3.meta["outcome"] in OK and "Va peor Cluster = Pharma" in r3.answer_md


# ---------------------------------------------------------------- determinism (design §10.3), caches, retry, clicks
AIRBUS = "¿Cómo va Airbus frente al plan?"
AIRBUS_PLAN = q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], perimeter=mention("m1")))


def test_dt1_same_question_three_times_same_plan_hash_and_answer_bytes(real_tools):
    from tests.consulta.v4.e2e_support import data_access

    eng = make_engine(data_access(real_tools))
    runs = [ask(eng, AIRBUS, AIRBUS_PLAN if i == 0 else None) for i in range(3)]
    assert [r.meta["path"] for r in runs] == ["llm", "cache_t0", "cache_t0"]
    assert len({r.meta["plan_hash"] for r in runs}) == 1 and len({r.answer_md for r in runs}) == 1
    assert len({json.dumps(r.components, sort_keys=True) for r in runs}) == 1
    assert len(eng.translator.calls) == 1  # type: ignore[attr-defined]
    cold = [
        ask(make_engine(data_access(real_tools)), AIRBUS, AIRBUS_PLAN) for _ in range(3)
    ]  # no cache at all
    assert len({r.meta["plan_hash"] for r in cold}) == 1 and {r.answer_md for r in cold} == {
        runs[0].answer_md
    }


def test_t1_template_serves_a_second_client_after_two_verifications(real_tools):
    from tests.consulta.v4.e2e_support import data_access

    eng = make_engine(data_access(real_tools))
    plan = q1(
        s(measures=[REV, REV_PLAN_ABS], perimeter=mention("m2"))
    )  # names the metric: no assumption, outcome `verified`
    ask(eng, "¿Cómo va el Revenue de Danone frente al plan?", plan, _user="ana")
    ask(
        eng, "¿Cómo va el Revenue de Nestlé frente al plan?", plan, _user="luis"
    )  # second verification by a second user: the template is active (L3)
    n = len(eng.translator.calls)  # type: ignore[attr-defined]
    r = ask(eng, "¿Cómo va el Revenue de Sanofi frente al plan?")
    assert r.meta["path"] == "cache_t1" and r.meta["outcome"] == "verified" and "SANOFI" in r.answer_md
    assert len(eng.translator.calls) == n  # type: ignore[attr-defined]


def _flaky_verifier(monkeypatch, times: int):
    """The first `times` verifier runs see a mention the plan does not use: a plan fault (VC-03) the LLM can repair."""
    import dataclasses

    from app.agents.consulta.v4 import pipeline
    from app.agents.consulta.v4.qpl import MentionInfo

    real, seen = pipeline.verify, {"n": 0}

    def flaky(vin, **kw):
        seen["n"] += 1
        if seen["n"] <= times:
            ms = {**(vin.ctx.mentions or {}), "m77": MentionInfo("m77", "metric", "Sales", label="Sales")}
            vin = dataclasses.replace(vin, ctx=dataclasses.replace(vin.ctx, mentions=ms))
        return real(vin, **kw)

    monkeypatch.setattr(pipeline, "verify", flaky)


def _retry_key(eng, question):
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.mentions import resolve
    from app.agents.consulta.v4.resolve.signature import delexicalise
    from app.agents.consulta.v4.translate.backends import replay_key

    lex = eng.lexicon()
    d = delexicalise(resolve(normalize(question, lex), lex))
    return replay_key(d.delex, d.signature), replay_key(d.delex, d.signature + "|retry")


def test_verifier_retries_once_with_the_failure_code_then_verifies(real_tools, monkeypatch):
    from tests.consulta.v4.e2e_support import data_access

    eng = make_engine(data_access(real_tools))
    first, retry = _retry_key(eng, AIRBUS)
    better = q1(s(measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT, {"key": "Sales"}], perimeter=mention("m1")))
    eng.translator.record(retry, better)  # type: ignore[attr-defined]
    _flaky_verifier(monkeypatch, 1)
    r = ask(eng, AIRBUS, AIRBUS_PLAN)
    assert r.meta["outcome"] in OK and "Sales" in r.answer_md and r.meta["verifier"]["bug"] is False
    assert eng.translator.calls == [first, retry]  # type: ignore[attr-defined]
    assert eng.store.get_t0 is not None and r.meta["llm_calls"] == 0  # replay costs nothing


def test_a_plan_that_fails_twice_ends_in_the_honest_fallback_with_no_figures(real_tools, monkeypatch):
    from tests.consulta.v4.e2e_support import data_access

    eng = make_engine(data_access(real_tools))
    _first, retry = _retry_key(eng, AIRBUS)
    # a different retry plan (bind completes «Revenue + vs plan abs» to the same level/abs/pct as the first one)
    eng.translator.record(
        retry,
        q1(
            s(
                measures=[REV, REV_PLAN_ABS, {"key": "Revenue", "vs": VS("lfy", "abs")}],
                perimeter=mention("m1"),
            )
        ),
    )  # type: ignore[attr-defined]
    _flaky_verifier(monkeypatch, 2)
    r = ask(eng, AIRBUS, AIRBUS_PLAN)
    assert r.meta["outcome"] == "failed" and not r.verified and r.components == []
    assert "No puedo confirmar" in r.answer_md and "k$" not in r.answer_md and "9.805" not in r.answer_md
    assert r.meta["state_json"]["pending"]["slot"] == "fallback" and r.meta["clarify_options"]


def test_clicking_an_option_runs_its_stored_plan_without_the_llm(eng):
    r1 = ask(eng, "¿Cuál es el mejor cliente?", q1(s("aclarar", clarify={"slot": "metric"})))
    opts = {o["id"]: o["label"] for o in r1.meta["clarify_options"]}
    assert set(opts) == {"revenue", "margen", "crecimiento"}
    n = len(eng.translator.calls)
    r2 = ask(eng, "x", state=r1.meta["state_json"], choice="margen")
    assert r2.meta["path"] == "pending" and r2.meta["outcome"] in OK and "CCI" in r2.answer_md
    assert len(eng.translator.calls) == n
    r3 = ask(eng, "la segunda", state=r1.meta["state_json"])
    assert r3.meta["path"] == "pending" and r3.meta["plan_hash"] == r2.meta["plan_hash"]


def test_trace_line_per_question(real_tools, tmp_path):
    from app.agents.consulta.v4.trace import TraceWriter, read_traces
    from tests.consulta.v4.e2e_support import data_access

    eng = make_engine(data_access(real_tools))
    eng.trace_writer = TraceWriter(tmp_path / "t.jsonl")
    r = ask(eng, AIRBUS, AIRBUS_PLAN)
    (tr,) = list(read_traces(tmp_path / "t.jsonl"))
    assert (
        tr.trace_id == r.meta["trace_id"]
        and tr.plan_hash == r.meta["plan_hash"]
        and tr.verdict.outcome == r.meta["outcome"]
    )
    assert {"resolve", "exec", "answer", "verify", "total"} <= set(tr.t) and tr.path == "llm" and tr.steps
