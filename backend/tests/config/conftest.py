"""Fixtures of the config tests: synthetic API (reused from tests/api) and an admin / viewer switch."""

from __future__ import annotations

import pytest

from tests.api.conftest import real_client, synthetic_client, synthetic_state  # noqa: F401  (re-exported fixtures)


@pytest.fixture()
def admin(monkeypatch):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "carla.admin")
    monkeypatch.setenv("SPP_ADMINS", "carla.admin")
    return "carla.admin"


@pytest.fixture()
def viewer(monkeypatch):
    monkeypatch.delenv("SPP_AUTH_MODE", raising=False)
    monkeypatch.setenv("SPP_USER", "victor.viewer")
    monkeypatch.setenv("SPP_ADMINS", "carla.admin")
    return "victor.viewer"
