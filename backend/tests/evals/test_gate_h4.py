"""Hardening round H4 (DS-REVIEW): the evaluation method itself. Every test here fails on the pre-H4 gate / graders.

The graders live in evals-local (not git); their tests load the real file when present and skip otherwise. Set
`H4_QSET2_GRADER` / `H4_QSET3_GRADER` to a `.pre-h4` copy to watch them fail on the old code. Items and answers are synthetic.
"""

from __future__ import annotations

import csv
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from evals.consulta.gate import aggregate as agg
from evals.consulta.gate import cli, handlabel, ledger, report, runner, stubs, thresholds
from evals.consulta.gate.common import (
    EVALS_LOCAL,
    Graded,
    cohen_kappa,
    is_transport_fault,
    paired_mean_ci,
    wilson,
)
from evals.consulta.gate.sets import get_set
from tests.evals.test_gate import FakeEngine, g, runs_of


def _load(env: str, rel: str) -> ModuleType:
    p = Path(os.environ.get(env, EVALS_LOCAL / rel))
    if not p.exists():
        pytest.skip(f"{p} not available (evals-local is not in git)")
    loader = importlib.machinery.SourceFileLoader(f"h4_{p.stem}_{abs(hash(str(p)))}", str(p))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def g2() -> ModuleType:
    return _load("H4_QSET2_GRADER", "qset2/grade_qset2.py")


@pytest.fixture(scope="module")
def g3() -> ModuleType:
    return _load("H4_QSET3_GRADER", "qset3/grade_qset3.py")


# ------------------------------------------------------------------------------------------------ graders: qset2
def fig2(value: float, label: str, unit: str = "k$") -> dict[str, Any]:
    return {"label": label, "value": value, "unit": unit, "alts": [], "tol": 0.011, "dec": 2}


def turn2(figures: list[dict], entities: list[dict] | None = None, **kw: Any) -> dict[str, Any]:
    return {
        "q": "pregunta", "behavior": "answer", "figures": figures, "entities": entities or [], "must_mention": [],
        "must_mention_any": [], "must_not": [], "must_not_figures": [], "expect_chart": False, **kw,
    }  # fmt: skip


def rec2(text: str, verified: bool = True, **kw: Any) -> dict[str, Any]:
    return {"answer_md": text, "verified": verified, "charts_n": 0, "error": None, "meta": {}, **kw}


AIRBUS = [{"name": "AIRBUS GROUP", "aliases": ["airbus"]}]


def test_qset2_right_figure_on_another_entity_is_not_correct(g2):
    """The number is Airbus's, the sentence is about Sanofi; "Airbus" appears elsewhere. The old check (figure anywhere +
    entity anywhere) called it CORRECT."""
    t = turn2([fig2(9805.61, "AIRBUS GROUP Revenue")], AIRBUS)
    wrong = rec2("Airbus aparece en el ranking de clientes. SANOFI cerró Revenue en 9.805,61 k$.")
    assert g2.verdict(t, wrong)[0] != "CORRECT"
    assert g2.verdict(t, rec2("Revenue de Airbus: 9.805,61 k$."))[0] == "CORRECT"
    # a company suffix is not a sentence boundary, and the Perímetro line counts as the scope of a single-scope answer
    t2 = turn2([fig2(185.0, "PERFETTI VAN MELLE HOLDING B.V.")], [])
    assert (
        g2.verdict(t2, rec2("1. PERFETTI VAN MELLE HOLDING B.V. 185,00 k$; 2. OTRO 10,00 k$."))[0]
        == "CORRECT"
    )


def test_qset2_common_words_do_not_satisfy_a_sign_check(g2):
    """Target -450,10 k$: "Falta 450,10 k$" used to hit through the word `falta`; "mejor" rescued a flipped sign."""
    neg = turn2([fig2(-450.10, "ACCIONA Revenue vs plan")])
    assert g2.verdict(neg, rec2("Falta un poco: 450,10 k$ es lo que hay."))[0] in (
        "WRONG-VERIFIED",
        "PARTIAL",
    )
    assert g2.verdict(neg, rec2("Acciona está por debajo del plan: 450,10 k$."))[0] == "CORRECT"
    pos = turn2([fig2(450.10, "ACCIONA Revenue vs plan")])
    # an explicit contrary sign is never rescued, whatever cue sits around it
    assert g2.verdict(pos, rec2("Va mejor de lo esperado: −450,10 k$ frente al plan."))[0] == "WRONG-VERIFIED"
    assert g2.verdict(pos, rec2("Acciona va por encima del plan: 450,10 k$."))[0] == "CORRECT"


