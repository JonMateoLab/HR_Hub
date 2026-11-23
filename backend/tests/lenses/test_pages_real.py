"""Lens pages over the REAL Sep FY27 Book1 (-m data; skips with an explicit reason if ../sources is missing).

TRACE: REQ FR-06; ADR-0026; ADR-0003; ADR-0018 amendment; docs/design/16-LENS-DESIGNS.md
"""

from __future__ import annotations

import pytest

from app.api import schemas as S

pytestmark = pytest.mark.data
LENSES = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]


@pytest.fixture(scope="module")
def pages(real_client):
    out = {}
    for lens in LENSES:
        r = real_client.get(f"/api/lenses/{lens}")
        assert r.status_code == 200, r.text
        out[lens] = S.LensPage.model_validate(r.json())
    return out


def sec(page, sid):
    return next(s for s in page.sections if s.id == sid)


def test_cg_lead_bridge_start_is_revenue_plan_end_is_revenue(pages):
    b = sec(pages["cg-lead"], "bridge").data
    assert b["end"]["value"] == pytest.approx(68491.32, abs=0.01)
    assert b["start"]["value"] == pytest.approx(
        73863.60, abs=0.01
    )  # Revenue Plan = Revenue - B/(W) Plan(-5.372,28)
    assert b["identity_ok"] and abs(b["residual"]["value"]) <= 0.5
    deltas = [s for s in b["steps"] if s["role"] == "delta"]
    assert b["start"]["value"] + sum(s["value"]["value"] for s in deltas) == pytest.approx(68491.32, abs=0.5)
    assert [s["role"] for s in b["steps"]][0] == "start" and b["steps"][-1]["label"] == "Revenue real"
    assert b["steps"][1]["label"] == "Pequeñas cuentas (sin cliente)"
    assert len([s for s in deltas if s["kind"] == "contributor"]) == 5


def test_cg_lead_bridge_small_accounts_equal_the_headline_split(pages):
    h = sec(pages["cg-lead"], "headline").data["kpis"][0]
    b = sec(pages["cg-lead"], "bridge").data
    assert h["key"] == "Revenue" and h["split"]["small_accounts"]["value"] == pytest.approx(
        b["small_accounts"]["value"], abs=0.01
    )
    assert h["split"]["performance"]["value"] == pytest.approx(b["performance"]["value"], abs=0.01)


def test_cg_lead_agenda_three_items_by_abs_gap(pages):
    items = sec(pages["cg-lead"], "agenda").data["items"]
    assert [i["scope"] for i in items] == ["Sub-CG LS", "Sub-CG Top Client", "Sub-CG I&S"]
    assert [i["gap"]["value"] for i in items] == pytest.approx([-1166.70, -557.19, -513.77], abs=0.01)


def test_top_clients_account_count_is_the_master_clients_under_top_client(pages, real_repo):
    load_id = real_repo.current_load_id()
    rows = real_repo.aggregate(
        {
            "measures": ["Revenue"],
            "group_by": ["Master Client Level 1 Name"],
            "filters": {"Sub-CG": {"include": ["Top Client"]}, "G Bucket": {"exclude": [None]}},
            "match": "raw",
            "load_id": load_id,
        }
    )
    a = sec(pages["top-clients"], "accounts").data
    assert a["rows_total"] == len(a["rows"]) == len(rows) == 14
    # default order = urgency: more signals first, then the worst Revenue gap vs plan
    keys = [(-len(r["signals"]), r["values"]["rev_vs_plan"]["value"]) for r in a["rows"]]
    assert keys == sorted(keys)
    assert {"AIRBUS GROUP", "CORTE INGLES S.A., E"} <= {r["label"] for r in a["rows"]}


