"""REAL-data lane (-m data): the API over the real Sep FY27 Book1. Skips with an explicit reason if ../sources
is missing (see tests/conftest.py). Backtest = docs/design/06-EVALUATION.md §1.

TRACE: REQ FR-06, FR-07, FR-09, FR-10 (TDS §8, §6); PRD §9 step 3; ADR-0003
"""

from __future__ import annotations

import pytest

from app.api import schemas as S

pytestmark = pytest.mark.data
LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]


@pytest.fixture(scope="module")
def lens(real_client):
    out = {}
    for lid in LENSES:
        r = real_client.get(f"/api/lenses/{lid}")
        assert r.status_code == 200, r.text
        out[lid] = S.LensResponse.model_validate(r.json())
    return out


def card(resp, kpi):
    return next(c for c in resp.cards if c.kpi == kpi)


def test_cg_lead_cards_match_prd_close(lens):
    r = lens["cg-lead"]
    rev = card(r, "Revenue")
    assert rev.value == pytest.approx(68491.32, abs=0.01)
    assert rev.vs_plan.abs == pytest.approx(-5372.28, abs=0.01)  # standard B/(W) (ADR-0003)
    assert rev.vs_plan.pct == pytest.approx(-0.0727, abs=0.0001)  # -5.372 / 73.864
    assert rev.vs_lfy.pct == pytest.approx(0.0083, abs=0.0005) and rev.vs_lfy.unit == "k€"
    cci = card(r, "CCI%")
    assert cci.value == pytest.approx(0.3057, abs=0.0001) and cci.vs_plan.abs == pytest.approx(
        -0.0203, abs=0.0002
    )
    assert card(r, "Sales").value == pytest.approx(31116.94, abs=0.01)
    assert card(r, "Sales").vs_plan.abs == pytest.approx(-40353.54, abs=0.01)
    assert card(r, "Missing Rev").value == pytest.approx(1253.61, abs=0.01)


def test_adr_0003_both_variants_coexist_and_are_alerted(lens):
    view = lens["cg-lead"].view
    summary = next(c for c in view.children if c.label == "Summary")
    sub_cg = next(c for c in view.children if c.label == "Sub CG")
    assert summary.kpis["Revenue B/(W) Plan Operations"].value == pytest.approx(-5284.67, abs=0.01)
    assert sub_cg.kpis["Revenue B/(W) Plan"].value == pytest.approx(-5372.28, abs=0.01)
    ctrl = [a for a in lens["cg-lead"].alerts if a.level == "control"]
    assert len(ctrl) == 1 and ctrl[0].value == pytest.approx(87.61, abs=0.01)


def test_card_equals_view_cell(lens):
    r = lens["cg-lead"]
    sub_cg = next(c for c in r.view.children if c.label == "Sub CG")
    assert card(r, "Revenue").value == sub_cg.kpis["Revenue"].value == r.view.kpis["Revenue"].value


def test_children_rows_add_up_to_cell(real_client):
    """FR-07 on real data: Book1 rows behind each Sub-CG add up to its Revenue; children add up to the total."""
    root = S.ViewNode.model_validate(real_client.get("/api/views/sub-cg").json())
    total = 0.0
    for kid in root.children:
        d = S.DrillResponse.model_validate(
            real_client.get(
                "/api/drill", params={"view": "sub-cg", "path": kid.path, "page_size": 500}
            ).json()
        )
        pages = d.total // 500 + 1
        rows = list(d.book1_rows)
        for p in range(2, pages + 1):
            rows += real_client.get(
                "/api/drill", params={"view": "sub-cg", "path": kid.path, "page_size": 500, "page": p}
            ).json()["book1_rows"]
        assert len(rows) == d.total
        assert sum(r["Revenue"] or 0 for r in rows) == pytest.approx(kid.kpis["Revenue"].value, abs=0.01)
        total += kid.kpis["Revenue"].value
    assert total == pytest.approx(root.kpis["Revenue"].value, abs=0.01)


def find(alerts, rule, path):
    return next((a for a in alerts if a.rule.startswith(rule) and a.path == path), None)


def test_backtest_known_deviations_all_fire(lens):
    """06-EVALUATION §1: the known deviations of the Sep FY27 close generate an alert. After F-01 the Revenue
    total -5.372 is 94 % small-accounts plan (covered by the unmapped rule): it is explained by the card split,
    not alerted as performance (the performance gap is -300 k$, -0,4 %)."""
    cg = lens["cg-lead"].alerts
    verdicts = {
        "Sales B/(W) Plan total -40.354": find(cg, "Sales B/(W) Plan", "Sub CG"),
        "LS Sales -5.678 vs plan": find(cg, "Sales B/(W) Plan", "Sub CG › LS"),
        "I&S CCI% ~-8 pp vs plan": find(cg, "CCI% B/(W) Plan", "Sub CG › I&S"),
        "Sub-CG 0 with 30.071 Sales Plan": find(cg, "Plan de pequeñas cuentas", "Sub CG › 0"),
        "Missing Rev 1.254": find(cg, "Missing Rev", "Sub CG"),
    }
    missing = [k for k, v in verdicts.items() if v is None]
    assert not missing, f"known deviations without alert: {missing}"
    assert find(cg, "Revenue B/(W) Plan", "Sub CG") is None  # performance gap -0,4 %: below the -5 % rule
    sales = verdicts["Sales B/(W) Plan total -40.354"]
    assert sales.value == -11345.98  # performance (mapped) perimeter, at displayed precision (g14)
    assert sales.split.total == pytest.approx(-40353.54, abs=0.01)  # the PRD headline is still shown
    assert verdicts["LS Sales -5.678 vs plan"].value == pytest.approx(-5678.29, abs=0.01)
    assert verdicts["I&S CCI% ~-8 pp vs plan"].value == pytest.approx(-0.075, abs=0.001)  # -7,5 pp
    assert verdicts["Sub-CG 0 with 30.071 Sales Plan"].value == pytest.approx(30070.65, abs=0.01)
    mr = verdicts["Missing Rev 1.254"]
    assert mr.value == pytest.approx(1253.61, abs=0.01) and mr.contributors[0].label == "CON"
    assert mr.contributors[0].contribution == pytest.approx(739.7, abs=0.05)  # "de los cuales CON 739,7"


