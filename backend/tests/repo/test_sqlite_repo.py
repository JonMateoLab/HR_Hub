"""SqliteRepository on SYNTHETIC loads: ingest, idempotency, round trip, aggregate/rows parity with the
pandas executor, injection attempts executed against a real database. TRACE: ADR-0024."""

from __future__ import annotations

import json
import math
import sqlite3

import pytest

from app.engine.views import FilterDef, ViewDef, build_view
from app.repo.sqlite import SqliteRepository
from app.semantic.errors import SemanticError
from tests.repo.conftest import synthetic_load
from tests.synthetic import base_row


def assert_same(a: list[dict], b: list[dict]):
    assert len(a) == len(b)
    for x, y in zip(a, b, strict=True):
        assert set(x) == set(y)
        for k in x:
            if isinstance(x[k], float):
                assert math.isclose(x[k], y[k], rel_tol=1e-9, abs_tol=1e-9), (k, x[k], y[k])
            else:
                assert x[k] == y[k], k


REQUESTS = [
    {"measures": ["Revenue", "Sales", "Contract CI"]},
    {"measures": ["Revenue"], "group_by": ["Sub-CG"]},
    {
        "measures": ["Revenue", "Missing Revenues", "CTD Rev"],
        "group_by": ["Sub-CG", "Master Client Level 1 Name"],
        "match": "raw",
    },
    {"measures": ["Sales"], "group_by": ["Service Dimension"], "match": "raw"},  # OPERATIONS vs Operations
    {"measures": ["Sales"], "group_by": ["Service Dimension"], "match": "norm"},
    {
        "measures": ["Sales"],
        "group_by": ["Master Client Level 1 Name"],
        "match": "raw",
    },  # 'Consumer ' trailing space
    {"measures": ["Sales"], "group_by": ["G Bucket"], "filters": {"G Bucket": {"exclude": [None]}}},
    {"measures": ["Sales"], "group_by": ["Sub-CG"], "filters": {"Sub-CG": {"include": ["0", None]}}},
    {"measures": ["Sales"], "group_by": ["Sub-CG"], "filters": {"Sub-CG": {"include": []}}},
    {"measures": ["Sales", "Portfolio count"], "filters": {"Country/ Location": ["Portugal"]}},
    {"measures": ["Sales"], "group_by": ["MM-Cluster"], "filters": {"Segment": ["MM-PRD"]}, "match": "raw"},
    {
        "measures": ["Revenue"],
        "group_by": ["Sub-Ind"],
        "order_by": [{"by": "Revenue", "dir": "desc"}],
        "limit": 2,
    },
    {
        "measures": [{"sum_of": ["Revenue", "Sales"], "as": "rs"}],
        "group_by": ["Sub-CG"],
        "row_types": ["MMB"],
    },
    {"measures": ["Revenue"], "filters": {"Sub-CG": {"include": ["x'); DROP TABLE fact;--"]}}},
]


@pytest.mark.parametrize("r", REQUESTS)
def test_sqlite_aggregate_equals_pandas(repos, r):
    sq, pq = repos
    assert_same(sq.aggregate(r), pq.aggregate(r))


def test_roundtrip_get_fact_equals_ingested_frame(repos, load):
    sq, _ = repos
    back = sq.get_fact()
    assert list(back.columns) == list(load.fact.columns)
    for c in load.fact.columns:
        a, b = load.fact[c], back[c]
        assert (a.isna() == b.isna()).all()
        assert (a.dropna().reset_index(drop=True) == b.dropna().reset_index(drop=True)).all(), c


def test_save_load_is_idempotent_by_sha256(tmp_path, load):
    sq = SqliteRepository(tmp_path / "x.sqlite")
    assert sq.save_load(load) == load.load_id
    assert sq.save_load(load) == load.load_id
    other = synthetic_load([base_row(Sales=9.0)], sha="cd" * 32)
    assert sq.save_load(other) == other.load_id
    assert sq.list_loads() == sorted([load.load_id, other.load_id]) or len(sq.list_loads()) == 2
    n = sq._con().execute("SELECT COUNT(*) FROM fact WHERE load_id = ?", (load.load_id,)).fetchone()[0]
    assert n == len(load.fact)
    assert sq.save_load(load) == load.load_id and sq.current_load_id() == load.load_id  # re-points current


def test_wal_foreign_keys_and_indexes(tmp_path, load):
    sq = SqliteRepository(tmp_path / "x.sqlite")
    sq.save_load(load)
    con = sq._con()
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        con.execute('INSERT INTO fact ("load_id", "row_id") VALUES (?, 0)', ("missing",))
    idx = {r[1] for r in con.execute("PRAGMA index_list(fact)")}
    assert {"ix_fact_b", "ix_fact_sub_cg", "ix_fact_cluster", "ix_fact_country_location"} <= idx
    cols = {r[1] for r in con.execute("PRAGMA table_info(fact)")}
    assert {"revenue", "sub_cg", "sub_cg_ck", "master_client_level_1_name_raw", "load_id", "row_id"} <= cols


