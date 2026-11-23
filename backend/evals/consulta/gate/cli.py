"""`python -m evals.consulta.gate`: run, grade, aggregate, compare and gate-check Consulta evaluation sets.

  # what would run (nothing is executed)
  python -m evals.consulta.gate --label v2-haiku --engine v2 --planner-model haiku --sets qset2-holdout --runs 3 --dry-run
  # run (resumable: rerun the same command after an interruption) + grade + report
  python -m evals.consulta.gate --label v2-haiku --engine v2 --planner-model haiku --sets qset2-holdout --runs 3 --allow-sealed
  # re-grade what is on disk, no engine calls
  python -m evals.consulta.gate --label v2-haiku --report-only
  # side by side, and whether the ADR-0038 gate is met
  python -m evals.consulta.gate --compare v2-haiku v3-rc1 --profile promotion
  # determinism (DT-1 hot / DT-2 cold)
  python -m evals.consulta.gate --determinism --label v3-rc1 --engine v3 --sets golden,bank --k 3 --cold
  # negative controls (an always-decline and an echo engine through the same graders; open sets only)
  python -m evals.consulta.gate --label v3-rc1 --controls --sets qset2-design
  # a sealed run needs a reason, which goes into evals-local/gate/SPEND-LEDGER.md
  python -m evals.consulta.gate --label v3-rc1 --engine v3 --sets promotion --runs 3 --allow-sealed --reason "R3 promotion run"

Results go to `../evals-local/gate/<label>/` (never git). The hold-out and qset3 are single-use promotion sets: running
them needs `--allow-sealed` AND `--reason` (one row per run in SPEND-LEDGER.md), and nothing here prints their text.
Gate runs are cold: the cache is forced off and every run gets a fresh empty cache database; a turn served from a cache
voids the run (exit code 3).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from evals.consulta.gate import determinism, ledger, provenance, report, stubs
from evals.consulta.gate.common import GATE_ROOT, check_label
from evals.consulta.gate.runner import (
    CACHE_ENV,
    PLANNER_ENV,
    effective_models,
    load_engine,
    model_env,
    pending,
    run_set,
    select_units,
)
from evals.consulta.gate.sets import BUNDLES, SEALED, expand_sets, get_set

SECONDS_PER_TURN = 12.0  # v2 average (bank README): only for the --dry-run estimate


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="python -m evals.consulta.gate",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--label", help="name of this evaluation (directory under evals-local/gate/)")
    ap.add_argument(
        "--engine",
        default="v2",
        help="v2 | v3 | package.module:callable (question, context, history) -> result",
    )
    ap.add_argument(
        "--planner-model",
        help=f"model: v2 planner ({PLANNER_ENV}) and, for v3/shadow, the v3 translator too (haiku | sonnet | opus)",
    )
    ap.add_argument(
        "--sets",
        default="nightly",
        help=f"comma list of sets or bundles ({', '.join(BUNDLES)}); sets: golden, bank, qset2-design, qset2-holdout, qset3",
    )
    ap.add_argument("--runs", type=int, default=1, help="repetitions k (the gate needs 3)")
    ap.add_argument("--ids", help="only these ids (a conversation is always run whole)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N units of each set")
    ap.add_argument("--retry-infra", action="store_true", help="re-run turns whose previous record is INFRA")
    ap.add_argument("--timeout", type=int, default=300, help="seconds per turn")
    ap.add_argument("--sleep", type=float, default=0.0)
    ap.add_argument(
        "--dry-run", action="store_true", help="list what would run; call no engine, write nothing"
    )
    ap.add_argument("--report-only", action="store_true", help="grade and report what is already on disk")
    ap.add_argument(
        "--allow-sealed", action="store_true", help="confirm running the single-use sets (hold-out, qset3)"
    )
    ap.add_argument(
        "--reason",
        help="why this sealed-set spend is worth it (required with --allow-sealed; written to the ledger)",
    )
    ap.add_argument(
        "--controls",
        action="store_true",
        help="run the negative controls (always-decline, echo) on open sets",
    )
    ap.add_argument(
        "--profile",
        choices=("promotion", "design", "promotion-v2"),
        default="promotion",
        help="which gate to evaluate; promotion-v2 = DS-REVIEW criteria (mean + worst run, verified-flaw, paired); which one is official is the owner's call",
    )
    ap.add_argument("--baseline", help="label the bank must not regress against")
    ap.add_argument(
        "--compare", nargs=2, metavar=("A", "B"), help="compare two labels and gate-check B against A"
    )
    ap.add_argument("--determinism", action="store_true", help="DT-1/DT-2: ask each question --k times")
    ap.add_argument("--k", type=int, default=3, help="repetitions for --determinism")
    ap.add_argument(
        "--cold", action="store_true", help="determinism with caches off (DT-2); default hot (DT-1)"
    )
    ap.add_argument(
        "--hook", help="determinism hook for v3: package.module:callable(question, history, cold) -> dict"
    )
    ap.add_argument(
        "--eur-per-usd", type=float, default=1.0, help="cost conversion for S-10 (default 1.0, conservative)"
    )
    ap.add_argument("--root", help="gate results root (default: ../evals-local/gate)")
    ap.add_argument("--evals-root", help="evals-local directory (default: ../evals-local)")
    return ap


def _dry_run(
    a: argparse.Namespace, names: list[str], label_dir: Path, ids: set[str] | None, evals_root: Path | None
) -> int:
    print(
        f"DRY RUN  label={a.label}  engine={a.engine}  planner_model={a.planner_model or 'default'}  runs={a.runs}"
    )
    print(f"results -> {label_dir}")
    total = 0
    for n in names:
        try:
            es = get_set(n, evals_root)
            units = select_units(es.units(), ids, a.limit)
        except Exception as e:  # noqa: BLE001  a missing oracle / data must not hide the other sets
            print(f"  {n:<14} cannot load: {type(e).__name__}: {e}")
            continue
        turns = sum(len(u.turns) for u in units)
        pend = pending(es, units, label_dir, a.runs, a.retry_infra)
        todo = sum(len(v) for v in pend.values())
        total += todo
        flag = " [sealed: single-use, needs --allow-sealed]" if n in SEALED else ""
        per = " ".join(f"run{r}={len(v)}" for r, v in pend.items())
        print(
            f"  {n:<14} units={len(units):<4} turns/run={turns:<4} pending: {per}  (~{todo * SECONDS_PER_TURN / 60:.0f} min){flag}"
        )
    print(
        f"total pending turn-runs: {total}  (~{total * SECONDS_PER_TURN / 3600:.1f} h at {SECONDS_PER_TURN:.0f} s/turn)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point. The cache switch the gate forces (off) is restored on exit: a library caller keeps its own environment."""
    before = os.environ.get(CACHE_ENV)
    try:
        return _main(argv)
    finally:
        if before is None:
            os.environ.pop(CACHE_ENV, None)
        else:
            os.environ[CACHE_ENV] = before


