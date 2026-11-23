"""Canonical drill links: every alert / persona link points to the PRD view of the node's part (a view in the
Explorer picker), never to a composite lens id; /api/views/resolve maps old lens links.

TRACE: REQ FR-06, FR-09, FR-10 (TDS §8)
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import pytest

from app.api import lenses as L

LENS_IDS = ["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]


# ------------------------------------------------------------ synthetic: mapping per lens
def test_cg_lead_parts_map_to_their_own_view():
    assert L.canonical_target("cg-lead", ("Sub CG", "Cons")) == ("sub-cg", ("Cons",))
    assert L.canonical_target("cg-lead", ("Summary", "Op")) == ("summary", ("Op",))
    assert L.canonical_target("cg-lead", ("Sub CG",)) == ("sub-cg", ())
    assert L.canonical_target("cg-lead", ()) == ("sub-cg", ())  # card source = standard variant
    assert L.canonical_target("cg-lead", ("Nope",)) is None


def test_top_clients_prepends_base_path():
    assert L.canonical_target("top-clients", ()) == ("sub-cg", ("Top Client",))
    assert L.canonical_target("top-clients", ("Acme",)) == ("sub-cg", ("Top Client", "Acme"))


def test_responsable_strips_block_prefix():
    assert L.canonical_target("responsable", ("NS", "LS")) == ("responsable-ns", ("LS",))
    assert L.canonical_target("responsable", ("NS", "LS", "Cli")) == ("responsable-ns", ("LS", "Cli"))
    assert L.canonical_target("responsable", ("JMP",)) == ("responsable-jmp", ())
    assert L.canonical_target("responsable", ()) == ("responsable-ns", ())
    assert L.canonical_target("responsable", ("ZZ", "x")) is None


@pytest.mark.parametrize("lens", ["clusters", "mid-market"])
def test_single_part_lenses_keep_path(lens):
    view = L.load_lenses()[lens].parts[0].view
    assert L.canonical_target(lens, ("A", "B")) == (view, ("A", "B"))


def test_unknown_lens():
    assert L.canonical_target("nope", ()) is None


def test_every_lens_part_view_exists_in_picker(synthetic_client, synthetic_state):
    for ld in L.load_lenses().values():
        for p in ld.parts:
            assert p.view in synthetic_state.defs


def test_resolve_endpoint(synthetic_client):
    r = synthetic_client.get("/api/views/resolve", params={"view": "responsable", "path": "NS › LS"})
    assert r.status_code == 200, r.text
    assert r.json() == {"view": "responsable-ns", "path": "LS"}
    r = synthetic_client.get("/api/views/resolve", params={"view": "top-clients"})
    assert r.json() == {"view": "sub-cg", "path": "Top Client"}
    r = synthetic_client.get("/api/views/resolve", params={"view": "sub-cg", "path": "X"})
    assert r.json() == {"view": "sub-cg", "path": "X"}  # real views map to themselves
    assert synthetic_client.get("/api/views/resolve", params={"view": "zzz"}).status_code == 404
    assert (
        synthetic_client.get("/api/views/resolve", params={"view": "responsable", "path": "ZZ"}).status_code
        == 404
    )


def test_old_lens_ids_still_serve_views(synthetic_client):
    assert synthetic_client.get("/api/views/responsable").status_code == 200


def test_responsable_view_root_label_is_block(synthetic_client):
    r = synthetic_client.get("/api/views/responsable-ns")
    assert r.status_code == 200 and r.json()["label"] == "NS"


# ------------------------------------------------------------ real data: every alert link resolves
@pytest.mark.data
def test_every_alert_link_targets_a_picker_view_and_matches_label(real_client):
    views = {v["id"] for v in real_client.get("/api/views").json()}
    alerts = real_client.get("/api/alerts").json()["alerts"]
    assert alerts
    checked = 0
    for a in alerts:
        link = a["drill_link"]
        if link.startswith("/reconciliation"):
            continue
        u = urlparse(link)
        parts = u.path.split("/")
        assert parts[1] == "explore" and parts[2] in views, f"{a['id']}: {link}"
        path = parse_qs(u.query).get("path", [""])[0]
        r = real_client.get(f"/api/views/{parts[2]}", params={"path": path} if path else {})
        assert r.status_code == 200, f"{a['id']}: {link} -> {r.status_code}"
        node = r.json()
        if path and a["level"] != "control":
            last = path.split(" › ")[-1]
            expect = "(vacío)" if last == "∅" else last
            assert node["label"].casefold() == expect.casefold(), f"{a['id']}: {link}"
            # alert's own path ends with the same node label
            if a["path"] != "total":  # lens root keeps its own name ("Total ...")
                assert a["path"].split(" › ")[-1].casefold() == last.casefold(), a["id"]
        checked += 1
    assert checked >= 20


# ------------------------------------------------------------ cross-lens dedupe + wording
def _alert(aid: str, rule="Plan de pequeñas cuentas sin realizar", value=30071.0, level="sub_cg", path="0"):
    from app.agents.diagnostico.models import Alert, Contributor

    return Alert(
        id=aid, rule=rule, level=level, path=path, value=value, threshold=0.0, gap_abs=value, unit="k$",
        severity="ALERTA", contributors=[Contributor(label="STRAUMANN", contribution=1.0, unit="k$")],
        action="x", drill_link="/explore/sub-cg",
    )  # fmt: skip


def test_dedupe_merges_same_finding_across_lenses_and_keeps_distinct():
    a = _alert("cg-lead:unmapped:Sub CG › 0")
    b = _alert("clusters:unmapped:Cluster › 0")
    c = _alert("clusters:unmapped:Cluster › X", value=500.0)
    out = L.dedupe_findings([a, b, c])
    assert len(out) == 2
    merged = next(x for x in out if x.value == 30071.0)
    assert merged.lenses == ["CG Lead", "Clusters"] and merged.id == a.id


def test_dedupe_control_alerts_keep_their_own_path():
    a = _alert("cg-lead:r:Sub CG", level="control", path="Hoja Sub CG")
    b = _alert("top-clients:r:Sub CG", level="control", path="Hoja Sub CG")
    c = _alert("clusters:r:Cluster", level="control", path="Hoja Cluster")
    assert len(L.dedupe_findings([a, b, c])) == 2


def test_unmapped_action_has_no_location_repetition():
    from app.agents.diagnostico.rules import load_rulebook

    tpl = next(r for r in load_rulebook().rules if r.id == "unmapped").action_template
    assert "{label}" not in tpl and "sin cliente;" in tpl


@pytest.mark.data
def test_todas_has_no_duplicate_findings_on_real_load(real_client):
    alerts = real_client.get("/api/alerts").json()["alerts"]
    keys = [
        (a["rule"], a["unit"], round(a["value"] or 0, 4), tuple((c["label"], round(c["contribution"], 3)) for c in a["contributors"]),
         a["path"] if a["level"] == "control" else None)
        for a in alerts
    ]  # fmt: skip
    assert len(keys) == len(set(keys))
    unm = [a for a in alerts if a["rule"].startswith("Plan de pequeñas")]
    assert unm and any(len(a["lenses"]) >= 2 for a in unm)
    for a in alerts:
        parts = (a["location"] or "").split(" › ")
        assert all(x != y for x, y in zip(parts, parts[1:], strict=False)), a["location"]
