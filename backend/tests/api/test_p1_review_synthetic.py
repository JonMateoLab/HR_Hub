"""SYNTHETIC unit lane for the P1 controller-review fixes F-01..F-07 + location labels (invented numbers).

TRACE: REQ FR-06, FR-09; review-2026-10-26 F-01..F-07; ISSUE-013..019; ADR-0003, ADR-0018
"""

from __future__ import annotations

import json

import pytest

from app.agents.diagnostico import engine as D
from app.agents.diagnostico.metrics import plan_split
from app.agents.diagnostico.rules import load_rulebook
from app.api import nodes as N
from app.api import schemas as S
from app.engine.kpis import compute_kpis
from app.engine.views import ViewNode

LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]
SMALL = "Pequeñas cuentas (sin cliente)"


def lens(client, lid):
    r = client.get(f"/api/lenses/{lid}")
    assert r.status_code == 200, r.text
    return S.LensResponse.model_validate(r.json())


# ---------------------------------------------------------------- F-01 identity
@pytest.mark.parametrize("lid", LENSES)
def test_f01_card_split_identity(synthetic_client, lid):
    for c in lens(synthetic_client, lid).cards:
        sp = c.vs_plan.split if c.vs_plan else None
        if sp is None:
            continue
        assert sp.performance + sp.small_accounts == pytest.approx(sp.total, abs=1e-6)
        assert sp.total == pytest.approx(c.vs_plan.abs, abs=1e-6)


def test_f01_synthetic_cg_lead_small_accounts_is_the_zero_node(synthetic_client):
    r = lens(synthetic_client, "cg-lead")
    rev = next(c for c in r.cards if c.kpi == "Revenue")
    assert rev.vs_plan.split.small_accounts == pytest.approx(50 - 400)  # node "0": Revenue 50 vs plan 400
    assert rev.vs_plan.split.total == pytest.approx(rev.vs_plan.abs)
    assert rev.vs_plan.variant == "standard"


def test_f01_performance_alerts_never_blame_small_accounts(synthetic_client):
    for lid in LENSES:
        for a in lens(synthetic_client, lid).alerts:
            if a.rule.startswith(("Revenue", "Sales", "CCI")):
                assert SMALL not in [c.label for c in a.contributors], a.id
                assert SMALL not in a.action, a.id
    assert any(
        a.rule.startswith("Plan de pequeñas cuentas") for a in lens(synthetic_client, "cg-lead").alerts
    )


def test_plan_split_nested_zero_node_is_counted_once():
    keys = ["Revenue", "Revenue B/(W) Plan"]

    def n(path, rev, bw, kids=()):
        s = {"Revenue": rev, "Revenue B/(W) Plan": bw}
        return ViewNode(path, path[-1] if path else None, len(path), compute_kpis(s, keys), s, list(kids))

    zero = n(("F", "0"), 10, -40, [n(("F", "0", "0"), 10, -40)])
    root_sums = {"Revenue": 110, "Revenue B/(W) Plan": -50}
    f = n(("F",), 110, -50, [n(("F", "A"), 100, -10), zero])
    root = ViewNode((), None, 0, compute_kpis(root_sums, keys), root_sums, [f])
    sp = plan_split(root, "Revenue", "Revenue B/(W) Plan")
    assert (sp.total, sp.small_accounts, sp.performance) == (-50, -40, -10)


# ---------------------------------------------------------------- F-02 GILC significance
@pytest.mark.parametrize(
    ("value", "py", "ok"),
    [(0.05, 1000.0, True), (-0.9, 1000.0, True), (-1.3, 1000.0, False), (6.4, 1000.0, False), (11.0, 1000.0, False), (-1_095_596.6, 417.0, False),
     (0.0, 0.0, False), (0.2, 49.9, False), (0.2, 50.0, True), (None, 1000.0, False)],
)  # fmt: skip
def test_f02_gilc_significance(value, py, ok):
    assert N.gilc_significance(value, py) is ok


def test_f02_kpi_value_flags_and_omits_unset_flags():
    sums = {"Sales Restated": 5.0, "Sales Prior Year": 0.0, "Revenue": 1.0}
    node = ViewNode(("X",), "X", 1, compute_kpis(sums, ["Sales GILC%", "Revenue"]), sums, [])
    kv = N._kpi_value(node, "Sales GILC%")
    assert kv.significant is False and kv.base_py == 0.0
    dumped = json.loads(N._kpi_value(node, "Revenue").model_dump_json())
    assert dumped == {"value": 1.0, "unit": "k$"}  # no null flags on the wire


def test_f02_view_gilc_cells_carry_flag(synthetic_client):
    view = lens(synthetic_client, "mid-market").view
    for k in [view, *view.children]:
        for name in ("Sales GILC%", "Rev GILC%"):
            if name in k.kpis:
                assert k.kpis[name].significant is not None and k.kpis[name].base_py is not None
    cards = lens(synthetic_client, "mid-market").cards
    assert next(c for c in cards if c.kpi == "Revenue").vs_lfy.base_py is not None


