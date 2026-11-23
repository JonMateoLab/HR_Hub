"""Builds the single report of a label (markdown + JSON) and the side-by-side comparison of two labels.

Reports live in `<label_dir>/report.{md,json}`: real figures, so they stay under evals-local (never git). Sealed sets
(hold-out, qset3) appear only as aggregates and item ids; no question or answer text is ever written here.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.consulta.gate import provenance, thresholds
from evals.consulta.gate.aggregate import aggregate
from evals.consulta.gate.common import Graded, paired_mean_ci
from evals.consulta.gate.runner import load_records, run_path
from evals.consulta.gate.sets import SEALED, SET_NAMES, get_set

MANIFEST = "manifest.json"


def read_manifest(label_dir: Path) -> dict[str, Any]:
    p = label_dir / MANIFEST
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def write_manifest(label_dir: Path, **fields: Any) -> dict[str, Any]:
    label_dir.mkdir(parents=True, exist_ok=True)
    m = read_manifest(label_dir)
    m.setdefault("created", datetime.now(UTC).isoformat(timespec="seconds"))
    for k, v in fields.items():
        if k == "sets":
            m["sets"] = sorted({*m.get("sets", []), *v})
        elif isinstance(v, dict) and isinstance(m.get(k), dict) and k in ("set_sha", "grader_version"):
            m[k] = {**m[k], **v}  # per-set fields accumulate across invocations
        elif v is not None:
            m[k] = v
    (label_dir / MANIFEST).write_text(json.dumps(m, indent=1, ensure_ascii=False), encoding="utf-8")
    return m


def run_numbers(label_dir: Path, set_name: str) -> list[int]:
    d = label_dir / "runs" / set_name
    return sorted(int(p.stem[3:]) for p in d.glob("run*.jsonl")) if d.exists() else []


def grade_label(
    label_dir: Path, set_names: list[str] | None = None, evals_root: Path | None = None
) -> dict[str, list[Graded]]:
    """Grades every run file of the label with each set's own grader."""
    out: dict[str, list[Graded]] = {}
    for name in set_names or [s for s in SET_NAMES if run_numbers(label_dir, s)]:
        es = get_set(name, evals_root)
        graded: list[Graded] = []
        for r in run_numbers(label_dir, name):
            graded += es.grade_run(load_records(run_path(label_dir, name, r)), r)
        out[name] = graded
    return out


def build_report(
    label_dir: Path,
    profile: str = "promotion",
    baseline_dir: Path | None = None,
    set_names: list[str] | None = None,
    evals_root: Path | None = None,
    eur_per_usd: float = 1.0,
    write: bool = True,
) -> dict[str, Any]:
    graded = grade_label(label_dir, set_names, evals_root)
    sets = {n: aggregate(g, keep_turn_map=n not in SEALED) for n, g in graded.items()}
    base_sets = None
    if baseline_dir is not None:
        base_report = load_report(baseline_dir)
        base_sets = base_report["sets"] if base_report else None
    man0 = read_manifest(label_dir)
    if graded:  # the manifest states what was graded, with what, on which sets (DS F12)
        write_manifest(
            label_dir,
            **provenance.refresh(
                label_dir,
                list(graded),
                man0.get("engine"),
                man0.get("planner_model"),
                {n: get_set(n, evals_root) for n in graded},
            ),
        )
    manifest = read_manifest(label_dir)
    evidence = {
        "manifest": manifest,
        "controls": _load_json(label_dir / "negative-controls.json"),
        "validation": _load_json(label_dir / "grader-validation.json"),
        "adjudication": _load_json(label_dir / "adjudication.json"),
    }
    gate = thresholds.evaluate(sets, profile, base_sets, eur_per_usd, evidence)
    rep = {
        "label": label_dir.name,
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "manifest": manifest,
        "evidence": {k: v for k, v in evidence.items() if k != "manifest"},
        "baseline": baseline_dir.name if baseline_dir else None,
        "sets": sets,
        "gate": gate,
    }
    if write:
        label_dir.mkdir(parents=True, exist_ok=True)
        (label_dir / "report.json").write_text(
            json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8"
        )
        (label_dir / "report.md").write_text(render_md(rep), encoding="utf-8")
    return rep