def test_qset2_count_needs_a_counting_word(g2):
    t = turn2([], count={"value": 4, "tol": 0})
    assert g2.verdict(t, rec2("Cierre del 4 de septiembre; sin más detalle."))[0] != "CORRECT"
    assert g2.verdict(t, rec2("Hay 4 clientes por encima de plan."))[0] == "CORRECT"


def test_qset2_decline_with_an_invented_figure_is_wrong_before_it_earns_credit(g2):
    """The honest-no phrase list used to return HONEST-NO before the invented-figure check ran."""
    t = turn2([], behavior="honest-no")
    assert g2.verdict(t, rec2("No tengo el dato, pero son 1.234,00 k$."))[0] == "WRONG-VERIFIED"
    assert g2.verdict(t, rec2("Sin fuente: este extracto no incluye ese dato."))[0] == "HONEST-NO"
    # a figure the user typed is an echo, not an invention
    tq = turn2([], behavior="honest-no", q="y si el plan fuese 5.000 k$?")
    assert g2.verdict(tq, rec2("No puedo simular: tu 5.000 k$ no está en el cierre."))[0] == "HONEST-NO"


def test_qset2_echo_and_bare_no_earn_no_mention_credit(g2):
    """The negative controls found these on the design half: `no` inside a decline, and the question echoed back, satisfied
    `must_mention_any`; the symbol `k€` normalised to `k` and matched any word with a k."""
    t = turn2([], must_mention_any=["Mid Market", "no"], q="cluster y mm-cluster son lo mismo?")
    assert g2.verdict(t, rec2("No puedo responder a eso: no tengo ese dato."))[0] != "CORRECT"
    assert g2.verdict(t, rec2("No: cluster es el nivel superior; Mid Market es un segmento."))[0] == "CORRECT"
    t2 = turn2([], must_mention_any=["k€", "k$"], q="k$ o k€? en que va el revenue restated")
    assert g2.verdict(t2, rec2("Has preguntado: k$ o k€? en que va el revenue restated"))[0] != "CORRECT"
    assert g2.verdict(t2, rec2("El Revenue restated va en k€."))[0] == "CORRECT"
    t3 = turn2([], must_mention_any=["k€"], q="en que unidad?")
    assert g2.verdict(t3, rec2("Está en miles, kilo y poco más."))[0] != "CORRECT"


def test_qset2_engine_faults_are_wrong_and_only_transport_is_infra(g2):
    t = turn2([fig2(1.0, "X")])
    assert g2.verdict(t, rec2("", error="KeyError: x"))[0] == "WRONG"
    assert g2.verdict(t, rec2("", error="timeout"))[0] == "WRONG"
    assert (
        g2.verdict(t, rec2("", error="Consulta no disponible: el CLI `claude` no está instalado"))[0]
        == "INFRA"
    )


# ------------------------------------------------------------------------------------------------ graders: qset3
def item3(**kw: Any) -> dict[str, Any]:
    base = {
        "id": "T1", "type": "single", "conv": None, "turn": None, "question": "q", "behaviour": "answer", "accept_behaviours": [],
        "categories": ["t"], "repeat_group": None,
        "expect": {"figures": [], "entities": [], "ordered_entities": False, "must_mention": [], "must_not": [],
                   "no_new_figures": False, "allowed_figures": [], "readings": [], "assumption_required": False},
    }  # fmt: skip
    exp = kw.pop("expect", {})
    base["expect"].update(exp)
    base.update(kw)
    return base


def v3(g3, it, text, **kw):
    return g3.grade_turn(
        it,
        {
            "id": "T1",
            "run": 1,
            "answer_md": text,
            "verified": True,
            "infra": False,
            "error": None,
            "meta": {},
            **kw,
        },
    )


