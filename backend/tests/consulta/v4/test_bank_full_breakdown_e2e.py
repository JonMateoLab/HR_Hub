"""Decision of the controller 2026-11-05 (quinta tanda, ISSUE-170): a breakdown («¿y por cluster?», «desglose por X») shows ALL rows when its dimension has 15
or fewer values; above that, the top 5 and «el resto suma X». Only an UNLIMITED breakdown: a ranking with a stated or implied N («los peores»,
«top») keeps its cut. SYNTHETIC close: Sub-CG has 8 values (Grp1..Grp8), Cluster has 20 (Cl01..Cl20)."""

from __future__ import annotations

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.consulta.v4.e2e_support import REV, ask, data_access, make_engine, q1, s
from tests.synthetic import base_row, make_raw_book1

OK = ("verified", "verified_with_assumption")


@pytest.fixture()
def brk_tools(tmp_path) -> ConsultaTools:
    rows = [base_row(**{"Sub-CG": f"Grp{i % 8 + 1}", "Cluster": f"Cl{i + 1:02d}", "Master Client Level 1 Name": f"Cli{i}",
                        "Revenue": 100.0 + i, "Revenue Plan": 100.0}) for i in range(20)]
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(build_load(make_raw_book1(rows), "cd" * 32, "synthetic-brk.xlsx"))
    state = AppState(repo=repo, auto_book1=None, reports_dir=tmp_path / "r", tracking_db=tmp_path / "t.sqlite", conversations_db=tmp_path / "c.sqlite")
    return ConsultaTools(state, SessionRecorder(session_file=tmp_path / "s.jsonl", question_id="q", log_path=tmp_path / "l.jsonl"))


def _rows(text: str, prefix: str) -> int:
    return sum(1 for ln in text.splitlines() if ln.startswith(f"- {prefix}"))


def _split(tools, q, dim, **kw):
    return ask(make_engine(data_access(tools)), q, q1(s("ranking", measures=[REV], group_by=[{"kind": "dim", "name": dim}], **kw)))


@pytest.mark.parametrize("q", ["Revenue por Sub-CG", "Dime el Revenue por Sub-CG", "Revenue por Sub-CG, por favor", "¿Cuál es el Revenue por Sub-CG?"])
def test_a_small_dimension_split_shows_every_row(brk_tools, q):
    r = _split(brk_tools, q, "Sub-CG")
    assert r.meta["outcome"] in OK, r.answer_md
    assert _rows(r.answer_md, "Grp") == 8 and "Muestro" not in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["Revenue por cluster", "Dime el Revenue por cluster"])
def test_a_big_dimension_split_keeps_the_top_five_and_the_rest(brk_tools, q):
    r = _split(brk_tools, q, "Cluster")
    assert _rows(r.answer_md, "Cl") == 5 and "Muestro 5 de 20" in r.answer_md and "el resto suma" in r.answer_md, r.answer_md


@pytest.mark.parametrize("q", ["Los peores Sub-CG en Revenue", "top Sub-CG por Revenue", "el mejor Sub-CG por Revenue", "los 3 Sub-CG por Revenue"])
def test_a_ranking_with_an_implied_n_keeps_its_cut(brk_tools, q):
    r = _split(brk_tools, q, "Sub-CG")
    assert _rows(r.answer_md, "Grp") < 8, r.answer_md