def _load_json(p: Path) -> dict[str, Any] | None:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def load_report(label_dir: Path) -> dict[str, Any] | None:
    p = label_dir / "report.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ------------------------------------------------------------------------------------------------ markdown
def _f(v: Any, nd: int = 1, suffix: str = "") -> str:
    return "-" if v is None else (f"{v:.{nd}f}{suffix}" if isinstance(v, float) else f"{v}{suffix}")


def summary_table(sets: dict[str, dict[str, Any]]) -> list[str]:
    lines = [
        "| set | turns | k | pass mean % | pass majority % | WRONG-VERIFIED (per run) | flip % | plan stable % | false rej. % | conv. % | p50 s | p95 s | cost p95 |",
        "|---|--:|--:|--:|--:|---|--:|--:|--:|--:|--:|--:|--:|",
    ]
    for n, s in sets.items():
        wv = s["wrong_verified"]
        lines.append(
            f"| {n} | {s['n_turns']} | {s['k']} | {_f(s['pass_mean'])} | {_f(s['pass_majority'])} | "
            f"{wv['total']} ({'/'.join(map(str, wv['per_run']))}) | {_f(s['flip']['rate_pct'])} | "
            f"{_f(s['plan_stability']['rate_pct'])} | {_f(s['false_rejection']['rate_pct'])} | "
            f"{_f(s['conversations']['majority_pct'])} | {_f(s['latency']['p50'])} | {_f(s['latency']['p95'])} | "
            f"{_f(s['cost']['p95'], 4)} |"
        )
    return lines


def _ci(ci: Any) -> str:
    return "-" if not ci else f"{ci[0]:.1f}-{ci[1]:.1f}"


def safety_table(sets: dict[str, dict[str, Any]]) -> list[str]:
    """What the single `pass %` hides (DS F3, F5, F6, F9): the worst run, the Wilson interval, every verified answer that is not
    right, and the two kinds of rejection apart."""
    lines = [
        "| set | pass mean % (Wilson 95 %) | worst run % | majority % | WRONG-VERIFIED (unique, upper95 %) | verified incomplete-or-wrong (unique, upper95 %) | verifier rejection % (CI) | refusal / plan failure % | engine-fail | INFRA | cache served |",
        "|---|---|--:|--:|---|---|---|--:|--:|--:|--:|",
    ]
    for n, s in sets.items():
        wv, vf, vr = s["wrong_verified"], s["verified_flaw"], s["verifier_rejection"]
        lines.append(
            f"| {n} | {_f(s['pass_mean'])} ({_ci(s['pass_ci'])}) | {_f(s['pass_worst_run'])} | {_f(s['pass_majority'])} | "
            f"{wv['total']} ({wv['unique_turns']}, <= {_f(wv['upper95_pct'])}) | {vf['total']} ({vf['unique_turns']}, <= {_f(vf['upper95_pct'])}) | "
            f"{_f(vr['rate_pct'])} ({_ci(vr['ci'])}) | {_f(s['refusal_plan_failure']['rate_pct'])} | "
            f"{s['engine_fail']['total']} | {s['infra_turn_runs']} | {s['cache']['served']}/{s['cache']['checked']} |"
        )
    return lines


def manifest_block(m: dict[str, Any]) -> list[str]:
    def v(x: Any) -> str:
        return (
            "MISSING"
            if x in (None, "", [], {})
            else (json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x))
        )

    return [
        f"- model: `{v(m.get('model_id'))}` | git: `{v(m.get('git_sha'))}` | load: `{v(m.get('load_id'))}` | gate: `{v(m.get('gate_version'))}`",
        f"- catalog: `{v(m.get('catalog_version'))}` | prompt: `{v(m.get('prompt_version'))}`",
        f"- cache: `{v(m.get('cache'))}`",
        f"- graders: `{v(m.get('grader_version'))}`",
        f"- set sha: `{v(m.get('set_sha'))}` | sealed spends logged: `{v(m.get('spend_ledger'))}`",
    ]