def test_top_clients_accounts_footer_equals_the_headline_and_has_sales_backlog_bd(pages):
    p = pages["top-clients"]
    a = sec(p, "accounts").data
    head = sec(p, "headline").data["kpis"][0]
    assert a["total"]["revenue"]["display"] == head["value"]["display"] == "24.550,79 k$"
    assert a["total"]["rev_vs_plan"]["display"] == head["vs_plan"]["display"] == "−557,19 k$"
    assert {"sales", "sales_vs_plan", "sales_vs_plan_pct", "total_backlog", "bd"} <= set(a["total"])
    assert sum(r["values"]["revenue"]["value"] for r in a["rows"]) == pytest.approx(
        a["total"]["revenue"]["value"], abs=0.05
    )
    assert sum(r["values"]["total_backlog"]["value"] for r in a["rows"]) == pytest.approx(
        a["total"]["total_backlog"]["value"], abs=0.05
    )


def test_top_clients_signals_are_deterministic_and_counted(real_client, pages):
    s1 = sec(pages["top-clients"], "accounts").data
    again = S.LensPage.model_validate(real_client.get("/api/lenses/top-clients").json())
    assert sec(again, "accounts").data == s1
    counts = {i["id"]: i["count"] for i in s1["signal_filters"]}
    rows = sec(pages["top-clients"], "accounts").data["rows"]
    for sid, n in counts.items():
        assert n == sum(any(x["id"] == sid for x in r["signals"]) for r in rows)
    assert (
        s1["rows_total"] == 14
        and counts
        == {
            "margin-down": 3,
            "weak-book": 2,
            "unbilled": 2,
            "no-growth": 5,
            "rev-below-plan": 7,  # same -5 % threshold as the rev-vs-plan alert (A4c); ACCIONA -23,7 % is one of them
        }
    )


def test_top_clients_top5_concentration(pages):
    g = sec(pages["top-clients"], "concentration").data["groups"][0]
    assert g["top_share"]["value"] == pytest.approx(88.84, abs=0.01)
    d = sec(pages["top-clients"], "concentration").data
    # the five shares and the rest add up to 100 % on screen (fit #9)
    assert sum(i["share"]["value"] for i in g["top"]) == pytest.approx(g["top_share"]["value"], abs=0.001)
    assert g["top_share"]["value"] + d["rest_share"]["value"] == pytest.approx(100.0, abs=0.001)
    assert d["style"] == "stack" and d["rest_accounts"] == 9


def test_top_clients_fixed_columns_and_small_plan_pct_is_not_significant(pages):
    a = sec(pages["top-clients"], "accounts").data
    assert [c["key"] for c in a["columns"] if not c["detail"]] == [
        "revenue", "rev_vs_plan", "rev_vs_plan_pct", "cci_vs_plan_pp", "b2b", "total_backlog", "missing_rev"
    ]  # fmt: skip
    grifols = next(r for r in a["rows"] if r["label"].startswith("GRIFOLS"))
    assert grifols["values"]["sales_vs_plan_pct"]["value"] is None  # +1.465 % over a 495 k$ plan
    puig = next(r for r in a["rows"] if r["label"].startswith("ANTONIO PUIG"))
    assert puig["values"]["sales_vs_plan_pct"]["value"] == pytest.approx(
        -100.0, abs=0.01
    )  # plan 859 k$: real


def test_clusters_gap_identity_and_concentration_signal(pages):
    c = sec(pages["clusters"], "contribution").data
    assert c["performance"]["value"] + c["small_accounts"]["value"] == pytest.approx(
        c["total_gap"]["value"], abs=0.5
    )
    assert sum(r["share"]["value"] for r in c["rows"]) == pytest.approx(100.0, abs=0.1)
    conc = sec(pages["clusters"], "concentration").data["groups"]
    cd = sec(pages["clusters"], "concentration").data
    assert cd["min_accounts"] == 5 and cd["scope"] == "sobre el perímetro filtrado"
    # only the flagged clusters are listed (> threshold AND >= 5 accounts), highest share first
    assert all(g["signal"] and g["top_share"]["value"] > 60.0 and g["n_accounts"] >= 5 for g in conc)
    shares = [g["top_share"]["value"] for g in conc]
    assert shares == sorted(shares, reverse=True) and cd["evaluated"] > len(conc)
    mix = sec(pages["clusters"], "service_mix").data["rows"]
    assert [r["label"] for r in mix][-1] == "Pequeñas cuentas (sin cliente)"
    assert all(abs(p["value"]["value"]) > 0 for r in mix for p in r["parts"])
    for r in mix:
        assert sum(p["value"]["value"] for p in r["parts"]) == pytest.approx(r["total"]["value"], abs=0.05)


