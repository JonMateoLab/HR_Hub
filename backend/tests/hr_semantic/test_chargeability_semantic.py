"""The Chargeability semantic layer against the engine: what it describes must exist and mean what it says."""

from __future__ import annotations

import shutil

import pandas as pd
import pytest

from app.cargable import ask, kpis, understand, views
from app.cargable.ingest import HOUR_CATEGORIES, IDENTIFIERS
from app.hr_semantic import load
from app.hr_semantic.catalog import HR_SEMANTIC_DIR, CatalogError

CAT = load("chargeability")


def _fact() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "period_type": ["PTD"] * 2,
            "l3": ["A", "B"],
            "fte": [1.0, 2.0],
            "std_hrs": [100.0, 200.0],
            "chg_hrs": [80.0, 100.0],
            "mon_var_kusd": [1.0, -1.0],
            "absence_hrs": [0.0, 0.0],
            **{c: [1.0, 2.0] for c in HOUR_CATEGORIES},
            "dynamic_goal": [0.8, 0.8],
            "prev_chg": [0.7, 0.7],
        }
    )


def test_every_engine_field_of_a_metric_exists_in_the_aggregate():
    agg = kpis.aggregate(_fact(), "PTD")
    goals = pd.DataFrame(
        {"period_type": ["PTD"], "scope": ["total"], "official_target": [0.82], "prev_chg": [0.7]}
    )
    out = kpis.with_effective_goal(agg, goals, "PTD")
    for m in CAT.metrics.values():
        col = m["engine"]
        if col == "pct_<category>":
            assert {f"pct_{label}" for label in kpis.CATEGORY_LABELS.values()} <= set(out.columns)
        elif col not in ("deficit_h", "impact_pp"):  # computed on the view rows by views._row, not in the aggregate
            assert col in out.columns, f"{m['id']}: the engine has no {col!r}"


def test_summable_metrics_are_the_engine_sums_and_ratios_are_never_additive():
    for m in CAT.metrics.values():
        if m["kind"] == "sum" and m["engine"] in kpis.SUM_COLS:
            assert m["additive"] is True
        if m["kind"] in ("ratio", "label"):
            assert m["additive"] is False
    assert {
        m["engine"] for m in CAT.metrics.values() if m["kind"] == "sum" and m["engine"] != "official_target"
    } <= set(kpis.SUM_COLS)
    assert set(kpis.SUM_COLS) <= {
        m["engine"] for m in CAT.metrics.values()
    }  # no summed column goes undescribed


def test_chargeability_is_the_ratio_of_hours():
    c = CAT.metrics["chargeability"]
    assert (c["numerator"], c["denominator"]) == ("chg_hrs", "std_hrs")
    out = kpis.aggregate(_fact(), "PTD")
    assert out["chg"].iloc[0] == pytest.approx(180 / 300)  # from the sums, not the mean of 80 % and 50 %


def test_categories_are_the_engines():
    cats = {m["category"]: m["engine"] for m in CAT.metrics.values() if "category" in m}
    assert cats == {label: col for col, label in kpis.CATEGORY_LABELS.items()}
    assert {col for _p, col, _n in CAT.hours_measures()} <= set(kpis.SUM_COLS)


def test_dimensions_are_the_identifier_columns_of_the_source():
    source = {name: header for header, name in IDENTIFIERS}
    for d in CAT.dimensions.values():
        if d["column"] == "period_type":
            continue
        assert d["column"] in source, d["id"]
        assert d["source"] == next(h for h, n in IDENTIFIERS if n == d["column"]), d["id"]
    assert set(source) - {"date"} <= {d["column"] for d in CAT.dimensions.values()}  # none undescribed


def test_the_askable_dimensions_exist_in_the_vocabulary():
    ids = {b["id"] for b in CAT.vocabulary["ask_breakdowns"]} | {
        b["id"] for b in CAT.vocabulary["by_dimension"]
    }
    for d in CAT.dimensions.values():
        if "askable" in d:
            assert d["askable"] in ids, d["id"]


def test_ask_and_understand_read_the_layer():
    assert ask.P_QTD == CAT.pattern("qtd") and understand.INTENTS == CAT.intents()
    assert understand.COUNTRY_ALIASES == {"espana": "Spain", "espanha": "Spain"}
    assert [d for _p, d, _n in ask._CAT.breakdowns()] == ["country", "mgmt_level", "job_family", "industry"]


def test_a_hidden_unit_is_not_named_in_the_layer():
    text = " ".join(str(v) for v in (CAT.metrics, CAT.dimensions, CAT.vocabulary, CAT.rules)).lower()
    for unit in views.hidden_units():
        assert unit.lower() not in text


def test_a_broken_catalogue_stops_the_load(tmp_path):
    root = tmp_path / "hr"
    shutil.copytree(HR_SEMANTIC_DIR, root)
    f = root / "chargeability" / "metrics.yaml"
    f.write_text(
        f.read_text(encoding="utf-8").replace("denominator: std_hrs", "denominator: nope"), encoding="utf-8"
    )
    with pytest.raises(CatalogError, match="not a metric"):
        load("chargeability", root)
    g = root / "chargeability" / "vocabulary.yaml"
    g.write_text(g.read_text(encoding="utf-8").replace("pattern: jobfam", "pattern: nope"), encoding="utf-8")
    f.write_text(
        f.read_text(encoding="utf-8").replace("denominator: nope", "denominator: std_hrs"), encoding="utf-8"
    )
    with pytest.raises(CatalogError, match="not defined"):
        load("chargeability", root)


def test_a_ratio_cannot_be_additive(tmp_path):
    root = tmp_path / "hr"
    shutil.copytree(HR_SEMANTIC_DIR, root)
    f = root / "chargeability" / "metrics.yaml"
    f.write_text(
        f.read_text(encoding="utf-8").replace(
            "kind: ratio\n    unit: pct\n    additive: false\n    numerator",
            "kind: ratio\n    unit: pct\n    additive: true\n    numerator",
            1,
        ),
        encoding="utf-8",
    )
    with pytest.raises(CatalogError, match="never additive"):
        load("chargeability", root)


def test_the_api_serves_the_layer():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.hr_semantic import api

    app = FastAPI()
    app.include_router(api.create_router())
    c = TestClient(app)
    index = c.get("/api/semantic/hr").json()
    assert index["areas"] == ["attrition", "chargeability", "hc-plan", "talent-acquisition"]
    body = c.get("/api/semantic/hr/chargeability").json()
    assert {m["id"] for m in body["metrics"]} >= {"chargeability", "chg_hrs", "std_hrs", "goal"}
    # Since ADR-0059 the vocabulary IS served: «attrition» belongs to two areas and only it disambiguates them.
    assert body["vocabulary"]["patterns"] and c.get("/api/semantic/hr/nope").status_code == 404