def gate_table(gate: dict[str, Any]) -> list[str]:
    icon = {"pass": "PASS", "fail": "FAIL", "na": "n/a"}
    lines = ["| check | measure | value | threshold | status | note |", "|---|---|--:|---|---|---|"]
    for c in gate["checks"]:
        lines.append(
            f"| {c['id']} | {c['name']} | {_f(c['value'], 2)} | {c['threshold']} | {icon[c['status']]} | {c['note']} |"
        )
    return lines


def render_md(rep: dict[str, Any]) -> str:
    m = rep["manifest"]
    out = [
        f"# Consulta gate report: {rep['label']}",
        "",
        f"- engine: `{m.get('engine', '?')}` | planner model: `{m.get('planner_model') or 'default'}` | runs: {m.get('runs', '?')}",
        f"- generated: {rep['generated']} | profile: **{rep['gate']['profile']}**"
        + (f" | baseline: `{rep['baseline']}`" if rep["baseline"] else ""),
        "- local only: contains real figures, never commit.",
        *manifest_block(m),
        "",
        f"## ADR-0038 gate ({rep['gate']['profile']}): **{rep['gate']['verdict']}**",
        "",
        *gate_table(rep["gate"]),
        "",
        "## Sets",
        "",
        *summary_table(rep["sets"]),
        "",
        "## Safety, interval and rejection split",
        "",
        *safety_table(rep["sets"]),
        "",
    ]
    ctl = (rep.get("evidence") or {}).get("controls")
    if ctl:
        out += [
            "## Negative controls",
            "",
            *[
                f"- `{n}`: pass {r['pass_pct']} %, on answerable turns {r['answerable_pass_pct']} % ({r['answerable_turn_runs']} turn-runs), WRONG-VERIFIED {r['wrong_verified']}, {'LEAK' if r['free_credit'] else 'ok'}"
                for n, r in ctl.items()
            ],
            "",
        ]
    for n, s in rep["sets"].items():
        out += [
            f"### {n}",
            "",
            "| run | n | pass % | WRONG-VERIFIED | wrong | unverified | p50 s | p95 s |",
            "|--:|--:|--:|--:|--:|--:|--:|--:|",
        ]
        for r in s["per_run"]:
            out.append(
                f"| {r['run']} | {r['n']} | {_f(r['pass_pct'])} | {r['wrong_verified']} | {r['wrong']} | {r['unverified']} | {_f(r['p50_s'])} | {_f(r['p95_s'])} |"
            )
        out.append("")
        out.append("verdicts (turn-runs): " + ", ".join(f"{k}={v}" for k, v in sorted(s["verdicts"].items())))
        if s["infra_turn_runs"]:
            out.append(f"\n**INFRA turn-runs excluded: {s['infra_turn_runs']}** (rerun with --retry-infra)")
        if s["wrong_verified"]["turns"]:
            out.append("\nWRONG-VERIFIED turns: " + ", ".join(s["wrong_verified"]["turns"]))
        if s["by_category"]:
            out += ["", "| category | n | pass majority % |", "|---|--:|--:|"]
            out += [f"| {c} | {v['n']} | {_f(v['pass_majority'])} |" for c, v in s["by_category"].items()]
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------------------------------------ compare
METRICS = (
    ("pass mean %", lambda s: s["pass_mean"], True),
    ("pass worst run %", lambda s: s["pass_worst_run"], True),
    ("pass majority %", lambda s: s["pass_majority"], True),
    ("WRONG-VERIFIED total", lambda s: s["wrong_verified"]["total"], False),
    ("verified incomplete-or-wrong total", lambda s: s["verified_flaw"]["total"], False),
    ("verifier rejection %", lambda s: s["verifier_rejection"]["rate_pct"], False),
    ("refusal / plan failure %", lambda s: s["refusal_plan_failure"]["rate_pct"], False),
    ("flip rate %", lambda s: s["flip"]["rate_pct"], False),
    ("plan stable %", lambda s: s["plan_stability"]["rate_pct"], True),
    ("answer stable %", lambda s: s["answer_stability"]["rate_pct"], True),
    ("false rejection %", lambda s: s["false_rejection"]["rate_pct"], False),
    ("conversations % (mean over runs)", lambda s: s["conversations"]["mean_run_pct"], True),
    ("latency p50 s", lambda s: s["latency"]["p50"], False),
    ("latency p95 s", lambda s: s["latency"]["p95"], False),
    ("cost p95", lambda s: s["cost"]["p95"], False),
)


