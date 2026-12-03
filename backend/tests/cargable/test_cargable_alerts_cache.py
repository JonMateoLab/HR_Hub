"""The alerts are computed once per (cut, previous cut, period, rules file) and then served from memory (synthetic pivot)."""

from __future__ import annotations

import json
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from app.cargable import alerts
from app.cargable.api import create_app


@pytest.fixture(autouse=True)
def clean_cache():
    alerts._CACHE.clear()
    yield
    alerts._CACHE.clear()


@pytest.fixture()
def counter(monkeypatch):
    calls = []
    real = alerts.evaluate

    def counting(load, period, cfg=None, previous=None, noise=None):
        calls.append((load.load_id, period))
        return real(load, period, cfg, previous=previous, noise=noise)

    monkeypatch.setattr(alerts, "evaluate", counting)
    return calls


def test_second_call_is_served_from_memory(syn_repo, counter):
    load = syn_repo.get()
    a = alerts.evaluate_for(syn_repo, load, "PTD")
    b = alerts.evaluate_for(syn_repo, load, "PTD")
    assert a is b and len(counter) == 1


def test_each_period_is_its_own_entry(syn_repo, counter):
    load = syn_repo.get()
    alerts.evaluate_for(syn_repo, load, "PTD")
    alerts.evaluate_for(syn_repo, load, "QTD")
    alerts.evaluate_for(syn_repo, load, "QTD")
    assert [p for _, p in counter] == ["PTD", "QTD"]


def test_each_cut_is_its_own_entry_and_uses_its_previous_cut(syn_two_cuts, counter):
    new, old = syn_two_cuts.get(), syn_two_cuts.get(as_of="2026-10-31")
    with_prev = alerts.evaluate_for(syn_two_cuts, new, "PTD")
    alone = alerts.evaluate_for(syn_two_cuts, old, "PTD")
    assert with_prev is not alone and len(counter) == 2
    assert (
        syn_two_cuts.previous_load_id(new.load_id) == old.load_id
        and syn_two_cuts.previous_load_id(old.load_id) is None
    )
    assert with_prev == alerts.evaluate(
        new, "PTD", previous=old
    )  # the cached value is exactly the uncached one


def test_editing_the_rules_file_invalidates_the_cache(syn_repo, counter, tmp_path, monkeypatch):
    rules = tmp_path / "alerts.yaml"
    shutil.copy(alerts.ALERTS_PATH, rules)
    monkeypatch.setattr(alerts, "ALERTS_PATH", rules)
    load = syn_repo.get()
    alerts.evaluate_for(syn_repo, load, "PTD")
    alerts.evaluate_for(syn_repo, load, "PTD")
    assert len(counter) == 1
    st = rules.stat()
    os.utime(rules, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))  # the file was edited
    alerts.evaluate_for(syn_repo, load, "PTD")
    assert len(counter) == 2


def test_endpoint_matches_the_uncached_result_and_computes_once(syn_repo, counter):
    load = syn_repo.get()
    expected = alerts.evaluate(load, "PTD", previous=None)
    counter.clear()
    with TestClient(create_app(syn_repo)) as c:
        first = c.get("/api/cargable/alerts", params={"period": "PTD"})
        second = c.get("/api/cargable/alerts", params={"period": "PTD"})
    assert first.status_code == 200 and first.json() == second.json()
    assert first.json() == json.loads(json.dumps(expected))
    assert len(counter) == 1


def test_warm_up_is_opt_in(syn_repo, monkeypatch, counter):
    monkeypatch.delenv("CARGABLE_WARM_ALERTS", raising=False)
    create_app(syn_repo)
    assert counter == []  # no background thread unless the launcher asks for it