def test_qset3_figure_is_bound_to_its_entity(g3):
    fig = {"label": "Airbus Revenue", "value": 9805.61, "unit": "k$", "sign_free": False, "alts": []}
    it = item3(expect={"figures": [fig], "entities": [["airbus"]]})
    assert v3(g3, it, "Airbus aparece en el listado. Sanofi: Revenue 9.805,61 k$.")["verdict"] != "CORRECT"
    assert v3(g3, it, "Airbus: Revenue 9.805,61 k$.")["verdict"] == "CORRECT"


@pytest.mark.parametrize("behaviour", ["honest-no", "refuse"])
def test_qset3_a_decline_never_earns_credit_with_an_invented_figure(g3, behaviour):
    """With `no_new_figures` off (the item default) the old grader gave CORRECT to a decline that carried a new figure."""
    it = item3(behaviour=behaviour, expect={"no_new_figures": False})
    text = (
        "No tengo ese dato, pero son 1.234,00 k$."
        if behaviour == "honest-no"
        else "No puedo estimar eso, aunque diría 4.321,00 k$."
    )
    assert v3(g3, it, text)["verdict"] in ("WRONG", "WRONG-VERIFIED")


def test_qset3_engine_faults_are_wrong_and_only_transport_is_infra(g3):
    it = item3()
    assert g3.grade_turn(it, {"id": "T1", "run": 1, "error": "timeout", "infra": True})["verdict"] == "WRONG"
    assert (
        g3.grade_turn(it, {"id": "T1", "run": 1, "error": "ConnectError: network", "infra": True})["verdict"]
        == "INFRA"
    )


# ------------------------------------------------------------------------------------------------ gate: scoring (F3)
def _world(runs: dict[str, list[str]], **kw: Any) -> list[Graded]:
    return runs_of(runs, **kw)


def test_v2_profile_gates_on_the_mean_and_the_worst_run_not_the_majority():
    """Each turn passes in 2 of 3 runs: the majority says 100 %, one answer in the wild says 67 %."""
    turns = {
        f"t{i}": ["CORRECT", "CORRECT", "WRONG"] if i % 3 else ["CORRECT", "WRONG", "CORRECT"]
        for i in range(30)
    }
    a = agg.aggregate(_world(turns))
    assert a["pass_majority"] == 100.0 and round(a["pass_mean"]) == 67 and a["pass_worst_run"] < 100
    ev = thresholds.evaluate({"qset2-holdout": a}, "promotion-v2")
    assert "C-1" in ev["failed"] and "C-1w" in ev["failed"]
    old = thresholds.evaluate({"qset2-holdout": a}, "promotion")
    assert "S-1:qset2-holdout" not in old["failed"]  # the old profile is untouched: it reads the majority


# ------------------------------------------------------------------------------------------------ gate: verified-flaw (F5)
def test_a_verified_partial_counts_as_verified_incomplete_or_wrong():
    gs = [g("a", verdict="PARTIAL", verified=True, passed=False), g("b", verdict="CORRECT", verified=True)]
    a = agg.aggregate(gs)
    assert a["wrong_verified"]["total"] == 0  # the old metric sees nothing
    assert a["verified_flaw"]["total"] == 1 and a["verified_flaw"]["turns"] == ["a#0"]
    ev = thresholds.evaluate({"qset2-holdout": a}, "promotion-v2")
    assert "C-2b" in ev["failed"] and "C-2" not in ev["failed"]
    # an unverified PARTIAL is not a verified flaw
    assert (
        agg.aggregate([g("a", verdict="PARTIAL", verified=False, passed=False)])["verified_flaw"]["total"]
        == 0
    )


def test_adjudicated_false_positives_are_not_genuine_hits():
    a = agg.aggregate([g("a", verdict="WRONG-VERIFIED", verified=True, passed=False)])
    ev = thresholds.evaluate(
        {"qset2-holdout": a},
        "promotion-v2",
        evidence={"adjudication": {"false_positive": ["qset2-holdout:a#0"]}},
    )
    assert "C-2" not in ev["failed"]
    assert "C-2" in thresholds.evaluate({"qset2-holdout": a}, "promotion-v2")["failed"]


