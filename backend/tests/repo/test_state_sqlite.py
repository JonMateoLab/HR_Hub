"""AppState on SqliteRepository (SYNTHETIC): lazy fact, views via aggregate, filters options, env switch."""

from __future__ import annotations

import pytest

from app.api import filters as F
from app.api.state import AppState
from app.repo.factory import default_repository
from app.repo.parquet import ParquetRepository
from app.repo.sqlite import SqliteRepository


@pytest.fixture
def state(tmp_path, load):
    repo = SqliteRepository(tmp_path / "spp.sqlite")
    repo.save_load(load)
    return AppState(
        repo=repo, auto_book1=None, tracking_db=tmp_path / "t.sqlite", conversations_db=tmp_path / "c.sqlite"
    )


def test_current_load_does_not_materialise_the_fact(state, load):
    d = state.current()
    assert d.load_id == load.load_id and d._fact is None
    node = state.view("sg-ytd", {})
    assert node.kpis["Sales"] > 0 and d._fact is None  # views come from repo.aggregate


def test_filter_options_from_aggregate_equal_options_from_fact(state):
    d = state.current()
    cols = [*F.FILTER_COLUMN.values(), *F.PERIOD_COLUMNS]
    assert F.options(d.distinct_frame(cols)) == F.options(d.fact)


def test_period_filter_resolves_without_fact(state):
    state.current()._fact = None
    assert state.global_filters({"period": "Q1"})["Quarter"].include == ["Q1"]
    assert state.current()._fact is None


def test_meta_roundtrip_drives_period_label(state):
    state.repo.set_meta(state.current().load_id, {"fy": "FY27"})
    state._loaded = None
    assert state.current().period_label == "Sep FY27"


def test_env_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("SPP_REPO", "parquet")
    assert isinstance(default_repository(), ParquetRepository)
    monkeypatch.setenv("SPP_REPO", "sqlite")
    monkeypatch.setenv("SPP_DB_PATH", str(tmp_path / "e.sqlite"))
    assert isinstance(default_repository(), SqliteRepository)
    monkeypatch.setenv("SPP_REPO", "nope")
    with pytest.raises(ValueError):
        default_repository()