def test_clusters_performance_chart_small_accounts_note_and_client_drill(pages):
    c = sec(pages["clusters"], "contribution")
    d = c.data
    pts = c.components[0]["series"][0]["points"]
    assert "Pequeñas cuentas (sin cliente)" not in {p["label"] for p in pts}
    assert sum(p["value"] for p in pts) == pytest.approx(d["performance"]["value"], abs=0.1)
    assert d["performance"]["value"] == pytest.approx(257.10, abs=0.01)
    assert d["small_accounts_note"] == "Pequeñas cuentas: −5.019,10 k$ (plan sin cliente, aparte)"
    for r in d["rows"]:
        if r["small_accounts"]:
            assert r["clients"] == []
        else:
            assert r["clients"] and sum(x["revenue"]["value"] for x in r["clients"]) == pytest.approx(
                r["revenue"]["value"], abs=0.1
            )
            assert sum(x["gap"]["value"] for x in r["clients"]) == pytest.approx(r["gap"]["value"], abs=0.1)


@pytest.mark.data
def test_clusters_industry_tree_adds_up_and_international_delivery_is_transversal(pages):
    sections = pages["clusters"].sections
    assert not any(x.kind == "matrix" for x in sections)
    t = sec(pages["clusters"], "industry_tree").data
    top = t["total"]
    assert top["revenue"]["value"] == pytest.approx(43993.62, abs=0.01)
    # the Sub-Ind rows (small accounts and the Top Client group included) add up to the lens total
    assert sum(r["revenue"]["value"] for r in t["rows"]) == pytest.approx(top["revenue"]["value"], abs=0.5)
    assert sum(r["gap"]["value"] for r in t["rows"]) == pytest.approx(top["gap"]["value"], abs=0.5)
    inds = [r for r in t["rows"] if r["kind"] == "industry"]
    gaps = [r["gap"]["value"] for r in inds]
    assert gaps == sorted(gaps)
    assert t["rows"][-1]["kind"] == "small" and t["rows"][-1]["label"] == "Pequeñas cuentas (sin cliente)"
    for r in inds:  # every Sub-Ind adds up to its clusters
        assert sum(c["revenue"]["value"] for c in r["children"]) == pytest.approx(
            r["revenue"]["value"], abs=0.5
        )
    idl = [c for r in inds for c in r["children"] if c["label"] == "International Delivery"]
    assert len(idl) == 9 and all(c["tag"] == "transversal · en 9 Sub-Ind" for c in idl)
    tot = next(r for r in t["cross_totals"] if r["label"] == "International Delivery (total)")
    assert tot["cross_in"] == 9
    assert sum(c["revenue"]["value"] for c in idl) == pytest.approx(tot["revenue"]["value"], abs=0.5)
    assert sum(c["gap"]["value"] for c in idl) == pytest.approx(tot["gap"]["value"], abs=0.5)


def test_mid_market_distribution_drills_to_client_lists(pages):
    d = sec(pages["mid-market"], "distribution").data
    assert len(d["under_plan_list"]) == d["under_plan_clients"] == 29
    assert len(d["long_tail_list"]) == d["long_tail_clients"] == 70
    gaps = [x["gap"]["value"] for x in d["under_plan_list"]]
    assert gaps == sorted(gaps) and all(g < 0 for g in gaps)
    gaps = [x["gap"]["value"] for x in d["long_tail_list"]]
    assert gaps == sorted(gaps)
    assert all(x["revenue"]["value"] < d["long_tail_threshold"]["value"] for x in d["long_tail_list"])


