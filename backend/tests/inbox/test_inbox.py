"""Inbox core, SYNTHETIC: perimeter filtering, dedupe across reloads, per-user mute, ALERTA-only, users.yaml format.
Nothing here touches Book1; candidates are invented.

TRACE: REQ FR-15 (notifications); ADR-0033 (inbox primary, email opt-in); ADR-0029 (amended)
"""

from __future__ import annotations

import pytest

from app.inbox import perimeter as P
from app.inbox import service as S
from app.inbox.store import InboxStore


def cand(
    alert_id, rule="sales-vs-plan", *, lens="responsable", block=None, path="NS", severity="ALERTA", rank=0
):
    return S.Candidate(
        alert_id=alert_id, rule_id=rule, rule="Sales B/(W) Plan < -5 %", severity=severity,
        location=f"Total {block or path}", path=path, detail="SYNTHETIC detail", drill_link="/lens/responsable?block=NS",
        lens_ids=(lens,), blocks=(block,) if block else (), segments=tuple(s.strip() for s in path.split("›")), rank=rank,
    )  # fmt: skip


CANDS = [
    cand("responsable:sales-vs-plan:NS", block="NS", path="NS", rank=0),
    cand("responsable:rev-vs-plan:JMP › CLIENT-A", "rev-vs-plan", block="JMP", path="JMP › CLIENT-A", rank=1),
    cand("clusters:cci-vs-plan:Energy", "cci-vs-plan", lens="clusters", path="Energy › CLIENT-B", rank=2),
    cand("cg-lead:missing-rev:Sub CG", "missing-rev", lens="cg-lead", path="Sub CG", rank=3),
]


@pytest.fixture()
def store(tmp_path):
    return InboxStore(tmp_path / "inbox.sqlite")


def ids(items):
    return [i.alert_id for i in items]


# ------------------------------------------------------------------ perimeter entries
def test_entry_normalisation_and_validation():
    assert P.parse_entry(" ALL ") == "all"
    assert P.parse_entry("block:ns") == "block:NS"
    assert P.parse_entry("lens:Clusters") == "lens:clusters"
    assert P.parse_entry("client:Client-A") == "client:client-a"
    for bad in ("", "block:", "team:x", "nonsense", "lens:\n"):
        with pytest.raises(ValueError):
            P.parse_entry(bad)


def test_perimeter_filtering_per_entry(store):
    def got(perimeter):
        S.sync(store, "ana", "L1", "Sep FY27", CANDS, perimeter)
        return ids(S.visible_items(store, "ana", perimeter))

    assert got(["block:NS"]) == ["responsable:sales-vs-plan:NS"]
    assert got(["lens:clusters"]) == [
        "clusters:cci-vs-plan:Energy"
    ]  # items of the earlier syncs are hidden by scope
    assert got(["client:client-a"]) == ["responsable:rev-vs-plan:JMP › CLIENT-A"]
    assert sorted(got(["block:JMP", "lens:cg-lead"])) == [
        "cg-lead:missing-rev:Sub CG",
        "responsable:rev-vs-plan:JMP › CLIENT-A",
    ]
    assert len(got(["all"])) == 4
    assert got([]) == []  # nobody gets anything without a perimeter


def test_only_alerta_becomes_a_candidate():
    mixed = [cand("a", severity="REVISAR"), cand("b", severity="ALERTA")]
    assert [c.alert_id for c in S.only_alerta(mixed)] == ["b"]


# ------------------------------------------------------------------ dedupe, once per load
def test_item_appears_once_per_load_and_never_repeats(store):
    assert S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"]) == 4
    assert S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"]) == 0  # reload / restart / next poll
    items = S.visible_items(store, "ana", ["all"])
    assert len(items) == 4 and len({i.id for i in items}) == 4


def test_read_state_survives_reload_and_a_new_load_creates_new_items(store):
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    first = S.visible_items(store, "ana", ["all"])[0]
    store.set_status("ana", [first.id], "read")
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    again = {i.id: i for i in S.visible_items(store, "ana", ["all"])}
    assert again[first.id].status == "read"
    assert S.unread_count(store, "ana", ["all"]) == 3
    # a NEW load: same alerts are new facts for that close, once
    assert S.sync(store, "ana", "L2", "Oct FY27", CANDS[:2], ["all"]) == 2
    assert S.sync(store, "ana", "L2", "Oct FY27", CANDS[:2], ["all"]) == 0
    assert S.unread_count(store, "ana", ["all"]) == 5


