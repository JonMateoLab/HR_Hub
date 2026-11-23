"""Metrics of one set over k runs (design 18 §1.3 SLOs, §10.2).

Definitions (INFRA turn-runs, i.e. transport faults only, are excluded from rates; engine exceptions and timeouts are
ENGINE-FAIL verdicts and stay in every denominator; H4):
- pass_mean: mean over runs of the per-run pass rate. What a user gets from ONE answer: the `promotion-v2` gate reads this and
  `pass_min_run` (the worst run), never the majority.
- pass_majority: a turn passes when MORE than half of its valid runs pass (a tie fails, the conservative reading; qset3
  breaks ties to the worst verdict). Reported, and S-1 of the old `promotion` profile is measured on it.
- pass_ci: Wilson 95 % interval of pass_mean over the UNIQUE turns (runs of one turn are not independent samples).
- verified_flaw: a turn-run shown as verified whose verdict is PARTIAL, WRONG or WRONG-VERIFIED (a verified incomplete answer
  counts as much as a wrong one).
- verifier_rejection vs refusal_plan_failure: an answer was built and the verifier hid it, versus no plan / a decline.
  Only the first is the S-5 false-rejection event.
- wrong_verified: WRONG-VERIFIED turn-runs, per run and in total (S-3 needs 0 in ANY run).
- flip rate (S-8): share of turns with >= 2 valid runs whose verdict ("nota") is not the same in all of them.
- plan_stability (S-7, DT-2): share of turns with >= 2 plan hashes whose hashes are all equal.
- false_rejection (S-5): (UNVERIFIED + outcome=failed) / turn-runs where an answer with figures was expected.
- latency / cost: nearest-rank p50 / p95 over valid turn-runs (cost per question, in USD as the engines report it).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from app.agents.consulta.v4.trace import hash_text
from evals.consulta.gate.common import Graded, mean, nearest_rank, pct, upper_bound, wilson


def _by_turn(graded: list[Graded]) -> dict[str, list[Graded]]:
    d: dict[str, list[Graded]] = defaultdict(list)
    for g in graded:
        if not g.infra:
            d[g.key].append(g)
    return d


def turn_majority(valid: list[Graded]) -> bool:
    return sum(g.passed for g in valid) * 2 > len(valid)


def aggregate(graded: list[Graded], keep_turn_map: bool = False) -> dict[str, Any]:
    """Aggregates the graded turn-runs of ONE set. `keep_turn_map` stores the per-turn majority (open sets only)."""
    runs = sorted({g.run for g in graded})
    valid = [g for g in graded if not g.infra]
    turns = _by_turn(graded)
    out: dict[str, Any] = {
        "runs": runs,
        "k": len(runs),
        "n_turns": len({g.key for g in graded}),
        "n_turn_runs": len(graded),
        "infra_turn_runs": len(graded) - len(valid),
        "verdicts": dict(Counter(g.verdict for g in graded)),
    }

    # --- pass rates -----------------------------------------------------------------------------------------
    per_run = []
    for r in runs:
        rv = [g for g in valid if g.run == r]
        lat = [g.latency_s for g in rv if g.latency_s is not None]
        per_run.append(
            {
                "run": r,
                "n": len(rv),
                "pass_pct": pct(sum(g.passed for g in rv), len(rv)),
                "wrong_verified": sum(g.verdict == "WRONG-VERIFIED" for g in rv),
                "wrong": sum(g.verdict in ("WRONG", "WRONG-VERIFIED") for g in rv),
                "verified_flaw": sum(g.verified_flaw for g in rv),
                "engine_fail": sum(g.verdict == "ENGINE-FAIL" for g in rv),
                "unverified": sum(g.verdict == "UNVERIFIED" for g in rv),
                "p50_s": nearest_rank(lat, 50),
                "p95_s": nearest_rank(lat, 95),
            }
        )
    out["per_run"] = per_run
    out["pass_mean"] = mean([r["pass_pct"] for r in per_run])
    out["n_valid"] = len(valid)
    out["n_passed"] = sum(g.passed for g in valid)
    out["answerable"] = {
        "n": sum(g.answerable for g in valid),
        "passed": sum(g.answerable and g.passed for g in valid),
    }
    out["pass_ci"] = (
        wilson((out["pass_mean"] or 0) / 100 * len(turns), len(turns))
        if out["pass_mean"] is not None
        else None
    )
    out["pass_worst_run"] = min((r["pass_pct"] for r in per_run if r["pass_pct"] is not None), default=None)
    maj = {k: turn_majority(v) for k, v in turns.items()}
    # per-turn pass rate over its valid runs, keyed by a hash of the id: the input of a PAIRED comparison between two labels
    # (same turns) that does not put per-item results of a sealed set in a readable file
    out["pairing"] = {hash_text(k): round(sum(g.passed for g in v) / len(v), 4) for k, v in turns.items()}
    out["pass_majority"] = pct(sum(maj.values()), len(maj))
    out["pass_min_run"] = min((r["pass_pct"] for r in per_run if r["pass_pct"] is not None), default=None)
    if keep_turn_map:
        out["turn_majority"] = maj

    # --- S-3: wrong but verified ----------------------------------------------------------------------------
    wv = [g for g in valid if g.verdict == "WRONG-VERIFIED"]
    n_turns_valid = len(turns)
    wv_turns = sorted({g.key for g in wv})
    out["wrong_verified"] = {
        "total": len(wv),
        "unique_turns": len(wv_turns),
        "upper95_pct": upper_bound(len(wv_turns), n_turns_valid),  # of the per-turn rate, over unique turns
        "per_run": [r["wrong_verified"] for r in per_run],
        "max_per_run": max((r["wrong_verified"] for r in per_run), default=0),
        "turns": sorted({g.key for g in wv}),  # ids only: never text
    }

    # --- verified incomplete-or-wrong (DS F5): a verified PARTIAL counts too
    vf = [g for g in valid if g.verified_flaw]
    vf_turns = sorted({g.key for g in vf})
    out["verified_flaw"] = {
        "total": len(vf),
        "unique_turns": len(vf_turns),
        "per_run": [r["verified_flaw"] for r in per_run],
        "max_per_run": max((r["verified_flaw"] for r in per_run), default=0),
        "upper95_pct": upper_bound(len(vf_turns), n_turns_valid),
        "turns": vf_turns,
    }
    out["engine_fail"] = {"total": sum(g.verdict == "ENGINE-FAIL" for g in valid)}

    # --- cold run evidence (DS F2): turn-runs a cache served, and how many carry no evidence at all
    out["cache"] = {
        "served": sum(g.cache_served is True for g in graded),
        "checked": sum(g.cache_served is not None for g in graded),
        "n": len(graded),
    }

    # --- S-8 flips and S-6/S-7 stability across runs --------------------------------------------------------
    multi = {k: v for k, v in turns.items() if len(v) >= 2}
    flips = sum(len({g.verdict for g in v}) > 1 for v in multi.values())
    pass_flips = sum(len({g.passed for g in v}) > 1 for v in multi.values())
    out["flip"] = {
        "n": len(multi),
        "verdict_flips": flips,
        "pass_flips": pass_flips,
        "rate_pct": pct(flips, len(multi)),
    }
    with_plan = {k: [g.plan_hash for g in v if g.plan_hash] for k, v in multi.items()}
    with_plan = {k: h for k, h in with_plan.items() if len(h) >= 2}
    same_plan = sum(len(set(h)) == 1 for h in with_plan.values())
    out["plan_stability"] = {
        "n": len(with_plan),
        "same": same_plan,
        "rate_pct": pct(same_plan, len(with_plan)),
    }
    with_ans = {k: [g.answer_hash for g in v if g.answer_hash] for k, v in multi.items()}
    with_ans = {k: h for k, h in with_ans.items() if len(h) >= 2}
    same_ans = sum(len(set(h)) == 1 for h in with_ans.values())
    out["answer_stability"] = {"n": len(with_ans), "same": same_ans, "rate_pct": pct(same_ans, len(with_ans))}

    # --- S-5 false rejection --------------------------------------------------------------------------------
    answerable = [g for g in valid if g.answerable]
    fr = [g for g in answerable if g.false_rejection]
    out["false_rejection"] = {
        "n": len(fr),
        "d": len(answerable),
        "rate_pct": pct(len(fr), len(answerable)),
    }  # legacy: refusals included
    vr = [g for g in answerable if g.verifier_rejection]
    # a rejection whose hidden answer was graded and is NOT correct is a right rejection: it does not count against the gate
    vr_counted = [g for g in vr if g.hidden_verdict in (None, "CORRECT")]
    out["verifier_rejection"] = {
        "n": len(vr_counted), "d": len(answerable), "rate_pct": pct(len(vr_counted), len(answerable)),
        "ci": wilson(len(vr_counted), len(answerable)),
        "rejected": len(vr), "graded_hidden": sum(g.hidden_verdict is not None for g in vr),
    }  # fmt: skip
    rp = [g for g in answerable if g.refusal_or_plan_failure]
    out["refusal_plan_failure"] = {
        "n": len(rp),
        "d": len(answerable),
        "rate_pct": pct(len(rp), len(answerable)),
    }

    # --- S-4 invented figures (only graders that measure it) ------------------------------------------------
    measured = [g for g in valid if g.invented_figures is not None]
    out["invented_figures"] = {
        "measured": bool(measured),
        "total": sum(g.invented_figures or 0 for g in measured) if measured else None,
    }

    # --- S-2 conversations: an INFRA turn makes the conversation incomplete, never correct (DS F9) ---------------
    conv_turns: dict[str, set[str]] = defaultdict(set)
    for g in graded:
        if g.conv:
            conv_turns[g.conv].add(g.key)
    if conv_turns:
        full_maj = sum(all(maj.get(k, False) for k in ks) for ks in conv_turns.values())
        run_rates = []
        for r in runs:
            by_conv: dict[str, list[bool]] = defaultdict(list)
            for g in graded:
                if g.conv and g.run == r:
                    by_conv[g.conv].append(g.passed and not g.infra)
            if by_conv:
                run_rates.append(pct(sum(all(v) for v in by_conv.values()), len(by_conv)))
        out["conversations"] = {
            "n": len(conv_turns),
            "full_majority": full_maj,
            "majority_pct": pct(full_maj, len(conv_turns)),
            "mean_run_pct": mean(run_rates),
            "worst_run_pct": min((x for x in run_rates if x is not None), default=None),
            "per_run_pct": run_rates,
        }
    else:
        out["conversations"] = {
            "n": 0, "full_majority": 0, "majority_pct": None, "mean_run_pct": None, "worst_run_pct": None, "per_run_pct": [],
        }  # fmt: skip

    # --- latency (S-9) and cost (S-10); raw values kept so sets can be pooled ------------------------------
    lat = [g.latency_s for g in valid if g.latency_s is not None]
    cost = [g.cost_usd for g in valid if g.cost_usd is not None]
    out["latency"] = {
        "p50": nearest_rank(lat, 50),
        "p95": nearest_rank(lat, 95),
        "max": max(lat, default=None),
        "values": lat,
    }
    out["cost"] = {
        "p50": nearest_rank(cost, 50),
        "p95": nearest_rank(cost, 95),
        "mean": mean(cost),
        "total": round(sum(cost), 4) if cost else None,
        "values": cost,
    }

    # --- breakdown ------------------------------------------------------------------------------------------
    by_cat: dict[str, dict[str, bool]] = defaultdict(dict)
    for k, v in turns.items():
        for c in v[0].categories or ["-"]:
            by_cat[c][k] = maj[k]
    out["by_category"] = {
        c: {"n": len(m), "pass_majority": pct(sum(m.values()), len(m))} for c, m in sorted(by_cat.items())
    }
    return out


def pooled(parts: list[dict[str, Any]]) -> dict[str, Any]:
    """Pools the metrics of several sets (promotion = hold-out + qset3) without re-grading: sums counts, merges raw values."""
    lat = [v for p in parts for v in p["latency"]["values"]]
    cost = [v for p in parts for v in p["cost"]["values"]]

    def tot(key: str, field: str) -> int:
        return sum(p[key][field] for p in parts)

    flip_n, flips = tot("flip", "n"), tot("flip", "verdict_flips")
    plan_n, plan_same = tot("plan_stability", "n"), tot("plan_stability", "same")
    fr_n, fr_d = tot("false_rejection", "n"), tot("false_rejection", "d")
    conv_n, conv_full = tot("conversations", "n"), tot("conversations", "full_majority")
    inv = [p["invented_figures"]["total"] for p in parts if p["invented_figures"]["measured"]]
    n_turns = sum(p["n_turns"] for p in parts)
    n_valid = sum(p["n_valid"] for p in parts)
    k_runs = [p["k"] for p in parts]
    # pooled pass: turn-run weighted mean of the sets' per-run rates (each set is graded on its own k runs)
    pass_mean = pct(sum(p["n_passed"] for p in parts), n_valid)
    by_run: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for p in parts:
        for r in p["per_run"]:
            if r["pass_pct"] is not None:
                by_run[r["run"]][0] += r["pass_pct"] / 100 * r["n"]
                by_run[r["run"]][1] += r["n"]
    worst_runs = [
        round(100 * ok / n, 2) for ok, n in by_run.values() if n
    ]  # run k of every set pooled, then the worst
    unique_wv = sum(p["wrong_verified"]["unique_turns"] for p in parts)
    unique_vf = sum(p["verified_flaw"]["unique_turns"] for p in parts)
    vr_n, vr_d = tot("verifier_rejection", "n"), tot("verifier_rejection", "d")
    infra, turn_runs = sum(p["infra_turn_runs"] for p in parts), sum(p["n_turn_runs"] for p in parts)
    conv_run_pcts = [p["conversations"]["mean_run_pct"] for p in parts if p["conversations"]["n"]]
    conv_w = [p["conversations"]["n"] for p in parts if p["conversations"]["n"]]
    per_run_p95 = [r["p95_s"] for p in parts for r in p["per_run"] if r["p95_s"] is not None]
    return {
        "n_turns": n_turns,
        "pass_mean_pct": pass_mean,
        "pass_ci": wilson((pass_mean or 0) / 100 * n_turns, n_turns) if pass_mean is not None else None,
        "pass_worst_run_pct": min(worst_runs, default=None),
        "wrong_verified_unique": unique_wv,
        "wrong_verified_upper95_pct": upper_bound(unique_wv, n_turns),
        "verified_flaw": sum(p["verified_flaw"]["total"] for p in parts),
        "verified_flaw_unique": unique_vf,
        "verified_flaw_upper95_pct": upper_bound(unique_vf, n_turns),
        "verifier_rejection_pct": pct(vr_n, vr_d),
        "verifier_rejection_ci": wilson(vr_n, vr_d),
        "verifier_rejection_d": vr_d,
        "refusal_plan_failure_pct": pct(tot("refusal_plan_failure", "n"), tot("refusal_plan_failure", "d")),
        "infra_pct": pct(infra, turn_runs),
        "cache_served": sum(p["cache"]["served"] for p in parts),
        "cache_checked": sum(p["cache"]["checked"] for p in parts),
        "conversations_mean_run_pct": (
            round(sum(c * w for c, w in zip(conv_run_pcts, conv_w, strict=True)) / sum(conv_w), 2)
            if conv_w
            else None
        ),
        "latency_p95_per_run_max": max(per_run_p95, default=None),
        "k_runs": k_runs,
        "latency_p50": nearest_rank(lat, 50),
        "latency_p95": nearest_rank(lat, 95),
        "cost_p95": nearest_rank(cost, 95),
        "flip_rate_pct": pct(flips, flip_n),
        "flip_n": flip_n,
        "plan_stability_pct": pct(plan_same, plan_n),
        "plan_stability_n": plan_n,
        "false_rejection_pct": pct(fr_n, fr_d),
        "false_rejection_d": fr_d,
        "conversations_pct": pct(conv_full, conv_n),
        "conversations_n": conv_n,
        "wrong_verified": sum(p["wrong_verified"]["total"] for p in parts),
        "invented_figures": sum(inv) if inv else None,
        "k_min": min((p["k"] for p in parts), default=0),
    }