def test_mid_market_chase_list_and_distribution(pages):
    chase = sec(pages["mid-market"], "chase_list").data
    assert chase["total"]["value"] == pytest.approx(370.50, abs=0.01) and chase["rows_total"] == 9
    assert sum(r["missing_revenue"]["value"] for r in chase["rows"]) == pytest.approx(
        chase["total"]["value"], abs=0.05
    )
    # same client in several service groups = one row (fit #17): 9 contracts -> 6 clients, figures still add up
    assert len(chase["clients"]) == 6
    assert sum(c["missing_revenue"]["value"] for c in chase["clients"]) == pytest.approx(
        chase["total"]["value"], abs=0.005
    )
    garrigues = next(c for c in chase["clients"] if c["client"].startswith("J&A GARRIGUES"))
    assert len(garrigues["contracts"]) == 3 and garrigues["missing_revenue"]["value"] == pytest.approx(
        19.0, abs=0.001
    )
    d = sec(pages["mid-market"], "distribution").data
    assert d["clients"] == 101 and d["under_plan_clients"] == 29 and d["long_tail_clients"] == 70
    assert d["avg_revenue"]["value"] == pytest.approx(159.76, abs=0.01)
    comp = sec(pages["mid-market"], "compliance").data
    assert comp["small_accounts"]["label"] == "Pequeñas cuentas (sin cliente)"
    # fit #14: ordered by gap in k$ (worst first), plan-mapping anomaly apart, bars scaled on one axis
    gaps = [r["gap"]["value"] for r in comp["rows"]]
    assert gaps == sorted(gaps)
    assert [a["label"] for a in comp["anomalies"]] == ["Industrial Equipment"]
    assert max(abs(r["bar"]) for r in comp["rows"]) == 1.0
    # fit #15: the "0" bucket has no plan this close -> no standalone section, one footer line in the compliance block
    assert comp["small_accounts"]["plan"]["value"] == 0.0
    assert not any(s.id == "small_accounts" for s in pages["mid-market"].sections)
    assert {r["label"] for r in sec(pages["mid-market"], "segments").data["rows"]} == {
        "Accenture Edge",
        "ELE",
    }


def test_responsable_ns_returns_only_its_sub_inds(real_client):
    p = S.LensPage.model_validate(real_client.get("/api/lenses/responsable?block=NS").json())
    assert p.block == "NS" and p.blocks[0] == "NS"
    assert {r["sub_ind"] for r in sec(p, "my_clients").data["rows"]} == {"LS", "Grifols"}
    assert sec(p, "headline").data["scope"] == "Total NS"
    acts = sec(p, "my_actions").data
    assert (
        acts["alerts_count"] == sum(t["kind"] == "alert" for t in acts["tasks"]) == len(p.alerts)
    )  # fit #19: one list
    assert not any(s.id == "my_alerts" for s in p.sections)


def test_responsable_my_actions_missing_rev_equals_block_missing_rev(real_client):
    for block, expected in [("JMP", 477.20), ("JC", 124.00), ("MO", 136.41), ("NS", 0.0)]:
        p = S.LensPage.model_validate(real_client.get(f"/api/lenses/responsable?block={block}").json())
        tasks = sec(p, "my_actions").data["tasks"]
        assert sum(t["amount"]["value"] for t in tasks if t["kind"] == "missing_rev") == pytest.approx(
            expected, abs=0.01
        )
        assert {t["status"] for t in tasks if t["kind"] == "missing_rev"} <= {
            "pendiente",
            "recuperable",
            "no_recuperable",
        }