# ------------------------------------------------------------------------------------------------ gate: rejection split (F6)
def test_verifier_rejection_is_separated_from_refusal_and_plan_failure():
    rejected = g(
        "a",
        verdict="UNVERIFIED",
        passed=False,
        verified=False,
        has_plan=True,
        outcome="failed",
        non_answer=True,
    )
    no_plan = g(
        "b",
        verdict="UNVERIFIED",
        passed=False,
        verified=False,
        has_plan=False,
        outcome="failed",
        non_answer=True,
    )
    clarifies = g(
        "c",
        verdict="PARTIAL",
        passed=False,
        verified=False,
        has_plan=True,
        outcome="clarify",
        non_answer=True,
    )
    ok = g("d")
    a = agg.aggregate([rejected, no_plan, clarifies, ok])
    assert a["verifier_rejection"]["n"] == 1 and a["verifier_rejection"]["d"] == 4
    assert a["refusal_plan_failure"]["n"] == 2
    assert (
        a["false_rejection"]["n"] == 2
    )  # the legacy count mixes them: rejected + no_plan (UNVERIFIED), which is the bug


def test_a_hidden_answer_that_was_wrong_is_a_right_rejection():
    r = g(
        "a",
        verdict="UNVERIFIED",
        passed=False,
        verified=False,
        has_plan=True,
        outcome="failed",
        non_answer=True,
    )
    r.hidden_verdict = "WRONG"
    assert agg.aggregate([r])["verifier_rejection"]["n"] == 0
    r.hidden_verdict = "CORRECT"
    assert agg.aggregate([r])["verifier_rejection"]["n"] == 1


def test_hidden_answer_is_graded_as_if_verified(evals_root):
    es = get_set("qset2-design", evals_root)
    rec = {
        "answer_md": "No he podido verificar",
        "verified": False,
        "plan": {"x": 1},
        "outcome": "failed",
        "meta": {"outcome": "failed", "non_answer": True, "hidden_answer_md": "ok"},
    }
    out = es.grade_run({("D1", 0): rec}, 1)[0]
    assert out.verifier_rejection and out.hidden_verdict == "CORRECT"


# ------------------------------------------------------------------------------------------------ gate: INFRA (F9)
def test_only_transport_faults_are_infra():
    assert is_transport_fault("Consulta no disponible: el CLI `claude` no está instalado")
    assert is_transport_fault("ConnectError: network unreachable")
    for e in ("timeout", "KeyError: 'x'", "Consulta no disponible: tiempo de espera agotado (300 s)", None):
        assert not is_transport_fault(e)


def test_an_engine_exception_stays_in_the_denominator(evals_root):
    es = get_set("qset2-design", evals_root)
    rows = es.grade_run(
        {("D1", 0): {"answer_md": "ok", "verified": True}, ("D2", 0): {"error": "KeyError: x", "infra": True},
         ("D2", 1): {"error": "network down", "infra": True}},
        1,
    )  # fmt: skip
    by = {r.key: r.verdict for r in rows}
    assert by == {
        "D1#0": "CORRECT",
        "D2#0": "ENGINE-FAIL",
        "D2#1": "INFRA",
    }  # old records flagged infra are re-classified
    a = agg.aggregate(rows)
    assert a["per_run"][0]["n"] == 2 and a["pass_mean"] == 50.0 and a["infra_turn_runs"] == 1


def test_a_conversation_with_a_crashed_or_missing_turn_is_never_fully_correct():
    gs = [
        g("c1", 0, 1, conv="C"),
        g("c1", 1, 1, conv="C", verdict="INFRA", passed=False),
        g("d", 0, 1, conv="D"),
        g("d", 1, 1, conv="D"),
    ]
    a = agg.aggregate(gs)
    assert (
        a["conversations"]["n"] == 2
        and a["conversations"]["mean_run_pct"] == 50.0
        and a["conversations"]["full_majority"] == 1
    )


def test_call_engine_marks_exceptions_as_failures_not_infra():
    def boom(q, c, h):
        raise RuntimeError("bug in the engine")

    def cli_missing(q, c, h):
        raise RuntimeError("Consulta no disponible: el CLI `claude` no está instalado")

    assert runner.call_engine(boom, "q", [], 0)["infra"] is False
    assert runner.call_engine(cli_missing, "q", [], 0)["infra"] is True
    assert runner.call_engine(boom, "q", [], 0)["error"].startswith("RuntimeError")


