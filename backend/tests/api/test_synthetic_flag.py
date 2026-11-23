"""SPP_DEMO_SYNTHETIC=1 makes /api/loads/current say the data is invented (portal banner); off by default.

TRACE: demo-video v2-panel; knowledge/reference/ref-synthetic-demo-data.md
"""

from __future__ import annotations


def test_synthetic_flag_default_off(synthetic_client, monkeypatch):
    monkeypatch.delenv("SPP_DEMO_SYNTHETIC", raising=False)
    assert synthetic_client.get("/api/loads/current").json()["synthetic"] is False


def test_synthetic_flag_on(synthetic_client, monkeypatch):
    monkeypatch.setenv("SPP_DEMO_SYNTHETIC", "1")
    assert synthetic_client.get("/api/loads/current").json()["synthetic"] is True
