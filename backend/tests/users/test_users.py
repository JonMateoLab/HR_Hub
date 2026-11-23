"""User & block management (ADR-0036). SYNTHETIC: invented people (María Pérez, Juan Gómez), tmp SQLite per test.

TRACE: REQ FR-09; ADR-0036
"""

from __future__ import annotations

import pytest

from app import users as U
from app.api import identity


@pytest.fixture
def yaml_seed(tmp_path, monkeypatch):
    f = tmp_path / "users.yaml"
    f.write_text(
        "admins:\n  - boss\nusers:\n  boss:\n    role: admin\n    perimeter: all\n"
        "  ana:\n    role: viewer\n    email: ana@accenture.com\n    block: NS\n"
        '  zed:\n    role: viewer\n    perimeter: ["block:JMP", "cluster:Foo", "lens:mid-market"]\n'
    )
    monkeypatch.setattr(identity, "USERS_YAML", f)
    return f


@pytest.fixture
def admin_client(synthetic_client, yaml_seed, monkeypatch):
    monkeypatch.setenv("SPP_USER", "boss")
    return synthetic_client


def _new(c, login="maria", **kw):
    body = {
        "login": login,
        "display_name": "María Pérez",
        "email": f"{login}@accenture.com",
        "role": "viewer",
        "blocks": ["NS"],
    }
    return c.post("/api/users", json={**body, **kw})


def test_seed_from_yaml_then_db_wins(yaml_seed):
    assert {u.login for u in U.get_store().list()} == {"boss", "ana", "zed"}
    assert U.role_of("boss") == "admin" and U.role_of("ana") == "viewer" and U.role_of("nobody") is None
    assert U.blocks_of("ana") == ["NS"]
    yaml_seed.write_text("admins: [other]\n")  # DB wins afterwards: no re-import
    U.get_store().update("ana", "boss", blocks=["AM"])
    assert U.blocks_of("ana") == ["AM"] and U.get_user("other") is None
    assert [h.action for h in U.get_store().history("ana")] == ["update", "seed"]


def test_perimeters_of_merges_blocks_and_extras(yaml_seed):
    assert U.perimeters_of("boss") == ["all"]
    assert U.perimeters_of("zed") == ["block:JMP", "cluster:foo", "lens:mid-market"]
    U.get_store().update(
        "zed",
        "boss",
        blocks=["NS", "JMP"],
        perimeters=[U.Perimeter(lens="mid-market", key="segment", value="ELE")],
    )
    assert U.perimeters_of("zed") == ["block:NS", "block:JMP", "path:ele"]
    U.get_store().set_active("zed", False, "boss")
    assert U.perimeters_of("zed") == [] and U.blocks_of("zed") == []
    assert U.perimeters_of("unknown") == []  # falls back to users.yaml: not listed


def test_email_allow_list_and_validation_messages(admin_client):
    r = _new(admin_client, email="maria@gmail.com")
    assert r.status_code == 422
    errs = {e["field"]: e["message"] for e in r.json()["detail"]["errors"]}
    assert "@accenture.com" in errs["email"]
    assert _new(admin_client, email="maria@accenture.com.evil.io").status_code == 422
    assert _new(admin_client, login="Bad Login!").status_code == 422
    assert _new(admin_client, blocks=["ZZ"]).status_code == 422
    assert _new(admin_client, email=None).status_code == 422  # required on create
    assert _new(admin_client, display_name="x").status_code == 422
    assert _new(admin_client, login="María.P").status_code == 422  # logins are ASCII (GitHub-style)


def test_create_normalises_and_rejects_duplicates(admin_client):
    r = _new(admin_client, login="MariaP", email="Maria.P@Accenture.COM", blocks=["ns", "NS", "am"])
    assert r.status_code == 201
    j = r.json()
    assert (j["login"], j["email"], j["blocks"], j["created_by"]) == (
        "mariap",
        "maria.p@accenture.com",
        ["NS", "AM"],
        "boss",
    )
    assert _new(admin_client, login="MARIAP").status_code == 409


def test_last_admin_guard(admin_client, monkeypatch):
    r = admin_client.put("/api/users/boss", json={"role": "viewer"})
    assert r.status_code == 409 and "administrador" in r.json()["detail"]
    assert admin_client.post("/api/users/boss/deactivate").status_code == 409
    assert _new(admin_client, login="deputy", role="admin").status_code == 201
    assert (
        admin_client.put("/api/users/boss", json={"role": "viewer"}).status_code == 200
    )  # another admin exists
    monkeypatch.setenv("SPP_USER", "deputy")  # boss is a viewer now; deputy is the last admin
    assert admin_client.post("/api/users/deputy/deactivate").status_code == 409


def test_inactive_admin_does_not_count_as_remaining(yaml_seed):
    s = U.get_store()
    s.create("deputy", "Dep Uty", "d@accenture.com", "admin", [], [], "boss")
    s.set_active("deputy", False, "boss")
    with pytest.raises(U.UserError) as e:
        s.update("boss", "boss", role="viewer")
    assert e.value.status == 409
    s.set_active("deputy", True, "boss")
    s.update("boss", "boss", role="viewer")
    assert U.role_of("boss") == "viewer"


