"""Controller findings (g5): reconciliation causes + verdict per sheet, /quality verdict and deduplicated
unmapped-plan card, B/(W) variant declared in the export. SYNTHETIC data only.

TRACE: REQ FR-02, FR-04, FR-05, FR-10; ADR-0003
"""

from __future__ import annotations

import json

import openpyxl

from app.api import quality as Q
from app.api import schemas as S
from app.engine.export import BW_NOTE, build_prd_close
from app.engine.reconcile import cause_key, explained_pct, summarise_diffs


def _diff(kpi="Sales", delta=10.0, cls="reclassification", note="offsets x", row_kind="row", path=("A", "X")):
    return {"view": "mm", "path": list(path), "column": kpi, "kpi": kpi, "sheet_value": 1.0,
            "engine_value": 1.0 + delta, "delta": delta, "row_kind": row_kind, "class": cls, "note": note}  # fmt: skip


# ------------------------------------------------------------------ reconcile reporting
def test_cause_keys():
    assert cause_key("reclassification", "offsets x", "row") == "reclassification"
    assert (
        cause_key("reclassification", "derived from a reclassified amount in the same row", "row")
        == "reclassification_derived"
    )
    assert cause_key("unknown", "", "missing-in-sheet") == "missing-in-sheet"
    assert cause_key("unknown", "", "row") == "unknown"


def test_summary_groups_by_cause_with_delta_per_unit():
    diffs = [
        _diff(delta=10.0),
        _diff(delta=-10.0),
        _diff(kpi="CCI%", delta=0.1, note="derived from a reclassified amount"),
    ]
    s = summarise_diffs(diffs)
    assert s["verdict"] == "explicado" and s["explained"] == 3 and s["unexplained"] == 0
    amount = next(c for c in s["causes"] if c["key"] == "reclassification")
    assert amount["count"] == 2 and amount["abs_delta"] == {"k$": 20.0} and amount["net_delta"] == {"k$": 0.0}
    assert (
        next(c for c in s["causes"] if c["key"] == "reclassification_derived")["abs_delta"] == {}
    )  # ratios are counted, not summed


def test_summary_unexplained_and_ok():
    assert summarise_diffs([])["verdict"] == "ok"
    s = summarise_diffs([_diff(), _diff(cls="unknown", note="")])
    assert s["verdict"] == "sin_explicar" and s["unexplained"] == 1
    assert (
        explained_pct(10, 7, [_diff(), _diff(cls="unknown", note="")]) == 80.0
    )  # 7 matched + 1 explained of 10


# ------------------------------------------------------------------ /quality
DQ = {
    "empty_dimensions": [
        {"dimension": d, "rows_zero": 5, "rows_blank": 0, "impact_zero": {"Sales": 1.0, "Revenue": 2.0, "Sales Plan": 300.0, "Revenue Plan": 0.0}, "impact_blank": {}}
        for d in ("Sub-CG", "Sub-Ind", "Cluster", "MM-Cluster", "Segment", "G Bucket", "Industry")
    ],
    "alias_families": [], "undefined_kpis": {}, "zero_period_rows": {}, "bw_coherence": {},
}  # fmt: skip


def test_unmapped_plan_is_one_card_with_dimensions_and_links():
    issues = Q.build_issues(DQ)
    assert [i.type for i in issues] == ["unmapped_plan"]
    card = issues[0]
    assert card.title.startswith("Pequeñas cuentas (sin cliente)") and "Sin asignar" not in card.title
    assert [d.dimension for d in card.dimensions] == [
        "Sub-CG",
        "Sub-Ind",
        "Cluster",
        "MM-Cluster",
        "Segment",
        "G Bucket",
        "Industry",
    ]
    assert card.dimensions[0].link == "/explore/sub-cg?path=0"
    assert all(d.bucket == "Pequeñas cuentas (sin cliente)" for d in card.dimensions)
    assert card.links and card.severity == "aviso"


def _sheet(name, pct, matched, cells, diffs):
    return {"sheet": name, "pct": pct, "cells_compared": cells, "cells_matched": matched, "diffs": diffs}


