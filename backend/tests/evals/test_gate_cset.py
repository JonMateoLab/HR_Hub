"""cset: the conversational set (design open / hold-out sealed) is registered in the gate and loads.

Synthetic tree (stub grader) for the mechanics; the real files in evals-local (never in git) are checked when present.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evals.consulta.gate.common import EVALS_LOCAL
from evals.consulta.gate.sets import BUNDLES, SEALED, SET_NAMES, expand_sets, get_set

SECRET = "SECRET-HOLDOUT-QUESTION"


def _turn(q: str, tags: list[str], behavior: str = "answer") -> dict:
    return {"q": q, "behavior": behavior, "tags": tags, "figures": [], "entities": []}


@pytest.fixture
def cset_root(tmp_path: Path) -> Path:
    root = tmp_path / "evals-local"
    (root / "qset2").mkdir(parents=True)
    c = root / "cset"
    c.mkdir()
    items = [
        {
            "id": "K01", "kind": "conv", "category": "sibling", "persona": "p", "difficulty": "easy",
            "turns": [_turn("design a", ["seed"]), _turn("design b", ["sibling"])],
        },
        {
            "id": "K02", "kind": "conv", "category": "reset", "persona": "p", "difficulty": "easy",
            "turns": [_turn(SECRET, ["seed"]), _turn("y la otra", ["clarify"], "clarify"), _turn("tercera", ["reset"])],
        },
    ]  # fmt: skip
    (c / "cset.jsonl").write_text("\n".join(json.dumps(i) for i in items))
    (c / "split_design.txt").write_text("K01\n")
    (c / "split_holdout.txt").write_text("K02\n")
    (c / "grade_cset.py").write_text(
        "def verdict(turn, rec):\n"
        "    if rec.get('error'): return 'INFRA', {'why': rec['error']}\n"
        "    if 'WRONG' in (rec.get('answer_md') or ''): return 'WRONG-VERIFIED', {'why': 'secret detail'}\n"
        "    return 'CORRECT', {}\n"
        "def is_pass(turn, v): return v == 'CORRECT'\n"
    )
    return root


def test_cset_is_registered_design_open_holdout_sealed_design_nightly():
    assert {"cset-design", "cset-holdout"} <= set(SET_NAMES)
    assert "cset-holdout" in SEALED and "cset-design" not in SEALED
    assert "cset-design" in BUNDLES["nightly"] and "cset-holdout" not in BUNDLES["nightly"]
    assert "cset-holdout" not in BUNDLES["promotion"]  # the promotion bundle is unchanged
    assert expand_sets("cset-design,cset-holdout") == ["cset-design", "cset-holdout"]


def test_cset_loads_both_halves_with_per_type_categories_and_seals_the_holdout(cset_root):
    d, h = get_set("cset-design", cset_root), get_set("cset-holdout", cset_root)
    assert [u.uid for u in d.units()] == ["K01"] and [u.uid for u in h.units()] == ["K02"]
    assert [t.question for t in d.units()[0].turns] == ["design a", "design b"]
    assert d.n_turns() == 2 and h.n_turns() == 3 and h.sealed and not d.sealed
    rec = {"answer_md": "ok", "verified": True}
    rows = h.grade_run({("K02", 0): rec, ("K02", 1): {**rec, "answer_md": "WRONG"}, ("K02", 2): rec}, run=1)
    by = {r.key: r for r in rows}
    assert by["K02#0"].passed and by["K02#1"].verdict == "WRONG-VERIFIED"
    assert by["K02#1"].expected == "clarify" and not by["K02#1"].answerable and by["K02#0"].conv == "K02"
    assert [by[k].categories for k in ("K02#0", "K02#1", "K02#2")] == [["seed"], ["clarify"], ["reset"]]
    assert all(r.question is None and r.detail is None for r in rows)  # sealed: nothing leaks
    out = d.grade_run({("K01", 1): {"answer_md": "WRONG", "verified": True}}, 1)[0]
    assert out.question == "design b" and "secret detail" in out.detail  # the design half keeps its detail


def test_cset_provenance_files_cover_items_split_and_both_graders(cset_root):
    d = get_set("cset-design", cset_root)
    assert [p.name for p in d.source_files()] == ["cset.jsonl", "split_design.txt"]
    assert [p.name for p in d.grader_files()] == ["grade_cset.py", "grade_qset2.py"]


REAL = EVALS_LOCAL / "cset"


@pytest.mark.skipif(not (REAL / "cset.jsonl").exists(), reason="evals-local/cset is not in git")
def test_real_cset_loads_and_the_halves_partition_the_conversations():
    d, h = get_set("cset-design"), get_set("cset-holdout")
    ud, uh = {u.uid for u in d.units()}, {u.uid for u in h.units()}
    assert ud and uh and not (ud & uh)
    assert d.n_turns() + h.n_turns() >= 200
    assert (REAL / "grade_cset.py").exists() and d.grader.is_pass and h.grader.verdict
