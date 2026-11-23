"""B6 on the real Sep FY27 load (-m data): total, by Service Group and the CCI% impact come from the engine.

TRACE: REQ FR-08; review 2026-10-27 B6
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.data


def test_summary_real(real_client):
    s = real_client.get("/api/missing-rev/summary").json()
    assert s["total"] == pytest.approx(1253.61, abs=0.01) and s["rows"] == 19
    assert sum(x["amount"] for x in s["by_service_group"]) == pytest.approx(s["total"], abs=1e-6)
    assert s["cci_pct"] == pytest.approx(0.3057, abs=1e-4) and s["cci_pct_incl_mr"] == pytest.approx(
        0.3182, abs=1e-4
    )
    assert s["impact_bps"] == pytest.approx((s["cci_pct_incl_mr"] - s["cci_pct"]) * 10_000)
    assert round(s["impact_bps"]) == 125
    assert s["bau_k"] is None and s["bau_note"] == "BAU: sin referencia configurada"
    assert sum(e["rows"] for e in s["by_estado"]) == s["rows"]


def test_filters_partition_real(real_client):
    opts = real_client.get("/api/missing-rev/summary").json()["options"]
    tot = sum(r["missing_revenue"] for r in real_client.get("/api/missing-rev").json())
    parts = [
        sum(
            r["missing_revenue"]
            for r in real_client.get("/api/missing-rev", params={"responsable": o["value"]}).json()
        )
        for o in opts["responsable"]
    ]
    assert sum(parts) == pytest.approx(tot, abs=1e-6)  # blocks + "fuera de portfolio" partition the load


def test_parallel_accounts_real(real_client):
    """Cuentas paralelas (K-078): exactly the Sub-Ind of the load that no Responsable block owns (minus "0")."""
    from app.agents.diagnostico import owners
    from app.api import parallel_accounts as PA

    d = real_client.app.state.spp.current()
    par = PA.derive(d)
    print("REAL PARALLEL LIST:", par)
    owned, _ = owners.block_map()
    every = {str(v) for v in d.distinct_frame(["Sub-Ind"])["Sub-Ind"]}
    assert set(par) == {v for v in every if v != "0" and v.casefold() not in owned}
    assert par == ["Airbus", "Amadeus", "PORTUGAL", "Sonae", "TRV"]
    assert [p.value for p in PA.rows(d, [])] == par and not any(p.has_manager for p in PA.rows(d, []))
    rows = real_client.get("/api/missing-rev").json()
    out = [r for r in rows if r["responsable"] is None]
    assert {r["sub_ind"] for r in out} <= set(par) | {
        "0"
    }  # "0" = Pequeñas cuentas (sin cliente), not a parallel account
    assert all(
        r["responsable_label"]
        == (
            "Pequeñas cuentas (sin cliente)"
            if r["sub_ind"] == "0"
            else f"Fuera de portfolio · {r['sub_ind']}"
        )
        for r in out
    )
    assert any(r["sub_ind"] == "Airbus" for r in out), "Missing Rev Airbus row expected in the real load"
    n = {
        v: len(real_client.get("/api/missing-rev", params={"responsable": v}).json())
        for v in ("fuera-portfolio", "sin-bloque")
    }
    assert n["fuera-portfolio"] == n["sin-bloque"] == len(out)