def _main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    root = Path(a.root) if a.root else GATE_ROOT
    evals_root = Path(a.evals_root) if a.evals_root else None

    if a.compare:
        ca, cb = (check_label(x) for x in a.compare)
        c = report.write_compare(root / ca, root / cb, a.profile, a.eur_per_usd)
        print(report.render_compare_md(c))
        return 0 if c["gate_B"]["met"] else 1

    if not a.label:
        print("error: --label is required (or --compare A B)", file=sys.stderr)
        return 2
    label_dir = root / check_label(a.label)
    try:
        names = expand_sets(a.sets)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    ids = {x for x in (a.ids or "").split(",") if x} or None

    if a.dry_run and not a.determinism:
        return _dry_run(a, names, label_dir, ids, evals_root)

    sealed = [n for n in names if n in SEALED]
    if sealed and not (a.report_only or a.dry_run) and not a.allow_sealed:
        print(
            f"error: {', '.join(sealed)} are single-use promotion sets; confirm with --allow-sealed",
            file=sys.stderr,
        )
        return 2
    if sealed and not (a.report_only or a.dry_run) and not a.controls:
        try:
            ledger.require_reason(a.reason)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2

    if a.controls:
        try:
            res = stubs.run_controls(label_dir, names, evals_root, a.runs, ids, a.limit, min(a.timeout, 60))
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
        print((label_dir / "negative-controls.md").read_text(encoding="utf-8"))
        return 1 if any(r["free_credit"] for r in res.values()) else 0

    if a.determinism:
        return _determinism(a, names, label_dir, ids, evals_root)

    prev = report.read_manifest(label_dir)
    cache_void = False
    if not a.report_only:
        for key, val in (("engine", a.engine), ("planner_model", a.planner_model)):
            if prev.get(key) not in (None, val):
                print(
                    f"error: label {a.label!r} was created with {key}={prev.get(key)!r}, not {val!r}; use a new label",
                    file=sys.stderr,
                )
                return 2
        os.environ.update(model_env(a.engine, a.planner_model))
        os.environ[CACHE_ENV] = (
            "off"  # a gate run is cold (DS F2); the runner also gives every run a fresh empty store
        )
        spent = list(prev.get("spend_ledger") or [])
        sha = provenance.git_sha()
        for n in sealed:  # logged BEFORE the run: a crash must not make a spend invisible
            resume = bool(report.run_numbers(label_dir, n))
            ledger.record_spend(root, a.label, n, sha, a.engine, a.reason or "", resume)
            if n not in spent:
                spent.append(n)
        report.write_manifest(
            label_dir,
            engine=a.engine,
            planner_model=a.planner_model,
            models=effective_models(os.environ),
            runs=max(a.runs, prev.get("runs", 0)),
            sets=names,
            spend_ledger=spent or None,
            reasons=[*prev.get("reasons", []), a.reason] if a.reason else None,
        )
        engine = load_engine(a.engine, label_dir)
        stats: dict[str, int] = {}
        for n in names:
            run_set(
                get_set(n, evals_root),
                engine,
                label_dir,
                a.runs,
                ids,
                a.limit,
                a.retry_infra,
                a.timeout,
                a.sleep,
                stats=stats,
            )
        if stats.get("cache_served"):
            print(
                f"error: {stats['cache_served']} turn-run(s) were served from a cache: this run is NOT cold and is void (DS F2)",
                file=sys.stderr,
            )
            cache_void = True

    baseline = root / check_label(a.baseline) if a.baseline else None
    rep = report.build_report(
        label_dir, a.profile, baseline, names if not a.report_only else None, evals_root, a.eur_per_usd
    )
    print((label_dir / "report.md").read_text(encoding="utf-8"))
    print(f"\nreport -> {label_dir / 'report.md'}")
    if cache_void or rep["manifest"].get("cache", {}).get("violations"):
        return 3
    return 0 if rep["gate"]["met"] else 1


def _determinism(
    a: argparse.Namespace, names: list[str], label_dir: Path, ids: set[str] | None, evals_root: Path | None
) -> int:
    hook = determinism.load_hook(a.hook) if a.hook else None
    if a.dry_run:
        for n in names:
            qs = determinism.first_turns(get_set(n, evals_root), ids, a.limit)
            print(
                f"  {n:<14} questions={len(qs)} x k={a.k} = {len(qs) * a.k} calls ({'cold' if a.cold else 'hot'})"
            )
        return 0
    os.environ.update(model_env(a.engine, a.planner_model))
    engine = None if hook else load_engine(a.engine)
    results = {}
    for n in names:
        es = get_set(n, evals_root)
        path = determinism.run_determinism(es, label_dir, a.k, a.cold, engine, hook, ids, a.limit, a.timeout)
        results[n] = determinism.analyze(determinism._load(path), a.cold)
    out = determinism.write_report(label_dir, results)
    print(out.read_text(encoding="utf-8"))
    return 0 if all(r["status"] == "pass" for r in results.values()) else 1