def test_top_cause_explains_at_least_30_percent_of_the_gap(lens):
    """06-EVALUATION §2: top-1 cause explains >= 30 % of the parent delta (money alerts with a gap)."""
    checked = 0
    for resp in lens.values():
        for a in resp.alerts:
            if a.level == "control" or not a.contributors or a.unit != "k$" or not a.value:
                continue
            checked += 1
            assert abs(a.contributors[0].contribution) / abs(a.value) >= 0.30, a.id
    assert checked >= 10


def test_alerts_per_lens_within_alarm(lens):
    counts = {k: len(v.alerts) for k, v in lens.items()}
    assert all(n <= 15 for n in counts.values()), counts  # S5 alarm: > 15 is noise


def test_missing_rev_real(real_client):
    rows = [S.MissingRevRow.model_validate(r) for r in real_client.get("/api/missing-rev").json()]
    assert sum(r.missing_revenue for r in rows) == pytest.approx(1253.61, abs=0.01)
    assert len({r.contract for r in rows}) == len(rows)  # unique keys for the UI


def test_reconciliation_maps_to_types(real_client):
    rep = S.ReconciliationReport.model_validate(real_client.get("/api/reconciliation").json())
    assert len(rep.sheets) == 12
    assert all(
        s.match_pct is None or 0 <= s.match_pct <= 1 for s in rep.sheets
    )  # fraction, as the portal expects


def test_filters_options_are_real(real_client):
    f = S.FiltersResponse.model_validate(real_client.get("/api/filters").json())
    assert "CON" in f.group and "Q1" in f.period and "Sep" in f.period and "G2K Nat" in f.gbucket
    r = real_client.get("/api/lenses/cg-lead", params={"filters": '{"group":"CON"}'}).json()
    assert 0 < r["cards"][0]["value"] < 68491.32


# ---------------------------------------------------------------- P1 controller review (F-01..F-07), real Sep FY27
def test_p1_f01_revenue_split_identity_and_numbers(lens):
    sp = card(lens["cg-lead"], "Revenue").vs_plan.split
    assert sp.total == pytest.approx(-5372.28, abs=0.01)
    assert sp.performance == pytest.approx(-300.09, abs=0.01) and sp.small_accounts == pytest.approx(
        -5072.19, abs=0.01
    )
    assert sp.performance + sp.small_accounts == pytest.approx(sp.total, abs=1e-6)
    sales = card(lens["cg-lead"], "Sales").vs_plan.split
    assert sales.small_accounts == pytest.approx(-29007.56, abs=0.01)
    assert sales.performance + sales.small_accounts == pytest.approx(-40353.54, abs=0.01)


def test_p1_f01_no_performance_alert_blames_small_accounts(lens):
    for r in lens.values():
        for a in r.alerts:
            if a.rule.startswith(("Revenue", "Sales", "CCI")):
                assert "Pequeñas cuentas" not in " ".join(c.label for c in a.contributors) + a.action, a.id
    # Revenue is no longer an ALERT driver at CG Lead: performance gap is -0.4 %
    assert card(lens["cg-lead"], "Revenue").severity == "OK"


def test_p1_f02_gilc_absurd_values_are_not_significant(lens):
    mm = lens["mid-market"].view
    flagged = [k for k in mm.children if k.kpis["Sales GILC%"].significant is False]
    assert all(abs(k.kpis["Sales GILC%"].value) > 1 or k.kpis["Sales GILC%"].base_py < 50 for k in flagged)
    assert all(k.kpis["Sales GILC%"].base_py is not None for k in mm.children)
    ok = [k for k in mm.children if k.kpis["Sales GILC%"].significant]
    assert ok and all(abs(k.kpis["Sales GILC%"].value) <= 1 for k in ok)


def test_p1_f03_bd_has_no_plan(lens):
    bd = lens["cg-lead"].view.kpis["BD B/(W) Plan"]
    assert bd.value is None and bd.note == "Sin plan de BD"


def test_p1_f04_variant_and_f06_f07_flags(lens):
    cg = lens["cg-lead"]
    assert card(cg, "Revenue").vs_plan.variant == "standard"
    summ = next(c for c in cg.view.children if c.label == "Summary")
    assert summ.kpis["Revenue B/(W) Plan Operations"].variant == "operations"
    assert all(a.provisional for r in lens.values() for a in r.alerts)
    mm = lens["mid-market"]
    assert mm.reclassified_nodes > 0
    pt = next(k for k in mm.view.children if k.label == "PRD-Portugal")
    assert pt.reclassified.delta == pytest.approx(174.815, abs=0.01) and pt.reclassified.kpi == "Sales"


def test_p1_location_roots(lens):
    for lid, root in [("cg-lead", "SPP PRD"), ("mid-market", "Mid Market"), ("clusters", "Clusters")]:
        locs = [a.location for a in lens[lid].alerts if a.level != "control"]
        assert locs and all(
            loc == f"Total {root}" or loc.startswith(("CG Lead › ", f"{root} › ")) for loc in locs
        )
