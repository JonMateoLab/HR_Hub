"""Compiler guardrails, parameterisation and dialect checks. SYNTHETIC only (no real data)."""

from __future__ import annotations

import sqlite3

import pytest

from app.semantic import errors as E
from app.semantic.compiler import compile, compile_aggregate, compile_labels, compile_rows, resolve
from app.semantic.layer import build_slug_map, load_layer
from app.semantic.request import AggregateRequest, coerce_request

LID = "abc123"


def req(**kw):
    kw.setdefault("measures", ["Revenue"])
    kw.setdefault("load_id", LID)
    return kw


# ---------------------------------------------------------------- guardrails
@pytest.mark.parametrize(
    ("kw", "exc"),
    [
        (req(group_by=["Nope"]), E.UnknownDimension),
        (req(filters={"Nope": ["x"]}), E.UnknownDimension),
        (req(measures=["Nope"]), E.UnknownMeasure),
        (req(measures=["Book to Bill"]), E.MeasureRefused),  # K-054
        (req(measures=["Sales GILC"]), E.MeasureRefused),  # K-055
        (req(measures=["Total CCI % Backlog"]), E.MeasureRefused),  # K-056 non-additive
        (req(measures=["Sales Forecast"]), E.MeasureRefused),  # unit unknown / no source
        (req(group_by=["B"]), E.BadRequest),  # row type is not a business axis
        (req(group_by=["Sub-CG", "Sub-CG"]), E.BadRequest),
        (req(measures=[]), E.BadRequest),
        (req(group_by=["MM-Cluster"]), E.RequiresFilter),  # K-059
        (req(filters={"MM-Cluster": ["x"]}), E.RequiresFilter),
        (req(group_by=["MM-Cluster"], filters={"Segment": ["G2K"]}), E.RequiresFilter),
        (req(group_by=["MM-Cluster"], filters={"Segment": {"exclude": ["G2K"]}}), E.RequiresFilter),
        (req(row_types=["Nope"]), E.RowTypeViolation),
        (req(measures=["Revenue"], row_types=["EAC"]), E.RowTypeViolation),  # P&L only from MMB
        (req(measures=["CTD Rev"], row_types=["MMB"]), E.RowTypeViolation),
        (req(order_by=[{"by": "Nope"}]), E.BadRequest),
        (req(limit=0), E.BadRequest),
        (req(match="loose"), E.BadRequest),
        (req(filters={"Sub-CG": 5}), E.BadRequest),
        ({"measures": ["Revenue"], "bogus": 1}, E.BadRequest),
    ],
)
def test_guardrails_reject(kw, exc):
    with pytest.raises(exc):
        compile(kw)


def test_unit_mix_refused_k_dollar_with_k_euro():
    with pytest.raises(E.UnitMix):
        compile(req(measures=[{"sum_of": ["Revenue", "Revenue Prior Year"], "as": "x"}]))


def test_derived_and_cross_row_type_sums_refused():
    with pytest.raises(E.MeasureRefused):  # B/(W) Plan is derived (K-050)
        compile(req(measures=[{"sum_of": ["Revenue", "Revenue B/(W) Plan"], "as": "x"}]))
    with pytest.raises(E.RowTypeViolation):  # K-060
        compile(req(measures=[{"sum_of": ["Revenue", "CTD Rev"], "as": "x"}]))
    with pytest.raises(E.BadRequest):  # alias may not shadow a Book1 column
        compile(req(measures=[{"sum_of": ["Revenue", "Sales"], "as": "Revenue"}]))


def test_valid_sum_of_same_unit_and_row_type():
    sql, params = compile(req(measures=[{"sum_of": ["Revenue", "Sales"], "as": "rs"}]))
    assert "AS m0" in sql and params.count("MMB") == 2


def test_mm_cluster_allowed_with_segment_mm_prd_any_case():
    compile(req(group_by=["MM-Cluster"], filters={"Segment": ["mm-prd"]}, match="raw"))


def test_every_measure_of_the_engine_is_queryable():
    from app.engine.kpis import BASE_MEASURES, PORTFOLIO_COUNT

    for m in (*BASE_MEASURES, PORTFOLIO_COUNT):
        resolve(req(measures=[m]))


def test_slug_map_unique_and_collision_checked():
    layer = load_layer()
    assert len(set(layer.slugs.values())) == len(layer.slugs) == 95
    with pytest.raises(E.SemanticError):
        build_slug_map(["Sales B/(W)", "Sales B (W)"])
    with pytest.raises(E.SemanticError):
        build_slug_map(["row id"])


