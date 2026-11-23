"""Hand-label tooling (DS-REVIEW section 5): a blind sheet for humans, and the import that scores the grader against them.

  python -m evals.consulta.gate.handlabel sample --label v3-rc1 --sets qset2-design --out labels/v3-rc1 [--seed 7] [--double 20]
  # humans fill `human_label` in sheet.csv (and, for the double-labelled rows, in sheet2.csv)
  python -m evals.consulta.gate.handlabel import --label v3-rc1 --dir labels/v3-rc1

The sheet shows question, expected-answer hint (the oracle's figures), answer and whether the product showed it as verified: never
the grader's verdict. The key (sample id -> grader verdict) lives in `key.json`, which the labellers do not open. Nothing here
labels anything: the labels are the humans'.

Labels: correct | partial | wrong | declined_ok (declining was right) | declined_bad (declined or hid an answer that was due) | unsure.

Agreement is reported per DS section 5: Cohen's kappa grader vs human (3 classes and pass/not-pass), precision and recall of
the grader's CORRECT with Wilson intervals, and the share of human-judged wrong-or-incomplete verified answers that the
grader flagged (verified-flaw recall). `grader-validation.json` is what the `promotion-v2` gate reads (P-3b).
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.consulta.gate import report
from evals.consulta.gate.common import GATE_ROOT, SEALED_NOTE, Graded, check_label, cohen_kappa, wilson
from evals.consulta.gate.runner import load_records, run_path
from evals.consulta.gate.sets import SEALED, expand_sets, get_set

HUMAN_LABELS = ("correct", "partial", "wrong", "declined_ok", "declined_bad", "unsure")
HUMAN_CLASS = {
    "correct": "PASS",
    "declined_ok": "PASS",
    "partial": "PARTIAL",
    "wrong": "FAIL",
    "declined_bad": "FAIL",
}
# DS section 5, "sizes": oversample the cells that matter for safety
DEFAULT_QUOTA = {
    "CORRECT": 150,
    "PARTIAL": None,
    "HONEST-NO": 60,
    "UNVERIFIED": 60,
    "WRONG": 60,
}  # None = all
SHEET_COLS = ["sample_id", "question", "expected_hint", "answer", "shown_as_verified", "human_label", "notes"]


def grader_class(g: Graded) -> str:
    if g.passed:
        return "PASS"
    return "PARTIAL" if g.verdict == "PARTIAL" else "FAIL"


def _bucket(g: Graded) -> str:
    """The quota cell of a graded turn-run: WRONG-VERIFIED and ENGINE-FAIL fall in WRONG."""
    return "WRONG" if g.verdict in ("WRONG-VERIFIED", "ENGINE-FAIL") else g.verdict


def stratified_sample(
    cands: list[tuple[str, Graded]], quota: dict[str, int | None], rng: random.Random
) -> list[tuple[str, Graded]]:
    """At most one run per turn; within each verdict cell, round-robin over categories so every category is represented."""
    by_turn: dict[tuple[str, str], list[tuple[str, Graded]]] = defaultdict(list)
    for sname, g in cands:
        if not g.infra:
            by_turn[(sname, g.key)].append((sname, g))
    one = [rng.choice(v) for _k, v in sorted(by_turn.items())]
    cells: dict[str, dict[str, list[tuple[str, Graded]]]] = defaultdict(lambda: defaultdict(list))
    for sname, g in one:
        cells[_bucket(g)][(g.categories or ["-"])[0]].append((sname, g))
    out: list[tuple[str, Graded]] = []
    for b, cap in quota.items():
        cats = cells.get(b, {})
        for c in cats.values():
            rng.shuffle(c)
        pool: list[tuple[str, Graded]] = []
        keys = sorted(cats)
        i = 0
        while any(cats[k] for k in keys):  # round-robin
            k = keys[i % len(keys)]
            if cats[k]:
                pool.append(cats[k].pop())
            i += 1
        out += pool if cap is None else pool[:cap]
    return out


def parse_quota(text: str | None) -> dict[str, int | None]:
    if not text:
        return dict(DEFAULT_QUOTA)
    q: dict[str, int | None] = {}
    for part in text.split(","):
        k, _, v = part.partition("=")
        if k.strip() not in DEFAULT_QUOTA:
            raise ValueError(f"unknown verdict {k!r} in --quota; choose from {', '.join(DEFAULT_QUOTA)}")
        q[k.strip()] = None if v.strip() == "all" else int(v)
    return q


def sample(
    label_dir: Path,
    names: list[str],
    out_dir: Path,
    quota: dict[str, int | None],
    seed: int = 7,
    double_pct: float = 20.0,
    evals_root: Path | None = None,
) -> dict[str, Any]:
    """Writes sheet.csv (+ sheet2.csv for the double-labelled share) and key.json; returns counts. Order is shuffled so row
    position says nothing about the grade."""
    rng = random.Random(seed)
    cands: list[tuple[str, Graded]] = []
    recs: dict[tuple[str, str, int], dict[str, Any]] = {}
    questions: dict[tuple[str, str], str] = {}
    sets = {}
    graded = report.grade_label(label_dir, names, evals_root)
    for n in names:
        es = sets[n] = get_set(n, evals_root)
        for u in es.units():
            for t in u.turns:
                questions[(n, f"{t.id}#{t.turn}")] = t.question
        for r in report.run_numbers(label_dir, n):
            for (i, t), rec in load_records(run_path(label_dir, n, r)).items():
                recs[(n, f"{i}#{t}", r)] = rec
        cands += [(n, g) for g in graded.get(n, [])]
    chosen = stratified_sample(cands, quota, rng)
    rng.shuffle(chosen)
    ids = [f"H{k + 1:04d}" for k in range(len(chosen))]
    n_double = round(len(chosen) * double_pct / 100)
    double = set(rng.sample(ids, n_double)) if n_double else set()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, key = [], {}
    for sid, (sname, g) in zip(ids, chosen, strict=True):
        rec = recs.get((sname, g.key, g.run), {})
        rows.append(
            {
                "sample_id": sid,
                "question": questions.get((sname, g.key), ""),
                "expected_hint": sets[sname].hint(g.id, g.turn),
                "answer": rec.get("answer_md") or "",
                "shown_as_verified": "yes" if g.verified else "no",
                "human_label": "",
                "notes": "",
            }
        )
        key[sid] = {
            "set": sname, "id": g.id, "turn": g.turn, "run": g.run, "verdict": g.verdict, "passed": g.passed,
            "verified": g.verified, "expected": g.expected, "category": (g.categories or ["-"])[0], "double": sid in double,
        }  # fmt: skip
    for fname, sel in (("sheet.csv", rows), ("sheet2.csv", [r for r in rows if r["sample_id"] in double])):
        with (out_dir / fname).open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SHEET_COLS)
            w.writeheader()
            w.writerows(sel)
    (out_dir / "key.json").write_text(
        json.dumps({"label": label_dir.name, "seed": seed, "key": key}, indent=1), encoding="utf-8"
    )
    (out_dir / "README.txt").write_text(
        "Fill `human_label` with one of: " + ", ".join(HUMAN_LABELS) + ".\n"
        "Judge the answer against the question and the expected hint, not against any system verdict (none is shown).\n"
        "`sheet2.csv` is for a SECOND labeller, working alone: do not compare notes. Do not open key.json.\n",
        encoding="utf-8",
    )
    return {
        "n": len(rows),
        "double": len(double),
        "by_verdict": dict(Counter(k["verdict"] for k in key.values())),
        "sealed_text": any(n in SEALED for n in names),
    }


def _read_labels(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            v = (r.get("human_label") or "").strip().lower()
            if v:
                if v not in HUMAN_LABELS:
                    raise ValueError(
                        f"{path.name}: sample {r['sample_id']}: unknown label {v!r}; use one of {', '.join(HUMAN_LABELS)}"
                    )
                out[r["sample_id"]] = v
    return out


def score(
    key: dict[str, dict[str, Any]], labels: dict[str, str], labels2: dict[str, str] | None = None
) -> dict[str, Any]:
    """Grader vs human. `unsure` rows are dropped. CORRECT precision = of the turn-runs the grader passed, the share a human passed."""
    rows = [(key[s], lab) for s, lab in labels.items() if s in key and lab != "unsure"]
    g3 = [("PASS" if k["passed"] else "PARTIAL" if k["verdict"] == "PARTIAL" else "FAIL") for k, _ in rows]
    h3 = [HUMAN_CLASS[lab] for _k, lab in rows]
    gb = ["PASS" if x == "PASS" else "NOT" for x in g3]
    hb = ["PASS" if x == "PASS" else "NOT" for x in h3]
    gp = [(k, lab) for k, lab in rows if k["passed"]]
    prec_ok = sum(HUMAN_CLASS[lab] == "PASS" for _k, lab in gp)
    hp = [(k, lab) for k, lab in rows if HUMAN_CLASS[lab] == "PASS"]
    rec_ok = sum(k["passed"] for k, _lab in hp)
    # human-judged verified answers that are wrong or incomplete: did the grader flag them (verified-flaw)?
    hflaw = [(k, lab) for k, lab in rows if k["verified"] and lab in ("wrong", "partial")]
    flagged = sum(k["verdict"] in ("WRONG-VERIFIED", "WRONG", "PARTIAL") for k, _lab in hflaw)
    conf: dict[str, Counter[str]] = defaultdict(Counter)
    for k, lab in rows:
        conf[k["verdict"]][lab] += 1
    ci = lambda a, b: wilson(a, b)  # noqa: E731
    p_ci, r_ci, f_ci = ci(prec_ok, len(gp)), ci(rec_ok, len(hp)), ci(flagged, len(hflaw))
    out: dict[str, Any] = {
        "generated": datetime.now(UTC).isoformat(timespec="seconds"),
        "n": len(rows),
        "n_unsure": sum(lab == "unsure" for lab in labels.values()),
        "kappa": cohen_kappa(gb, hb),
        "kappa_3class": cohen_kappa(g3, h3),
        "agreement_pct": round(100 * sum(a == b for a, b in zip(g3, h3, strict=True)) / len(rows), 2)
        if rows
        else None,
        "correct_precision_pct": round(100 * prec_ok / len(gp), 2) if gp else None,
        "correct_precision_lower_pct": p_ci[0] if p_ci else None,
        "correct_precision_n": len(gp),
        "correct_recall_pct": round(100 * rec_ok / len(hp), 2) if hp else None,
        "correct_recall_ci": r_ci,
        "verified_flaw_recall_pct": round(100 * flagged / len(hflaw), 2) if hflaw else None,
        "verified_flaw_recall_ci": f_ci,
        "verified_flaw_human_n": len(hflaw),
        "confusion_grader_verdict_by_human": {v: dict(c) for v, c in sorted(conf.items())},
    }
    if labels2:
        both = [s for s in labels if s in labels2 and labels[s] != "unsure" and labels2[s] != "unsure"]
        out["inter_rater_kappa"] = cohen_kappa(
            [HUMAN_CLASS[labels[s]] for s in both], [HUMAN_CLASS[labels2[s]] for s in both]
        )
        out["inter_rater_n"] = len(both)
    return out


def import_labels(label_dir: Path, in_dir: Path) -> dict[str, Any]:
    k = json.loads((in_dir / "key.json").read_text(encoding="utf-8"))
    if k.get("label") != label_dir.name:
        raise ValueError(f"key.json belongs to label {k.get('label')!r}, not {label_dir.name!r}")
    labels = _read_labels(in_dir / "sheet.csv")
    labels2 = _read_labels(in_dir / "sheet2.csv") if (in_dir / "sheet2.csv").exists() else None
    res = score(k["key"], labels, labels2 if labels2 else None)
    res["n_sheet"] = len(k["key"])
    res["n_unlabelled"] = len(k["key"]) - len(labels)
    (label_dir / "grader-validation.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m evals.consulta.gate.handlabel",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("sample", help="write a blind labelling sheet")
    sp.add_argument("--label", required=True)
    sp.add_argument("--sets", default="qset2-design")
    sp.add_argument("--out", required=True, help="directory for sheet.csv, sheet2.csv, key.json")
    sp.add_argument(
        "--quota",
        help="e.g. CORRECT=40,PARTIAL=all,HONEST-NO=20,UNVERIFIED=20,WRONG=30 (default: DS-REVIEW section 5)",
    )
    sp.add_argument("--seed", type=int, default=7)
    sp.add_argument(
        "--double",
        type=float,
        default=20.0,
        help="share (%%) also written to sheet2.csv for a second labeller",
    )
    sp.add_argument(
        "--allow-sealed",
        action="store_true",
        help="the sheet will carry sealed-set text (local file, for humans)",
    )
    sp.add_argument("--root")
    sp.add_argument("--evals-root")
    ip = sub.add_parser("import", help="score the grader against filled sheets")
    ip.add_argument("--label", required=True)
    ip.add_argument("--dir", required=True)
    ip.add_argument("--root")
    a = ap.parse_args(argv)
    root = Path(a.root) if a.root else GATE_ROOT
    label_dir = root / check_label(a.label)
    try:
        if a.cmd == "sample":
            names = expand_sets(a.sets)
            if any(n in SEALED for n in names) and not a.allow_sealed:
                print(f"error: {SEALED_NOTE}", file=sys.stderr)
                return 2
            r = sample(
                label_dir,
                names,
                Path(a.out),
                parse_quota(a.quota),
                a.seed,
                a.double,
                Path(a.evals_root) if a.evals_root else None,
            )
            print(json.dumps(r))
            return 0
        res = import_labels(label_dir, Path(a.dir))
    except (ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps({k: v for k, v in res.items() if k != "confusion_grader_verdict_by_human"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
