# ruff: noqa: F811  (pytest fixtures imported from test_users)
"""Cuentas paralelas (K-078, ISSUE-027): Sub-Ind outside the 7 portfolios are managed in parallel, not "sin bloque".
SYNTHETIC: invented people; tmp SQLite per test.

TRACE: REQ FR-09, FR-15; ADR-0035; ADR-0036; K-078
"""

from __future__ import annotations

from app import users as U
from app.agents.diagnostico import owners
from app.api import missing_rev as MR
from app.api import schemas as S
from app.inbox import perimeter as P
from tests.users.test_users import admin_client, yaml_seed  # noqa: F401


def _row(resp: str | None) -> S.MissingRevRow:
    return S.MissingRevRow(
        contract="c", client="X", missing_revenue=1.0, missing_cci=1.0, recoverable=None, date=None, comment=None,
        responsable=resp,
    )  # fmt: skip


def test_label_is_neutral_fuera_de_portfolio(yaml_seed):
    assert owners.display([], ["TRV"]) == "Fuera de portfolio · TRV"
    assert owners.display(["AG"], ["Sonae"]) == "AG · Fuera de portfolio · Sonae"
    assert U.owner_label_for("Sonae") == "Fuera de portfolio · Sonae"
    assert U.owner_label_for("ns") == "NS · ana" and "sin bloque" not in owners.display([], ["TRV"]).lower()


def test_owners_of_parallel_and_label(yaml_seed):
    U.get_store().update("ana", "boss", perimeters=[U.Perimeter(key="parallel", value="Sonae")])
    assert [u.login for u in U.owners_of_parallel("sonae")] == ["ana"]
    assert U.parallel_of("ana") == ["Sonae"] and U.owners_of_parallel("Airbus") == []
    assert U.owner_label_for("Sonae") == "Fuera de portfolio · Sonae · ana"
    assert owners.display([], ["Sonae"]) == "Fuera de portfolio · Sonae · ana"
    U.get_store().set_active("ana", False, "boss")
    assert U.owners_of_parallel("Sonae") == [] and U.parallel_of("ana") == []


def test_perimeter_of_a_parallel_manager_reaches_its_alerts(yaml_seed):
    U.get_store().update("zed", "boss", perimeters=[U.Perimeter(key="parallel", value="Sonae")])
    assert "path:sonae" in U.perimeters_of("zed")
    per = P.parse_entries(U.perimeters_of("zed"))
    assert P.covers(per, P.Scope(lenses=("responsable",), segments=("Sonae", "Revenue")))
    assert not P.covers(per, P.Scope(lenses=("other",), segments=("Airbus",)))


def test_missing_rev_filter_accepts_both_values():
    for v in ("fuera-portfolio", "sin-bloque"):
        assert MR.matches(_row(None), {"responsable": v}) and not MR.matches(_row("NS"), {"responsable": v})
    assert MR.NO_BLOCK == "fuera-portfolio"


def test_blocks_endpoint_lists_parallel_derived_from_data(admin_client):
    r = admin_client.get("/api/blocks").json()
    assert "parallel" in r
    vals = {p["value"] for p in r["parallel"]}
    assert (
        "0" not in vals and "LS" not in vals
    )  # small accounts bucket and block-owned Sub-Ind are not parallel
    for p in r["parallel"]:
        assert p["label"] == f"Fuera de portfolio · {p['value']}" and p["has_manager"] is False
    if r["parallel"]:
        v = r["parallel"][0]["value"]
        admin_client.put(
            "/api/users/ana",
            json={"perimeters": [{"key": "parallel", "value": v, "lens": None}], "reason": "t"},
        )
        again = {p["value"]: p for p in admin_client.get("/api/blocks").json()["parallel"]}
        assert again[v]["has_manager"] and again[v]["managers"][0]["login"] == "ana"
