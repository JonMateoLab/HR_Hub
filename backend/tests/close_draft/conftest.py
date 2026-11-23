"""Fixtures of the close-draft tests: SYNTHETIC load (invented numbers) and a client with a chosen role.

TRACE: REQ FR-15; ADR-0032
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.state import AppState
from app.ingest.pipeline import build_load
from app.repo.parquet import ParquetRepository
from tests.api.conftest import synthetic_book1_rows
from tests.synthetic import make_raw_book1


@pytest.fixture()
def synth_state(tmp_path) -> AppState:
    load = build_load(make_raw_book1(synthetic_book1_rows()), "cd" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    repo.save_load(load)
    return AppState(
        repo=repo,
        auto_book1=None,
        reports_dir=tmp_path / "reports",
        tracking_db=tmp_path / "t.sqlite",
        conversations_db=tmp_path / "c.sqlite",
    )


def make_client(state: AppState, monkeypatch, *, admin: bool) -> TestClient:
    monkeypatch.setenv("SPP_USER", "tester")
    monkeypatch.setenv("SPP_ADMINS", "tester" if admin else "someone-else")
    return TestClient(create_app(state, autoload=False))


@pytest.fixture()
def admin_client(synth_state, monkeypatch):
    with make_client(synth_state, monkeypatch, admin=True) as c:
        yield c