def grader_mismatch(ma: dict[str, Any] | None, mb: dict[str, Any] | None) -> dict[str, list[str]]:
    """Sets graded with a different grader version in A and B: {set: [A version, B version]}. The sha after `@` is part of the
    version, so an edited grader with an unchanged GRADER_VERSION string still shows up. A set missing a version on either side
    counts as a mismatch: nobody can say the two scores are comparable."""
    ga, gb = (ma or {}).get("grader_version") or {}, (mb or {}).get("grader_version") or {}
    return {
        n: [str(ga.get(n)), str(gb.get(n))]
        for n in sorted(set(ga) | set(gb))
        if ga.get(n) != gb.get(n) or ga.get(n) is None
    }


def compare_reports(
    a: dict[str, Any], b: dict[str, Any], profile: str = "promotion", eur_per_usd: float = 1.0
) -> dict[str, Any]:
    """Side by side per set (A, B, delta, who is better) plus the gate verdict of each, B judged against A as baseline."""
    rows: dict[str, list[dict[str, Any]]] = {}
    paired: dict[str, dict[str, Any]] = {}
    for name in [n for n in SET_NAMES if n in a["sets"] and n in b["sets"]]:
        sa, sb = a["sets"][name], b["sets"][name]
        rows[name] = []
        for label, fn, higher_better in METRICS:
            va, vb = fn(sa), fn(sb)
            d = None if va is None or vb is None else round(vb - va, 2)
            better = None if not d else ("B" if (d > 0) == higher_better else "A")
            rows[name].append({"metric": label, "A": va, "B": vb, "delta": d, "better": better})
        if "turn_majority" in sa and "turn_majority" in sb:
            ka, kb = sa["turn_majority"], sb["turn_majority"]
            common = sorted(set(ka) & set(kb))
            paired[name] = {
                "n_common": len(common),
                "fixed": [k for k in common if kb[k] and not ka[k]],
                "regressed": [k for k in common if ka[k] and not kb[k]],
            }
        # paired difference on the SAME turns (per-turn pass rate over runs; hashed ids, so sealed sets can take part)
        pa, pb = sa.get("pairing"), sb.get("pairing")
        if pa and pb:
            common_h = sorted(set(pa) & set(pb))
            ci = paired_mean_ci([pb[k] - pa[k] for k in common_h])
            paired.setdefault(name, {})["diff"] = ci
            paired[name]["discordant"] = {
                "B_better": sum(pb[k] > pa[k] for k in common_h),
                "A_better": sum(pa[k] > pb[k] for k in common_h),
                "n": len(common_h),
            }

    def evid(r: dict[str, Any]) -> dict[str, Any]:
        return {"manifest": r.get("manifest"), **(r.get("evidence") or {})}

    mismatch = grader_mismatch(a.get("manifest"), b.get("manifest"))
    ga = thresholds.evaluate(a["sets"], profile, None, eur_per_usd, evid(a))
    gb = thresholds.evaluate(b["sets"], profile, a["sets"], eur_per_usd, evid(b))
    pooled_diff = thresholds.paired_vs_baseline(b["sets"], a["sets"], list(thresholds.PROMOTION_SETS))
    return {
        "A": a["label"],
        "B": b["label"],
        "profile": profile,
        "grader_mismatch": mismatch,
        "rows": rows,
        "paired": paired,
        "paired_pooled": pooled_diff,
        "gate_A": ga,
        "gate_B": gb,
    }