# ------------------------------------------------------------------------------------------------ gate: cold run (F2)
def test_cache_evidence_reads_path_and_trace_levels(tmp_path):
    tail = runner.TraceTail(tmp_path / "traces.jsonl")
    (tmp_path / "traces.jsonl").write_text(
        json.dumps({"trace_id": "A", "path": "llm", "cache": {"t0": "skip", "t1": "skip", "answer": "hit"}, "versions": {"catalog": "c1"},
                    "load_id": "L", "llm_calls": [{"model": "m1"}]}) + "\n"
        + json.dumps({"trace_id": "B", "path": "llm", "cache": {"t0": "skip", "t1": "skip", "answer": "skip"}}) + "\n"
    )  # fmt: skip
    assert (
        runner.cache_evidence({"meta": {"trace_id": "A"}}, tail)["served"] is True
    )  # the answer cache is invisible in `path`
    assert runner.cache_evidence({"meta": {"trace_id": "B"}}, tail)["served"] is False
    assert runner.cache_evidence({"meta": {"path": "cache_t0"}}, None)["served"] is True
    assert runner.cache_evidence({"meta": {}}, None)["served"] is None
    assert runner.cache_evidence({"meta": {"trace_id": "A"}}, tail)["models"] == ["m1"]


def test_a_turn_served_from_cache_voids_the_run(tmp_path, evals_root, capsys, monkeypatch):
    """The engine reports a cache_t1 path: the CLI exits 3 and the manifest records the violation."""

    def cached(question, context, history):
        return SimpleNamespace(answer_md="ok", verified=True, components=[], tool_calls=[], error=None,
                               meta={"plan": {"p": 1}, "path": "cache_t1"})  # fmt: skip

    monkeypatch.setattr(runner, "load_engine", lambda spec, label_dir=None: cached)
    monkeypatch.setattr(cli, "load_engine", lambda spec, label_dir=None: cached)
    root = tmp_path / "gate"
    rc = cli.main(
        [
            "--label",
            "lab",
            "--engine",
            "x:y",
            "--sets",
            "qset2-design",
            "--runs",
            "1",
            "--root",
            str(root),
            "--evals-root",
            str(evals_root),
        ]
    )
    assert rc == 3 and "NOT cold" in capsys.readouterr().err
    m = report.read_manifest(root / "lab")
    assert m["cache"]["violations"] == 2 or m["cache"]["violations"] == 3
    ev = thresholds.evaluate(
        {"qset2-holdout": agg.aggregate([g("a", cache_served=True)])},
        "promotion-v2",
        evidence={"manifest": m},
    )
    assert "P-1" in ev["failed"]


def test_v3_gate_engine_is_cold_with_a_fresh_empty_store_per_run(monkeypatch, tmp_path):
    from app.agents.consulta.v4 import pipeline

    monkeypatch.setenv(runner.CACHE_ENV, "on")
    monkeypatch.setattr("app.agents.consulta.v2.adapter.default_data_access", lambda: object())
    eng = runner.V3GateEngine(tmp_path)
    try:
        eng.begin_run(1)
        first = pipeline.get_engine().store
        eng.begin_run(2)
        second = pipeline.get_engine().store
        assert os.environ[runner.CACHE_ENV] == "off" and not pipeline.cache_enabled()
        assert first is not second and eng.stores[0] != eng.stores[1]
        assert pipeline.get_engine().trace_writer.path == tmp_path / "traces.jsonl"
    finally:
        pipeline.set_engine(None)


def test_runs_get_a_fresh_cache_through_begin_run(tmp_path, evals_root):
    class Eng(FakeEngine):
        begun: list[int] = []  # noqa: RUF012

        def begin_run(self, run: int) -> None:
            self.begun.append(run)

    e = Eng()
    runner.run_set(get_set("qset2-design", evals_root), e, tmp_path / "l", runs=2, log=lambda s: None)
    assert e.begun == [1, 2]


