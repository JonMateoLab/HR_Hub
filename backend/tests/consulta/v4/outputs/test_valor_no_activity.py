"""HN-5 in `valor` (ISSUE-033): an existing perimeter whose level sums are all 0 answers the 0 WITH the no-activity
sentence, never a bare «0,00 k$». Synthetic Book1 plus a client with rows but every measure at 0 (no activity) and a client
with Revenue 0 but Sales and plan (activity: the sentence would be false). The verifier must still pass the answer."""

from __future__ import annotations

import pathlib
import tempfile
from functools import lru_cache

from app.agents.consulta.v4.answer.doc import build_answer_doc
from app.agents.consulta.v4.outputs.view import exec_view
from app.agents.consulta.v4.policy.rules import data_rule
from tests.consulta.v4.exec_support import CLIENT, answer, flt, query, step


@lru_cache(maxsize=1)
def _repo():
    from app.ingest.pipeline import build_load
    from app.repo.parquet import ParquetRepository
    from tests.api.conftest import synthetic_book1_rows
    from tests.synthetic import base_row, make_raw_book1

    rows = synthetic_book1_rows()
    # Z: rows exist but every measure is 0 (no activity). Y: Revenue is 0 but Sales and plan are not (activity!).
    rows.append(base_row(**{"Sub-CG": "LS", "Master Client Level 1 Name": "CLIENT-Z", "Revenue": 0.0}))
    rows.append(
        base_row(
            **{"Sub-CG": "LS", "Master Client Level 1 Name": "CLIENT-Y", "Sales": 50.0, "Revenue Plan": 100.0}
        )
    )
    repo = ParquetRepository(pathlib.Path(tempfile.mkdtemp(prefix="v3noact")))
    repo.save_load(build_load(make_raw_book1(rows), "cd" * 32, "synthetic.xlsx"))
    return repo


REPO = _repo()
REV = {"key": "Revenue"}


def _plan(client: str):
    return query(step(measures=[REV], perimeter=flt(CLIENT, client)))


def _render(plan, period="Sep FY27"):
    from app.agents.consulta.v4.answer import render
    from app.agents.consulta.v4.verify import checks

    od, res = answer(REPO, plan)
    built = build_answer_doc(od, period_label=period)
    r = render.render_answer(built.doc, labels=built.labels, component_data=built.component_data)
    return od, res, r, built, checks


def test_zero_perimeter_with_rows_says_it_has_no_activity():
    od, res, r, _built, _checks = _render(_plan("CLIENT-Z"))
    assert [n.template for n in od.notes] == ["caveat.no_activity"]
    assert "0,00 k$" in r.answer_md
    assert "no tiene actividad en Sep FY27" in r.answer_md
    assert r.unbacked == []


def test_label_and_wording_share_one_predicate():
    from app.agents.consulta.v4.qpl import parse_turn_plan

    plan = _plan("CLIENT-Z")
    od, res = answer(REPO, plan)
    q = parse_turn_plan(plan)
    assert data_rule(q, res) == "HN-5"
    assert any(n.template == "caveat.no_activity" for n in od.notes)


def test_nonzero_perimeter_has_no_no_activity_sentence():
    od, res = answer(REPO, _plan("CLIENT-A"))
    assert od.notes == ()
    from app.agents.consulta.v4.qpl import parse_turn_plan

    assert data_rule(parse_turn_plan(_plan("CLIENT-A")), res) != "HN-5"


def test_verifier_passes_the_no_activity_answer():
    from app.agents.consulta.v4.qpl import ValidationContext, load_catalog, parse_turn_plan

    plan = _plan("CLIENT-Z")
    od, res, r, built, checks = _render(plan)
    v = checks.VerifyInput(
        plan=parse_turn_plan(plan), ctx=ValidationContext(), exec=exec_view(res, {res.shown[-1]: od}),
        doc=built.doc, rendered=checks.Rendered(r.answer_md, {c["id"]: c for c in r.components}),
        catalog=load_catalog(),
    )  # fmt: skip
    hard = [f for f in checks.run_checks(v) if f.kind == "fail" and f.code != "provenance_not_provided"]
    assert hard == [], [(f.check, f.code) for f in hard]


def test_revenue_zero_with_other_activity_is_not_reported_as_no_activity():
    """A client with Revenue 0 but Sales / plan HAS activity: «no tiene actividad» would be a false verified statement."""
    od, res, r, _b, _c = _render(_plan("CLIENT-Y"))
    assert "0,00 k$" in r.answer_md
    assert "no tiene actividad" not in r.answer_md
    assert [n.template for n in od.notes] == ["caveat.zero_measure"]
    assert "no tiene Revenue en Sep FY27" in r.answer_md
    from app.agents.consulta.v4.qpl import parse_turn_plan

    assert data_rule(parse_turn_plan(_plan("CLIENT-Y")), res) == "HN-5"  # still an honest zero, same label