# ---------------------------------------------------------------- measure scoping & SQL shape
def test_measures_are_scoped_to_their_row_type():
    sql, params = compile(req(measures=["Revenue", "CTD Rev", "Missing Revenues"]))
    assert params[:3] == ("MMB", "EAC", "Missing Revenues")
    assert sql.count('CASE WHEN "b" IN') == 3


def test_portfolio_count_pseudo_measure_not_scoped():
    sql, params = compile(req(measures=["Portfolio count"]))
    assert "IS NOT NULL THEN 1" in sql and params == (LID,)


# ---------------------------------------------------------------- parameterisation
EVIL = ["x'); DROP TABLE fact; --", '" OR 1=1 --', "a\\'b", "Robert'); --", "%", "\x00"]


@pytest.mark.parametrize("evil", EVIL)
@pytest.mark.parametrize("match", ["norm", "raw"])
def test_values_never_reach_the_sql_text(evil, match):
    r = req(
        group_by=["Sub-CG"],
        filters={"Sub-CG": {"include": [evil, None], "exclude": [evil]}, "Country/ Location": [evil]},
        row_types=["MMB"],
        match=match,
        limit=5,
    )
    c = compile_aggregate(coerce_request(r), LID)
    assert evil not in c.sql
    assert evil.casefold() in c.params or evil in c.params
    lab = compile_labels(coerce_request(r), LID, "Sub-CG")
    assert evil not in lab.sql
    assert c.sql.count("?") == len(c.params)
    assert lab.sql.count("?") == len(lab.params)


def test_identifier_injection_is_impossible_names_are_whitelisted():
    for bad in ('Sub-CG"; DROP TABLE fact;--', "fact", "sub_cg"):  # slugs are NOT accepted as names
        with pytest.raises(E.UnknownDimension):
            compile(req(group_by=[bad]))
        with pytest.raises(E.UnknownDimension):
            compile(req(filters={bad: ["x"]}))
    with pytest.raises(E.UnknownMeasure):
        compile(req(measures=['Revenue"); DROP TABLE fact;--']))


def test_paramstyle_format_for_postgres_drivers():
    c = compile_aggregate(coerce_request(req(filters={"Sub-CG": ["a"]}, limit=3)), LID, paramstyle="format")
    assert "?" not in c.sql and c.sql.count("%s") == len(c.params)


def test_rows_query_is_paged_and_capped():
    pq, cq, cols = compile_rows(coerce_request(req(measures=[])), LID, page=2, page_size=10**9)
    assert pq.params[-2:] == (1000, 2000)  # capped at MAX_PAGE_SIZE, offset = page * size
    assert cols[0] == "row_id" and "Sales" in cols and "Total CCI % Backlog" not in cols
    with pytest.raises(E.BadRequest):
        compile_rows(coerce_request(req(group_by=["Sub-CG"])), LID, 0, 10)


# ---------------------------------------------------------------- dialect: SQLite executes, Postgres parses
def _sample_requests():
    return [
        req(
            measures=["Revenue", "Sales", "Portfolio count"],
            group_by=["Sub-CG", "Master Client Level 1 Name"],
            filters={"G Bucket": {"exclude": [None]}, "Country/ Location": {"include": ["Spain", None]}},
            match="raw",
            order_by=[{"by": "Revenue", "dir": "desc"}],
            limit=10,
        ),
        req(measures=[{"sum_of": ["Revenue", "Sales"], "as": "rs"}], row_types=["MMB"]),
        req(measures=["CTD Rev"], group_by=["Segment"], filters={"Sub-CG": {"include": []}}),
    ]


def test_generated_sql_parses_as_postgres_via_sqlglot():
    sqlglot = pytest.importorskip("sqlglot")
    for r in _sample_requests():
        rr = coerce_request(r)
        stmts = [compile_aggregate(rr, LID, paramstyle="format").sql]
        if rr.group_by:
            stmts.append(compile_labels(rr, LID, rr.group_by[0], paramstyle="format").sql)
        stmts.append(
            compile_rows(
                rr.__class__(
                    **{**rr.__dict__, "group_by": (), "order_by": (), "limit": None, "measures": ()}
                ),
                LID,
                0,
                10,
                paramstyle="format",
            )[0].sql
        )
        for sql in stmts:
            sqlglot.parse_one(sql, read="postgres", error_level=sqlglot.ErrorLevel.RAISE)


def test_sqlite_accepts_every_statement_shape():
    from app.repo.sqlite import ddl

    con = sqlite3.connect(":memory:")
    for stmt in ddl():
        con.execute(stmt)
    for r in _sample_requests():
        rr: AggregateRequest = coerce_request(r)
        c = compile_aggregate(rr, LID)
        con.execute(c.sql, c.params).fetchall()
        if rr.group_by:
            lc = compile_labels(rr, LID, rr.group_by[0])
            con.execute(lc.sql, lc.params).fetchall()
