"""Root-cause grouping of alerts (g20 #3): nothing lost, nothing re-valued, ~half the cards.

TRACE: REQ FR-09; review g20 #3
"""

from __future__ import annotations

import pytest

from app.agents.diagnostico.models import Alert, Contributor
from app.agents.diagnostico.rootcause import group_alerts


def _a(
    id_: str,
    level: str,
    path: str,
    value: float,
    contrib: list[str],
    owner: list[str] | None = None,
    sev="ALERTA",
):
    return Alert(
        id=id_, rule="Sales B/(W) Plan < -25 % del plan", level=level, path=path, value=value, threshold=0.0,
        gap_abs=value, unit="k$", severity=sev, drill_link="/x", action="a", owner_blocks=owner or [],
        contributors=[Contributor(label=c, contribution=-1.0, unit="k$") for c in contrib],
    )  # fmt: skip


def test_rollups_attach_to_the_deepest_node_and_nothing_is_lost():
    alerts = [
        _a("cg-lead:sales-vs-plan:Sub CG › LS", "sub_cg", "Sub CG › LS", -5678, ["SANOFI", "NOVARTIS"]),
        _a("clusters:sales-vs-plan:LS › Pharma", "cluster", "LS › Pharma", -5682, ["SANOFI", "NOVARTIS"]),
        _a("clusters:sales-vs-plan:root", "summary", "total", -11164, ["LS", "TRV"]),
        _a("responsable:sales-vs-plan:JC", "responsable_block", "JC", -2880, ["I&S", "Acciona"], ["JC"]),
    ]
    out = group_alerts(alerts, {"clusters": "Clusters", "cg-lead": "CG Lead", "responsable": "Responsable"})
    assert out.summary.n_alerts == 4 and out.summary.n_groups == 2
    pharma = next(g for g in out.groups if g.id == "clusters:sales-vs-plan:LS › Pharma")
    assert {a.id for a in pharma.also_in} == {
        "cg-lead:sales-vs-plan:Sub CG › LS",
        "clusters:sales-vs-plan:root",
    }
    assert sorted(i for g in out.groups for i in g.member_ids) == sorted(a.id for a in alerts)


def test_peers_of_one_lens_never_merge():
    alerts = [
        _a("responsable:missing-rev:JMP", "responsable_block", "JMP", 477, ["CON", "SC"], ["JMP"]),
        _a("responsable:missing-rev:MO", "responsable_block", "MO", 136, ["CON", "IMS"], ["MO"]),
    ]
    assert group_alerts(alerts).summary.n_groups == 2


def test_other_rules_and_controls_stay_apart():
    a = _a("clusters:sales-vs-plan:LS › Pharma", "cluster", "LS › Pharma", -5682, ["SANOFI"])
    b = a.model_copy(update={"id": "clusters:rev-vs-plan:LS › Pharma", "rule": "Revenue"})
    c = _a("cg-lead:bw-coherence:root", "control", "Summary", -88, ["SANOFI"], sev="REVISAR")
    assert group_alerts([a, b, c]).summary.n_groups == 3


@pytest.mark.data
def test_real_load_groups_the_36_findings_into_about_half(real_client):
    r = real_client.get("/api/alerts")
    assert r.status_code == 200, r.text
    d = r.json()
    flat = {a["id"]: a for a in d["alerts"]}
    g = d["grouped"]
    ids = [i for grp in g["groups"] for i in grp["member_ids"]]
    assert sorted(ids) == sorted(flat), "every finding is in exactly one group"
    assert g["summary"]["n_alerts"] == len(flat)
    assert len(flat) > 30 and 8 <= g["summary"]["n_groups"] <= 18
    for grp in g["groups"]:  # values come from the engine untouched
        assert grp["carrier"] == flat[grp["id"]]
        assert [x["value_display"] for x in grp["also_in"]] == [
            flat[x["id"]]["value_display"] for x in grp["also_in"]
        ]
    assert sum(rc["groups"] for rc in g["summary"]["by_rule"]) == g["summary"]["n_groups"]
    assert sum(rc["alerts"] for rc in g["summary"]["by_rule"]) == len(flat)
    # the LS / Pharma sales gap is one card, not three
    pharma = next(x for x in g["groups"] if x["id"] == "clusters:sales-vs-plan:LS › Pharma")
    assert "cg-lead:sales-vs-plan:Sub CG › LS" in [x["id"] for x in pharma["also_in"]]
