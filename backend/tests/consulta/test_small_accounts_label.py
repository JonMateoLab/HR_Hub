"""K-074: the "0" bucket is the small-accounts portfolio plan without client; every Consulta component shows it as
"Pequeñas cuentas (sin cliente)" (raw "0" stays in paths / provenance), like the portal (label_text).

TRACE: K-074; ADR-0018 amendment; REQ FR-11
"""

from __future__ import annotations

from app.agents.consulta import catalog as C
from app.agents.diagnostico.engine import label_text

SMALL = "Pequeñas cuentas (sin cliente)"


def test_label_display_matches_the_portal_label():
    assert C.label_display("0") == SMALL == label_text("0")
    assert C.fence_label("0") == SMALL
    assert C.label_display(None) == "(vacío)"


def test_label_roundtrip_and_legacy_alias_in_filters():
    assert C.label_from_display(SMALL) == "0"
    assert C.label_from_display("Sin asignar (0)") == "0"  # old chips / history still resolve
    assert C.label_from_display("(vacío)") is None


def test_v1_tools_show_small_accounts_but_keep_raw_path(tools):
    res = tools.call("get_kpis", group_by="Sub-CG", kpis=["Revenue"])
    labels = [r["group"]["Sub-CG"] for r in res["rows"]]
    assert SMALL in labels and "Sin asignar (0)" not in labels
    tb = tools.call("make_table", group_by="Sub-CG", columns=["Revenue"])["component"]
    row = next(r for r in tb["rows"] if r["label"] == SMALL)
    assert row["path"] == "0"  # raw label kept for drill paths
    # filtering by the displayed label still works
    assert tools.call("get_kpis", filters={"Sub-CG": SMALL}, kpis=["Revenue"])["row_count"] > 0