# ---------------------------------------------------------------- F-03 BD, F-04 variants
def test_f03_bd_plan_absent_is_no_plan_not_zero(synthetic_client):
    v = lens(synthetic_client, "cg-lead").view
    bd = v.kpis["BD B/(W) Plan"]
    assert bd.value is None and bd.note == "Sin plan de BD"


def test_f03_bd_with_plan_keeps_value_and_flags_assumed_unit():
    sums = {"BD Plan": 100.0, "BD Actual restated": 40.0}
    node = ViewNode(("X",), "X", 1, compute_kpis(sums, ["BD B/(W) Plan"]), sums, [])
    kv = N._kpi_value(node, "BD B/(W) Plan")
    assert kv.value == 60.0 and kv.unit == "k€" and kv.unit_assumed is True and kv.note is None


def test_f04_variant_on_every_bw_plan_kpi(synthetic_client):
    view = lens(synthetic_client, "cg-lead").view
    sub = next(c for c in view.children if c.label == "Sub CG")
    summ = next(c for c in view.children if c.label == "Summary")
    assert sub.kpis["Revenue B/(W) Plan"].variant == "standard"
    assert (
        summ.kpis["Revenue B/(W) Plan Operations"].variant == "operations"
    )  # Summary shows the Operations variant
    assert sub.kpis["CCI%"].variant is None


# ---------------------------------------------------------------- F-05 units
def test_f05_reconciliation_alert_is_all_ratios():
    rep = {"sheets": [{"sheet": "MM", "pct": 90.0, "diff_classes": {"reclassification": 3}, "diffs": []}]}
    ctx = D.EvalContext(lens="t", levels=[], path_fn=lambda n: "", explore_view="t")
    (a,) = D.reconciliation_alerts(rep, ["MM"], load_rulebook(), ctx)
    assert a.unit == "ratio"
    assert (a.value, a.threshold, a.gap_abs) == pytest.approx((0.90, 0.98, -0.08))


def test_f05_pp_alerts_are_fractions(synthetic_client):
    for a in lens(synthetic_client, "cg-lead").alerts:
        if a.rule.startswith("CCI%"):
            assert a.unit == "pp" and abs(a.value) < 1 and abs(a.threshold) < 1  # 0.02 = 2 pp, never 2.0


# ---------------------------------------------------------------- F-07 provisional + location
def test_f07_every_alert_and_lens_is_provisional(synthetic_client):
    for lid in LENSES:
        r = lens(synthetic_client, lid)
        assert r.provisional is True
        assert all(a.provisional is True for a in r.alerts)
    assert lens(synthetic_client, "cg-lead").alerts
    raw = synthetic_client.get("/api/alerts").json()["alerts"]
    assert raw and all(a["provisional"] is True for a in raw)


def test_location_labels_are_perimeter_prefixed(synthetic_client):
    expect = {
        "cg-lead": "SPP PRD",
        "mid-market": "Mid Market",
        "clusters": "Clusters",
        "top-clients": "Top Clients",
    }
    for lid, name in expect.items():
        locs = [a.location for a in lens(synthetic_client, lid).alerts if a.level != "control"]
        assert all(
            loc
            and (loc == f"Total {name}" or loc.startswith(f"{'CG Lead' if lid == 'cg-lead' else name} › "))
            for loc in locs
        ), locs
    resp = [a.location for a in lens(synthetic_client, "responsable").alerts if a.level != "control"]
    assert resp and all(
        loc.startswith(("Total ", "AG", "AM", "BP", "JC", "JMP", "MO", "NS")) for loc in resp
    ), resp
    for lid in LENSES:
        for a in lens(synthetic_client, lid).alerts:
            assert a.location and a.location.strip() == a.location and "∅" not in a.location


# ---------------------------------------------------------------- F-06 reclassification markers
def test_f06_reclassified_nodes_are_marked(synthetic_state, synthetic_client):
    load_id = synthetic_state.current().load_id
    synthetic_state.reports_dir.mkdir(parents=True, exist_ok=True)
    diff = {"view": "mm", "path": ["MM-LS"], "column": "Sales", "kpi": "Sales", "delta": 12.5,
            "class": "reclassification"}  # fmt: skip
    rep = {"load": {"load_id": load_id}, "sheets": [{"sheet": "MM", "pct": 99.0, "diffs": [diff]}]}
    (synthetic_state.reports_dir / "reconciliation.json").write_text(json.dumps(rep), encoding="utf-8")
    synthetic_state._lens.clear()
    r = lens(synthetic_client, "mid-market")
    marked = {c.label: c.reclassified for c in r.view.children if c.reclassified}
    assert list(marked) == ["MM-LS"] and marked["MM-LS"].delta == 12.5
    assert r.reclassified_nodes == 1
    assert "reclassified" not in json.loads(r.view.model_dump_json())  # unset flags are omitted
