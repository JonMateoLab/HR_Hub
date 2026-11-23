"""Lens pages over a SYNTHETIC Book1 (invented labels/numbers): one assertion block per section kind plus the
identities the design promises (bridge start + deltas = end, shares = 100 %, performance + small = total).

TRACE: REQ FR-06; ADR-0026; docs/design/16-LENS-DESIGNS.md
"""

from __future__ import annotations

import pytest

from app.api import schemas as S
from app.api.lens_models import SECTION_KINDS

LAYOUTS = {
    "cg-lead": ["headline", "agenda", "bridge", "heatmap"],
    "top-clients": ["headline", "accounts", "concentration"],
    "clusters": ["headline", "contribution", "industry_tree", "concentration", "service_mix", "no_source"],
    "mid-market": [
        "headline",
        "compliance",
        "segments",
        "distribution",
        "chase_list",
        "no_source",
    ],
    "responsable": ["headline", "my_clients", "my_actions", "my_vs_total"],
}


@pytest.fixture()
def pages(synthetic_client):
    out = {}
    for lens in LAYOUTS:
        r = synthetic_client.get(f"/api/lenses/{lens}")
        assert r.status_code == 200, r.text
        out[lens] = S.LensPage.model_validate(r.json())
    return out


def sec(page, sid):
    return next(s for s in page.sections if s.id == sid)


def test_layouts_have_the_sections_of_the_design_in_order(pages):
    for lens, kinds in LAYOUTS.items():
        assert [s.kind for s in pages[lens].sections] == kinds
        assert pages[lens].layout == lens and pages[lens].title and pages[lens].question


def test_every_section_kind_is_exercised_and_backward_compat_fields_remain(pages):
    seen = {s.kind for p in pages.values() for s in p.sections}
    assert seen == set(SECTION_KINDS) - {
        "matrix",
        "forward",
        "signals_summary",
        "my_alerts",  # merged into my_actions (fit #19)
        "small_accounts",  # only emitted when the "0" bucket holds plan (none in these closes)
    }  # "matrix" / "forward" / "signals_summary" are kept in the contract (additive) but no longer emitted
    for p in pages.values():
        assert p.cards and p.view and p.alerts is not None and p.provisional is True


def test_every_section_carries_provenance_and_consulta_shaped_components(pages):
    for p in pages.values():
        for s in p.sections:
            assert s.provenance.load_id and len(s.provenance.request_hash) == 16
            for c in s.components:
                assert c["type"] in ("chart", "table", "kpi", "alert_list") and c["id"]


def test_one_hero_figure_per_page(pages):
    for p in pages.values():
        assert sum(k["hero"] for k in sec(p, "headline").data["kpis"]) == 1


def test_cg_lead_bridge_identity_and_roles(pages):
    d = sec(pages["cg-lead"], "bridge").data
    steps = d["steps"]
    assert [s["role"] for s in steps][0] == "start" and steps[-1]["role"] == "end"
    assert steps[1]["kind"] == "small_accounts" and steps[1]["label"] == "Pequeñas cuentas (sin cliente)"
    assert d["start"]["value"] + sum(
        s["value"]["value"] for s in steps if s["role"] == "delta"
    ) == pytest.approx(d["end"]["value"], abs=0.5)
    assert d["identity_ok"] and d["performance"]["value"] + d["small_accounts"]["value"] == pytest.approx(
        d["end"]["value"] - d["start"]["value"], abs=0.5
    )
    assert sec(pages["cg-lead"], "bridge").components == []  # contribution bars are drawn from `steps`


def test_cg_lead_agenda_is_deterministic_adverse_performance_only(pages):
    d = sec(pages["cg-lead"], "agenda").data
    gaps = [i["gap"]["value"] for i in d["items"]]
    assert gaps == sorted(gaps) and all(g < 0 for g in gaps) and len(gaps) <= 3
    assert all("Pequeñas" not in i["title"] for i in d["items"])
    assert d["aside"]["label"] == "Plan de pequeñas cuentas sin realizar"
    # topics + the fixed small-accounts topic explain (part of) the lens gap, said with both figures
    assert d["explained"]["unit"] == "k$" and d["total_gap"]["unit"] == "k$"
    assert d["explained"]["value"] == pytest.approx(sum(gaps) + d["aside"]["gap"]["value"], abs=0.02)


