"""REAL-data parity gate (ADR-0024, BLOCKING): SqliteRepository == ParquetRepository == the legacy engine.

Runs with `pytest -m data`; SKIPS with an explicit reason if ../sources is missing.
"""

from __future__ import annotations

import hashlib
import json
import math

import pytest

from app.api import filters as F
from app.engine.export import build_prd_close
from app.engine.reconcile import reconcile
from app.engine.views import build_view, load_view_defs, walk
from app.paths import PRD_REF_PATH, REPORTS_DIR
from app.repo.sqlite import SqliteRepository
from tests.repo.legacy_engine import legacy_nodes

pytestmark = pytest.mark.data
REL = 1e-9
GLOBAL_FILTERS = [{}, {"country": "Spain"}, {"period": "Q1"}, {"group": "SI"}, {"gbucket": "G2K Nat"}]


@pytest.fixture(scope="module")
def sqlite_repo(real_load, tmp_path_factory):
    repo = SqliteRepository(tmp_path_factory.mktemp("spp") / "spp.sqlite")
    repo.save_load(real_load)
    return repo


def close(a, b) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=REL, abs_tol=REL)


def test_sqlite_fact_round_trip_is_lossless(sqlite_repo, real_load):
    back = sqlite_repo.get_fact()
    assert list(back.columns) == list(real_load.fact.columns)
    assert back.shape == real_load.fact.shape
    for c in real_load.fact.columns:
        a, b = real_load.fact[c], back[c]
        assert (a.isna() == b.isna()).all(), c
        assert (a.dropna().reset_index(drop=True) == b.dropna().reset_index(drop=True)).all(), c


@pytest.mark.parametrize("gf", GLOBAL_FILTERS, ids=lambda g: json.dumps(g) or "none")
def test_every_view_node_kpi_matches_legacy_and_parquet(sqlite_repo, real_repo, real_load, gf):
    fact = real_load.fact
    defs = load_view_defs()
    g = F.to_engine(gf, fact)
    checked = 0
    for vid, v in defs.items():
        ref = legacy_nodes(fact, v, defs, g)
        for src in (sqlite_repo, real_repo):
            root = build_view(src, v, defs=defs, global_filters=g)
            nodes = list(walk(root))
            assert {n.path for n in nodes} == set(ref), vid
            for n in nodes:
                r = ref[n.path]
                for k, val in n.kpis.items():
                    assert close(val, r["kpis"][k]), (vid, n.path, k, val, r["kpis"][k])
                for k, val in n.sums.items():
                    assert close(val, r["sums"][k]), (vid, n.path, k)
                checked += 1
        # child ORDER (first appearance in Book1 when the pivot has no sort) must match too
        root = build_view(sqlite_repo, v, defs=defs, global_filters=g)
        if not any(v.sort) and not v.source_view:
            for n in walk(root):
                got = [c.path for c in n.children]
                want = sorted(
                    (p for p in ref if len(p) == n.level + 1 and p[:-1] == n.path),
                    key=lambda p: ref[p]["order"],
                )
                assert got == want, (vid, n.path)
    assert checked > 1000


def test_reconciliation_report_unchanged_via_sqlite(sqlite_repo, real_report):
    rep = reconcile(sqlite_repo, PRD_REF_PATH)
    assert rep["total"] == real_report["total"]
    by = {s["sheet"]: s for s in rep["sheets"]}
    for s in real_report["sheets"]:
        got = by[s["sheet"]]
        for k in ("cells_compared", "cells_matched", "pct"):
            assert got.get(k) == s.get(k), (s["sheet"], k)
        assert len(got["diffs"]) == len(s["diffs"])
        for d1, d2 in zip(
            got["diffs"], s["diffs"], strict=True
        ):  # same diffs; values equal up to float noise
            for k in d1:
                if isinstance(d1[k], float):
                    assert close(d1[k], d2[k]), (s["sheet"], k)
                else:
                    assert d1[k] == d2[k], (s["sheet"], k)
    # and identical to the report committed to reports/ when it belongs to this load
    p = REPORTS_DIR / "reconciliation.json"
    if p.exists():
        stored = json.loads(p.read_text(encoding="utf-8"))
        if stored.get("load", {}).get("load_id") == rep["load"]["load_id"]:
            assert stored["total"] == rep["total"]
            assert {s["sheet"]: (s["cells_compared"], s["cells_matched"]) for s in stored["sheets"]} == {
                s["sheet"]: (s["cells_compared"], s["cells_matched"]) for s in rep["sheets"]
            }


def test_export_bytes_identical_whatever_the_repository(sqlite_repo, real_repo, real_report):
    kw = {"fy": "FY27", "tracking_db": None, "reconciliation": real_report}
    a, _ = build_prd_close(sqlite_repo, None, **kw)
    b, _ = build_prd_close(real_repo, None, **kw)
    assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest()