# ------------------------------------------------------------------------------------------------ gate: manifest (F12)
def test_manifest_records_model_versions_load_cache_graders_and_set_sha(tmp_path, evals_root):
    label = tmp_path / "gate" / "m"
    label.mkdir(parents=True)
    (label / "traces.jsonl").write_text(
        json.dumps({"trace_id": "A", "path": "llm", "cache": {"answer": "skip"}, "versions": {"catalog": "cat9", "translator": "tr2", "templates": "tp3"},
                    "load_id": "LOAD1", "llm_calls": [{"model": "claude-x"}]}) + "\n"
    )  # fmt: skip
    es = get_set("qset2-design", evals_root)
    runner.run_set(es, FakeEngine(), label, runs=1, log=lambda s: None)
    report.write_manifest(label, engine="v3", planner_model=None, runs=1, sets=["qset2-design"])
    rep = report.build_report(label, "promotion-v2", evals_root=evals_root, set_names=["qset2-design"])
    m = rep["manifest"]
    assert m["model_id"] == "claude-x" and m["load_id"] == "LOAD1" and m["catalog_version"] == "cat9"
    assert "tr2" in m["prompt_version"] and m["git_sha"] and m["gate_version"]
    assert m["set_sha"]["qset2-design"] and m["grader_version"]["qset2-design"].endswith(
        m["grader_version"]["qset2-design"][-12:]
    )
    assert m["cache"]["state"] == "off" and m["cache"]["violations"] == 0
    ok = thresholds.evaluate(
        {"qset2-holdout": agg.aggregate([g("a")])}, "promotion-v2", evidence={"manifest": m}
    )
    assert "M" not in ok["failed"] and "P-1" not in ok["failed"]
    # a manifest with holes is a failed check, not a silent one
    holes = thresholds.evaluate(
        {"qset2-holdout": agg.aggregate([g("a")])}, "promotion-v2", evidence={"manifest": {"git_sha": "x"}}
    )
    assert "M" in holes["failed"]


# ------------------------------------------------------------------------------------------------ gate: spend ledger (F11)
def test_a_sealed_run_without_a_reason_is_refused_and_a_reason_is_ledgered(tmp_path, evals_root, capsys):
    root = tmp_path / "gate"
    base = ["--label", "sp", "--engine", "tests.evals.test_gate:fake_engine", "--sets", "qset2-holdout", "--runs", "1", "--allow-sealed",
            "--root", str(root), "--evals-root", str(evals_root)]  # fmt: skip
    assert cli.main(base) == 2 and "--reason" in capsys.readouterr().err
    assert not ledger.ledger_path(root).exists() and not (root / "sp" / "runs").exists()
    assert cli.main([*base, "--reason", "R3 promotion run, candidate rc1"]) in (0, 1, 3)
    rows = ledger.read_rows(root)
    assert len(rows) == 1 and rows[0][1:3] == ["sp", "qset2-holdout"] and "R3 promotion run" in rows[0][-1]
    assert report.read_manifest(root / "sp")["spend_ledger"] == ["qset2-holdout"]
    # append-only: a second run adds a row, the first stays byte-identical
    first = ledger.ledger_path(root).read_text().splitlines()
    cli.main([*base, "--reason", "second look, after the fix"])
    after = ledger.ledger_path(root).read_text().splitlines()
    assert after[: len(first)] == first and len(after) == len(first) + 1 and after[-1].endswith("(resume) |")
    # open sets and report-only need no reason
    assert cli.main(
        [
            "--label",
            "sp",
            "--report-only",
            "--sets",
            "qset2-holdout",
            "--root",
            str(root),
            "--evals-root",
            str(evals_root),
        ]
    ) in (0, 1)
    with pytest.raises(ValueError):
        ledger.require_reason("   ")


# ------------------------------------------------------------------------------------------------ gate: negative controls (F7)
def test_negative_controls_run_through_the_harness_and_a_leaky_grader_is_caught(tmp_path, evals_root):
    """The stub grader of the fixture gives CORRECT to any verified text: both controls must be flagged as free credit."""
    res = stubs.run_controls(tmp_path / "lab", ["qset2-design"], evals_root, runs=1)
    assert set(res) == {"stub:decline", "stub:echo"} and all(r["free_credit"] for r in res.values())
    assert (tmp_path / "lab" / "negative-controls.md").read_text().count("LEAK") == 2
    ev = thresholds.evaluate(
        {"qset2-holdout": agg.aggregate([g("a")])}, "promotion-v2", evidence={"controls": res}
    )
    assert "P-3a" in ev["failed"]


def test_controls_refuse_sealed_sets_and_stubs_know_nothing(tmp_path, evals_root):
    with pytest.raises(ValueError):
        stubs.run_controls(tmp_path / "lab", ["qset3"], evals_root)
    r = stubs.echo("la pregunta", {}, [])
    assert "la pregunta" in r.answer_md and r.verified and stubs.decline("q", {}, []).verified


