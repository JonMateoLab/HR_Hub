"""The Talent Acquisition semantic layer against the engine."""

from __future__ import annotations

import re

from app.hr_semantic import load
from app.talent import ask, engine, source

CAT = load("talent-acquisition")


def test_every_engine_field_of_a_metric_exists(eng):
    v = eng.recruiting_view(None)
    for m in CAT.metrics.values():
        col = m.get("engine")
        if not col:
            continue
        where = v["pipeline"]["kpi"] if col.startswith("pipeline.") else v["kpi"]
        assert col.removeprefix("pipeline.") in where, f"{m['id']}: the engine has no {col!r}"


def test_every_kpi_the_engine_returns_is_described(eng):
    v = eng.recruiting_view(None)
    described = {m["engine"] for m in CAT.metrics.values() if m.get("engine")}
    assert {k for k in v["kpi"]} <= described
    assert {f"pipeline.{k}" for k in v["pipeline"]["kpi"]} <= described


def test_ratios_use_the_denominators_the_layer_says(eng):
    k = eng.recruiting_view(None)["kpi"]
    m = CAT.metrics
    assert (m["canceled_pct"]["numerator"], m["canceled_pct"]["denominator"]) == (
        "canceled",
        "total_positions",
    )
    assert k["canceled_pct"] == k["canceled"] / (k["open"] + k["frozen"] + k["canceled"] + k["filled"])
    assert m["filled_pct"]["denominator"] == "open_plus_filled" and k["filled_pct"] == k["filled"] / (
        k["open"] + k["filled"]
    )
    assert all(not m[i]["additive"] for i in m if m[i]["kind"] == "ratio")


def test_dimensions_are_the_columns_of_the_file():
    cols = {v: k for k, v in source.COLS.items()}
    for d in CAT.dimensions.values():
        if d["column"] in cols:
            assert d["source"] == cols[d["column"]], d["id"]
    assert set(cols) - {"file"} <= {
        d["column"] for d in CAT.dimensions.values()
    }  # no column of the file goes undescribed


def test_stages_and_buckets_are_the_engines():
    doc = CAT.dimensions_doc
    assert tuple(doc["stages"]["in_process"]) == engine.IN_PROC
    assert (
        tuple(doc["stages"]["hired"]) == engine.HIRE
        and tuple(doc["stages"]["economic_reasons"]) == engine.ECON
    )
    assert doc["buckets"]["ageing"] == [b[0] for b in engine.AGE_BUCKETS]
    assert doc["buckets"]["overdue_ageing"] == [b[0] for b in engine.OVERDUE_BUCKETS]
    assert doc["table_dimensions"] == engine.DIMS


def test_ask_names_only_known_things():
    v = CAT.vocabulary
    assert {"open_overdue" if k == "overdue" else k for k in v["pos_metrics"]} <= set(CAT.metrics)
    assert {f"cand_{k}" for k in v["cand_metrics"]} <= set(CAT.metrics)
    cols = {d["column"] for d in CAT.dimensions.values()}
    assert set(v["dim_col"].values()) <= cols
    assert set(v["dim_col"]) == set(v["dim_name"])


def test_ask_reads_the_layer():
    pats = {k[2:].lower() for k in dir(ask) if k.startswith("P_") and isinstance(getattr(ask, k), re.Pattern)}
    assert pats == set(CAT.vocabulary["patterns"])
    assert ask.POS_METRICS == CAT.vocabulary["pos_metrics"] and ask._STOP_CAPS == set(
        CAT.vocabulary["stop_caps"]
    )
