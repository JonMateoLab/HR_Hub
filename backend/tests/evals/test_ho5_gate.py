"""ho-s5 (hold-out grader), gate: grader versions reach the manifest and the compare, and the S-4 note says what it sums."""

from __future__ import annotations

from pathlib import Path

from evals.consulta.gate import aggregate as agg
from evals.consulta.gate import provenance, report, thresholds
from evals.consulta.gate.sets import Bank, Golden, Qset2, get_set, grader_files
from tests.evals.test_gate import g


# --------------------------------------------------------------------------------- 6. grader versions
def test_bank_and_golden_manifests_carry_their_grader_version():
    for es, prefix in ((Bank(), "bank-"), (Golden(), "golden-")):
        v = provenance.grader_version(grader_files(es), provenance._module_of(es))
        assert v and v.startswith(prefix) and "@" in v and not v.startswith("unversioned")


def test_a_set_built_fresh_for_the_manifest_still_reads_the_grader_version(evals_root: Path):
    # the manifest builds NEW set objects, whose grader had never been loaded: it used to read `unversioned`
    p = evals_root / "qset2" / "grade_qset2.py"
    p.write_text('GRADER_VERSION = "qset2-test.7"\n' + p.read_text())
    es = get_set("qset2-holdout", evals_root)
    assert isinstance(es, Qset2) and es._grader is None
    assert provenance.grader_version(grader_files(es), provenance._module_of(es)).startswith("qset2-test.7@")


def test_a_grader_without_a_version_stays_unversioned_and_a_broken_one_does_not_stop_the_report(
    evals_root: Path,
):
    es = get_set("qset2-holdout", evals_root)
    assert provenance.grader_version(grader_files(es), provenance._module_of(es)).startswith("unversioned@")
    (evals_root / "qset2" / "grade_qset2.py").write_text("raise RuntimeError('boom')")
    assert provenance._module_of(get_set("qset2-holdout", evals_root)) is None


def test_compare_flags_sets_graded_with_different_grader_versions():
    a = {"grader_version": {"bank": "bank-1@aaa", "qset3": "qset3-1@ccc"}}
    b = {"grader_version": {"bank": "bank-2@bbb", "qset3": "qset3-1@ccc"}}
    assert report.grader_mismatch(a, b) == {"bank": ["bank-1@aaa", "bank-2@bbb"]}
    # the sha is part of the version: an edited grader that kept its version string is still a mismatch
    assert report.grader_mismatch(a, {"grader_version": {"bank": "bank-1@zzz", "qset3": "qset3-1@ccc"}}) == {
        "bank": ["bank-1@aaa", "bank-1@zzz"]
    }
    assert report.grader_mismatch(a, a) == {}
    # an old report with no versions at all is not comparable either
    assert set(report.grader_mismatch({}, b)) == {"bank", "qset3"}


def test_compare_markdown_warns_before_any_delta():
    gate = {"verdict": "NOT MET", "failed": [], "not_measured": [], "checks": []}
    c = {"A": "a", "B": "b", "profile": "promotion", "rows": {}, "paired": {}, "paired_pooled": None, "gate_A": gate, "gate_B": gate,
         "grader_mismatch": {"bank": ["bank-1@aaa", "bank-2@bbb"]}}  # fmt: skip
    md = report.render_compare_md(c)
    assert "DIFFERENT grader versions" in md and "`bank-1@aaa` | `bank-2@bbb`" in md
    assert md.index("DIFFERENT grader versions") < md.index("ADR-0038 promotion gate")
    assert "DIFFERENT grader versions" not in report.render_compare_md({**c, "grader_mismatch": {}})


# --------------------------------------------------------------------------------- 5. S-4 note
def test_s4_names_the_sets_it_sums_and_says_so():
    w = {
        "qset2-holdout": agg.aggregate([g("a", invented_figures=1), g("b", invented_figures=0)]),
        "qset3": agg.aggregate([g("c", invented_figures=2)]),
        "golden": agg.aggregate([g("d")]),  # its grader does not measure it
    }
    ev = thresholds.evaluate(w, "promotion")
    s4 = next(c for c in ev["checks"] if c["id"] == "S-4")
    assert s4["value"] == 3 and s4["status"] == "fail"  # 1 (qset2-holdout) + 2 (qset3)
    assert "qset2-holdout 1" in s4["note"] and "qset3 2" in s4["note"]
    assert "golden" not in s4["note"] and "qset3 only" not in s4["note"]


def test_s4_is_not_measured_when_no_grader_measures_it():
    ev = thresholds.evaluate({"golden": agg.aggregate([g("d")])}, "promotion")
    s4 = next(c for c in ev["checks"] if c["id"] == "S-4")
    assert s4["value"] is None and s4["status"] != "pass"