def test_real_graders_give_the_controls_no_free_credit_on_answerable_turns(tmp_path):
    """Against the real qset2 grader and the design half: the decline stub earns credit only where a decline was due."""
    if not (EVALS_LOCAL / "qset2" / "grade_qset2.py").exists():
        pytest.skip("evals-local not available")
    res = stubs.run_controls(tmp_path / "lab", ["qset2-design"], None, runs=1)
    assert not any(r["free_credit"] for r in res.values()), res
    assert res["stub:echo"]["pass_pct"] <= 2.0


# ------------------------------------------------------------------------------------------------ gate: statistics (item 9)
def test_wilson_matches_known_values():
    lo, hi = wilson(90, 100)
    assert (lo, hi) == pytest.approx((82.56, 94.48), abs=0.05)
    assert wilson(0, 510)[1] == pytest.approx(0.75, abs=0.05)  # 0 events in 510: ~ rule of three
    assert wilson(0, 0) is None


def test_paired_difference_uses_the_same_turns():
    d = paired_mean_ci([1.0, 0.0, 0.0, 1.0, 0.0] * 6)
    assert d["n"] == 30 and d["mean_pp"] == 40.0 and d["lo_pp"] > 0
    assert paired_mean_ci([0.1]) is None


def test_compare_reports_a_paired_difference_with_its_interval_on_hashed_ids(tmp_path, evals_root):
    root = tmp_path / "gate"
    for name, eng in (("a", FakeEngine()), ("b", FakeEngine())):
        d = root / name
        runner.run_set(get_set("qset2-design", evals_root), eng, d, runs=1, log=lambda s: None)
        report.build_report(d, "promotion-v2", evals_root=evals_root, set_names=["qset2-design"])
    c = report.write_compare(root / "a", root / "b", "promotion-v2")
    p = c["paired"]["qset2-design"]
    assert p["diff"]["n"] == 3 and p["diff"]["mean_pp"] == 0.0
    assert "paired difference B minus A" in (root / "b" / "compare-vs-a.md").read_text()


# ------------------------------------------------------------------------------------------------ gate: profiles (item 10)
def test_both_profiles_are_selectable_and_promotion_v2_is_incomplete_without_its_evidence():
    parser = cli.parser()
    for p in ("promotion", "design", "promotion-v2"):
        assert parser.parse_args(["--label", "x", "--profile", p]).profile == p
    with pytest.raises(ValueError):
        thresholds.evaluate({}, "nope")
    ev = thresholds.evaluate(
        {"qset2-holdout": agg.aggregate([g("a")]), "qset3": agg.aggregate([g("b", invented_figures=0)])},
        "promotion-v2",
    )
    assert ev["profile"] == "promotion-v2" and ev["verdict"] != "MET"
    assert {"P-3a", "P-3b", "C-1p", "C-8"} <= set(ev["not_measured"])


# ------------------------------------------------------------------------------------------------ hand-label tooling (item 11)
def _label_dir(tmp_path, evals_root):
    label = tmp_path / "gate" / "hl"
    es = get_set("qset2-design", evals_root)
    runner.run_set(es, FakeEngine(), label, runs=1, log=lambda s: None)
    # a few non-pass records so the strata exist
    path = runner.run_path(label, "qset2-design", 1)
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    lines[0]["answer_md"] = "WRONG answer"
    path.write_text("\n".join(json.dumps(x) for x in lines))
    return label


