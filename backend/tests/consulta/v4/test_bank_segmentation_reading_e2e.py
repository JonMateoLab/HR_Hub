"""Decision of the controller 2026-11-05 (quinta tanda, ISSUE-168): a name that lives in the segmentation columns is answered with the usual reading,
Segment Classification-NEW, then Client Designation H1, then Client Designation Sep, and declared with the designations as alternatives
(bank MM-09 / MM-22 asked instead). SYNTHETIC: «Orbit» is in the three columns with DIFFERENT figures; «Lumen» only in the designation H1."""

from __future__ import annotations

import re

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.agents.consulta.v4.ingress.normalize import normalize
from app.agents.consulta.v4.resolve.mentions import resolve
from app.api.state import AppState
from app.consulta import actions as ACT
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, mention, q1, s
from tests.synthetic import base_row, make_raw_book1

NEW, H1, SEP = "Segment Classification-NEW", "Client Designation H1 Official (Acc Edge/Edge Gov)", "Client Designation SepFY27 Review"
OK = ("verified", "verified_with_assumption")


@pytest.fixture()
def seg_tools(tmp_path) -> ConsultaTools:
    spec = [(NEW, "Orbit", H1, "Other", SEP, "Other", 300.0), (NEW, "Other", H1, "Orbit", SEP, "Other", 200.0),
            (NEW, "Other", H1, "Other", SEP, "Orbit", 100.0), (NEW, "Other", H1, "Lumen", SEP, "Other", 50.0)]
    rows = [base_row(**{"Sub-CG": f"S{i}", "Master Client Level 1 Name": f"C{i}", NEW: a, H1: b, SEP: c, "Revenue": r, "Revenue Plan": r})
            for i, (_n, a, _h, b, _s, c, r) in enumerate(spec)]
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw_book1(rows), "ab" * 32, "synthetic-seg.xlsx"))
    state = AppState(repo=repo, auto_book1=None, reports_dir=tmp_path / "r", tracking_db=tmp_path / "t.sqlite", conversations_db=tmp_path / "c.sqlite")
    return ConsultaTools(state, SessionRecorder(session_file=tmp_path / "s.jsonl", question_id="q", log_path=tmp_path / "l.jsonl"))


def _answer(eng, question):
    lex = eng.lexicon()
    m = next(x for x in resolve(normalize(question, lex), lex).mentions if x.type == "dim_value" and not x.weak)
    return ask(eng, question, q1(s(measures=[REV], perimeter=mention(m.id))))


def test_the_precedence_ranks_the_three_columns_in_order():
    from app.agents.consulta.v4.policy import policies as POL

    p = POL.clarify()["dimension_precedence"]
    assert p.index("Cluster") < p.index(NEW) < p.index(H1) < p.index(SEP) < p.index("Sub-Ind")


@pytest.mark.parametrize("q", ["Revenue de Orbit", "¿cómo va Orbit?", "dame el revenue de Orbit", "Orbit revenue"])
def test_a_name_in_the_segmentation_columns_is_answered_as_segment_classification_and_declared(seg_tools, q):
    r = _answer(make_engine(data_access(seg_tools)), q)
    assert r.meta["outcome"] in OK and r.meta["outcome"] != "clarify", r.answer_md
    assert "300,00 k$" in r.answer_md, r.answer_md  # the classification's own figure, not the designations' 200 / 100
    assert re.search(r"Leído como [^;]+Orbit; también existen? ", r.answer_md), r.answer_md


def test_the_designations_are_one_click_alternatives(seg_tools):
    r = _answer(make_engine(data_access(seg_tools)), "Revenue de Orbit")
    note = next(a for a in r.meta["assumptions"] if a.startswith("Leído como"))
    alts = ACT.v3_alternatives([note], [{"kind": "measure", "label": "Revenue"}])
    assert len(alts) == 2 and all("Orbit" in a["question"] for a in alts), alts


def test_a_name_in_one_designation_column_only_is_read_there(seg_tools):
    r = _answer(make_engine(data_access(seg_tools)), "Revenue de Lumen")
    assert r.meta["outcome"] in OK and "50,00 k$" in r.answer_md, r.answer_md
