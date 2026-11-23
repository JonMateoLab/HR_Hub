"""Shared fixtures. Real-data fixtures SKIP with an explicit reason when ../sources is missing."""

from __future__ import annotations

import pytest

from app.paths import BOOK1_PATH, PRD_REF_PATH


def pytest_configure(config):
    config.addinivalue_line("markers", "data: needs the confidential ../sources files")


def _need_sources():
    missing = [str(p) for p in (BOOK1_PATH, PRD_REF_PATH) if not p.exists()]
    if missing:
        pytest.skip(f"SKIPPED (not passed): confidential sources not found: {', '.join(missing)}")


@pytest.fixture(scope="session")
def real_load():
    _need_sources()
    from app.ingest.pipeline import ingest_book1

    return ingest_book1(BOOK1_PATH)


@pytest.fixture(scope="session")
def real_repo(real_load, tmp_path_factory):
    from app.repo.parquet import ParquetRepository

    repo = ParquetRepository(tmp_path_factory.mktemp("loads"))
    repo.save_load(real_load)
    return repo


@pytest.fixture(scope="session")
def real_report(real_repo):
    from app.engine.reconcile import reconcile

    return reconcile(real_repo, PRD_REF_PATH)


@pytest.fixture(autouse=True)
def _isolated_config_store(tmp_path, monkeypatch):
    """Configuration overrides (data/config.sqlite, ADR-0027) never leak into or out of a test: tmp store each time,
    and no ambient admin list."""
    monkeypatch.setenv("SPP_CONFIG_DB", str(tmp_path / "config.sqlite"))
    monkeypatch.setenv(
        "SPP_USERS_DB", str(tmp_path / "users.sqlite")
    )  # ADR-0036: tmp user store, seeded from users.yaml
    monkeypatch.delenv("SPP_ADMINS", raising=False)


@pytest.fixture(autouse=True)
def _fresh_ask_rate_limit():
    """/api/ask is rate-limited per user (M3): every test starts with full buckets."""
    from app.api import ratelimit

    ratelimit.ask_limiter._b.clear()
    yield
