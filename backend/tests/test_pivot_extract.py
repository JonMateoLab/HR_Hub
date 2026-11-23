"""Pivot extractor on a SYNTHETIC minimal OOXML package + (data lane) on the real reference PRD.

TRACE: REQ FR-03 (TDS §5.1); K-010, K-011, K-014, K-018, K-021
"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
import yaml

from app.engine.pivot_extract import extract_views, write_views
from app.engine.views import ViewDef, load_view_defs
from app.paths import PRD_REF_PATH, VIEWS_DIR

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def make_synthetic_prd(path: Path) -> Path:
    """SYNTHETIC package: sheet 'MM' with one pivot. Segment page filter selects item index 2, whose
    ``x`` is 1 -> 'MM-PRD' (sharedItems[2] would wrongly give 'OTHER')."""
    parts = {
        "xl/workbook.xml": f'<workbook {NS} {R}><sheets><sheet name="MM" sheetId="1" r:id="rId1"/></sheets>'
        '<pivotCaches><pivotCache cacheId="4" r:id="rId2"/></pivotCaches></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{PKG}">'
        '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Target="pivotCache/pivotCacheDefinition1.xml"/></Relationships>',
        "xl/worksheets/_rels/sheet1.xml.rels": f'<Relationships xmlns="{PKG}">'
        '<Relationship Id="rId1" Target="../pivotTables/pivotTable1.xml"/></Relationships>',
        "xl/pivotCache/pivotCacheDefinition1.xml": f"<pivotCacheDefinition {NS}><cacheFields>"
        '<cacheField name="Segment"><sharedItems><s v="G2K"/><s v="MM-PRD"/><s v="OTHER"/></sharedItems></cacheField>'
        '<cacheField name="Sub-CG"><sharedItems><s v="A"/><s v="B"/><m/></sharedItems></cacheField>'
        '<cacheField name="Sales"><sharedItems containsNumber="1"/></cacheField>'
        "</cacheFields></pivotCacheDefinition>",
        "xl/pivotTables/pivotTable1.xml": f'<pivotTableDefinition {NS} name="PT" cacheId="4">'
        '<location ref="A9:C12"/><pivotFields count="3">'
        '<pivotField axis="axisPage"><items count="4"><item x="2"/><item x="0"/><item x="1"/><item t="default"/></items></pivotField>'
        '<pivotField axis="axisRow" sortType="descending"><items count="4"><item x="0" h="1"/><item x="1"/><item x="2"/>'
        '<item t="default"/></items><autoSortScope><pivotArea><references count="1"><reference field="4294967294">'
        '<x v="0"/></reference></references></pivotArea></autoSortScope></pivotField>'
        '<pivotField dataField="1"/></pivotFields>'
        '<rowFields count="1"><field x="1"/></rowFields>'
        '<pageFields count="1"><pageField fld="0" item="2"/></pageFields>'
        '<dataFields count="1"><dataField name=" Sales" fld="2"/></dataFields></pivotTableDefinition>',
    }
    with zipfile.ZipFile(path, "w") as z:
        for name, xml in parts.items():
            z.writestr(name, xml)
    return path


def test_page_filter_resolves_double_hop(tmp_path):
    views = extract_views(make_synthetic_prd(tmp_path / "synthetic_prd.xlsx"))
    v = next(x for x in views if x["id"] == "mm")
    assert v["filters"]["Segment"] == {"include": ["MM-PRD"]}  # NOT "OTHER" and NOT "G2K"


def test_hidden_row_items_blank_and_sort_and_columns(tmp_path):
    views = extract_views(make_synthetic_prd(tmp_path / "synthetic_prd.xlsx"))
    v = next(x for x in views if x["id"] == "mm")
    assert v["hidden_row_items"] == {"Sub-CG": ["A"]}
    assert v["rows"] == ["Sub-CG"] and v["location"] == "A9:C12"
    assert v["sort"] == [{"by": "Sales", "order": "descending"}]
    assert v["columns"] == [{"header": "Sales", "kpi": "Sales", "agg": "sum"}]


def test_summary_is_an_alias_of_sg_ytd(tmp_path):
    views = extract_views(make_synthetic_prd(tmp_path / "synthetic_prd.xlsx"))
    s = next(x for x in views if x["id"] == "summary")
    assert s["source_view"] == "sg-ytd" and "rows" not in s


def test_write_views_roundtrips_into_viewdefs(tmp_path):
    views = extract_views(make_synthetic_prd(tmp_path / "synthetic_prd.xlsx"))
    paths = write_views(views, tmp_path / "views")
    assert {p.stem for p in paths} == {"mm", "summary"}
    defs = load_view_defs(tmp_path / "views")
    assert isinstance(defs["mm"], ViewDef) and defs["mm"].filters["Segment"].include == ["MM-PRD"]


# ---------------------------------------------------------------- committed definitions
def test_committed_views_load_and_cover_the_twelve_sheets():
    defs = load_view_defs()
    sheets = {d.sheet for d in defs.values()}
    assert sheets == {
        "Summary",
        "Sub CG",
        "Sub Ind",
        "Cluster",
        "Client Segment",
        "MM",
        "Responsable",
        "Industry",
        "Evolution",
        "SG",
        "Client Detail PRD",
    }  # fmt: skip (Missing Rev is a manual list, compared by reconcile)
    assert sum(d.pivot is not None for d in defs.values()) == 21  # 21 pivot tables
    assert len([d for d in defs.values() if d.sheet == "Responsable"]) == 7  # K-018
    assert defs["summary"].source_view == "sg-ytd"  # K-021
    # Summary shows the Operations B/(W) Plan columns of the SG YTD block (K-015)
    assert defs["summary"].column_aliases["Rev B/(W) Plan"] == "Revenue B/(W) Plan Operations"


def test_committed_mm_view_filters_mm_prd_not_g2k():
    mm = load_view_defs()["mm"]
    assert mm.filters["Segment"].include == ["MM-PRD"]
    assert mm.hidden_row_items["Segment Classification-NEW"] == ["0", "Large Enterprise"]


def test_responsable_blocks_have_visible_sub_ind_include_lists():
    resp = [d for d in load_view_defs().values() if d.sheet == "Responsable"]
    assert {d.block for d in resp} == {"NS", "JMP", "AM", "JC", "BP", "AG", "MO"}
    for d in resp:
        assert d.rows == ["Sub-Ind", "Master Client Level 1 Name"]
        assert d.filters["Sub-Ind"].include  # visible Sub-Ind list


@pytest.mark.data
def test_generated_views_are_up_to_date_with_the_reference_prd():
    """The committed config/views/*.yaml must equal a fresh extraction (diff reviewed on regeneration)."""
    if not PRD_REF_PATH.exists():
        pytest.skip(f"SKIPPED (not passed): reference PRD not found at {PRD_REF_PATH}")
    fresh = {v["id"]: v for v in extract_views(PRD_REF_PATH)}
    committed = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in VIEWS_DIR.glob("*.yaml")}
    assert set(fresh) == set(committed)
    for vid, v in fresh.items():
        assert yaml.safe_load(yaml.safe_dump(v, sort_keys=False)) == committed[vid], vid
