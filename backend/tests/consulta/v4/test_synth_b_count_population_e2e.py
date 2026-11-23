"""ISSUE-065 (P4): «4 de 15 clientes» had 14 in /api/missing-rev. The count's population is STATED («clientes con Missing
Revenues») and is the clients that have the thing counted: the no-client bucket «0» (a row of Missing Revenues with 0,00)
is not one, and the answer says what it left out. Synthetic close with a «0» client row added."""

from __future__ import annotations

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.api.conftest import synthetic_book1_rows
from tests.consulta.v4.e2e_support import ask, data_access, make_engine, q1, s
from tests.synthetic import base_row, make_raw_book1

CLIENT = "Master Client Level 1 Name"
OK = ("verified", "verified_with_assumption")


@pytest.fixture()
def tools0(tmp_path):
    rows = synthetic_book1_rows()
    rows.append(base_row(B="Missing Revenues", **{"Sub-CG": "LS", "Sub-Ind": "LS", CLIENT: "0", "Service Group": "CON",
                         "Missing Revenues": 0.0, "Missing CCI": 0.0, "Quarter": "0", "Month": "0"}))  # fmt: skip
    load = build_load(make_raw_book1(rows), "ab" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    state = AppState(repo=repo, auto_book1=None, reports_dir=tmp_path / "reports", tracking_db=tmp_path / "t.sqlite",
                     conversations_db=tmp_path / "c.sqlite")  # fmt: skip
    return ConsultaTools(state, SessionRecorder(session_file=tmp_path / "s.jsonl", question_id="q", log_path=tmp_path / "l.jsonl"))


def _count(tools, threshold_id="n1"):
    eng = make_engine(data_access(tools))
    plan = q1(s("conteo", population={"kind": "dim", "name": CLIENT},
                condition={"op": "cmp", "measure": {"key": "Missing Revenues"}, "cmp": ">", "threshold": {"number": threshold_id}}))
    return ask(eng, "¿Cuántos clientes con missing rev > 100?", plan)


def test_the_population_is_stated_and_the_no_client_bucket_is_not_a_client(tools0):
    r = _count(tools0)
    assert r.meta["outcome"] in OK, r.answer_md
    head = r.answer_md.splitlines()[0]
    assert head.startswith("1 de 1 clientes con Missing Revenues cumplen"), head  # not «1 de 2»: «0» is not a client
    assert "sin cliente" in r.answer_md.lower() and "«0»" in r.answer_md  # the answer says what it left out