def test_block_assignment_several_managers_and_unassigned(admin_client):
    r = admin_client.get("/api/blocks").json()
    assert [b["block"] for b in r["blocks"]] == ["NS", "JMP", "AM", "JC", "BP", "AG", "MO"]
    assert r["unassigned"] == ["AM", "JC", "BP", "AG", "MO"] and "(D6)" in r["note"]  # ana: NS, zed: JMP
    _new(admin_client, login="maria", blocks=["NS", "AM"])
    r = admin_client.get("/api/blocks").json()
    ns = next(b for b in r["blocks"] if b["block"] == "NS")
    assert {m["login"] for m in ns["managers"]} == {"ana", "maria"} and ns["has_manager"]
    assert "AM" not in r["unassigned"]
    assert [u.login for u in U.owners_of_block("ns")] == ["ana", "maria"]
    admin_client.post("/api/users/maria/deactivate")
    assert [u.login for u in U.owners_of_block("NS")] == ["ana"]
    assert "AM" in admin_client.get("/api/blocks").json()["unassigned"]


def test_owner_label_and_short_name(yaml_seed):
    s = U.get_store()
    s.create("maria", "María Pérez López", "m@accenture.com", "viewer", ["MO"], [], "boss")
    s.create("juan", "Juan Gómez", "j@accenture.com", "viewer", ["MO"], [], "boss")
    assert U.owner_label("MO") == "MO · Juan G., María P."
    assert U.owner_label("AG") == "AG"
    assert U.short_name("Cher") == "Cher"


def test_history_records_who_what_before_after_reason(admin_client):
    _new(admin_client, login="maria")
    admin_client.put("/api/users/maria", json={"blocks": ["NS", "JC"], "reason": "Reparto de bloques"})
    admin_client.post("/api/users/maria/deactivate", json={"reason": "Baja"})
    admin_client.post("/api/users/maria/activate")
    h = admin_client.get("/api/users/maria/history").json()
    assert [x["action"] for x in h] == ["activate", "deactivate", "update", "create"]
    upd = h[2]
    assert upd["by"] == "boss" and upd["reason"] == "Reparto de bloques"
    assert upd["before"]["blocks"] == ["NS"] and upd["after"]["blocks"] == ["NS", "JC"]
    assert h[1]["before"]["active"] is True and h[1]["after"]["active"] is False
    assert U.get_user("maria").blocks == ["NS", "JC"]  # deactivating kept the data
    assert admin_client.get("/api/users/nobody/history").status_code == 404


def test_noop_update_writes_no_history(admin_client):
    admin_client.put("/api/users/ana", json={"blocks": ["NS"]})
    assert len(admin_client.get("/api/users/ana/history").json()) == 1  # only the seed row


def test_viewer_gets_403_everywhere(synthetic_client, yaml_seed, monkeypatch):
    monkeypatch.setenv("SPP_USER", "ana")
    c = synthetic_client
    for method, url in [("get", "/api/users"), ("post", "/api/users"), ("put", "/api/users/ana"),
                        ("post", "/api/users/ana/deactivate"), ("post", "/api/users/ana/activate"),
                        ("get", "/api/users/ana/history"), ("get", "/api/blocks")]:  # fmt: skip
        assert (
            getattr(c, method)(url, **({"json": {}} if method in ("post", "put") else {})).status_code == 403
        ), url


def test_me_reads_store_role_name_and_blocks(synthetic_client, yaml_seed, monkeypatch):
    U.get_store().update("ana", "boss", display_name="Ana Ruiz", blocks=["NS", "AM"])
    monkeypatch.setenv("SPP_USER", "ana")
    me = synthetic_client.get("/api/me").json()
    assert me == {
        "user": "ana",
        "source": "local",
        "role": "viewer",
        "display_name": "Ana Ruiz",
        "blocks": ["NS", "AM"],
    }
    U.get_store().update("ana", "boss", role="admin")  # DB wins over yaml (viewer)
    assert synthetic_client.get("/api/me").json()["role"] == "admin"


def test_spp_admins_env_still_overrides_locally(synthetic_client, yaml_seed, monkeypatch):
    monkeypatch.setenv("SPP_USER", "boss")
    monkeypatch.setenv("SPP_ADMINS", "someone-else")
    assert synthetic_client.get("/api/me").json()["role"] == "viewer"


def test_deactivated_github_user_is_denied(synthetic_client, yaml_seed, monkeypatch):
    monkeypatch.setenv("SPP_AUTH_MODE", "easy-auth")
    h = {"X-MS-CLIENT-PRINCIPAL-NAME": "ana", "X-MS-CLIENT-PRINCIPAL-IDP": "github"}
    assert synthetic_client.get("/api/me", headers=h).json()["role"] == "viewer"
    U.get_store().set_active("ana", False, "boss")
    assert synthetic_client.get("/api/me", headers=h).status_code == 403
    U.get_store().set_active("ana", True, "boss")
    assert synthetic_client.get("/api/me", headers=h).status_code == 200
