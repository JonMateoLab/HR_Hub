"""Determinism tests (design 18 §10.3): the same question k times must give the same plan and the same answer.

- DT-1 (hot, caches on): same `plan_hash`, same `answer_hash` and same `outcome`, 100 %. A failure blocks CI.
- DT-2 (cold, caches off): the plan hash of each turn is the same in all k runs for >= 97 % of the turns (S-7).

Only self-contained questions are replayed (single questions and the first turn of each conversation): a later turn
depends on state built by the engine's own previous answers, which belongs to the gate's k-run comparison instead.

Engine hook for v3: `--hook package.module:callable`, signature
`hook(question: str, history: list, cold: bool) -> {"plan_hash": str, "answer_hash": str, "outcome": str | None}`.
It receives `cold=True` for DT-2 and must switch T0/T1/answer caches off itself. Without a hook the engine's records are
used: `plan_hash` is the hash of the canonical plan (v2: the planner's plan), so for v2 the test compares plans.
"""

from __future__ import annotations

import importlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from evals.consulta.gate.common import pct
from evals.consulta.gate.runner import Engine, call_engine
from evals.consulta.gate.sets import EvalSet, TurnSpec, select_units_for_determinism

HOT_MIN_PCT = 100.0
COLD_PLAN_MIN_PCT = 97.0

Hook = Callable[[str, list[Any], bool], dict[str, Any]]


def load_hook(spec: str) -> Hook:
    mod, _, attr = spec.partition(":")
    if not attr:
        raise ValueError(f"hook {spec!r}: expected 'package.module:callable'")
    return getattr(importlib.import_module(mod), attr)


def sample_path(label_dir: Path, set_name: str, cold: bool) -> Path:
    return label_dir / "determinism" / f"{set_name}.{'cold' if cold else 'hot'}.jsonl"


def _load(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.strip():
            try:
                rows.append(json.loads(ln))
            except json.JSONDecodeError:
                continue
    return rows


def first_turns(
    eval_set: EvalSet, ids: set[str] | None = None, limit: int = 0
) -> list[tuple[TurnSpec, list[Any]]]:
    return select_units_for_determinism(eval_set.units(), ids, limit)


def run_determinism(
    eval_set: EvalSet,
    label_dir: Path,
    k: int = 3,
    cold: bool = False,
    engine: Engine | None = None,
    hook: Hook | None = None,
    ids: set[str] | None = None,
    limit: int = 0,
    timeout: int = 300,
    log: Callable[[str], None] = print,
) -> Path:
    """Asks every sampled question k times (consecutively), resumable; returns the sample file."""
    path = sample_path(label_dir, eval_set.name, cold)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {(r["id"], r["rep"]) for r in _load(path) if not r.get("error")}
    for spec, history in first_turns(eval_set, ids, limit):
        for rep in range(1, k + 1):
            if (spec.id, rep) in done:
                continue
            if hook is not None:
                try:
                    out = hook(spec.question, list(history), cold)
                    row = {
                        "plan_hash": out.get("plan_hash"),
                        "answer_hash": out.get("answer_hash"),
                        "outcome": out.get("outcome"),
                        "error": None,
                    }
                except Exception as e:  # noqa: BLE001  a hook failure is INFRA, not instability
                    row = {
                        "plan_hash": None,
                        "answer_hash": None,
                        "outcome": None,
                        "error": f"{type(e).__name__}: {e}"[:200],
                    }
            else:
                assert engine is not None, "determinism needs an engine or a hook"
                rec = call_engine(engine, spec.question, history, timeout)
                row = {
                    "plan_hash": rec["plan_hash"],
                    "answer_hash": rec["answer_hash"],
                    "outcome": rec["outcome"],
                    "error": rec["error"],
                }
            row.update(id=spec.id, rep=rep, cold=cold)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            log(
                f"[determinism {eval_set.name} {'cold' if cold else 'hot'}] {spec.id} rep{rep} {'ERR' if row['error'] else 'ok'}"
            )
    return path


def analyze(rows: list[dict[str, Any]], cold: bool) -> dict[str, Any]:
    """Per question: are the k samples identical? Questions with < 2 clean samples are skipped (INFRA, not evidence)."""
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if not r.get("error"):
            by.setdefault(r["id"], []).append(r)
    by = {i: v for i, v in by.items() if len(v) >= 2}

    def same(field: str) -> tuple[int, list[str]]:
        vals = {i: [r.get(field) for r in v] for i, v in by.items()}
        usable = {i: x for i, x in vals.items() if all(y is not None for y in x)}
        bad = sorted(i for i, x in usable.items() if len(set(x)) > 1)
        return len(usable), bad

    n_plan, bad_plan = same("plan_hash")
    n_ans, bad_ans = same("answer_hash")
    n_out, bad_out = same("outcome")
    plan_pct = pct(n_plan - len(bad_plan), n_plan)
    ans_pct = pct(n_ans - len(bad_ans), n_ans)
    out_pct = pct(n_out - len(bad_out), n_out)
    if cold:
        test, threshold, value = "DT-2", COLD_PLAN_MIN_PCT, plan_pct
    else:
        # DT-1 needs all three identical; a question unstable in any of them fails it
        unstable = sorted(set(bad_plan) | set(bad_ans) | set(bad_out))
        test, threshold = "DT-1", HOT_MIN_PCT
        value = pct(len(by) - len(unstable), len(by))
    status = "na" if value is None else ("pass" if value >= threshold else "fail")
    return {
        "test": test,
        "mode": "cold" if cold else "hot",
        "questions": len(by),
        "plan_same_pct": plan_pct,
        "answer_same_pct": ans_pct,
        "outcome_same_pct": out_pct,
        "threshold_pct": threshold,
        "value_pct": value,
        "status": status,
        "unstable_plan": bad_plan,
        "unstable_answer": bad_ans,
        "unstable_outcome": bad_out,
    }


def write_report(label_dir: Path, results: dict[str, dict[str, Any]]) -> Path:
    """`results` = {set_name: analyze(...)}; writes determinism-<mode>.json / .md next to the label's report."""
    mode = next(iter(results.values()))["mode"] if results else "hot"
    (label_dir / f"determinism-{mode}.json").write_text(
        json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    lines = [
        f"# Determinism ({mode})",
        "",
        "| set | test | questions | plan same % | answer same % | outcome same % | value % | threshold % | status |",
        "|---|---|--:|--:|--:|--:|--:|--:|---|",
    ]
    for name, r in results.items():
        lines.append(
            f"| {name} | {r['test']} | {r['questions']} | {r['plan_same_pct']} | {r['answer_same_pct']} | {r['outcome_same_pct']} | {r['value_pct']} | {r['threshold_pct']} | {r['status'].upper()} |"
        )
        for key in ("unstable_plan", "unstable_answer", "unstable_outcome"):
            if r[key]:
                lines.append(f"\n{name} {key}: {', '.join(r[key][:60])}\n")
    p = label_dir / f"determinism-{mode}.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p
