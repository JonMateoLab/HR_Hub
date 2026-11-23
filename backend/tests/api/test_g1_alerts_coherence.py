"""Alert coherence round (review 2026-10-27, A1/A4/B7): Missing Rev breakdown by Service Group, severity reason,
owners (Responsable block codes), unit consistency, compliance bands, ratio-of-sums peers, signal reasons.

SYNTHETIC data only (invented numbers). TRACE: REQ FR-09; review A1, A4a-f, B7
"""

from __future__ import annotations

import re

import pandas as pd
import pytest

from app.agents.diagnostico import owners
from app.agents.diagnostico.engine import (
    EvalContext,
    encode_path,
    evaluate_tree,
    fmt_num,
    severity_reason,
)
from app.agents.diagnostico.rules import load_rulebook
from app.api import schemas as S
from app.engine.kpis import compute_kpis
from app.engine.views import ViewNode
from app.lenses import signals as SG
from tests.api.test_diagnostico_synthetic import BOOK, KEYS, node

LENSES = ["cg-lead", "top-clients", "clusters", "mid-market"]


def _mr_root(mr: float, label="LS") -> ViewNode:
    kid = node((label,), 1000, 1000, mr=mr)
    return ViewNode((), None, 0, kid.kpis, kid.sums, [kid])


def _sg_ctx(groups: dict[str, float]) -> EvalContext:
    def grouped(n, dims):
        if dims[0] == "Service Group":
            return pd.DataFrame([{"Service Group": k, "Missing Revenues": v} for k, v in groups.items()])
        return pd.DataFrame([{dims[0]: "LS", "Missing Revenues": sum(groups.values())}])

    return EvalContext(lens="t", levels=["summary", "sub_cg"], path_fn=lambda n: encode_path(n.path),
                       grouped_fn=grouped, explore_view="t")  # fmt: skip


# ---------------------------------------------------------------- A1: breakdown by Service Group
def test_missing_rev_breakdown_names_every_group_and_adds_up():
    groups = {"CON": 739.70, "SC": 215.85, "SI": 201.15, "AMS": 60.0, "IMS": 36.91}
    root = _mr_root(sum(groups.values()))
    a = next(x for x in evaluate_tree(root, BOOK, _sg_ctx(groups)) if x.rule.startswith("Missing Rev"))
    assert a.value == pytest.approx(1253.61)
    assert "Reclamar a CON" not in a.action
    assert "CON 739,70 · SC 215,85 · SI 201,15 · resto 96,91 k$" in a.action
    assert "empezando por CON (59 %)" in a.action
    nums = [
        float(n.replace(".", "").replace(",", "."))
        for n in re.findall(r"(\d[\d.]*,\d\d)", a.action.split("(")[1])
    ]
    assert sum(nums) == pytest.approx(1253.61, abs=0.011)  # top 3 + resto = the alert figure


# ---------------------------------------------------------------- A4a: same rule, same bands, reason shown
def test_missing_rev_severity_follows_the_figure_not_the_lens():
    for lens in ("a", "b"):
        ctx = _sg_ctx({"CON": 300.0})
        ctx.lens = lens
        assert next(iter(evaluate_tree(_mr_root(300.0), BOOK, ctx))).severity == "REVISAR"
        assert next(iter(evaluate_tree(_mr_root(600.0), BOOK, _sg_ctx({"CON": 600.0})))).severity == "ALERTA"


def test_severity_reason_states_the_band():
    mr = next(r for r in BOOK.rules if r.id == "missing-rev")
    assert "banda de alerta (500 k$)" in severity_reason(mr, "REVISAR", "k$")
    assert "≥ 500 k$" in severity_reason(mr, "ALERTA", "k$") and "100 k$" in severity_reason(
        mr, "ALERTA", "k$"
    )
    rev = next(r for r in BOOK.rules if r.id == "rev-vs-plan")
    assert "≤ −10,00 %" in severity_reason(rev, "ALERTA", "ratio")


# ---------------------------------------------------------------- B7: owners
def test_owner_map_comes_from_the_responsable_views():
    assert owners.block_of("LS") == owners.block_of("grifols") == "NS"
    assert owners.block_of("I&S") == "JC" and owners.block_of("MOBILITY") == "MO"
    assert (
        owners.block_of("NS") == "NS" and owners.block_of("TRV") is None
    )  # no block owns TRV: said, not hidden
    assert owners.display([], ["TRV"]) == "Fuera de portfolio · TRV"
    assert owners.display(["NS", "JC"], []) == "NS · JC"


def test_alert_owner_from_path_and_text():
    kids = [node(("LS",), 600, 2000, sales=0, sales_plan=0), node(("TRV",), 3000, 3000)]
    sums = {k: sum(c.sums[k] for c in kids) for k in kids[0].sums}
    root = ViewNode((), None, 0, compute_kpis(sums, KEYS), sums, kids)
    ctx = EvalContext(
        lens="t", levels=["summary", "sub_cg"], path_fn=lambda n: encode_path(n.path), explore_view="t"
    )
    alerts = evaluate_tree(root, BOOK, ctx)
    ls = next(a for a in alerts if a.path == "LS" and a.rule.startswith("Revenue"))
    assert ls.owner == "NS" and ls.owner_blocks == ["NS"]
    assert ls.action.startswith("NS: revisar el gap de LS (−1.400,00 k$ vs plan")


