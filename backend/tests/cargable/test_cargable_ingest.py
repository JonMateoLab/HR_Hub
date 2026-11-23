"""Ingest of the Detalle pivot on a synthetic file: leaf extraction, goals, DQ, header guard."""

from __future__ import annotations

import numpy as np
import pytest

from app.cargable.ingest import SchemaError, build_load, tidy_rows
from tests.cargable.synthetic_detalle import make_raw


@pytest.fixture()
def load():
    return build_load(make_raw(), "0" * 64, "synthetic.xlsx")


def test_only_leaves_become_facts(load):
    f = load.fact
    assert len(f) == 10  # 5 leaves x PTD/QTD; every repeated Total row is ignored
    assert set(f["level"]) == {"Analyst", "Manager", "Leadership"}
    assert f["country"].notna().sum() == 4  # Leadership Spain/Portugal x 2 periods
    assert not (f[["l3", "l4"]] == "Total").any().any()


def test_leaves_add_up_to_root(load):
    for p, scale_h, scale_m in (("PTD", 1, 1), ("QTD", 4, 3)):
        f = load.fact[load.fact["period_type"] == p]
        assert f["fte"].sum() == pytest.approx(19)
        assert f["std_hrs"].sum() == pytest.approx(1900 * scale_h)
        assert f["chg_hrs"].sum() == pytest.approx(1550 * scale_h)
        assert f["mon_var_kusd"].sum() == pytest.approx(-3.6 * scale_m)


def test_chargeability_recomputed_from_hours(load):
    f = load.fact[(load.fact["period_type"] == "PTD") & (load.fact["node_path"] == "A > X") & (load.fact["level"] == "Analyst")]
    assert f["chg"].iloc[0] == pytest.approx(0.9)


def test_dash_placeholder_is_missing_not_zero(load):
    assert load.fact["official_target"].isna().all()  # '-' on every leaf: official targets only exist on subtotals


def test_goals_come_from_service_total_and_root(load):
    g = load.goals[load.goals["period_type"] == "PTD"].set_index("scope")
    assert g.loc["total", "official_target"] == pytest.approx(0.86)
    assert g.loc["l3", "official_target"] == pytest.approx(0.85)
    assert g.loc["l3", "l3"] == "A"


def test_dq_clean_extraction_has_no_failures(load):
    assert load.dq["summary"]["fail"] == 0
    ids = {c["id"]: c for c in load.dq["checks"]}
    assert ids["leaf-sum-equals-root:PTD"]["status"] == "ok"
    assert ids["leaf-sum-equals-root:QTD"]["status"] == "ok"
    assert ids["chg-matches-source"]["status"] == "ok"


def test_dq_flags_leaf_without_any_goal(load):
    c = {c["id"]: c for c in load.dq["checks"]}["no-goal:PTD"]
    assert c["status"] == "warn" and c["rows"] == 1 and c["fte"] == pytest.approx(2.0)


def test_dq_fails_when_leaves_do_not_match_root():
    bad = build_load(make_raw(corrupt_root=True), "0" * 64, "synthetic.xlsx")
    assert bad.dq["summary"]["fail"] >= 1
    assert any(c["id"].startswith("leaf-sum-equals-root") and c["status"] == "fail" for c in bad.dq["checks"])


def test_header_drift_stops_the_load():
    raw = make_raw()
    raw.iloc[1, 10] = "Some other metric"
    with pytest.raises(SchemaError):
        tidy_rows(raw)
    short = make_raw().iloc[:, :40]
    with pytest.raises(SchemaError):
        tidy_rows(short)


def test_manifest_traceability(load):
    m = load.manifest
    assert m["load_id"] == "0" * 12 and m["as_of"] == ["2026-11-15"] and m["rows_fact"] == 10
    assert load.fact["src_row"].min() >= 3  # Excel row numbers, header is rows 1-2
    assert load.fact["src_file"].eq("synthetic.xlsx").all()
    assert np.isfinite(load.fact["fte"]).all()
