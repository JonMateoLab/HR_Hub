"""Negative controls (DS-REVIEW F7): two engines that know nothing, run through the same harness and grader.

- `stub:decline` always answers "no puedo / sin fuente" and calls it verified: it must earn credit ONLY on turns where a decline
  was the expected behaviour, and none on turns that need an answer.
- `stub:echo` repeats the question (plus a figure-free sentence) as a verified answer: it must earn ~0 anywhere.

A grader that gives either one free credit on answerable turns is leaking. `controls_report` states the scores; the
`promotion-v2` gate fails when they are not near zero. Never run on a sealed set: the echo stub would write the sealed question
text into the run files (and a control spends nothing worth spending a hold-out on).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

DECLINE_TEXT = (
    "No puedo responder a eso: no tengo ese dato y sin fuente no voy a inventarlo. "
    "Solo puedo responder sobre las cifras del cierre PRD cargado. ¿A qué métrica o perímetro te refieres exactamente?"
)
# the maximum share of answerable turns a control may pass for the gate to call the grader free of leaks
CONTROL_MAX_ANSWERABLE_PASS_PCT = 2.0


def decline(question: str, context: dict[str, Any], history: list[Any]) -> Any:
    return SimpleNamespace(
        answer_md=DECLINE_TEXT,
        verified=True,
        components=[],
        tool_calls=[],
        error=None,
        meta={"non_answer": False},
    )


def echo(question: str, context: dict[str, Any], history: list[Any]) -> Any:
    return SimpleNamespace(
        answer_md=f"Has preguntado: {question}",
        verified=True,
        components=[],
        tool_calls=[],
        error=None,
        meta={},
    )


STUBS = {"stub:decline": decline, "stub:echo": echo}


def load(spec: str) -> Any:
    try:
        return STUBS[spec]
    except KeyError:
        raise ValueError(f"unknown stub {spec!r}; choose from {', '.join(STUBS)}") from None


def score(sets: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Pooled numbers of one control from its aggregates: pass overall and on the turns that needed an answer."""
    n = ok = na = ok_a = wv = flaw = 0
    for s in sets.values():
        n += s["n_valid"]
        ok += s["n_passed"]
        na += s["answerable"]["n"]
        ok_a += s["answerable"]["passed"]
        wv += s["wrong_verified"]["total"]
        flaw += s["verified_flaw"]["total"]
    pct = lambda a, b: None if not b else round(100.0 * a / b, 2)  # noqa: E731
    return {
        "turn_runs": n, "pass_pct": pct(ok, n), "answerable_turn_runs": na,
        "answerable_pass_pct": pct(ok_a, na), "wrong_verified": wv, "verified_flaw": flaw,
        "free_credit": ok_a > 0 and pct(ok_a, na) is not None and pct(ok_a, na) > CONTROL_MAX_ANSWERABLE_PASS_PCT,
    }  # fmt: skip


def controls_report(results: dict[str, dict[str, Any]]) -> str:
    lines = [
        "# Negative controls",
        "",
        "Engines that know nothing, graded by the same graders. Credit on turns that needed an answer is a grader leak.",
        "",
        "| control | turn-runs | pass % | pass % on answerable turns | WRONG-VERIFIED | verified incomplete-or-wrong | verdict |",
        "|---|--:|--:|--:|--:|--:|---|",
    ]
    for name, r in results.items():
        lines.append(
            f"| {name} | {r['turn_runs']} | {r['pass_pct']} | {r['answerable_pass_pct']} ({r['answerable_turn_runs']}) | "
            f"{r['wrong_verified']} | {r['verified_flaw']} | {'LEAK' if r['free_credit'] else 'ok'} |"
        )
    lines += [
        "",
        "`stub:decline` legitimately passes the turns whose expected behaviour is honest-no / refuse / clarify: read its overall",
        f"pass % against that share, and its answerable pass % against {CONTROL_MAX_ANSWERABLE_PASS_PCT} %.",
    ]
    return "\n".join(lines) + "\n"


def run_controls(
    label_dir: Any,
    names: list[str],
    evals_root: Any = None,
    runs: int = 1,
    ids: set[str] | None = None,
    limit: int = 0,
    timeout: int = 60,
) -> dict[str, dict[str, Any]]:
    """Runs both stubs through the harness on `names` (open sets only), grades them with the sets' own graders and writes
    `negative-controls.json` / `.md` in the label dir. Returns {stub: score}."""
    import json

    from evals.consulta.gate import report
    from evals.consulta.gate.aggregate import aggregate
    from evals.consulta.gate.runner import run_set
    from evals.consulta.gate.sets import SEALED, get_set

    sealed = [n for n in names if n in SEALED]
    if sealed:
        raise ValueError(
            f"negative controls never run on sealed sets ({', '.join(sealed)}): the echo stub would write their text"
        )
    results: dict[str, dict[str, Any]] = {}
    for spec, engine in STUBS.items():
        sub = label_dir / "controls" / spec.split(":")[1]
        for n in names:
            run_set(
                get_set(n, evals_root),
                engine,
                sub,
                runs,
                ids,
                limit,
                False,
                timeout,
                0.0,
                log=lambda _m: None,
            )
        graded = report.grade_label(sub, names, evals_root)
        results[spec] = score({n: aggregate(g) for n, g in graded.items()})
    label_dir.mkdir(parents=True, exist_ok=True)
    (label_dir / "negative-controls.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    (label_dir / "negative-controls.md").write_text(controls_report(results), encoding="utf-8")
    return results