def test_responsable_lens_path_prefix_is_the_block_code():
    assert owners.from_path(["NS", "LS"]) == ["NS"] and owners.from_path(["JMP"]) == ["JMP"]


# ---------------------------------------------------------------- A4f: units
def test_alert_units_are_consistent_fractions_with_displays():
    alerts = evaluate_tree(
        _mr_root(0.0), BOOK, EvalContext(lens="t", levels=["summary"], path_fn=lambda n: "", explore_view="t")
    )
    kids = [node(("LS",), 600, 2000, cci=-300, cci_plan=100)]
    root = ViewNode((), None, 0, kids[0].kpis, kids[0].sums, kids)
    ctx = EvalContext(
        lens="t", levels=["summary", "sub_cg"], path_fn=lambda n: encode_path(n.path), explore_view="t"
    )
    alerts = evaluate_tree(root, BOOK, ctx)
    cci = next(a for a in alerts if a.unit == "pp")
    assert (
        abs(cci.value) <= 1 and abs(cci.threshold) <= 1 and abs(cci.gap_abs) <= 1
    )  # fractions, as types.ts says
    assert cci.threshold == pytest.approx(-0.02) and cci.threshold_display == "−2,00 pp"
    assert cci.value_display.endswith(" pp") and all(c.unit == "k$" for c in cci.contributors)
    rev = next(a for a in alerts if a.rule.startswith("Revenue"))
    assert rev.unit == "k$" and rev.value_display == f"{fmt_num(rev.value, 2)} k$"


# ---------------------------------------------------------------- A4b: compliance bands
def test_compliance_rule_bands_and_anomalous_note():
    c = load_rulebook().compliance
    assert c is not None and c.status == "provisional"
    assert [c.severity(x) for x in (0.1388, 0.79, 0.85, 0.95, 1.2, None)] == [
        "ALERTA",
        "ALERTA",
        "REVISAR",
        "OK",
        "OK",
        "NA",
    ]
    assert c.note(0.1388) == "cumplimiento anómalo: revisar mapeo/plan" and c.note(0.6) is None


# ---------------------------------------------------------------- A4c: signals
def test_rev_below_plan_signal_uses_the_alert_threshold_and_gives_a_reason():
    rule = next(r for r in BOOK.rules if r.id == "rev-vs-plan")
    (cond,) = next(s for s in SG.load_signals().signals if s.id == "rev-below-plan").all
    assert cond.value == rule.threshold.lt  # one definition of "Revenue below plan"
    sums = {"Revenue": 1447.0 * 0.7628, "Revenue B/(W) Plan": 1447.0 * (0.7628 - 1)}
    sums["Revenue B/(W) Plan"] = sums["Revenue"] - 1447.0
    m = SG.metrics_of(sums, {"CCI% B/(W) Plan": -0.0181})
    assert m["rev_bw_plan_pct"] == pytest.approx(-0.2372, abs=1e-4)
    (hit,) = SG.evaluate("account", m)
    assert hit.id == "rev-below-plan" and hit.reason == "Revenue −23,72 % vs plan (umbral −5,00 %)"
    assert SG.evaluate("account", SG.metrics_of({"Revenue": 980.0, "Revenue B/(W) Plan": -20.0}, {})) == []


def test_every_hit_carries_a_reason():
    hits = SG.evaluate(
        "account", {**{k: None for k in SG.METRIC_UNITS}, "cci_bw_plan_pp": -0.05, "missing_rev": 500.0}
    )
    assert [h.reason for h in hits] == [
        "CCI% −5,00 pp vs plan (umbral −2,00 pp)",
        "Missing Rev 500,00 k$ (umbral 100,00 k$)",
    ]


# ---------------------------------------------------------------- whole pages (synthetic API)
@pytest.mark.parametrize("lens", LENSES)
def test_every_alert_of_a_lens_has_an_owner_except_controls(synthetic_client, lens):
    p = S.LensPage.model_validate(synthetic_client.get(f"/api/lenses/{lens}").json())
    for a in p.alerts:
        if a.level == "control":
            assert a.owner is None
        else:
            assert a.owner and a.action.startswith(a.owner), a.id


def test_cg_lead_agenda_items_have_an_owner(synthetic_client):
    p = S.LensPage.model_validate(synthetic_client.get("/api/lenses/cg-lead").json())
    items = next(s for s in p.sections if s.id == "agenda").data["items"]
    assert items and all(i["owner"] for i in items)


def test_total_reference_delta_reconciles_on_screen(synthetic_client):
    p = S.LensPage.model_validate(synthetic_client.get("/api/lenses/responsable").json())
    d = next(s for s in p.sections if s.id == "my_vs_total").data
    assert [m["key"] for m in d["metrics"]] == ["rev", "cci"]
    for m in d["metrics"]:
        mine, tot, delta = (m[k]["value"] for k in ("mine", "total", "delta"))
        assert delta == pytest.approx(mine - tot, abs=0.011)
        assert m["delta"]["unit"] == "pp" and (delta <= 0 or m["delta"]["display"].startswith("+"))