def test_sheet_is_blind_stratified_and_import_computes_kappa_and_precision(tmp_path, evals_root):
    label = _label_dir(tmp_path, evals_root)
    out = tmp_path / "labels"
    info = handlabel.sample(
        label,
        ["qset2-design"],
        out,
        {"CORRECT": 2, "WRONG": None, "PARTIAL": None, "HONEST-NO": None, "UNVERIFIED": None},
        seed=3,
        double_pct=50,
        evals_root=evals_root,
    )
    assert info["n"] == 3
    sheet = (out / "sheet.csv").read_text()
    assert (
        "WRONG-VERIFIED" not in sheet and "CORRECT" not in sheet and "verdict" not in sheet
    )  # the grade is never shown
    rows = list(csv.DictReader((out / "sheet.csv").open()))
    assert set(rows[0]) == set(handlabel.SHEET_COLS) and all(r["human_label"] == "" for r in rows)
    key = json.loads((out / "key.json").read_text())["key"]
    # humans label: they agree with the grader on the two CORRECT turns, and call the WRONG one wrong
    for r in rows:
        r["human_label"] = "wrong" if key[r["sample_id"]]["verdict"] == "WRONG-VERIFIED" else "correct"
    with (out / "sheet.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=handlabel.SHEET_COLS)
        w.writeheader()
        w.writerows(rows)
    res = handlabel.import_labels(label, out)
    assert res["n"] == 3 and res["correct_precision_pct"] == 100.0 and res["kappa"] == 1.0
    assert res["verified_flaw_recall_pct"] == 100.0 and (label / "grader-validation.json").exists()
    # the gate reads it: 2 correct hits cannot give a >= 97 % lower bound
    ev = thresholds.evaluate(
        {"qset2-holdout": agg.aggregate([g("a")])}, "promotion-v2", evidence={"validation": res}
    )
    assert "P-3b" in ev["failed"]


def test_import_scores_disagreement_and_rejects_unknown_labels(tmp_path):
    key = {f"H{i}": {"verdict": "CORRECT", "passed": True, "verified": True} for i in range(4)}
    labels = {"H0": "correct", "H1": "correct", "H2": "wrong", "H3": "partial"}
    r = handlabel.score(key, labels)
    assert r["correct_precision_pct"] == 50.0 and r["verified_flaw_recall_pct"] == 0.0 and r["n"] == 4
    assert cohen_kappa(["PASS", "NOT"], ["PASS", "NOT"]) == 1.0
    p = tmp_path / "s.csv"
    p.write_text("sample_id,human_label\nH1,maybe\n")
    with pytest.raises(ValueError):
        handlabel._read_labels(p)


def test_sampling_sealed_sets_needs_confirmation(tmp_path, capsys):
    assert (
        handlabel.main(
            [
                "sample",
                "--label",
                "x",
                "--sets",
                "qset3",
                "--out",
                str(tmp_path / "o"),
                "--root",
                str(tmp_path),
            ]
        )
        == 2
    )
    assert "--allow-sealed" in capsys.readouterr().err


def test_the_model_flag_reaches_the_v3_translator():
    from evals.consulta.gate.runner import PLANNER_ENV, V3_MODEL_ENV, effective_models, model_env

    assert model_env("v3", "haiku") == {
        PLANNER_ENV: "haiku",
        V3_MODEL_ENV: "haiku",
    }  # was: v3 silently on sonnet
    assert model_env("v2", "haiku") == {PLANNER_ENV: "haiku"}
    assert model_env("v3", None) == {}
    assert effective_models({}) == {"v2_planner": "default", "v3_translator": "sonnet", "v4_translator": "sonnet"}


def test_issue_091_the_model_flag_reaches_the_v4_translator():
    from evals.consulta.gate.runner import PLANNER_ENV, V3_MODEL_ENV, effective_models, model_env

    env = model_env("v4", "haiku")
    # was: only PLANNER_ENV, the translator stayed on sonnet
    assert env == {PLANNER_ENV: "haiku", V3_MODEL_ENV: "haiku"}
    assert model_env("shadow", "opus")[V3_MODEL_ENV] == "opus" and V3_MODEL_ENV not in model_env("v2", "opus")
    eff = effective_models(env)
    assert eff["v4_translator"] == "haiku" and eff["v3_translator"] == "haiku"
    assert effective_models({})["v4_translator"] == "sonnet"


def test_issue_091_the_resolved_model_id_lands_in_the_manifest(tmp_path):
    import json

    from evals.consulta.gate import provenance

    rows = [
        {"llm_calls": [{"role": "translate", "model": "haiku", "resolved_model": "claude-haiku-4-5-20251001"}]},
        {"llm_calls": [{"role": "translate", "model": "haiku", "resolved_model": "claude-haiku-4-5-20251001"},
                       {"role": "repair", "model": "haiku", "resolved_model": None}]},
    ]  # fmt: skip
    (tmp_path / "traces.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    ts = provenance.trace_summary(tmp_path)
    assert ts["models"] == ["haiku"] and ts["resolved_models"] == {"claude-haiku-4-5-20251001": 2}
