"""Synthetic users (2026-11-04), ISSUE-064: a sign count must agree with what is DISPLAYED. A client whose deviation is
-0,0005 k$ shows «0,00» and is not negative; the answer says how many such clients were left out of the count, and the
rows are not printed twice.

Invented close: the synthetic Book1 plus, in Sub-CG LS, one client under plan by 0,0005 k$ (plan 0, revenue -0,0005:
its % is n/s), one clearly under plan and one over."""

from __future__ import annotations

import pathlib
import tempfile
from functools import lru_cache

import pytest

from app.agents.consulta.v2.adapter import EngineDataAccess
from app.agents.consulta.v4.cache.store import CacheStore, MemoryBackend
from app.agents.consulta.v4.pipeline import V3Engine
from app.agents.consulta.v4.translate.backends import ReplayTranslator
from tests.consulta.v4.e2e_support import CLIENT, REV, REV_PLAN_ABS, REV_PLAN_PCT, ask, mention, q1, s
from tests.consulta.v4.test_wpi_list_ops_e2e import follow
from tests.synthetic import base_row

OK = ("verified", "verified_with_assumption")
DUST, NEG, POS = "CLIENT-DUST", "CLIENT-NEG", "CLIENT-POS"


def _row(client, rev, plan):
    return base_row(**{
        "Sub-CG": "LS", "Sub-Ind": "LS", "Cluster": "CL-LS", "MM-Cluster": "MM-LS", "Segment": "MM-PRD",
        "Segment Classification-NEW": "Accenture Edge", "Master Client Level 1 Name": client,
        "Master Client Level 1#": f"X-{client}", "Revenue": rev, "Revenue Plan": plan, "Revenue B/(W) Plan": rev - plan,
        "Revenue B/(W) Plan Operations": rev - plan,
    })  # fmt: skip


@lru_cache(maxsize=1)
def _repo():
    from app.ingest.pipeline import build_load
    from app.repo.parquet import ParquetRepository
    from tests.api.conftest import synthetic_book1_rows
    from tests.synthetic import make_raw_book1

    rows = [*synthetic_book1_rows(), _row(DUST, -0.0005, 0.0), _row(NEG, 40.0, 100.0), _row(POS, 90.0, 50.0)]
    repo = ParquetRepository(pathlib.Path(tempfile.mkdtemp(prefix="v4zero")))
    repo.save_load(build_load(make_raw_book1(rows), "cd" * 32, "synthetic-zero.xlsx"))
    return repo


def _tools(tmp_path):
    from app.agents.consulta.session import SessionRecorder
    from app.agents.consulta.tools import ConsultaTools
    from app.api.state import AppState

    state = AppState(repo=_repo(), auto_book1=None, reports_dir=tmp_path / "reports", tracking_db=tmp_path / "t.sqlite",
                     conversations_db=tmp_path / "c.sqlite")  # fmt: skip
    rec = SessionRecorder(
        session_file=tmp_path / "s.jsonl", question_id="q-zero", log_path=tmp_path / "log.jsonl"
    )
    return ConsultaTools(state, rec)


def _engine(tools):
    return V3Engine(EngineDataAccess(tools), ReplayTranslator(None), CacheStore(MemoryBackend()), None)


@pytest.fixture()
def listed_ls(tmp_path):
    eng = _engine(_tools(tmp_path))
    r = ask(eng, "Revenue de Life Sciences frente al plan por cliente", q1(s(
        "ranking", measures=[REV, REV_PLAN_ABS, REV_PLAN_PCT], group_by=[{"kind": "dim", "name": CLIENT}],
        perimeter=mention("m2"), order={"by": REV_PLAN_ABS, "dir": "asc"},
    )))  # fmt: skip
    assert r.meta["outcome"] in OK, r.answer_md
    return eng, r


def _body(md: str) -> str:
    return md.split("*Perímetro")[0].split("*Clientes")[0]


def test_a_count_of_negatives_leaves_out_the_client_that_shows_zero_and_says_so(listed_ls):
    assert DUST in listed_ls[1].answer_md and "0,00" in listed_ls[1].answer_md
    r = follow(listed_ls, "¿cuántos están en negativo?")
    assert "3 de 5" in r.answer_md and NEG in r.answer_md, r.answer_md
    assert "1 cliente en 0,00 no cuenta" in r.answer_md, r.answer_md


def test_keeping_only_the_negatives_drops_the_zero_client_and_says_so(listed_ls):
    r = follow(listed_ls, "quédate solo con los negativos")
    rows = [ln for ln in _body(r.answer_md).splitlines() if ln.startswith("- ")]
    assert any(NEG in ln for ln in rows) and not any(DUST in ln for ln in rows), r.answer_md
    assert r.answer_md.startswith("3 de 5 clientes cumplen"), r.answer_md
    assert "1 cliente en 0,00 no cuenta" in r.answer_md, r.answer_md


def test_the_positives_do_not_count_the_zero_client_either(listed_ls):
    r = follow(listed_ls, "¿cuántos están en positivo?")
    assert "1 de 5" in r.answer_md and "1 cliente en 0,00 no cuenta" in r.answer_md, r.answer_md


def test_no_note_when_nobody_rounds_to_zero(tools):
    eng = _engine(tools)
    r = ask(eng, "los clientes frente al plan", q1(s("ranking", measures=[REV, REV_PLAN_ABS],
                                                    group_by=[{"kind": "dim", "name": CLIENT}],
                                                    order={"by": REV_PLAN_ABS, "dir": "asc"})))  # fmt: skip
    r2 = follow((eng, r), "¿cuántos están en negativo?")
    assert "no cuenta" not in r2.answer_md


def test_an_n_s_percentage_stays_in_its_row_and_is_not_a_second_line(listed_ls):
    lines = [ln for ln in _body(listed_ls[1].answer_md).splitlines() if DUST in ln]
    assert len(lines) == 1 and "n/s" in lines[0], listed_ls[1].answer_md
