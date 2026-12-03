"""The HC Plan semantic layer against the engine."""

from __future__ import annotations

import re

import pytest

from app.hcplan import ask, engine, source
from app.hr_semantic import load

CAT = load("hc-plan")


def _year() -> dict:
    period = {"beg": 100.0, "end": 110.0, "actual": True, **{k: 2.0 for k in engine.FLOWS}}
    return engine._fy_from([period])


def test_every_engine_field_of_a_metric_exists():
    fy = _year()
    for m in CAT.metrics.values():
        if "engine" in m:
            assert m["engine"] in fy or m["engine"] == "net", f"{m['id']}: the engine has no {m['engine']!r}"
    assert set(engine.FLOWS) <= {
        m["engine"] for m in CAT.metrics.values() if "engine" in m
    }  # no flow goes undescribed


def test_rates_are_the_ratios_the_layer_says():
    fy = _year()
    assert fy["attr_rate"] == pytest.approx(fy["tot_a"] / ((fy["beg"] + fy["end"]) / 2) * 100)
    a = CAT.metrics["attr_rate"]
    assert (a["numerator"], a["denominator"]) == ("tot_a", "avg_fte")
    assert (
        CAT.metrics["pct_org"]["denominator"] == "beg" and CAT.metrics["promo_rate"]["denominator"] == "beg"
    )
    assert fy["pct_org"] == pytest.approx((fy["org_j"] - fy["tot_a"]) / fy["beg"] * 100)


def test_a_stock_is_never_additive():
    assert not CAT.metrics["beg"]["additive"] and not CAT.metrics["end"]["additive"]
    assert all(CAT.metrics[k]["additive"] for k in ("org_j", "vol_a", "promos"))


def test_segments_are_the_engines():
    seg = [(s["key"], s["label"], s["where"], s.get("country"), tuple(map(tuple, s.get("any_of", []))), s.get("memo", False)) for s in CAT.dimensions_doc["segments"]]
    assert seg == [(s.key, s.label, s.where, s.country, s.any_of, s.memo) for s in engine.SEGMENTS]
    assert tuple(CAT.dimensions_doc["level_order"]) == engine.LEVEL_ORDER


def test_dimensions_are_the_columns_the_engine_reads():
    keep = {v: k for k, v in source._KEEP.items()}
    for d in CAT.dimensions.values():
        if d["column"] in keep:
            assert d["source"] == keep[d["column"]], d["id"]
    assert {d["column"] for d in CAT.dimensions.values()} >= {"l1", "l2", "l3", "mlg", "country"}


def test_the_vocabulary_names_only_known_metrics_and_levels():
    assert set(CAT.vocabulary["metric_names"]) <= set(CAT.metrics)
    assert set(CAT.vocabulary["levels"]) <= set(engine.LEVEL_ORDER)
    assert {a["level"].title() for a in CAT.vocabulary["level_aliases"]} <= set(engine.LEVEL_ORDER)


def test_ask_reads_the_layer():
    assert ask.P_ATTR.pattern == CAT.pattern("attr") and ask.COUNTRIES == CAT.vocabulary["countries"]
    pats = {k[2:].lower() for k in dir(ask) if k.startswith("P_") and isinstance(getattr(ask, k), re.Pattern)}
    assert pats == set(CAT.vocabulary["patterns"])  # none left in the code, none unused in the layer
