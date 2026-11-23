"""Semantic layer coverage and drift tests (config/semantic_layer.yaml is the single source of truth).

TRACE: REQ FR-11 (TDS §7); K-050..K-061; K-030
"""

from __future__ import annotations

import pytest
import yaml

from app.agents.consulta.semantic import (
    client_alias_index,
    load_semantic_layer,
    render_vocabulary,
    simplify_name,
)
from app.engine.kpis import COLUMN_CURRENCY, KPI_SPECS
from app.paths import CONFIG_DIR


def _columns():
    return yaml.safe_load((CONFIG_DIR / "columns.yaml").read_text(encoding="utf-8"))["columns"]


def test_every_book1_column_is_classified_exactly_once():
    L = load_semantic_layer()
    dims = [d.column for d in L.dimensions]
    meas = [m.column for m in L.measures]
    ign = [i["column"] for i in L.ignored_columns]
    allc = dims + meas + ign
    assert len(allc) == len(set(allc)), "a column is classified twice"
    schema = {c["name"]: c["role"] for c in _columns()}
    assert set(allc) == set(schema), set(schema) ^ set(allc)
    for c in dims:
        assert schema[c] == "dimension"
    for c in meas:
        assert schema[c] == "metric"
    assert all(i["reason"] for i in L.ignored_columns)


def test_kpis_match_the_engine():
    L = load_semantic_layer()
    assert [k.key for k in L.kpis] == [s.key for s in KPI_SPECS]
    assert {k.key: k.unit for k in L.kpis} == {s.key: s.unit for s in KPI_SPECS}


def test_measure_units_agree_with_engine_currency():
    for m in load_semantic_layer().measures:
        if m.column in COLUMN_CURRENCY and m.queryable:
            assert m.unit == COLUMN_CURRENCY[m.column], m.column


def test_non_additive_and_undocumented_measures_are_not_queryable():
    L = load_semantic_layer()
    for m in L.measures:
        if "CCI % Backlog" in m.column or m.column in ("Book to Bill", "Sales GILC", "Revenue GILC"):
            assert not m.queryable and not m.additive and m.refuse_reason, m.column
        if not m.queryable:
            assert m.refuse_reason, f"{m.column} not queryable without a reason"
        if m.queryable:
            assert m.unit in ("k$", "k€") and m.additive, m.column


def test_hierarchy_declarations_follow_the_ledger():
    L = load_semantic_layer()
    h = {d.column: d.hierarchy for d in L.dimensions}
    assert h["Sub-Ind"].kind == "nested" and h["Sub-Ind"].parent == "Sub-CG"
    assert h["Customer Name"].parent == "Master Client Level 1 Name"
    assert h["Parent WBS"].parent == "Contract Name"
    assert h["Cluster"].kind == "cross" and h["Sub-CG"].kind == "cross"
    assert L.dimension("MM-Cluster").requires_filter == {"Segment": "MM-PRD"}
    for d in L.dimensions:
        if d.hierarchy.kind == "nested":
            assert L.dimension(d.hierarchy.parent) is not None


def test_lenses_cover_lenses_yaml():
    lenses = yaml.safe_load((CONFIG_DIR / "lenses.yaml").read_text(encoding="utf-8"))["lenses"]
    assert set(load_semantic_layer().lenses) == set(lenses)


def test_synonyms_do_not_collide_across_dimensions():
    seen: dict[str, str] = {}
    for d in load_semantic_layer().dimensions:
        for s in [d.column, *d.es, *d.en]:
            k = " ".join(s.split()).casefold()
            assert seen.setdefault(k, d.column) == d.column, f"synonym {s!r} maps to two dimensions"


def test_vocabulary_is_rendered_from_the_layer():
    v = render_vocabulary()
    for needle in (
        "Master Client Level 1 Name",
        "cuenta",
        "NUNCA se consultan",
        "Total CCI % Backlog",
        "Sin fuente",
        "D6",
        "k€",
    ):
        assert needle in v
    assert "MM-PRD" in v and "TRANSVERSAL" in v


def test_simplify_name_and_alias_index():
    assert simplify_name("GRUPO FERROVIAL, S.A") == "ferrovial"
    assert simplify_name("CORTE INGLES S.A., E") == "corte ingles"
    idx = client_alias_index(["CORTE INGLES S.A., E", "GRUPO FERROVIAL, S.A", "ACME", "ACME LTD"])
    assert idx["el corte ingles"] == "CORTE INGLES S.A., E" and idx["ferrovial"] == "GRUPO FERROVIAL, S.A"
    assert "acme" not in idx  # ambiguous automatic alias is dropped


@pytest.mark.data
def test_curated_client_aliases_exist_in_book1(real_load):
    names = set(real_load.fact["Master Client Level 1 Name"].dropna())
    for alias, target in load_semantic_layer().entities["master_client_l1"]["aliases"].items():
        assert target in names, f"{alias!r} -> {target!r} not in Book1"


@pytest.mark.data
def test_declared_dimension_values_exist_in_book1(real_load):
    for d in load_semantic_layer().dimensions:
        if d.values:
            actual = {str(v) for v in real_load.fact[d.column].dropna().unique()}
            assert set(d.values) <= actual, d.column