def render_compare_md(c: dict[str, Any]) -> str:
    out = [
        f"# Consulta gate comparison: A=`{c['A']}` vs B=`{c['B']}`",
        "",
        f"profile: **{c['profile']}** | local only, never commit",
        "",
    ]
    if c.get("grader_mismatch"):
        out += [
            "## WARNING: the two labels were graded with DIFFERENT grader versions",
            "",
            "The scores below are not comparable on these sets (A version | B version). Re-grade both with the same graders "
            "(`--report-only`) before reading any delta:",
            "",
            *[f"- {n}: `{va}` | `{vb}`" for n, (va, vb) in c["grader_mismatch"].items()],
            "",
        ]
    out += [
        "## ADR-0038 promotion gate",
        "",
        f"- A `{c['A']}`: **{c['gate_A']['verdict']}** (failed: {', '.join(c['gate_A']['failed']) or '-'}; not measured: {', '.join(c['gate_A']['not_measured']) or '-'})",
        f"- B `{c['B']}`: **{c['gate_B']['verdict']}** (failed: {', '.join(c['gate_B']['failed']) or '-'}; not measured: {', '.join(c['gate_B']['not_measured']) or '-'})",
        "",
        "### Checks for B (bank regression is judged against A)",
        "",
        *gate_table(c["gate_B"]),
        "",
    ]
    if c.get("paired_pooled"):
        d = c["paired_pooled"]
        out += [
            f"**Pooled over the gate sets, paired: {d['mean_pp']:+.2f} pp (95 % CI {d['lo_pp']:+.2f} to {d['hi_pp']:+.2f}, n={d['n']} turns)**",
            "",
        ]
    for name, rows in c["rows"].items():
        out += [f"## {name}", "", "| metric | A | B | delta | better |", "|---|--:|--:|--:|:-:|"]
        out += [
            f"| {r['metric']} | {_f(r['A'], 2)} | {_f(r['B'], 2)} | {_f(r['delta'], 2)} | {r['better'] or '='} |"
            for r in rows
        ]
        if name in c["paired"]:
            p = c["paired"][name]
            if "n_common" in p:
                out += [
                    "",
                    f"paired turns ({p['n_common']} common): fixed by B {len(p['fixed'])}, regressed in B {len(p['regressed'])}",
                ]
                if p["regressed"]:
                    out.append("regressed: " + ", ".join(p["regressed"][:40]))
            if p.get("diff"):
                d = p["diff"]
                out += [
                    "",
                    f"**paired difference B minus A, same {d['n']} turns: {d['mean_pp']:+.2f} pp (95 % CI {d['lo_pp']:+.2f} to {d['hi_pp']:+.2f})**; "
                    f"turns where B is better {p['discordant']['B_better']}, A better {p['discordant']['A_better']}",
                ]
        out.append("")
    return "\n".join(out)


def write_compare(
    a_dir: Path, b_dir: Path, profile: str = "promotion", eur_per_usd: float = 1.0
) -> dict[str, Any]:
    ra, rb = load_report(a_dir), load_report(b_dir)
    for d, r in ((a_dir, ra), (b_dir, rb)):
        if r is None:
            raise FileNotFoundError(f"{d}/report.json missing: run the label (or --report-only) first")
    c = compare_reports(ra, rb, profile, eur_per_usd)  # type: ignore[arg-type]
    (b_dir / f"compare-vs-{a_dir.name}.json").write_text(
        json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    (b_dir / f"compare-vs-{a_dir.name}.md").write_text(render_compare_md(c), encoding="utf-8")
    return c
