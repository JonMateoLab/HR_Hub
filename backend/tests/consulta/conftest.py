"""Consulta fixtures. SYNTHETIC: invented labels/numbers (tests.api.conftest.synthetic_book1_rows); the `data`
fixtures use the real load of ../sources and skip with an explicit reason when it is missing.

TRACE: TDS §9 (unit lane synthetic, data lane real)
"""

from __future__ import annotations

import shutil

import pytest

from app.agents.consulta.session import SessionRecorder
from app.agents.consulta.tools import ConsultaTools
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.api.conftest import synthetic_book1_rows
from tests.synthetic import make_raw_book1


@pytest.fixture()
def synthetic_state(tmp_path) -> AppState:
    load = build_load(make_raw_book1(synthetic_book1_rows()), "ab" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    return AppState(
        repo=repo,
        auto_book1=None,
        reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "c.sqlite",
    )


@pytest.fixture()
def tools(synthetic_state, tmp_path) -> ConsultaTools:
    rec = SessionRecorder(
        session_file=tmp_path / "session.jsonl", question_id="q-test", log_path=tmp_path / "log.jsonl"
    )
    return ConsultaTools(synthetic_state, rec)


@pytest.fixture(scope="session")
def real_tools(real_repo, tmp_path_factory):
    d = tmp_path_factory.mktemp("consulta")
    state = AppState(
        repo=real_repo,
        auto_book1=None,
        reports_dir=d / "reports",
        tracking_db=d / "t.sqlite",
        conversations_db=d / "c.sqlite",
    )
    # the reconciliation report is part of the session once and for all: every test sees the same lens alerts, whatever
    # the order (the lens cache key also carries the report identity, so a later copy rebuilds consistently)
    from app.paths import REPORTS_DIR

    state.reports_dir.mkdir(parents=True, exist_ok=True)
    if (REPORTS_DIR / "reconciliation.json").exists():
        shutil.copy(REPORTS_DIR / "reconciliation.json", state.reports_dir / "reconciliation.json")
    rec = SessionRecorder(session_file=d / "s.jsonl", question_id="q-real", log_path=d / "log.jsonl")
    return ConsultaTools(state, rec)