def test_manifest_dq_meta_and_period_columns(tmp_path, load):
    sq = SqliteRepository(tmp_path / "x.sqlite")
    sq.save_load(load)
    assert sq.get_manifest() == json.loads(json.dumps(load.manifest, sort_keys=True))
    assert sq.get_dq()["summary"] == load.dq["summary"]
    assert sq.get_meta() == {}
    sq.set_meta(load.load_id, {"fy": "FY27", "source_path": "x"})
    assert sq.get_meta()["fy"] == "FY27"
    row = (
        sq._con()
        .execute("SELECT period_fy, period_month, period_quarter, rows, source_file FROM loads")
        .fetchone()
    )
    assert row[0] == "FY27" and row[3] == len(load.fact) and row[4] == "synthetic.xlsx"


def test_injection_attempts_are_inert_against_a_real_database(repos):
    sq, _ = repos
    for evil in ["x'); DROP TABLE fact;--", "' OR '1'='1", '"; DELETE FROM loads;--']:
        out = sq.aggregate(
            {"measures": ["Sales"], "group_by": ["Sub-CG"], "filters": {"Sub-CG": [evil]}, "match": "raw"}
        )
        assert len(out) <= 1  # only the planted literal label can match (case-folded), never everything
        if out:
            assert out[0]["Sub-CG"] == "x'); DROP TABLE fact;--"
    assert sq._con().execute("SELECT COUNT(*) FROM fact").fetchone()[0] > 0
    assert sq._con().execute("SELECT COUNT(*) FROM loads").fetchone()[0] == 1


def test_measure_scoping_ignores_foreign_row_type_values(repos):
    sq, pq = repos
    # synthetic MMB rows carry Missing Revenues = 5.0 every 9th row: they must NOT be counted (K-060)
    got = sq.aggregate({"measures": ["Missing Revenues"]})[0]["Missing Revenues"]
    assert got == 11.0 == pq.aggregate({"measures": ["Missing Revenues"]})[0]["Missing Revenues"]
    assert (
        sq.aggregate({"measures": ["Missing Revenues"], "row_types": ["Missing Revenues"]})[0][
            "Missing Revenues"
        ]
        == 11.0
    )


def test_guardrails_apply_in_both_repositories(repos):
    for repo in repos:
        with pytest.raises(SemanticError):
            repo.aggregate({"measures": ["Book to Bill"]})
        with pytest.raises(SemanticError):
            repo.aggregate({"measures": ["Sales"], "group_by": ["MM-Cluster"]})


def test_rows_paging_cap_and_parity(repos):
    sq, pq = repos
    r = {"measures": ["Sales", "Revenue"], "filters": {"Country/ Location": ["Spain"]}}
    a, b = sq.rows(r, page=1, page_size=10), pq.rows(r, page=1, page_size=10)
    assert a["total"] == b["total"] and len(a["rows"]) == len(b["rows"]) == 10
    assert [x["row_id"] for x in a["rows"]] == [x["row_id"] for x in b["rows"]]
    assert a["capped"] and a["rows"][0]["Sub-CG"] == b["rows"][0]["Sub-CG"]
    assert sq.rows(r, page_size=10**9)["page_size"] == 1000


def test_count_and_first_row_metadata(repos):
    sq, pq = repos
    a = sq.aggregate({"measures": ["Sales"], "group_by": ["Sub-CG"]})
    assert [x["_first_row"] for x in a] == sorted(x["_first_row"] for x in a)
    assert sum(x["_n_rows"] for x in a) == len(sq.get_fact())
    assert a[0]["_units"] == {"Sales": "k$"}


def test_build_view_on_repo_equals_dataframe(repos, load):
    sq, pq = repos
    v = ViewDef(id="t", sheet="T", rows=["Sub-CG", "Master Client Level 1 Name"], match="raw",
                columns=[{"header": "Sales", "kpi": "Sales"}, {"header": "CCI%", "kpi": "CCI%"}],
                filters={"G Bucket": FilterDef(exclude=[None])}, hidden_row_items={"Sub-CG": ["BBB"]})  # fmt: skip
    gf = {"Country/ Location": FilterDef(include=["spain"])}
    ref = build_view(load.fact, v, global_filters=gf)
    for src in (sq, pq):
        got = build_view(src, v, global_filters=gf)
        assert [c.label for c in got.children] == [c.label for c in ref.children]
        assert got.kpis == pytest.approx(ref.kpis)