def test_verdict_rules():
    issues = Q.build_issues(DQ)
    ok_rep = {"sheets": [_sheet("MM", 100.0, 10, 10, [])]}
    v = Q.verdict(issues, ok_rep, {"rows": 5})
    assert v.ready and v.label == "Listo para distribuir" and v.blockers == 0 and v.warnings == 1
    # below 98 % but every difference explained -> warning, not blocker
    expl = {"sheets": [_sheet("MM", 90.0, 90, 100, [_diff()] * 10)]}
    v = Q.verdict(issues, expl, {"rows": 5})
    assert v.ready and v.warnings == 2 and "explicadas" in v.reasons[0].text and "90,0 %" in v.reasons[0].text
    # below 98 % with unexplained differences -> blocker
    bad = {"sheets": [_sheet("MM", 90.0, 90, 100, [_diff(cls="unknown", note="")] * 10)]}
    v = Q.verdict(issues, bad, {"rows": 5})
    assert not v.ready and v.blockers == 1 and v.label == "1 bloqueo · 1 aviso"
    assert v.reasons[0].link == "/reconciliation?sheet=MM"
    # load errors block; unmeasured reconciliation is a warning
    v = Q.verdict([], None, {"rows": 5, "errors": ["Book1 inválido"]})
    assert v.blockers == 1 and v.warnings == 1


def test_quality_endpoint_has_verdict(synthetic_client):
    q = S.DQReport.model_validate(synthetic_client.get("/api/quality").json())
    assert q.verdict is not None and q.verdict.label


# ------------------------------------------------------------------ /reconciliation
def test_reconciliation_endpoint_causes_and_verdict(synthetic_state, synthetic_client):
    load_id = synthetic_state.current().load_id
    synthetic_state.reports_dir.mkdir(parents=True, exist_ok=True)
    rep = {
        "load": {"load_id": load_id}, "target_pct": 98.0,
        "sheets": [
            {"sheet": "MM", "pct": 90.0, "meets_target": False, "cells_compared": 100, "cells_matched": 90,
             "diffs": [_diff(delta=5.0, path=("0", "Edge")), _diff(delta=-5.0, path=("PT", "Edge"))] + [_diff(kpi="B2B", delta=0.1, note="derived from a reclassified amount")] * 8},
            {"sheet": "Sub CG", "pct": 100.0, "meets_target": True, "cells_compared": 10, "cells_matched": 10, "diffs": []},
        ],
    }  # fmt: skip
    (synthetic_state.reports_dir / "reconciliation.json").write_text(json.dumps(rep), encoding="utf-8")
    r = S.ReconciliationReport.model_validate(synthetic_client.get("/api/reconciliation").json())
    mm, ok = r.sheets
    assert mm.verdict == "explicado" and mm.explained == 10 and mm.unexplained == 0 and r.all_explained
    assert "por debajo del 98 %" in mm.verdict_text
    top = mm.causes[0]
    assert (
        top.key == "reclassification"
        and top.count == 2
        and top.abs_delta == {"k$": 10.0}
        and top.net_delta == {"k$": 0.0}
    )
    d0 = mm.differences[0]
    assert d0.delta == 5.0 and d0.unit == "k$" and d0.explained and d0.link.startswith("/explore/mm?path=")
    assert ok.verdict == "ok" and ok.verdict_text == "Sin diferencias"


# ------------------------------------------------------------------ export: variant declared, values untouched
def test_export_declares_bw_variant_and_note(synthetic_state):
    data, _ = build_prd_close(synthetic_state.repo, tracking_db=None, reconciliation=None)
    import io

    wb = openpyxl.load_workbook(io.BytesIO(data))
    notes = [c.value for row in wb["Summary"].iter_rows(max_row=12) for c in row if c.value == BW_NOTE]
    assert (
        notes == [BW_NOTE]
        and BW_NOTE == "B/(W) Plan: variante Operations (como el PRD); estándar en Evolution (ADR-0003)"
    )
    assert all(BW_NOTE != c.value for row in wb["Evolution"].iter_rows() for c in row)
    meta = list(wb["_meta"].iter_rows(values_only=True))
    hdr = next(i for i, r in enumerate(meta) if r[4] == "Variante B/(W) Plan")
    variants = {r[0]: r[4] for r in meta[hdr + 1 : hdr + 13]}
    assert variants["Summary"].startswith("Operations") and variants["SG"].startswith("Operations")
    assert (
        variants["Evolution"] == "estándar"
        and variants["Sub CG"] == "estándar"
        and variants["Missing Rev"] == "Sin B/(W) Plan"
    )
