"""Ingest unit tests (SYNTHETIC fixtures). TRACE: FR-01, FR-02; TDS §4."""

from __future__ import annotations

import pytest

from app.ingest.loader import IngestError, validate_and_coerce
from app.ingest.normalise import normalise_dimensions, stringify_label
from app.ingest.pipeline import build_load
from app.ingest.schema import load_schema, normalise_column_name
from app.repo.base import FinancialsRepository
from app.repo.parquet import ParquetRepository
from tests.synthetic import base_row, make_raw_book1, synthetic_rows


def test_schema_has_95_columns():
    s = load_schema()
    assert len(s.names) == 95 and s.expected_columns == 95
    assert len(set(s.names)) == 95


def test_column_name_normalisation_collapses_newline():
    assert normalise_column_name("CTD\nRev") == "CTD Rev"
    assert normalise_column_name("  Sales   Restated ") == "Sales Restated"


def test_validate_rejects_missing_and_unexpected():
    df = make_raw_book1([base_row()])
    bad = df.drop(columns=["Sales"]).assign(Bogus=1)
    with pytest.raises(IngestError) as e:
        validate_and_coerce(bad)
    assert e.value.missing == ["Sales"] and e.value.unexpected == ["Bogus"]


def test_validate_rejects_non_numeric_metric():
    df = make_raw_book1([base_row()])
    df["Sales"] = df["Sales"].astype(object)
    df.loc[0, "Sales"] = "abc"
    with pytest.raises(IngestError) as e:
        validate_and_coerce(df)
    assert e.value.bad_metrics == {"Sales": 1}


def test_stringify_keeps_zero_as_category_and_blank_as_none():
    assert stringify_label(0) == "0"
    assert stringify_label(0.0) == "0"
    assert stringify_label(None) is None
    assert stringify_label(float("nan")) is None
    assert stringify_label("") is None
    assert stringify_label("Consumer ") == "Consumer "


def test_normalise_keeps_raw_and_applies_aliases():
    rows = [
        base_row(**{"Industry": "Industrials", "MM-Cluster": "Consumer "}),
        base_row(**{"Industry": "INDUSTRIALS", "MM-Cluster": "Consumer"}),
    ]
    df = validate_and_coerce(make_raw_book1(rows))
    out = normalise_dimensions(df, load_schema().dimensions)
    assert list(out["Industry"]) == ["INDUSTRIALS", "INDUSTRIALS"]
    assert list(out["Industry_raw"]) == ["Industrials", "INDUSTRIALS"]
    assert list(out["MM-Cluster"]) == ["Consumer", "Consumer"]
    assert list(out["MM-Cluster_raw"]) == ["Consumer ", "Consumer"]
    assert "Sub-Ind_raw" not in out.columns  # untouched dimensions get no *_raw


def test_build_load_manifest_and_dq():
    rows = synthetic_rows()
    load = build_load(make_raw_book1(rows), "ab" * 32, "synthetic.xlsx")
    m = load.manifest
    assert m["rows"] == len(rows) and m["rows_by_source"] == {"EAC": 1, "MMB": len(rows) - 1}
    assert m["period"] == {"quarter": "Q1", "month": "Sep"}
    assert m["load_id"] == "ab" * 6
    dq = load.dq
    assert set(dq) >= {
        "empty_dimensions",
        "alias_families",
        "undefined_kpis",
        "zero_period_rows",
        "bw_coherence",
    }
    # synthetic Sub-CG has the '0' category -> check 1 must see it
    assert any(e["dimension"] == "Sub-CG" and e["rows_zero"] > 0 for e in dq["empty_dimensions"])
    # Service Dimension has case variants -> check 2
    assert any(e["dimension"] == "Service Dimension" for e in dq["alias_families"])


def test_zero_month_rows_flagged():
    rows = [base_row(), base_row(Month=0, Quarter=0, B="Missing Revenues")]
    load = build_load(make_raw_book1(rows), "cd" * 32, "synthetic.xlsx")
    z = load.dq["zero_period_rows"]
    assert z["Month"]["rows"] == 1 and z["Quarter"]["rows"] == 1
    assert load.manifest["period"]["month"] == "Sep"


def test_parquet_repository_roundtrip(tmp_path):
    load = build_load(make_raw_book1(synthetic_rows()), "ef" * 32, "synthetic.xlsx")
    repo = ParquetRepository(tmp_path / "loads")
    assert isinstance(repo, FinancialsRepository)
    assert repo.current_load_id() is None
    repo.save_load(load)
    assert repo.current_load_id() == load.load_id
    back = repo.get_fact()
    assert len(back) == len(load.fact) and list(back.columns) == list(load.fact.columns)
    assert repo.get_manifest()["sha256"] == "ef" * 32
    assert "summary" in repo.get_dq()


def test_read_book1_keeps_na_labels_and_header_row_1(tmp_path):
    """'N/A' is a real label (Country/ Location); pandas would turn it into NaN by default."""
    import openpyxl

    from app.ingest.loader import read_book1

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Country/ Location", "CTD\nRev", "Sales"])
    ws.append(["N/A", 1.5, None])
    ws.append([None, 2.0, 3.0])
    ws.append(["Spain", None, 4.0])
    p = tmp_path / "tiny.xlsx"
    wb.save(p)
    df = read_book1(p)
    assert list(df.columns) == ["Country/ Location", "CTD Rev", "Sales"]
    assert df["Country/ Location"].tolist()[0] == "N/A"
    assert df["Country/ Location"].isna().tolist() == [False, True, False]
    assert df["Sales"].isna().tolist() == [True, False, False]