def test_dismissed_never_returns(store):
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    it = S.visible_items(store, "ana", ["all"])[0]
    store.set_status("ana", [it.id], "dismissed")
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    assert it.id not in [i.id for i in S.visible_items(store, "ana", ["all"])]
    assert it.id in [i.id for i in S.visible_items(store, "ana", ["all"], status="dismissed")]


def test_users_are_independent(store):
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    S.sync(store, "bob", "L1", "Sep FY27", CANDS, ["block:NS"])
    ana = S.visible_items(store, "ana", ["all"])
    store.set_status("ana", [i.id for i in ana], "read")
    assert S.unread_count(store, "ana", ["all"]) == 0
    assert S.unread_count(store, "bob", ["block:NS"]) == 1


# ------------------------------------------------------------------ mute
def test_mute_rule_hides_and_uncounts_then_unmute_restores(store):
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    assert S.unread_count(store, "ana", ["all"]) == 4
    store.set_prefs("ana", muted_rules=["sales-vs-plan"])
    assert "responsable:sales-vs-plan:NS" not in ids(S.visible_items(store, "ana", ["all"]))
    assert S.unread_count(store, "ana", ["all"]) == 3
    S.sync(store, "ana", "L2", "Oct FY27", CANDS, ["all"])  # muted rule stays silent in later loads too
    assert S.unread_count(store, "ana", ["all"]) == 6
    store.set_prefs("ana", muted_rules=[])
    assert S.unread_count(store, "ana", ["all"]) == 8


def test_mute_is_per_user(store):
    S.sync(store, "ana", "L1", "Sep FY27", CANDS, ["all"])
    S.sync(store, "bob", "L1", "Sep FY27", CANDS, ["all"])
    store.set_prefs("ana", muted_rules=["missing-rev"])
    assert S.unread_count(store, "ana", ["all"]) == 3
    assert S.unread_count(store, "bob", ["all"]) == 4


def test_email_is_off_by_default(store):
    assert store.get_prefs("ana").email_digest is False


# ------------------------------------------------------------------ users.yaml (format shared with the identity work)
def test_yaml_perimeter_formats(tmp_path, monkeypatch):
    f = tmp_path / "users.yaml"
    f.write_text(
        "admins: [root]\nusers:\n  ana:\n    role: viewer\n    perimeter: all\n"
        "  bob:\n    perimeter: [block:ns, lens:Clusters]\n"
        "  eve:\n    role: viewer\n    lens: responsable\n    block: jmp\n"  # ADR-0029 default-perimeter keys
        "  zed:\n    role: viewer\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(P, "USERS_YAML", f)
    assert P.yaml_perimeter("ana") == ["all"]
    assert P.yaml_perimeter("ANA") == ["all"]
    assert P.yaml_perimeter("bob") == ["block:NS", "lens:clusters"]
    assert P.yaml_perimeter("eve") == ["block:JMP"]
    assert P.yaml_perimeter("zed") == []
    assert P.yaml_perimeter("nobody") == []


def test_shipped_users_yaml_gives_the_local_user_everything():
    assert P.yaml_perimeter("k.telleria.kennedy") == ["all"]


def test_effective_perimeter_is_a_subset_of_what_yaml_allows():
    assert P.effective(["all"], None) == ["all"]
    assert P.effective(["all"], ["block:NS"]) == ["block:NS"]
    assert P.effective(["block:NS"], None) == ["block:NS"]
    assert P.effective(["block:NS"], ["block:NS", "block:JMP"]) == [
        "block:NS"
    ]  # cannot subscribe beyond the grant
    assert P.effective([], ["all"]) == []


def test_granted_perimeter_prefers_the_user_store_and_falls_back_to_yaml(monkeypatch):
    import sys
    import types

    assert P.granted_perimeter("k.telleria.kennedy") == ["all"]  # no app.users yet: users.yaml
    fake = types.ModuleType("app.users")
    fake.perimeters_of = lambda login: ["block:ns", "bogus"] if login == "ana" else "all"
    monkeypatch.setitem(sys.modules, "app.users", fake)
    assert P.granted_perimeter("ana") == ["block:NS"]
    assert P.granted_perimeter("bob") == ["all"]