def test_cg_lead_heatmap_and_forward(pages):
    h = sec(pages["cg-lead"], "heatmap").data
    assert [c["key"] for c in h["columns"]] == ["rev_vs_plan_pct", "cci_vs_plan_pp", "b2b", "backlog_months"]
    assert h["rows"][-1]["small_accounts"] and h["rows"][-1]["cells"]["rev_vs_plan_pct"]["severity"] == "NA"
    assert all(set(r["cells"]) == {c["key"] for c in h["columns"]} for r in h["rows"])
    assert "aprox., con el Revenue de Sep" in sec(pages["cg-lead"], "heatmap").notes
    assert not any(
        s.kind == "forward" for s in pages["cg-lead"].sections
    )  # B2B / backlog live in the heatmap (fit #21)


def test_top_clients_accounts_signals_and_concentration(pages):
    p = pages["top-clients"]
    a = sec(p, "accounts").data
    assert a["rows_total"] == len(a["rows"]) == 2 and {r["label"] for r in a["rows"]} == {
        "CLIENT-A",
        "CLIENT-B",
    }
    assert {c["key"] for c in a["columns"]} == set(a["rows"][0]["values"])
    assert a["disclaimer"] == "señal, no predicción"
    for it in a["signal_filters"]:
        assert it["count"] == sum(any(s["id"] == it["id"] for s in r["signals"]) for r in a["rows"])
    c = sec(p, "concentration").data["groups"][0]
    assert sum(i["share"]["value"] for i in c["top"]) == pytest.approx(c["top_share"]["value"], abs=0.02)
    assert c["top_share"]["value"] == pytest.approx(100.0, abs=0.01)  # only two accounts: top-5 = 100 %
    assert c["n_accounts"] == 2
    # footer total + extra columns (Sales, backlog, BD); default order = urgency
    assert set(a["total"]) == {c["key"] for c in a["columns"]} and a["sort_rule"]
    assert {"sales", "sales_vs_plan", "sales_vs_plan_pct", "total_backlog", "bd"} <= set(a["total"])
    keys = [(-len(r["signals"]), r["values"]["rev_vs_plan"]["value"]) for r in a["rows"]]
    assert keys == sorted(keys)


def test_clusters_contribution_service_mix_and_no_source(pages):
    p = pages["clusters"]
    c = sec(p, "contribution").data
    assert c["performance"]["value"] + c["small_accounts"]["value"] == pytest.approx(
        c["total_gap"]["value"], abs=0.5
    )
    gaps = [r["gap"]["value"] for r in c["rows"]]
    assert gaps == sorted(gaps)
    assert sum(r["share"]["value"] for r in c["rows"]) == pytest.approx(100.0, abs=0.1)
    t = sec(p, "industry_tree").data
    assert not any(x.kind == "matrix" for x in p.sections)
    assert sum(r["revenue"]["value"] for r in t["rows"]) == pytest.approx(
        t["total"]["revenue"]["value"], abs=0.5
    )
    assert sum(r["gap"]["value"] for r in t["rows"]) == pytest.approx(t["total"]["gap"]["value"], abs=0.5)
    assert c["small_accounts_note"].startswith("Pequeñas cuentas: ")
    pts = {x["label"] for x in sec(p, "contribution").components[0]["series"][0]["points"]}
    assert "Pequeñas cuentas (sin cliente)" not in pts
    for r in sec(p, "service_mix").data["rows"]:
        assert sum(x["share"]["value"] for x in r["parts"]) == pytest.approx(100.0, abs=0.1)
    assert sec(p, "service_mix").components == []  # 100 % bars are drawn from the rows
    ns = sec(p, "pipeline").data
    assert ns["label"] == "Sin fuente" and "MME" in ns["source_needed"]


def test_mid_market_sections(pages):
    p = pages["mid-market"]
    c = sec(p, "compliance").data
    assert c["total"]["label"] == "Total Mid Market"
    assert sec(p, "compliance").components[0]["unit"] == "ratio"
    assert {r["label"] for r in sec(p, "segments").data["rows"]} == {"Accenture Edge"}
    d = sec(p, "distribution").data
    assert d["clients"] >= d["long_tail_clients"] >= 0 and d["long_tail_threshold"]["value"] == 100.0
    assert len(d["under_plan_list"]) == d["under_plan_clients"]
    assert len(d["long_tail_list"]) == d["long_tail_clients"]
    assert not any(s.id == "small_accounts" for s in p.sections)  # no plan held without client: no block
    assert sec(p, "chase_list").data["rows_total"] >= 0
    assert sec(p, "utilizacion").data["source_needed"].startswith("HR")