def test_labels_total_and_blank(pages):
    assert sec(pages["cg-lead"], "headline").data["scope"] == "Total SPP PRD"
    assert sec(pages["top-clients"], "headline").data["scope"] == "Total Top Clients"
    assert sec(pages["clusters"], "headline").data["scope"] == "Total Clusters"
    assert sec(pages["mid-market"], "headline").data["scope"] == "Total Mid Market"


# ---------------------------------------------------------------- lens-specific filters (ADR-0028), real Sep FY27
def _rev(page: dict) -> float:
    return next(k for k in page["sections"][0]["data"]["kpis"] if k["key"] == "Revenue")["value"]["value"]


def test_mid_market_segment_edge_recomputes_segments_headline_and_alerts(real_client):
    r = real_client.get("/api/lenses/mid-market", params={"segment": "Accenture Edge"})
    assert r.status_code == 200, r.text
    page = r.json()
    segs = next(s for s in page["sections"] if s["id"] == "segments")["data"]["rows"]
    assert [x["label"] for x in segs] == ["Accenture Edge"]
    assert segs[0]["revenue"]["value"] == pytest.approx(10228.60, abs=0.01)  # 10.228,60 k$
    assert _rev(page) == pytest.approx(10228.60, abs=0.01)
    # alerts: recomputed over Edge rows only, every root-level figure says so
    alerts = real_client.get(
        "/api/alerts", params={"lens": "mid-market", "segment": "Accenture Edge"}
    ).json()["alerts"]
    assert alerts and all(
        a["location"].endswith("Segmento Accenture Edge") for a in alerts if a["path"] == "total"
    )
    assert {a["id"] for a in alerts} <= {
        a["id"] for a in real_client.get("/api/alerts", params={"lens": "mid-market"}).json()["alerts"]
    }
    ele = real_client.get("/api/lenses/mid-market", params={"segment": "ELE"}).json()
    assert _rev(page) + _rev(ele) == pytest.approx(
        _rev(real_client.get("/api/lenses/mid-market").json()), abs=0.01
    )


def test_responsable_ns_alerts_and_headline_are_the_block(real_client):
    full = real_client.get("/api/alerts", params={"lens": "responsable"}).json()["alerts"]
    per_block = {
        b: real_client.get("/api/alerts", params={"lens": "responsable", "block": b}).json()["alerts"]
        for b in ["NS", "JMP", "AM", "JC", "BP", "AG", "MO"]
    }
    assert sorted(a["id"] for al in per_block.values() for a in al) == sorted(
        a["id"] for a in full
    )  # identity
    assert per_block["NS"] and all(a["path"].split(" › ")[0] == "NS" for a in per_block["NS"])
    page = real_client.get("/api/lenses/responsable", params={"block": "NS"}).json()
    assert _rev(page) == pytest.approx(9670.91, abs=0.01)  # Total NS 9.670,91 k$
    assert sorted(a["id"] for a in page["alerts"]) == sorted(a["id"] for a in per_block["NS"])
    n = next(s for s in page["sections"] if s["id"] == "my_actions")["data"]["alerts_count"]
    assert n == len(per_block["NS"])


def test_every_lens_filter_option_is_a_real_tree_label_and_slices_add_up(real_client):
    # sub-industries of NS partition the NS headline
    opts = {
        f["key"]: f["options"]
        for f in real_client.get("/api/lenses/responsable/filters", params={"block": "NS"}).json()
    }
    assert [o["value"] for o in opts["block"]][:2] == ["NS", "JMP"]
    subs = [o["value"] for o in opts["sub_ind"]]
    assert subs  # NS = LS + Grifols
    total = _rev(real_client.get("/api/lenses/responsable", params={"block": "NS"}).json())
    parts = [
        _rev(real_client.get("/api/lenses/responsable", params={"block": "NS", "sub_ind": s}).json())
        for s in subs
    ]
    assert sum(parts) == pytest.approx(total, abs=0.02)
    # Top Clients: the clients of the Top Client node partition its headline
    tc = real_client.get("/api/lenses/top-clients/filters").json()[0]["options"]
    base = _rev(real_client.get("/api/lenses/top-clients").json())
    got = sum(
        _rev(real_client.get("/api/lenses/top-clients", params={"client": o["value"]}).json()) for o in tc
    )
    assert got == pytest.approx(base, abs=0.05)
    # small accounts keep their business label
    mm = {
        o["value"]: o["label"]
        for f in real_client.get("/api/lenses/clusters/filters").json()
        if f["key"] == "sub_ind"
        for o in f["options"]
    }
    assert mm.get("0", "Pequeñas cuentas (sin cliente)") == "Pequeñas cuentas (sin cliente)"


