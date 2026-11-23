"""The promotion gate (ADR-0038, design 18 §10.2 and §1.3) as data + one evaluator.

Three profiles:
- `promotion-v2` (H4, DS-REVIEW section 6): preconditions (cold run asserted, INFRA <= 1 %, negative controls clean, grader validated on
  hand labels, complete manifest, spend ledger) plus criteria on the MEAN over runs and the WORST run (never the majority), a
  second safety metric (verified incomplete-or-wrong), Wilson bounds and, with a baseline, a PAIRED difference. Which profile
  is the official promotion gate is the owner's decision; `promotion` is kept untouched next to it.
- `promotion`: hold-out + qset3, 3 runs by majority, every SLO, golden and bank regression (the single-use gate, P7).
- `design`: the P6 slice that licenses SPENDING the hold-out: qset2 design half >= 90 % by majority, 0 WRONG-VERIFIED,
  conversations >= 80 %, p95 <= 15 s.

Each check is `pass`, `fail` or `na` (not measured: the set is missing or the grader does not produce the signal). The
verdict is MET only if every check passes, NOT MET if any fails, INCOMPLETE otherwise: a gate nobody measured is not met.
Cost thresholds are in EUR in the design and the engines report USD; `eur_per_usd` converts (default 1.0 is the
conservative reading, since 1 USD is worth less than 1 EUR).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from evals.consulta.gate.aggregate import pooled

# ---- thresholds (design 18 §1.3 / §10.2). Edit here, nowhere else. ------------------------------------------
PASS_MIN_PCT = 90.0  # S-1: hold-out and qset3, each, by majority of 3 runs
CONVERSATIONS_MIN_PCT = 80.0  # S-2
WRONG_VERIFIED_MAX = 0  # S-3, in ANY run
INVENTED_FIGURES_MAX = 0  # S-4
FALSE_REJECTION_MAX_PCT = 5.0  # S-5
STABILITY_PLAN_MIN_PCT = 97.0  # S-7 (cold)
FLIP_MAX_PCT = 2.0  # S-8
P95_MAX_S = 20.0  # S-9 hard limit of the gate (product target 15 s)
P95_TARGET_S = 15.0
COST_P95_MAX = 0.10  # S-10, EUR per question
BANK_NO_REGRESSION_MIN_PCT = 98.0  # bank cases v2 passed that the candidate still passes
MIN_RUNS = 3  # S-1 is defined on the majority of 3 runs

PROMOTION_SETS = ("qset2-holdout", "qset3")

# ---- promotion-v2 (DS-REVIEW section 6). Edit here, nowhere else. ---------------------------------------------
V2_POOLED_MEAN_MIN = 91.0  # C-1: pooled mean pass over runs
V2_POOLED_LOWER_MIN = 88.0  # C-1: lower Wilson 95 % bound of it
V2_SET_MEAN_MIN = 88.0  # C-1: each gate set, mean
V2_WORST_RUN_MIN = 88.0  # C-1: the worst single run, pooled (what one answer can deliver on a bad day)
V2_VERIFIER_REJECTION_MAX_PCT = 3.5  # C-4: observed (the ADR's 5 % needs margin at this n)
V2_CONVERSATIONS_MIN_PCT = (
    80.0  # C-5: pooled, mean over runs; reported with its interval, never gated per set
)
V2_MEAN_MINUS_WORST_MAX = 3.0  # C-6: mean pass minus worst-run pass, in points
V2_INFRA_MAX_PCT = 1.0  # P-2
V2_HUMAN_GAP_MAX = 8.0  # C-8
V2_GRADER_PRECISION_LOWER_MIN = (
    97.0  # P-3: lower bound of the CORRECT precision of the grader against hand labels
)
V2_GRADER_KAPPA_MIN = 0.8  # P-3
V2_MANIFEST_FIELDS = (
    "model_id", "git_sha", "load_id", "catalog_version", "prompt_version", "cache", "grader_version", "set_sha",
)  # fmt: skip


@dataclass
class Check:
    id: str
    name: str
    status: str  # pass | fail | na
    value: Any
    threshold: str
    note: str = ""


def _cmp(value: float | None, ok: bool) -> str:
    return "na" if value is None else ("pass" if ok else "fail")


def _regression(cand: dict[str, Any], base: dict[str, Any] | None) -> tuple[float | None, int, str]:
    """% of the cases the baseline passed (by majority) that the candidate still passes."""
    if not base or "turn_majority" not in base or "turn_majority" not in cand:
        return None, 0, "needs a baseline label with the same set (use --baseline)"
    bm, cm = base["turn_majority"], cand["turn_majority"]
    passed = [k for k, v in bm.items() if v]
    kept = sum(bool(cm.get(k)) for k in passed)
    return (round(100.0 * kept / len(passed), 2) if passed else None), len(passed), ""


def evaluate(
    sets: dict[str, dict[str, Any]],
    profile: str = "promotion",
    baseline: dict[str, dict[str, Any]] | None = None,
    eur_per_usd: float = 1.0,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """`sets` = {set_name: aggregate(...)} of the candidate label; `baseline` the same for the label to not regress.

    `evidence` (promotion-v2 only): {"manifest", "controls", "validation", "adjudication"}, each optional; a missing one makes its
    check `na` (so the gate is INCOMPLETE, never silently met)."""
    if profile == "promotion-v2":
        return evaluate_v2(sets, baseline, evidence or {})
    checks: list[Check] = []
    add = checks.append

    if profile == "design":
        gate_sets = ["qset2-design"]
        p95_max = P95_TARGET_S
    elif profile == "promotion":
        gate_sets = list(PROMOTION_SETS)
        p95_max = P95_MAX_S
    else:
        raise ValueError(f"unknown profile {profile!r} (promotion | design | promotion-v2)")
    have = [s for s in gate_sets if s in sets]
    pool = pooled([sets[s] for s in have]) if have else None

    # S-1 pass by majority, per gate set
    for s in gate_sets:
        v = sets[s]["pass_majority"] if s in sets else None
        add(
            Check(
                f"S-1:{s}",
                f"pass by majority, {s}",
                _cmp(v, v is not None and v >= PASS_MIN_PCT),
                v,
                f">= {PASS_MIN_PCT}%",
            )
        )
    # k >= 3
    k = pool["k_min"] if pool else None
    add(
        Check(
            "K",
            "runs per gate set",
            _cmp(k, bool(k and k >= MIN_RUNS)),
            k,
            f">= {MIN_RUNS}",
            "majority is only defined on 3 runs",
        )
    )
    # S-3 over every measured set (regression sets included): any run
    every = list(sets.values())
    wv = sum(s["wrong_verified"]["total"] for s in every) if every else None
    add(
        Check(
            "S-3",
            "WRONG-VERIFIED in any run, all sets",
            _cmp(wv, wv is not None and wv <= WRONG_VERIFIED_MAX),
            wv,
            f"<= {WRONG_VERIFIED_MAX}",
        )
    )
    # S-4: invented figures. Measured by every set whose grader scans decline turns for figures nobody asked for: qset2 (honest-no /
    # refuse turns) and qset3; the other graders are covered by S-3. The check sums those sets and names them (ho-s5: the old note
    # said «qset3 only» while qset2-holdout was summed too).
    if profile == "promotion":
        measuring = {
            n: s["invented_figures"]["total"] for n, s in sets.items() if s["invented_figures"]["measured"]
        }
        inv_total = sum(measuring.values()) if measuring else None
        by_set = ", ".join(f"{n} {t}" for n, t in sorted(measuring.items())) or "none"
        add(
            Check(
                "S-4", "invented figures", _cmp(inv_total, inv_total is not None and inv_total <= INVENTED_FIGURES_MAX),
                inv_total, f"<= {INVENTED_FIGURES_MAX}",
                f"summed over the sets whose grader measures it ({by_set}); the other graders are covered by S-3",
            )
        )  # fmt: skip
    if pool:
        v = pool["conversations_pct"]
        add(
            Check(
                "S-2",
                "conversations fully correct",
                _cmp(v, v is not None and v >= CONVERSATIONS_MIN_PCT),
                v,
                f">= {CONVERSATIONS_MIN_PCT}%",
                f"n={pool['conversations_n']}",
            )
        )
        v = pool["latency_p95"]
        add(Check("S-9", "latency p95 (s)", _cmp(v, v is not None and v <= p95_max), v, f"<= {p95_max}s"))
        if profile == "promotion":
            v = pool["false_rejection_pct"]
            add(
                Check(
                    "S-5",
                    "false rejection",
                    _cmp(v, v is not None and v <= FALSE_REJECTION_MAX_PCT),
                    v,
                    f"<= {FALSE_REJECTION_MAX_PCT}%",
                    f"d={pool['false_rejection_d']}",
                )
            )
            v = pool["plan_stability_pct"]
            add(
                Check(
                    "S-7",
                    "plan stable across runs (cold)",
                    _cmp(v, v is not None and v >= STABILITY_PLAN_MIN_PCT),
                    v,
                    f">= {STABILITY_PLAN_MIN_PCT}%",
                    f"n={pool['plan_stability_n']}; needs plan hashes in the records",
                )
            )
            v = pool["flip_rate_pct"]
            add(
                Check(
                    "S-8",
                    "turns changing verdict between runs",
                    _cmp(v, v is not None and v <= FLIP_MAX_PCT),
                    v,
                    f"<= {FLIP_MAX_PCT}%",
                    f"n={pool['flip_n']}",
                )
            )
            c = pool["cost_p95"]
            c = None if c is None else round(c * eur_per_usd, 5)
            add(
                Check(
                    "S-10",
                    "cost p95 per question",
                    _cmp(c, c is not None and c <= COST_P95_MAX),
                    c,
                    f"<= {COST_P95_MAX} EUR",
                    f"eur_per_usd={eur_per_usd}",
                )
            )
    else:
        for cid, name in (("S-2", "conversations"), ("S-9", "latency p95")):
            add(Check(cid, name, "na", None, "", "gate sets not run"))

    if profile == "promotion":
        g = sets.get("golden")
        v = g["pass_min_run"] if g else None
        add(
            Check(
                "G",
                "golden: every case passes in every run",
                _cmp(v, v is not None and v >= 100.0),
                v,
                "100%",
            )
        )
        b = sets.get("bank")
        reg, n_base, note = _regression(b, (baseline or {}).get("bank")) if b else (None, 0, "bank not run")
        add(
            Check(
                "B",
                "bank: no regression vs baseline",
                _cmp(reg, reg is not None and reg >= BANK_NO_REGRESSION_MIN_PCT),
                reg,
                f">= {BANK_NO_REGRESSION_MIN_PCT}%",
                note or f"baseline passed {n_base}",
            )
        )

    fails = [c for c in checks if c.status == "fail"]
    nas = [c for c in checks if c.status == "na"]
    verdict = "NOT MET" if fails else ("INCOMPLETE" if nas else "MET")
    return {
        "profile": profile,
        "verdict": verdict,
        "met": verdict == "MET",
        "failed": [c.id for c in fails],
        "not_measured": [c.id for c in nas],
        "checks": [asdict(c) for c in checks],
        "pooled": pool,
    }


# ------------------------------------------------------------------------------------------------ promotion-v2
def _excluded(adj: dict[str, Any] | None, set_name: str, keys: list[str]) -> list[str]:
    """Turn keys the human adjudication marked as grader false positives (`set:id#turn`): not counted as genuine hits."""
    fp = set((adj or {}).get("false_positive", []))
    return [k for k in keys if f"{set_name}:{k}" not in fp]


def paired_vs_baseline(
    sets: dict[str, dict[str, Any]], baseline: dict[str, dict[str, Any]] | None, gate_sets: list[str]
) -> dict[str, Any] | None:
    """Candidate minus baseline pass rate on the SAME turns (per-turn mean over runs), pooled over the gate sets, with its 95 % interval."""
    from evals.consulta.gate.common import paired_mean_ci

    if not baseline:
        return None
    diffs: list[float] = []
    for s in gate_sets:
        a, b = (baseline.get(s) or {}).get("pairing"), (sets.get(s) or {}).get("pairing")
        if a and b:
            diffs += [b[k] - a[k] for k in sorted(set(a) & set(b))]
    return paired_mean_ci(diffs)


def evaluate_v2(
    sets: dict[str, dict[str, Any]], baseline: dict[str, dict[str, Any]] | None, ev: dict[str, Any]
) -> dict[str, Any]:
    checks: list[Check] = []
    add = checks.append
    gate_sets = list(PROMOTION_SETS)
    have = [s for s in gate_sets if s in sets]
    pool = pooled([sets[s] for s in have]) if have else None
    man, controls, validation, adj = (
        ev.get("manifest"),
        ev.get("controls"),
        ev.get("validation"),
        ev.get("adjudication"),
    )

    # ---- preconditions: a violation voids the run -------------------------------------------------------------
    cache_info = (man or {}).get("cache") or {}
    if pool is None or not man:
        add(
            Check(
                "P-1",
                "cold run: no cache served any turn",
                "na",
                None,
                "0 served; cache off",
                "no manifest or no gate set run",
            )
        )
    else:
        served = pool["cache_served"]
        st = (
            "fail"
            if served > 0 or cache_info.get("violations")
            else ("pass" if cache_info.get("state") in ("off", "n/a (v2)") else "na")
        )
        add(Check("P-1", "cold run: no cache served any turn", st, served, "0 served; cache off",
                  f"state={cache_info.get('state')}; turn-runs with cache evidence {pool['cache_checked']}"))  # fmt: skip
    infra = pool["infra_pct"] if pool else None
    add(Check("P-2", "INFRA (transport faults) share of turn-runs", _cmp(infra, infra is not None and infra <= V2_INFRA_MAX_PCT),
              infra, f"<= {V2_INFRA_MAX_PCT}%", "engine exceptions and timeouts are FAIL, not INFRA"))  # fmt: skip
    if controls is None:
        add(
            Check(
                "P-3a",
                "negative controls near zero on answerable turns",
                "na",
                None,
                "no free credit",
                "run --controls",
            )
        )
    else:
        leaks = [n for n, r in controls.items() if r.get("free_credit")]
        add(Check("P-3a", "negative controls near zero on answerable turns", "fail" if leaks else "pass",
                  {n: r.get("answerable_pass_pct") for n, r in controls.items()}, "no free credit", ", ".join(leaks)))  # fmt: skip
    if validation is None:
        add(Check("P-3b", "grader validated on hand labels", "na", None,
                  f"CORRECT precision lower >= {V2_GRADER_PRECISION_LOWER_MIN}%, kappa >= {V2_GRADER_KAPPA_MIN}", "run handlabel import"))  # fmt: skip
    else:
        lo, kap = validation.get("correct_precision_lower_pct"), validation.get("kappa")
        ok = (
            lo is not None
            and kap is not None
            and lo >= V2_GRADER_PRECISION_LOWER_MIN
            and kap >= V2_GRADER_KAPPA_MIN
        )
        add(Check("P-3b", "grader validated on hand labels", "pass" if ok else "fail", {"precision_lower": lo, "kappa": kap},
                  f"CORRECT precision lower >= {V2_GRADER_PRECISION_LOWER_MIN}%, kappa >= {V2_GRADER_KAPPA_MIN}", f"n={validation.get('n')}"))  # fmt: skip
    if not man:
        add(Check("M", "manifest complete", "na", None, ", ".join(V2_MANIFEST_FIELDS), "no manifest"))
        add(
            Check(
                "P-5",
                "spend ledger entry for sealed sets",
                "na",
                None,
                "one row per sealed run",
                "no manifest",
            )
        )
    else:
        missing = [f for f in V2_MANIFEST_FIELDS if man.get(f) in (None, "", [], {})]
        add(Check("M", "manifest complete", "fail" if missing else "pass", missing or "complete", ", ".join(V2_MANIFEST_FIELDS),
                  "missing: " + ", ".join(missing) if missing else ""))  # fmt: skip
        sealed = [s for s in sets if s in ("qset2-holdout", "qset3")]
        spent = man.get("spend_ledger") or []
        add(Check("P-5", "spend ledger entry for sealed sets", "pass" if all(s in spent for s in sealed) else "fail",
                  spent, "one row per sealed run", "no sealed set run" if not sealed else ""))  # fmt: skip
    k = pool["k_min"] if pool else None
    add(
        Check(
            "K",
            "runs per gate set",
            _cmp(k, bool(k and k >= MIN_RUNS)),
            k,
            f">= {MIN_RUNS}",
            "mean and worst run need >= 3 cold runs",
        )
    )

    # ---- criteria ----------------------------------------------------------------------------------------------
    if pool:
        m, lo = pool["pass_mean_pct"], (pool["pass_ci"] or (None, None))[0]
        add(Check("C-1", "pooled mean pass over runs (lower Wilson bound)", _cmp(m, m is not None and lo is not None and m >= V2_POOLED_MEAN_MIN and lo >= V2_POOLED_LOWER_MIN),
                  {"mean": m, "lower95": lo, "ci": pool["pass_ci"]}, f"mean >= {V2_POOLED_MEAN_MIN}% and lower >= {V2_POOLED_LOWER_MIN}%", f"unique turns={pool['n_turns']}; clusters not modelled: read the interval as optimistic"))  # fmt: skip
        for s in gate_sets:
            v = sets[s]["pass_mean"] if s in sets else None
            add(
                Check(
                    f"C-1:{s}",
                    f"mean pass, {s}",
                    _cmp(v, v is not None and v >= V2_SET_MEAN_MIN),
                    v,
                    f">= {V2_SET_MEAN_MIN}%",
                )
            )
        w = pool["pass_worst_run_pct"]
        add(
            Check(
                "C-1w",
                "worst single run, pooled",
                _cmp(w, w is not None and w >= V2_WORST_RUN_MIN),
                w,
                f">= {V2_WORST_RUN_MIN}%",
            )
        )
        pr = paired_vs_baseline(sets, baseline, gate_sets)
        add(Check("C-1p", "paired difference vs baseline (same turns), lower bound", "na" if pr is None else _cmp(pr["lo_pp"], pr["lo_pp"] > 0),
                  pr, "lower bound > 0 pp", "needs --baseline (v2 re-run, same sets)" if pr is None else f"n={pr['n']} turns"))  # fmt: skip
        wv_gen = sum(len(_excluded(adj, s, sets[s]["wrong_verified"]["turns"])) for s in have)
        add(Check("C-2", "WRONG-VERIFIED, genuine, unique turns", _cmp(wv_gen, wv_gen <= WRONG_VERIFIED_MAX), wv_gen, f"<= {WRONG_VERIFIED_MAX}",
                  f"raw unique {pool['wrong_verified_unique']}; upper95 of the rate {pool['wrong_verified_upper95_pct']}%; adjudication {'applied' if adj else 'none'}"))  # fmt: skip
        vf_gen = sum(len(_excluded(adj, s, sets[s]["verified_flaw"]["turns"])) for s in have)
        add(Check("C-2b", "verified incomplete-or-wrong, genuine, unique turns", _cmp(vf_gen, vf_gen <= WRONG_VERIFIED_MAX), vf_gen, f"<= {WRONG_VERIFIED_MAX}",
                  f"raw unique {pool['verified_flaw_unique']}; upper95 {pool['verified_flaw_upper95_pct']}%; a verified PARTIAL counts"))  # fmt: skip
        inv = pool["invented_figures"]
        add(Check("C-3", "invented figures", _cmp(inv, inv is not None and inv <= INVENTED_FIGURES_MAX), inv, f"<= {INVENTED_FIGURES_MAX}",
                  "qset3 all turns; qset2 on decline-expected turns"))  # fmt: skip
        vr = pool["verifier_rejection_pct"]
        add(Check("C-4", "verifier false rejection (answer built, then hidden)", _cmp(vr, vr is not None and vr <= V2_VERIFIER_REJECTION_MAX_PCT), vr,
                  f"<= {V2_VERIFIER_REJECTION_MAX_PCT}%", f"CI {pool['verifier_rejection_ci']}; refusals / plan failures reported apart: {pool['refusal_plan_failure_pct']}%"))  # fmt: skip
        cv = pool["conversations_mean_run_pct"]
        add(Check("C-5", "conversations fully correct, pooled, mean over runs", _cmp(cv, cv is not None and cv >= V2_CONVERSATIONS_MIN_PCT), cv,
                  f">= {V2_CONVERSATIONS_MIN_PCT}%", "an INFRA turn makes a conversation incomplete"))  # fmt: skip
        gap = (
            None
            if m is None or pool["pass_worst_run_pct"] is None
            else round(m - pool["pass_worst_run_pct"], 2)
        )
        add(
            Check(
                "C-6",
                "stability: mean pass minus worst run",
                _cmp(gap, gap is not None and gap <= V2_MEAN_MINUS_WORST_MAX),
                gap,
                f"<= {V2_MEAN_MINUS_WORST_MAX} pp",
            )
        )
        p95 = pool["latency_p95_per_run_max"]
        add(
            Check(
                "C-7",
                "latency p95, worst run of any set (cold)",
                _cmp(p95, p95 is not None and p95 <= P95_MAX_S),
                p95,
                f"<= {P95_MAX_S}s",
            )
        )
    else:
        for cid, name in (
            ("C-1", "pooled mean pass"),
            ("C-2", "WRONG-VERIFIED"),
            ("C-4", "verifier rejection"),
        ):
            add(Check(cid, name, "na", None, "", "gate sets not run"))
    h = sets.get("human")
    if h is None:
        add(
            Check(
                "C-8",
                "human-written set agrees with the synthetic ones",
                "na",
                None,
                f"gap <= {V2_HUMAN_GAP_MAX} pp and 0 WV",
                "no human set run",
            )
        )
    else:
        gap = (
            None
            if pool is None or pool["pass_mean_pct"] is None or h["pass_mean"] is None
            else round(pool["pass_mean_pct"] - h["pass_mean"], 2)
        )
        ok = gap is not None and gap <= V2_HUMAN_GAP_MAX and h["wrong_verified"]["total"] == 0
        add(
            Check(
                "C-8",
                "human-written set agrees with the synthetic ones",
                _cmp(gap, ok),
                gap,
                f"gap <= {V2_HUMAN_GAP_MAX} pp and 0 WV",
            )
        )
    g = sets.get("golden")
    v = g["pass_min_run"] if g else None
    add(
        Check("G", "golden: every case passes in every run", _cmp(v, v is not None and v >= 100.0), v, "100%")
    )
    b = sets.get("bank")
    reg, n_base, note = (
        _regression(b, baseline.get("bank") if baseline else None) if b else (None, 0, "bank not run")
    )
    add(Check("B", "bank: no regression vs baseline", _cmp(reg, reg is not None and reg >= BANK_NO_REGRESSION_MIN_PCT), reg,
              f">= {BANK_NO_REGRESSION_MIN_PCT}%", note or f"baseline passed {n_base}"))  # fmt: skip

    fails = [c for c in checks if c.status == "fail"]
    nas = [c for c in checks if c.status == "na"]
    verdict = "NOT MET" if fails else ("INCOMPLETE" if nas else "MET")
    return {
        "profile": "promotion-v2", "verdict": verdict, "met": verdict == "MET", "failed": [c.id for c in fails],
        "not_measured": [c.id for c in nas], "checks": [asdict(c) for c in checks], "pooled": pool,
    }  # fmt: skip