def test_responsable_block_selector(synthetic_client):
    r = synthetic_client.get("/api/lenses/responsable")
    p = S.LensPage.model_validate(r.json())
    assert p.block == "NS" and p.blocks == ["NS", "JMP", "AM", "JC", "BP", "AG", "MO"]
    mine = sec(p, "my_clients").data
    assert mine["block"] == "NS" and {x["sub_ind"] for x in mine["rows"]} <= {"LS", "Grifols"}
    vt = sec(p, "my_vs_total").data
    assert vt["block"] == "NS" and [m["key"] for m in vt["metrics"]] == ["rev", "cci"]
    assert "rows" not in vt and "peer_mean" not in vt  # no block-vs-block comparison
    assert synthetic_client.get("/api/lenses/responsable?block=JMP").json()["block"] == "JMP"
    assert synthetic_client.get("/api/lenses/responsable?block=ZZ").status_code == 422
    assert synthetic_client.get("/api/lenses/cg-lead?block=NS").json()["block"] is None


def test_my_actions_missing_rev_tasks_have_tracking_status(synthetic_client):
    p = S.LensPage.model_validate(synthetic_client.get("/api/lenses/responsable?block=NS").json())
    tasks = sec(p, "my_actions").data["tasks"]
    mr = [t for t in tasks if t["kind"] == "missing_rev"]
    assert mr and mr[0]["status"] == "pendiente" and mr[0]["amount"]["value"] == pytest.approx(150.0)
    synthetic_client.put(
        "/api/missing-rev", json={"contract": "CON · M1", "recoverable": True, "date": "2026-11-15"}
    )
    p = S.LensPage.model_validate(synthetic_client.get("/api/lenses/responsable?block=NS").json())
    mr = [t for t in sec(p, "my_actions").data["tasks"] if t["kind"] == "missing_rev"]
    assert mr[0]["status"] == "recuperable" and mr[0]["date"] == "2026-11-15"


def test_responsable_cards_and_view_are_the_selected_block_not_the_sum(synthetic_client):
    """A3: the 7 blocks overlap; cards / view / headline of a block page are that block's, never their sum."""
    for blk in ("NS", "JMP"):
        p = S.LensPage.model_validate(synthetic_client.get(f"/api/lenses/responsable?block={blk}").json())
        head = sec(p, "headline").data["kpis"]
        rev = next(c for c in p.cards if c.kpi == "Revenue")
        hrev = next(k for k in head if k["key"] == "Revenue")
        assert hrev["value"]["value"] == rev.value
        assert p.view.label == f"Total {blk}" and p.view.kpis["Revenue"].value == rev.value
        assert sec(p, "headline").data["scope"] == f"Total {blk}"


def test_period_is_labelled_on_every_headline_and_follows_the_period_filter(synthetic_client):
    for lens in LAYOUTS:
        h = sec(S.LensPage.model_validate(synthetic_client.get(f"/api/lenses/{lens}").json()), "headline")
        assert h.data["period"].endswith("· mes") and h.subtitle.startswith(h.data["period"])


def test_weak_book_marks_a_cell_only_when_both_conditions_hold():
    from app.lenses import cg_lead
    from app.lenses.common import Grp

    def g(b2b, backlog, revenue=100.0):
        return Grp(("X",), {"Revenue": revenue, "Current FY Backlog": backlog}, {"B2B": b2b})

    assert cg_lead.weak_book_sev(g(0.3, 300.0)) == "REVISAR"  # B2B < 50 % and 3 months < 6
    assert cg_lead.weak_book_sev(g(0.3, 900.0)) == "OK"  # low B2B alone is not the signal
    assert cg_lead.weak_book_sev(g(0.9, 300.0)) == "OK"  # short backlog alone neither
    assert cg_lead.weak_book_sev(g(None, 300.0)) == "NA"


def test_cg_lead_b2b_is_labelled_as_the_month(synthetic_client):
    p = S.LensPage.model_validate(synthetic_client.get("/api/lenses/cg-lead").json())
    h = sec(p, "heatmap").data
    assert next(c for c in h["columns"] if c["key"] == "b2b")["label"].startswith("B2B del mes (")


def test_mid_market_headline_names_the_active_slice(synthetic_client):
    p = S.LensPage.model_validate(
        synthetic_client.get("/api/lenses/mid-market?segment=Accenture%20Edge").json()
    )
    assert sec(p, "headline").data["scope"] == "Total Mid Market · Accenture Edge"