def test_cluster_rows_of_the_tree_carry_their_clients(pages):
    t = sec(pages["clusters"], "industry_tree").data
    for r in t["rows"]:
        for c in r["children"]:
            if c["label"] == "Pequeñas cuentas (sin cliente)":
                assert c["clients"] == []
            elif abs(c["revenue"]["value"]) > 0.5:
                assert c["clients"]
                assert sum(x["gap"]["value"] for x in c["clients"]) == pytest.approx(
                    c["gap"]["value"], abs=0.5
                )
    tot = next(x for x in t["cross_totals"] if x["label"] == "International Delivery (total)")
    assert sum(x["revenue"]["value"] for x in tot["clients"]) == pytest.approx(
        tot["revenue"]["value"], abs=0.5
    )


def test_cg_lead_heatmap_below_materiality_is_flagged_not_ok_silently(pages):
    """Fit #6: a % gap past the threshold but under the rule's min_abs (k$) is "bajo materialidad"."""
    h = sec(pages["cg-lead"], "heatmap").data
    low = {
        r["label"]: r["cells"]["rev_vs_plan_pct"]
        for r in h["rows"]
        if r["cells"]["rev_vs_plan_pct"]["low_materiality"]
    }
    assert "AUTO SUPP" in low and low["AUTO SUPP"]["severity"] == "OK"
    assert all(
        not c["low_materiality"] for r in h["rows"] if r["small_accounts"] for c in r["cells"].values()
    )


def test_responsable_ns_client_tree_adds_up_and_unsigned_share_in_an_adverse_block(real_client):
    p = S.LensPage.model_validate(real_client.get("/api/lenses/responsable?block=NS").json())
    d = sec(p, "my_clients").data
    assert d["total_gap"]["value"] < 0
    # fit #20: Sub-Ind lines add up to the block gap on screen; clients + rest add up to their Sub-Ind
    assert sum(g["gap"]["value"] for g in d["groups"]) == pytest.approx(d["total_gap"]["value"], abs=0.001)
    for g in d["groups"]:
        assert sum(c["gap"]["value"] for c in g["clients"]) + g["rest_gap"]["value"] == pytest.approx(
            g["gap"]["value"], abs=0.011
        )
    assert [g["label"] for g in d["groups"]] == ["LS", "Grifols"]  # worst gap first
    # no "+" on a share of an adverse block (SANOFI explains 86,69 % of the shortfall)
    assert all(not r["contribution"]["display"].startswith("+") for r in d["rows"])
    assert d["rows"][0]["contribution"]["display"] == "86,69 %"


def test_responsable_vs_total_numbers(real_client):
    p = S.LensPage.model_validate(real_client.get("/api/lenses/responsable?block=NS").json())
    d = sec(p, "my_vs_total").data
    rev, cci = d["metrics"]
    assert rev["total"]["display"] == "−1,91 %" and cci["total"]["display"] == "30,75 %"
    assert rev["delta"]["display"] == "−11,04 pp" and cci["delta"]["display"] == "+2,04 pp"
    assert 0 < rev["zero_pos"] < 1 and all(
        0 <= m[k] <= 1 for m in d["metrics"] for k in ("mine_pos", "total_pos")
    )
