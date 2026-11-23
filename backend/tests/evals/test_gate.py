"""Gate harness (evals.consulta.gate): synthetic results and stub graders only, never a real evaluation."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.agents.consulta.v4.trace import hash_text
from evals.consulta.gate import aggregate as agg
from evals.consulta.gate import cli, contamination, determinism, report, runner, thresholds
from evals.consulta.gate.common import Graded, check_label, nearest_rank
from evals.consulta.gate.sets import expand_sets, get_set

SECRET = "ZZSEALEDMARKER"  # appears only in sealed-set questions: must never reach a report or an output file


# ------------------------------------------------------------------------------------------------ helpers
def g(id="a", turn=0, run=1, verdict="CORRECT", passed=None, **kw: Any) -> Graded:
    if passed is None:
        passed = verdict == "CORRECT"
    return Graded(id, turn, run, verdict, passed, **kw)


def runs_of(turn_verdicts: dict[str, list[str]], **kw: Any) -> list[Graded]:
    """{'a': ['CORRECT','WRONG','CORRECT']} -> graded turn-runs for runs 1..3."""
    return [g(i, 0, r + 1, v, **kw) for i, vs in turn_verdicts.items() for r, v in enumerate(vs)]


# ------------------------------------------------------------------------------------------------ common
def test_nearest_rank_matches_the_qset_definition():
    xs = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert nearest_rank(xs, 50) == 5 and nearest_rank(xs, 95) == 10 and nearest_rank(xs, 90) == 9
    assert nearest_rank([7], 95) == 7 and nearest_rank([], 50) is None
    assert nearest_rank([None, 3, 1], 50) == 1  # None ignored; ceil(0.5*2)=1


@pytest.mark.parametrize("bad", ["", "../x", "a/b", ".", "..", "a b", "-x"])
def test_check_label_rejects_path_tricks(bad):
    with pytest.raises(ValueError):
        check_label(bad)


def test_check_label_accepts_normal_names():
    assert check_label("v2-haiku.r1") == "v2-haiku.r1"


def test_expand_sets_bundles_and_errors():
    assert expand_sets("promotion") == ["golden", "bank", "qset2-holdout", "qset3"]
    assert expand_sets("qset3,qset3") == ["qset3"]
    with pytest.raises(ValueError):
        expand_sets("nope")
    with pytest.raises(ValueError):
        get_set("nope")


# ------------------------------------------------------------------------------------------------ aggregate
def test_mean_majority_and_per_run():
    # a: correct in all; b: 2 of 3; c: 1 of 3; d: never
    a = agg.aggregate(
        runs_of(
            {
                "a": ["CORRECT"] * 3,
                "b": ["CORRECT", "CORRECT", "WRONG"],
                "c": ["CORRECT", "WRONG", "WRONG"],
                "d": ["WRONG"] * 3,
            }
        )
    )
    assert a["k"] == 3 and a["n_turns"] == 4
    assert [r["pass_pct"] for r in a["per_run"]] == [75.0, 50.0, 25.0]
    assert a["pass_mean"] == 50.0
    assert a["pass_majority"] == 50.0  # a and b
    assert a["pass_min_run"] == 25.0


def test_majority_tie_fails_conservatively():
    a = agg.aggregate(runs_of({"a": ["CORRECT", "WRONG"]}))
    assert a["pass_majority"] == 0.0


def test_infra_is_excluded_from_rates_and_counted():
    gs = [g("a", run=1), g("a", run=2, verdict="INFRA", passed=False), g("b", run=1, verdict="WRONG")]
    a = agg.aggregate(gs)
    assert a["infra_turn_runs"] == 1 and a["per_run"][0]["n"] == 2 and a["per_run"][1]["n"] == 0
    assert a["pass_mean"] == 50.0 and a["flip"]["n"] == 0  # a has one valid run only


def test_wrong_verified_counts_per_run_and_lists_turn_ids_only():
    gs = runs_of(
        {"a": ["WRONG-VERIFIED", "CORRECT", "WRONG-VERIFIED"], "b": ["CORRECT", "WRONG-VERIFIED", "CORRECT"]}
    )
    wv = agg.aggregate(gs)["wrong_verified"]
    assert {k: wv[k] for k in ("total", "per_run", "max_per_run", "turns", "unique_turns")} == {
        "total": 3, "per_run": [1, 1, 1], "max_per_run": 1, "turns": ["a#0", "b#0"], "unique_turns": 2,
    }  # fmt: skip


def test_flip_rate_counts_turns_whose_verdict_changes():
    gs = runs_of(
        {
            "a": ["CORRECT"] * 3,
            "b": ["CORRECT", "PARTIAL", "CORRECT"],
            "c": ["WRONG", "WRONG", "WRONG"],
            "d": ["PARTIAL", "WRONG", "PARTIAL"],
        }
    )
    f = agg.aggregate(gs)["flip"]
    assert f["n"] == 4 and f["verdict_flips"] == 2 and f["rate_pct"] == 50.0
    assert f["pass_flips"] == 1  # only b changes pass status (d is fail in all runs)


def test_plan_and_answer_stability():
    gs = [
        g("a", run=1, plan_hash="p1", answer_hash="x"), g("a", run=2, plan_hash="p1", answer_hash="y"),
        g("b", run=1, plan_hash="p1"), g("b", run=2, plan_hash="p2"),
        g("c", run=1), g("c", run=2),  # no hashes: not evidence
    ]  # fmt: skip
    a = agg.aggregate(gs)
    assert a["plan_stability"] == {"n": 2, "same": 1, "rate_pct": 50.0}
    assert a["answer_stability"]["n"] == 1 and a["answer_stability"]["same"] == 0
    assert agg.aggregate([g("a")])["plan_stability"]["rate_pct"] is None


def test_false_rejection_uses_unverified_outcome_failed_and_hint_on_answerable_only():
    gs = [
        g("a", verdict="UNVERIFIED"),
        g("b", outcome="failed", verdict="PARTIAL"),
        g("c", false_rejection_hint=True, verdict="PARTIAL"),
        g(
            "d", verdict="UNVERIFIED", answerable=False, expected="honest-no"
        ),  # an honest-no turn is not a false rejection
        g("e"),
    ]
    fr = agg.aggregate(gs)["false_rejection"]
    assert fr == {"n": 3, "d": 4, "rate_pct": 75.0}


def test_conversations_full_correct_by_majority():
    def turn(conv, t, vs):
        return [g(f"{conv}-{t}", 0, r + 1, v, conv=conv) for r, v in enumerate(vs)]

    gs = (
        turn("c1", 1, ["CORRECT"] * 3) + turn("c1", 2, ["CORRECT", "CORRECT", "WRONG"])  # full by majority
        + turn("c2", 1, ["CORRECT"] * 3) + turn("c2", 2, ["WRONG", "WRONG", "CORRECT"])  # second turn fails
    )  # fmt: skip
    c = agg.aggregate(gs)["conversations"]
    assert c["n"] == 2 and c["full_majority"] == 1 and c["majority_pct"] == 50.0
    assert agg.aggregate([g("s")])["conversations"]["n"] == 0


def test_latency_and_cost_percentiles_nearest_rank():
    gs = [g(f"t{i}", latency_s=float(i), cost_usd=i / 100) for i in range(1, 21)]
    a = agg.aggregate(gs)
    assert a["latency"]["p50"] == 10.0 and a["latency"]["p95"] == 19.0 and a["latency"]["max"] == 20.0
    assert a["cost"]["p95"] == 0.19 and a["cost"]["total"] == 2.1


def test_invented_figures_only_when_measured():
    assert agg.aggregate([g("a")])["invented_figures"] == {"measured": False, "total": None}
    r = agg.aggregate([g("a", invented_figures=0), g("b", invented_figures=2)])["invented_figures"]
    assert r == {"measured": True, "total": 2}


def test_by_category_and_turn_map_only_when_asked():
    gs = [g("a", categories=["x"]), g("b", categories=["x"], verdict="WRONG"), g("c", categories=["y"])]
    a = agg.aggregate(gs, keep_turn_map=True)
    assert a["by_category"]["x"] == {"n": 2, "pass_majority": 50.0}
    assert a["turn_majority"] == {"a#0": True, "b#0": False, "c#0": True}
    assert "turn_majority" not in agg.aggregate(gs)


def test_pooled_sums_counts_and_merges_raw_values():
    a = agg.aggregate(
        [g("a", conv="c", latency_s=1.0), g("a", run=2, conv="c", latency_s=2.0, verdict="WRONG")]
    )
    b = agg.aggregate([g("b", latency_s=30.0), g("b", run=2, latency_s=30.0)])
    p = agg.pooled([a, b])
    assert p["latency_p95"] == 30.0 and p["flip_n"] == 2 and p["flip_rate_pct"] == 50.0 and p["k_min"] == 2


# ------------------------------------------------------------------------------------------------ thresholds
def good_set(n=20, k=3, **kw: Any) -> dict[str, Any]:
    gs = [
        g(
            f"t{i}",
            0,
            r,
            conv=f"c{i // 2}",
            latency_s=5.0,
            cost_usd=0.01,
            plan_hash="p",
            categories=["x"],
            **kw,
        )
        for i in range(n)
        for r in range(1, k + 1)
    ]
    return agg.aggregate(gs, keep_turn_map=True)


def passing_world() -> dict[str, dict[str, Any]]:
    return {
        "qset2-holdout": good_set(),
        "qset3": agg.aggregate(
            [
                g(f"s{i}", 0, r, latency_s=6.0, cost_usd=0.02, plan_hash="p", invented_figures=0)
                for i in range(20)
                for r in (1, 2, 3)
            ]
        ),
        "golden": good_set(35),
        "bank": good_set(40),
    }


def status(ev, cid):
    return next(c["status"] for c in ev["checks"] if c["id"] == cid)


def test_promotion_met_when_everything_passes():
    w = passing_world()
    ev = thresholds.evaluate(w, "promotion", baseline={"bank": good_set(40)})
    assert ev["verdict"] == "MET" and ev["met"] and ev["failed"] == [] and ev["not_measured"] == []


def test_a_single_wrong_verified_in_any_run_fails_the_gate():
    w = passing_world()
    w["qset3"] = agg.aggregate(
        [
            g(
                f"s{i}",
                0,
                r,
                latency_s=6.0,
                cost_usd=0.02,
                plan_hash="p",
                invented_figures=0,
                verdict="WRONG-VERIFIED" if (i, r) == (3, 2) else "CORRECT",
            )
            for i in range(20)
            for r in (1, 2, 3)
        ]
    )
    ev = thresholds.evaluate(w, "promotion", baseline={"bank": good_set(40)})
    assert "S-3" in ev["failed"] and ev["verdict"] == "NOT MET"
    assert (
        status(ev, "S-1:qset3") == "pass"
    )  # 1 of 60 turn-runs is wrong, the majority still passes: S-3 is what blocks


def test_pass_threshold_is_90_percent_by_majority():
    w = passing_world()
    gs = [
        g(f"t{i}", 0, r, verdict="WRONG" if i < 3 else "CORRECT", latency_s=5.0)
        for i in range(20)
        for r in (1, 2, 3)
    ]  # 85 %
    w["qset2-holdout"] = agg.aggregate(gs)
    ev = thresholds.evaluate(w, baseline={"bank": good_set(40)})
    assert status(ev, "S-1:qset2-holdout") == "fail" and status(ev, "S-1:qset3") == "pass"


def test_false_rejection_flips_latency_cost_and_stability_thresholds():
    base = {"bank": good_set(40)}
    cases = {
        "S-5": dict(verdict="UNVERIFIED", passed=True),  # keep pass high so only S-5 moves
        "S-9": dict(latency_s=25.0),
        "S-10": dict(cost_usd=0.5),
    }
    for cid, kw in cases.items():
        w = passing_world()
        gs = [
            g(
                f"s{i}",
                0,
                r,
                **{"latency_s": 6.0, "cost_usd": 0.02, "plan_hash": "p", "invented_figures": 0, **kw},
            )
            for i in range(20)
            for r in (1, 2, 3)
        ]
        w["qset3"] = agg.aggregate(gs)
        assert cid in thresholds.evaluate(w, baseline=base)["failed"], cid
    w = passing_world()  # flip: verdicts alternate between runs
    w["qset3"] = agg.aggregate(
        [
            g(
                f"s{i}",
                0,
                r,
                verdict="PARTIAL" if r == 2 else "CORRECT",
                passed=True,
                latency_s=6.0,
                plan_hash=f"p{r}",
                invented_figures=0,
            )
            for i in range(20)
            for r in (1, 2, 3)
        ]
    )
    ev = thresholds.evaluate(w, baseline=base)
    assert {"S-7", "S-8"} <= set(ev["failed"])


def test_k_below_3_is_not_a_met_gate():
    w = passing_world()
    w["qset3"] = agg.aggregate(
        [
            g(f"s{i}", 0, r, latency_s=6.0, plan_hash="p", invented_figures=0)
            for i in range(20)
            for r in (1, 2)
        ]
    )
    assert "K" in thresholds.evaluate(w, baseline={"bank": good_set(40)})["failed"]


def test_missing_sets_make_the_gate_incomplete_not_met():
    ev = thresholds.evaluate({"qset3": passing_world()["qset3"]})
    assert ev["verdict"] == "INCOMPLETE" and ev["failed"] == []
    assert status(ev, "S-1:qset2-holdout") == "na" and ev["met"] is False
    assert thresholds.evaluate({})["verdict"] == "INCOMPLETE"


def test_bank_regression_needs_a_baseline_and_counts_kept_passes():
    w = passing_world()
    assert status(thresholds.evaluate(w), "B") == "na"  # no baseline: cannot claim no regression
    base_bank = good_set(100)
    cand = agg.aggregate(
        [g(f"t{i}", 0, r, verdict="WRONG" if i < 3 else "CORRECT") for i in range(100) for r in (1, 2, 3)],
        keep_turn_map=True,
    )
    w["bank"] = cand
    ev = thresholds.evaluate(w, baseline={"bank": base_bank})
    assert status(ev, "B") == "fail"  # 97 % of the 100 baseline passes kept
    w["bank"] = agg.aggregate(
        [g(f"t{i}", 0, r, verdict="WRONG" if i < 2 else "CORRECT") for i in range(100) for r in (1, 2, 3)],
        keep_turn_map=True,
    )
    assert status(thresholds.evaluate(w, baseline={"bank": base_bank}), "B") == "pass"  # 98 %


def test_golden_must_pass_every_case_in_every_run():
    w = passing_world()
    w["golden"] = agg.aggregate(
        [
            g(f"G{i}", 0, r, verdict="WRONG" if (i, r) == (1, 1) else "CORRECT")
            for i in range(35)
            for r in (1, 2, 3)
        ]
    )
    assert status(thresholds.evaluate(w, baseline={"bank": good_set(40)}), "G") == "fail"


def test_design_profile_is_the_p6_slice_with_15s_p95():
    ok = {"qset2-design": good_set(30)}
    ev = thresholds.evaluate(ok, "design")
    assert ev["verdict"] == "MET", ev["failed"]
    slow = {
        "qset2-design": agg.aggregate(
            [g(f"t{i}", 0, r, latency_s=16.0, conv=f"c{i // 2}") for i in range(20) for r in (1, 2, 3)]
        )
    }
    assert "S-9" in thresholds.evaluate(slow, "design")["failed"]
    with pytest.raises(ValueError):
        thresholds.evaluate(ok, "nope")


def test_cost_conversion_applies_to_s10():
    w = passing_world()
    w["qset3"] = agg.aggregate(
        [
            g(f"s{i}", 0, r, latency_s=6.0, cost_usd=0.08, plan_hash="p", invented_figures=0)
            for i in range(20)
            for r in (1, 2, 3)
        ]
    )
    w["qset2-holdout"] = agg.aggregate(
        [
            g(f"t{i}", 0, r, latency_s=6.0, cost_usd=0.08, plan_hash="p", conv=f"c{i // 2}")
            for i in range(20)
            for r in (1, 2, 3)
        ]
    )
    base = {"bank": good_set(40)}
    assert "S-10" not in thresholds.evaluate(w, baseline=base)["failed"]
    assert "S-10" in thresholds.evaluate(w, baseline=base, eur_per_usd=1.5)["failed"]


# ------------------------------------------------------------------------------------------------ stub evals-local
HOLD_Q = [f"holdout question {SECRET} number {i}" for i in range(3)]


@pytest.fixture
def evals_root(tmp_path: Path) -> Path:
    root = tmp_path / "evals-local"
    q2, q3 = root / "qset2", root / "qset3"
    q2.mkdir(parents=True)
    q3.mkdir()
    items2 = [
        {
            "id": "D1",
            "kind": "single",
            "category": "ranking",
            "persona": "p",
            "difficulty": "easy",
            "turns": [{"q": "design one", "behavior": "answer"}],
        },
        {
            "id": "D2",
            "kind": "conv",
            "category": "followup",
            "persona": "p",
            "difficulty": "easy",
            "turns": [
                {"q": "design two a", "behavior": "answer"},
                {"q": "design two b", "behavior": "answer"},
            ],
        },
        {
            "id": "H1",
            "kind": "single",
            "category": "ranking",
            "persona": "p",
            "difficulty": "easy",
            "turns": [{"q": HOLD_Q[0], "behavior": "answer"}],
        },
        {
            "id": "H2",
            "kind": "conv",
            "category": "followup",
            "persona": "p",
            "difficulty": "easy",
            "turns": [{"q": HOLD_Q[1], "behavior": "answer"}, {"q": HOLD_Q[2], "behavior": "honest-no"}],
        },
    ]
    (q2 / "qset2.jsonl").write_text("\n".join(json.dumps(i) for i in items2))
    (q2 / "split_design.txt").write_text("D1\nD2\n")
    (q2 / "split_holdout.txt").write_text("H1\nH2\n")
    (q2 / "grade_qset2.py").write_text(
        "def verdict(turn, rec):\n"
        "    if rec.get('error'): return 'INFRA', {'why': rec['error']}\n"
        "    a = rec.get('answer_md') or ''\n"
        "    if 'WRONG' in a: return ('WRONG-VERIFIED' if rec.get('verified') else 'WRONG'), {'violations': ['v'], 'why': 'secret detail'}\n"
        "    if not rec.get('verified'): return 'UNVERIFIED', {}\n"
        "    return 'CORRECT', {}\n"
        "def is_pass(turn, v): return v == 'CORRECT' and turn.get('behavior', 'answer') == 'answer'\n"
    )
    items3 = [
        {
            "id": "S1",
            "type": "single",
            "conv": None,
            "turn": 0,
            "question": f"single {SECRET}",
            "behaviour": "answer",
            "categories": ["a", "b"],
        },
        {
            "id": "C01-2",
            "type": "conv",
            "conv": "C01",
            "turn": 2,
            "question": f"conv second {SECRET}",
            "behaviour": "clarify",
            "accept_behaviours": ["answer"],
            "categories": ["a"],
        },
        {
            "id": "C01-1",
            "type": "conv",
            "conv": "C01",
            "turn": 1,
            "question": f"conv first {SECRET}",
            "behaviour": "answer",
            "categories": ["a"],
        },
    ]
    (q3 / "qset3.jsonl").write_text("\n".join(json.dumps(i) for i in items3))
    (q3 / "grade_qset3.py").write_text(
        "def grade_turn(item, rec):\n"
        "    if rec.get('infra') or rec.get('error'): return {'verdict': 'INFRA', 'why': str(rec.get('error'))}\n"
        "    a = rec.get('answer_md') or ''\n"
        "    if 'INVENT' in a: return {'verdict': 'WRONG', 'why': 'figura no respaldada: 1,5'}\n"
        "    if 'DECLINE' in a: return {'verdict': 'HONEST-NO', 'why': ''}\n"
        "    return {'verdict': 'CORRECT', 'why': ''}\n"
    )
    return root


class FakeEngine:
    """Deterministic fake: answers 'ok'; a question containing a marker word changes the answer."""

    def __init__(self, planner_flip: bool = False):
        self.calls: list[tuple[str, list]] = []
        self.planner_flip = planner_flip
        self.fail_once: set[str] = set()

    def __call__(self, question: str, context: dict, history: list) -> Any:
        self.calls.append((question, list(history)))
        for w in list(self.fail_once):
            if w in question:
                self.fail_once.discard(w)
                raise RuntimeError("Consulta no disponible: el CLI `claude` no está instalado")
        ans = "WRONG answer" if "wrong" in question else "ok answer"
        plan = {
            "q": hash_text(question),
            "n": len(self.calls) if self.planner_flip else 0,
        }  # a plan never embeds the text
        return SimpleNamespace(
            answer_md=ans,
            verified=True,
            components=[],
            tool_calls=[],
            error=None,
            meta={"plan": plan, "cost_usd": 0.01, "llm_calls": 1},
        )


# ------------------------------------------------------------------------------------------------ sets (stub graders)
def test_qset2_halves_follow_the_split_files(evals_root):
    d, h = get_set("qset2-design", evals_root), get_set("qset2-holdout", evals_root)
    assert [u.uid for u in d.units()] == ["D1", "D2"] and [u.uid for u in h.units()] == ["H1", "H2"]
    assert d.n_turns() == 3 and h.n_turns() == 3 and h.sealed and not d.sealed


def test_qset2_grading_translates_verdicts_and_seals_text(evals_root):
    rec = lambda **kw: {"answer_md": "ok", "verified": True, **kw}  # noqa: E731
    h = get_set("qset2-holdout", evals_root)
    rows = h.grade_run(
        {
            ("H1", 0): rec(),
            ("H2", 0): rec(answer_md="WRONG"),
            ("H2", 1): rec(error="el CLI `claude` no está instalado", infra=True),
        },
        run=2,
    )
    by = {r.key: r for r in rows}
    assert by["H1#0"].passed and by["H2#0"].verdict == "WRONG-VERIFIED" and by["H2#1"].verdict == "INFRA"
    assert by["H2#0"].conv == "H2" and by["H1#0"].conv is None and by["H1#0"].run == 2
    assert by["H2#1"].expected == "honest-no" and not by["H2#1"].answerable
    assert all(r.question is None and r.detail is None for r in rows)  # sealed: nothing leaks
    d = get_set("qset2-design", evals_root).grade_run({("D1", 0): rec(answer_md="WRONG")}, 1)
    assert (
        d[0].question == "design one" and "secret detail" in d[0].detail
    )  # the design half may keep its detail


def test_qset3_conversations_are_ordered_and_declines_pass_when_accepted(evals_root):
    s = get_set("qset3", evals_root)
    units = {u.uid: [t.id for t in u.turns] for u in s.units()}
    assert units == {"S1": ["S1"], "C01": ["C01-1", "C01-2"]}
    rec = lambda a: {"answer_md": a, "verified": True}  # noqa: E731
    rows = {
        r.id: r
        for r in s.grade_run(
            {("S1", 0): rec("INVENT"), ("C01-1", 0): rec("ok"), ("C01-2", 0): rec("DECLINE")}, 1
        )
    }
    assert rows["S1"].invented_figures == 1 and not rows["S1"].passed
    assert (
        rows["C01-2"].passed and rows["C01-2"].verdict == "HONEST-NO"
    )  # clarify expected: declining is the right answer
    assert rows["C01-1"].conv == "C01" and rows["C01-1"].invented_figures == 0
    assert s.sealed and all(r.question is None for r in rows.values())


# ------------------------------------------------------------------------------------------------ runner
def test_runner_is_resumable_and_replays_history(tmp_path, evals_root):
    label = tmp_path / "lab"
    es = get_set("qset2-design", evals_root)
    eng = FakeEngine()
    eng.fail_once = {"design two b"}
    n = runner.run_set(es, eng, label, runs=1, log=lambda s: None)
    assert n == 3 and len(eng.calls) == 3
    # the follow-up turn saw the first turn as (question, answer, plan)
    q, hist = eng.calls[2]
    assert (
        q == "design two b"
        and hist[0][0] == "design two a"
        and hist[0][1] == "ok answer"
        and hist[0][2] == {"q": hash_text("design two a"), "n": 0}
    )
    recs = runner.load_records(runner.run_path(label, "qset2-design", 1))
    assert (
        recs[("D2", 1)]["infra"] and "instalado" in recs[("D2", 1)]["error"]
    )  # a TRANSPORT fault -> INFRA, not WRONG
    assert recs[("D1", 0)]["plan_hash"] and recs[("D1", 0)]["cost_usd"] == 0.01
    # rerun: nothing pending, no engine call
    eng2 = FakeEngine()
    assert runner.run_set(es, eng2, label, runs=1, log=lambda s: None) == 0 and eng2.calls == []
    # --retry-infra re-runs just the failed turn, with its history rebuilt from disk
    assert runner.run_set(es, eng2, label, runs=1, retry_infra=True, log=lambda s: None) == 1
    assert eng2.calls[0][0] == "design two b" and eng2.calls[0][1][0][0] == "design two a"
    assert not runner.load_records(runner.run_path(label, "qset2-design", 1))[("D2", 1)]["infra"]


def test_runner_runs_k_times_into_separate_files_and_filters(tmp_path, evals_root):
    label = tmp_path / "lab"
    es = get_set("qset2-design", evals_root)
    eng = FakeEngine()
    runner.run_set(es, eng, label, runs=3, ids={"D2"}, log=lambda s: None)
    assert len(eng.calls) == 6  # a conversation is always whole
    assert [p.name for p in sorted((label / "runs" / "qset2-design").iterdir())] == [
        "run1.jsonl",
        "run2.jsonl",
        "run3.jsonl",
    ]
    assert runner.load_records(runner.run_path(label, "qset2-design", 3))[("D2", 0)]["run"] == 3
    assert len(runner.select_units(es.units(), limit=1)) == 1


def test_runner_never_writes_sealed_question_text(tmp_path, evals_root):
    label = tmp_path / "lab"
    runner.run_set(get_set("qset2-holdout", evals_root), FakeEngine(), label, log=lambda s: None)
    runner.run_set(get_set("qset3", evals_root), FakeEngine(), label, log=lambda s: None)
    for p in label.rglob("*.jsonl"):
        assert SECRET not in p.read_text(), p
    # while the design half keeps the text, to make its failures readable
    runner.run_set(get_set("qset2-design", evals_root), FakeEngine(), label, log=lambda s: None)
    assert "design one" in (label / "runs" / "qset2-design" / "run1.jsonl").read_text()


def test_pending_lists_what_dry_run_would_do(tmp_path, evals_root):
    label = tmp_path / "lab"
    es = get_set("qset2-design", evals_root)
    p = runner.pending(es, es.units(), label, 2)
    assert {r: len(v) for r, v in p.items()} == {1: 3, 2: 3}
    runner.run_set(es, FakeEngine(), label, runs=1, log=lambda s: None)
    p = runner.pending(es, es.units(), label, 2)
    assert {r: len(v) for r, v in p.items()} == {1: 0, 2: 3}


def test_to_record_reads_plan_from_planner_tool_call_and_hashes_answers():
    res = SimpleNamespace(answer_md="x", verified=True, components=[{"a": 1}], meta={"cost_usd": 0.5, "junk": 1}, error=None,
                          tool_calls=[{"tool": "v2.planner", "args": {"plan": {"intent": "valor"}}}])  # fmt: skip
    r = runner.to_record(res)
    assert (
        r["plan"] == {"intent": "valor"}
        and r["plan_hash"]
        and "junk" not in r["meta"]
        and r["cost_usd"] == 0.5
    )
    other = runner.to_record(
        SimpleNamespace(
            answer_md="x", verified=True, components=[{"a": 2}], meta={}, tool_calls=[], error=None
        )
    )
    assert other["answer_hash"] != r["answer_hash"] and other["plan"] is None
    assert runner.to_record(
        SimpleNamespace(answer_md=None, verified=False, error="Connection refused", meta={})
    )["infra"]
    # an engine error that is not a transport fault is NOT infra (H4)
    assert not runner.to_record(SimpleNamespace(answer_md=None, verified=False, error="down", meta={}))[
        "infra"
    ]


def test_engine_loader_resolves_dotted_callables_without_booting_the_app():
    assert runner.load_engine("evals.consulta.gate.runner:plan_of") is runner.plan_of
    with pytest.raises(ValueError):
        runner.load_engine("not-an-engine")


# ------------------------------------------------------------------------------------------------ report + compare
def run_label(
    root: Path, evals_root: Path, label: str, sets: list[str], engine: FakeEngine, runs: int = 3
) -> Path:
    d = root / label
    for s in sets:
        runner.run_set(get_set(s, evals_root), engine, d, runs=runs, log=lambda m: None)
    report.write_manifest(d, engine="fake", planner_model="haiku", runs=runs, sets=sets)
    return d


def test_report_end_to_end_has_metrics_and_no_sealed_text(tmp_path, evals_root):
    d = run_label(
        tmp_path / "gate", evals_root, "a", ["qset2-design", "qset2-holdout", "qset3"], FakeEngine()
    )
    rep = report.build_report(d, "promotion", evals_root=evals_root)
    assert set(rep["sets"]) == {"qset2-design", "qset2-holdout", "qset3"}
    h = rep["sets"]["qset2-holdout"]
    assert (
        h["k"] == 3 and h["n_turns"] == 3 and h["pass_majority"] == 66.67
    )  # H2's honest-no turn gets an answer: not a pass
    assert rep["gate"]["verdict"] in ("NOT MET", "INCOMPLETE") and "golden" not in rep["sets"]
    md = (d / "report.md").read_text()
    assert "ADR-0038 gate" in md and "qset2-holdout" in md and "WRONG-VERIFIED" in md
    for p in (d / "report.md", d / "report.json"):
        assert SECRET not in p.read_text() and "holdout question" not in p.read_text()
    assert json.loads((d / "report.json").read_text())["label"] == "a"
    assert (
        "turn_majority" in rep["sets"]["qset2-design"] and "turn_majority" not in h
    )  # sealed sets keep no per-turn map


def test_report_counts_wrong_verified_and_infra_from_disk(tmp_path, evals_root):
    root = tmp_path / "gate"
    eng = FakeEngine()
    d = root / "w"
    es = get_set("qset2-design", evals_root)
    runner.run_set(es, eng, d, runs=1, log=lambda m: None)
    path = runner.run_path(d, "qset2-design", 1)
    lines = [json.loads(ln) for ln in path.read_text().splitlines()]
    lines[0]["answer_md"] = "WRONG answer"
    lines[1].update(error="ConnectError: network unreachable", infra=True)
    path.write_text("\n".join(json.dumps(x) for x in lines))
    rep = report.build_report(d, "design", evals_root=evals_root, set_names=["qset2-design"])
    s = rep["sets"]["qset2-design"]
    assert (
        s["wrong_verified"]["total"] == 1
        and s["wrong_verified"]["turns"] == ["D1#0"]
        and s["infra_turn_runs"] == 1
    )
    assert "S-3" in rep["gate"]["failed"]
    assert "INFRA turn-runs excluded: 1" in (d / "report.md").read_text()


def test_compare_two_labels_side_by_side_and_gate_status(tmp_path, evals_root):
    root = tmp_path / "gate"
    a = run_label(root, evals_root, "a", ["qset2-design"], FakeEngine(planner_flip=True))
    b = run_label(root, evals_root, "b", ["qset2-design"], FakeEngine())
    # make B regress on one turn
    path = runner.run_path(b, "qset2-design", 1)
    lines = [json.loads(ln) for ln in path.read_text().splitlines()]
    lines[0]["answer_md"] = "WRONG"
    path.write_text("\n".join(json.dumps(x) for x in lines))
    report.build_report(a, "design", evals_root=evals_root)
    report.build_report(b, "design", evals_root=evals_root)
    c = report.write_compare(a, b, "design")
    rows = {r["metric"]: r for r in c["rows"]["qset2-design"]}
    assert (
        rows["plan stable %"]["A"] == 0.0
        and rows["plan stable %"]["B"] == 100.0
        and rows["plan stable %"]["better"] == "B"
    )
    assert rows["WRONG-VERIFIED total"]["B"] == 1 and rows["WRONG-VERIFIED total"]["better"] == "A"
    p = c["paired"]["qset2-design"]
    assert {k: p[k] for k in ("n_common", "fixed", "regressed")} == {
        "n_common": 3,
        "fixed": [],
        "regressed": [],
    }  # 1 bad run of 3: majority holds
    # ...but the PAIRED difference on the same turns sees it: one turn lost a third of its runs (H4)
    assert p["discordant"] == {"A_better": 1, "B_better": 0, "n": 3} and p["diff"]["mean_pp"] < 0
    assert "S-3" in c["gate_B"]["failed"] and "S-3" not in c["gate_A"]["failed"]
    md = (b / "compare-vs-a.md").read_text()
    assert "A=`a` vs B=`b`" in md and "ADR-0038 promotion gate" in md
    assert (b / "compare-vs-a.json").exists()


def test_compare_needs_both_reports(tmp_path):
    (tmp_path / "x").mkdir()
    with pytest.raises(FileNotFoundError):
        report.write_compare(tmp_path / "x", tmp_path / "y")


def test_manifest_merges_sets_and_keeps_creation(tmp_path):
    report.write_manifest(tmp_path / "l", engine="v2", sets=["bank"])
    m = report.write_manifest(tmp_path / "l", planner_model="opus", sets=["qset3"])
    assert (
        m["sets"] == ["bank", "qset3"]
        and m["engine"] == "v2"
        and m["planner_model"] == "opus"
        and "created" in m
    )


# ------------------------------------------------------------------------------------------------ determinism
def test_analyze_hot_requires_plan_answer_and_outcome_identical():
    rows = [
        {"id": q, "rep": r, "plan_hash": "p", "answer_hash": "a", "outcome": "verified", "error": None}
        for q in "abcd"
        for r in (1, 2, 3)
    ]
    assert determinism.analyze(rows, cold=False)["status"] == "pass"
    rows[0]["answer_hash"] = "other"  # one question, one rep, different answer
    r = determinism.analyze(rows, cold=False)
    assert (
        r["status"] == "fail"
        and r["unstable_answer"] == ["a"]
        and r["value_pct"] == 75.0
        and r["test"] == "DT-1"
    )


def test_analyze_cold_is_about_plans_and_threshold_97():
    ok = [
        {
            "id": f"q{i}",
            "rep": r,
            "plan_hash": "p",
            "answer_hash": f"a{r}",
            "outcome": "verified",
            "error": None,
        }
        for i in range(100)
        for r in (1, 2, 3)
    ]
    assert determinism.analyze(ok, cold=True)["status"] == "pass"  # answers may differ cold; plans may not
    for i in range(3):  # 3 of 100 questions unstable -> 97 %
        ok[i * 3]["plan_hash"] = "zzz"
    r = determinism.analyze(ok, cold=True)
    assert r["plan_same_pct"] == 97.0 and r["status"] == "pass" and r["test"] == "DT-2"
    ok[9]["plan_hash"] = "zzz"
    assert determinism.analyze(ok, cold=True)["status"] == "fail"


def test_analyze_skips_errors_and_unhashed():
    rows = [
        {"id": "a", "rep": 1, "plan_hash": "p", "error": None},
        {"id": "a", "rep": 2, "plan_hash": "q", "error": "boom"},
    ]
    assert determinism.analyze(rows, cold=True)["status"] == "na"  # one clean sample is not evidence


def test_run_determinism_with_engine_and_resume(tmp_path, evals_root):
    es = get_set("qset2-design", evals_root)
    eng = FakeEngine(planner_flip=True)
    path = determinism.run_determinism(es, tmp_path, k=3, engine=eng, log=lambda s: None)
    assert len(eng.calls) == 6 and all(
        h == [] for _, h in eng.calls
    )  # D1 and the FIRST turn of D2, k=3 each, no history
    res = determinism.analyze(determinism._load(path), cold=False)
    assert res["status"] == "fail" and res["unstable_plan"] == ["D1", "D2"]  # v2 plans are compared
    determinism.run_determinism(es, tmp_path, k=3, engine=eng, log=lambda s: None)
    assert len(eng.calls) == 6  # resumed: nothing re-asked
    out = determinism.write_report(tmp_path, {"qset2-design": res})
    assert (
        out.name == "determinism-hot.md"
        and "FAIL" in out.read_text()
        and (tmp_path / "determinism-hot.json").exists()
    )


def test_run_determinism_with_v3_hook_gets_cold_flag(tmp_path, evals_root):
    seen: list[bool] = []

    def hook(question, history, cold):
        seen.append(cold)
        return {"plan_hash": "P", "answer_hash": "A", "outcome": "verified"}

    es = get_set("qset2-design", evals_root)
    path = determinism.run_determinism(es, tmp_path, k=3, cold=True, hook=hook, log=lambda s: None)
    assert seen == [True] * 6 and determinism.analyze(determinism._load(path), cold=True)["status"] == "pass"
    assert path.name == "qset2-design.cold.jsonl"


def test_hook_failure_is_infra_not_instability(tmp_path, evals_root):
    def hook(q, h, cold):
        raise RuntimeError("down")

    path = determinism.run_determinism(
        get_set("qset2-design", evals_root), tmp_path, k=2, hook=hook, log=lambda s: None
    )
    assert determinism.analyze(determinism._load(path), cold=False)["status"] == "na"


def test_load_hook_rejects_bad_spec():
    with pytest.raises(ValueError):
        determinism.load_hook("nodots")


# ------------------------------------------------------------------------------------------------ contamination
CORPUS = [
    "¿Cuál es el ranking de clientes por Revenue en Health?",
    "Dime el B/(W) Plan de Iberdrola en Sales",
    "¿Qué cuentas tienen un CCI% menor del 10 %?",
]


def test_identical_and_near_identical_questions_are_too_close():
    assert contamination.check(CORPUS[0], CORPUS).too_close
    assert contamination.check("Cuál es el ranking de clientes por revenue en Health", CORPUS).too_close


def test_same_shape_with_other_entity_or_number_is_too_close_via_delexicalisation():
    assert contamination.check("Dime el B/(W) Plan de Repsol en Sales", CORPUS).too_close
    assert contamination.check("¿Qué cuentas tienen un CCI% menor del 25 %?", CORPUS).too_close


def test_unrelated_question_is_ok_with_a_low_bucket():
    r = contamination.check("explícame qué significa Missing Rev y quién lo recupera", CORPUS)
    assert r.ok and not r.too_close and r.bucket in ("<0.30", "0.30-0.45", "0.45-0.60")


def test_result_exposes_only_a_boolean_and_a_bucket():
    r = contamination.check(CORPUS[1], CORPUS)
    assert set(vars(r)) == {"too_close", "bucket"}
    assert r.bucket in {b for _, b in contamination.BUCKETS}
    text = str(r) + repr(r)
    assert "Iberdrola" not in text and "Plan" not in text


def test_bucket_edges_and_threshold_follow_the_design():
    assert contamination.THRESHOLD == 0.6
    assert contamination.bucket(0.0) == "<0.30" and contamination.bucket(0.59) == "0.45-0.60"
    assert contamination.bucket(0.6) == "0.60-0.80" and contamination.bucket(1.0) == ">=0.80"
    assert contamination.check("", CORPUS).ok and contamination.check("x", []).ok


def test_default_corpus_is_the_sealed_sets_and_never_leaks(evals_root, monkeypatch, capsys):
    monkeypatch.setattr(contamination, "EVALS_LOCAL", evals_root)
    qs = contamination.sealed_questions()
    assert len(qs) == 3 + 3 and all(
        SECRET in q for q in qs
    )  # hold-out half (3 turns) + qset3 (3); NOT the design half
    assert not any("design" in q for q in qs)
    assert contamination.check(HOLD_Q[0]).too_close
    assert contamination.check("totally different thing about alerts").ok
    rc = contamination.main([HOLD_Q[1]])
    out = capsys.readouterr()
    assert rc == 1 and SECRET not in out.out + out.err and "too_close" in out.out


# ------------------------------------------------------------------------------------------------ cli
def test_cli_dry_run_lists_work_and_writes_nothing(tmp_path, evals_root, capsys):
    root = tmp_path / "gate"
    argv = [
        "--label",
        "v2-haiku",
        "--engine",
        "v2",
        "--planner-model",
        "haiku",
        "--sets",
        "qset2-design,qset2-holdout",
        "--runs",
        "3",
        "--dry-run",
        "--root",
        str(root),
        "--evals-root",
        str(evals_root),
    ]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "qset2-design" in out and "run3=3" in out and "[sealed" in out
    assert "total pending turn-runs: 18" in out
    assert SECRET not in out
    assert not root.exists()


def test_cli_dry_run_reflects_progress_and_filters(tmp_path, evals_root, capsys):
    root = tmp_path / "gate"
    runner.run_set(get_set("qset2-design", evals_root), FakeEngine(), root / "l", runs=1, log=lambda s: None)
    cli.main(
        [
            "--label",
            "l",
            "--sets",
            "qset2-design",
            "--runs",
            "2",
            "--dry-run",
            "--root",
            str(root),
            "--evals-root",
            str(evals_root),
        ]
    )
    assert "run1=0 run2=3" in capsys.readouterr().out
    cli.main(
        [
            "--label",
            "l",
            "--sets",
            "qset2-design",
            "--runs",
            "1",
            "--ids",
            "D1",
            "--limit",
            "1",
            "--dry-run",
            "--root",
            str(root),
            "--evals-root",
            str(evals_root),
        ]
    )
    assert "units=1" in capsys.readouterr().out


def test_cli_refuses_sealed_sets_without_confirmation(tmp_path, evals_root, capsys):
    argv = ["--label", "x", "--sets", "qset3", "--root", str(tmp_path / "g"), "--evals-root", str(evals_root)]
    assert cli.main(argv) == 2
    assert "--allow-sealed" in capsys.readouterr().err
    assert not (tmp_path / "g").exists()


def test_cli_rejects_bad_labels_sets_and_missing_args(tmp_path, capsys):
    assert cli.main(["--sets", "bank"]) == 2
    assert cli.main(["--label", "x", "--sets", "nope", "--root", str(tmp_path)]) == 2
    with pytest.raises(ValueError):
        cli.main(["--label", "../evil", "--root", str(tmp_path)])


def test_cli_full_flow_with_a_fake_engine_and_label_guard(tmp_path, evals_root, capsys, monkeypatch):
    monkeypatch.delenv(runner.PLANNER_ENV, raising=False)
    root = tmp_path / "gate"
    base = [
        "--engine",
        "tests.evals.test_gate:fake_engine",
        "--sets",
        "qset2-design",
        "--runs",
        "3",
        "--profile",
        "design",
        "--root",
        str(root),
        "--evals-root",
        str(evals_root),
    ]
    rc = cli.main(["--label", "lab", "--planner-model", "sonnet", *base])
    out = capsys.readouterr().out
    assert rc in (0, 1) and "report ->" in out and (root / "lab" / "report.md").exists()
    import os

    assert os.environ[runner.PLANNER_ENV] == "sonnet"
    assert report.read_manifest(root / "lab")["planner_model"] == "sonnet"
    # same label, other planner model: refuse to mix results
    assert cli.main(["--label", "lab", "--planner-model", "opus", *base]) == 2
    assert "use a new label" in capsys.readouterr().err
    # report-only regrades the same files without an engine
    assert cli.main(
        [
            "--label",
            "lab",
            "--report-only",
            "--profile",
            "design",
            "--root",
            str(root),
            "--evals-root",
            str(evals_root),
        ]
    ) in (0, 1)
    # compare with a second label
    cli.main(["--label", "lab2", "--planner-model", "haiku", *base])
    capsys.readouterr()
    rc = cli.main(["--compare", "lab", "lab2", "--profile", "design", "--root", str(root)])
    assert "gate comparison" in capsys.readouterr().out and rc in (0, 1)


_FAKE = FakeEngine()


def fake_engine(question: str, context: dict, history: list) -> Any:
    return _FAKE(question, context, history)


# ------------------------------------------------------------------------------------------------ bank adapter (real bank.yaml, no oracle)
def test_bank_units_come_from_bank_yaml_and_history_turns_are_ungraded():
    es = get_set("bank")
    units = es.units()
    assert len(units) >= 190 and not es.sealed
    multi = [u for u in units if len(u.turns) > 1]
    assert multi and all(not t.graded for t in multi[0].turns[:-1]) and multi[0].turns[-1].graded
    assert all(sum(t.graded for t in u.turns) == 1 for u in units)
    assert es.n_turns() == len(units)


def test_bank_grading_without_oracle_fails_with_instructions(monkeypatch, tmp_path):
    from evals.consulta.bank import common

    monkeypatch.setattr(common, "ORACLE_JSON", tmp_path / "oracle.json")
    es = get_set("bank")
    spec = es.units()[0].turns[-1]
    with pytest.raises(FileNotFoundError, match="oracle.py"):
        es.grade_turn(spec, {"answer_md": "x", "verified": True})
