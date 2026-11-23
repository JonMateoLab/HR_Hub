"""REAL-data lane (-m data): with no overrides the configuration panel changes nothing.

The five lens pages (alerts, cards, signals, GILC significance, Mid Market long tail) built through the effective
config must be byte-identical to those built straight from the versioned YAML, which is what the code did before.

TRACE: REQ FR-09, NFR-08; ADR-0027
"""

from __future__ import annotations

import json

import pytest

from app.agents.diagnostico.rules import load_rulebook
from app.config_store import catalog as K

pytestmark = pytest.mark.data
LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]


def _pages(client) -> dict[str, str]:
    client.app.state.spp._lens.clear()
    out = {}
    for lid in LENSES:
        r = client.get(f"/api/lenses/{lid}")
        assert r.status_code == 200, r.text
        out[lid] = json.dumps(r.json(), sort_keys=True, ensure_ascii=False)
    out["alerts"] = json.dumps(client.get("/api/alerts").json(), sort_keys=True, ensure_ascii=False)
    return out


def test_defaults_are_byte_identical_to_the_yaml_baseline(real_client, monkeypatch):
    effective = _pages(real_client)
    yaml_book = lambda: load_rulebook(K.ALERTS_YAML)  # noqa: E731  (explicit path = the YAML as is)
    monkeypatch.setattr("app.api.lenses.load_rulebook", yaml_book)
    monkeypatch.setattr("app.lenses.common.load_rulebook", yaml_book)
    baseline = _pages(real_client)
    assert effective == baseline
    real_client.app.state.spp._lens.clear()


def test_general_parameters_at_defaults_keep_the_old_constants(real_client):
    from app.api import nodes as N

    assert (
        N.gilc_significance(1.0, 50.0),
        N.gilc_significance(1.01, 50.0),
        N.gilc_significance(6.4, 500.0),  # Sales GILC +640 % (PORTUGAL) no longer passes (A4d)
        N.gilc_significance(1.0, 49.9),
    ) == (True, False, False, False)
    page = real_client.get("/api/lenses/mid-market").json()
    assert "cola larga = Revenue < 100 k$." in json.dumps(page, ensure_ascii=False)
