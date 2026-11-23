"""GitHub SSO identity (ADR-0028): principal parsing, users.yaml roles, org/team stub, deny by default. No network."""

from __future__ import annotations

import base64
import json

import pytest

from app.api import identity

NAME = "X-MS-CLIENT-PRINCIPAL-NAME"


def _principal(**claims: str) -> str:
    return base64.b64encode(
        json.dumps(
            {"auth_typ": "github", "claims": [{"typ": k, "val": v} for k, v in claims.items()]}
        ).encode()
    ).decode()


def _h(login: str, **extra: str) -> dict[str, str]:
    return {NAME: login, "X-MS-CLIENT-PRINCIPAL-IDP": "github", "X-MS-CLIENT-PRINCIPAL-ID": "583231", **extra}


@pytest.fixture
def gh(synthetic_client, monkeypatch, tmp_path):
    users = tmp_path / "users.yaml"
    users.write_text(
        "admins:\n  - boss\nusers:\n  Octocat:\n    role: viewer\n    email: o@accenture.com\n  carol:\n    email: c@accenture.com\n"
    )
    monkeypatch.setattr(identity, "USERS_YAML", users)
    monkeypatch.setenv("SPP_AUTH_MODE", "easy-auth")
    for v in ("SPP_GITHUB_ORG", "SPP_GITHUB_ADMIN_TEAM", "SPP_GITHUB_MEMBER_TEAM", "SPP_ADMIN_GROUP"):
        monkeypatch.delenv(v, raising=False)
    identity._cache.clear()
    return synthetic_client


def test_listed_login_gets_yaml_role_key_and_display(gh):
    r = gh.get(
        "/api/me",
        headers=_h("OctoCat", **{"X-MS-CLIENT-PRINCIPAL": _principal(**{"urn:github:name": "Octo Cat"})}),
    )
    assert r.status_code == 200
    assert r.json() == {
        "user": "octocat",
        "source": "easy-auth",
        "role": "viewer",
        "display_name": "Octo Cat",
        "blocks": [],
    }


def test_user_key_is_numeric_id_and_display_name(gh):
    class Req:
        headers = {
            NAME: "octocat",
            "X-MS-CLIENT-PRINCIPAL-ID": "583231",
            "X-MS-CLIENT-PRINCIPAL-IDP": "github",
            "X-MS-CLIENT-PRINCIPAL": _principal(**{"urn:github:name": "Octo Cat"}),
        }

    user = identity.current_user(Req())  # type: ignore[arg-type]
    assert (user.user, user.key, user.display, user.idp) == ("octocat", "583231", "Octo Cat", "github")


def test_admins_list_and_role_default(gh):
    assert gh.get("/api/me", headers=_h("boss")).json()["role"] == "admin"
    assert gh.get("/api/me", headers=_h("carol")).json()["role"] == "viewer"


def test_unlisted_github_user_is_denied_with_403(gh):
    r = gh.get("/api/me", headers=_h("stranger"))
    assert r.status_code == 403 and r.json()["detail"] == "No tienes acceso a SPP Monitor"
    assert gh.get("/api/conversations", headers=_h("stranger")).status_code == 403


def test_org_member_is_viewer_and_admin_team_is_admin(gh, monkeypatch):
    calls: list[str] = []

    def fake(url: str, token: str):
        calls.append(url)
        assert token == "tok"
        if "/teams/spp-admins/memberships/admin1" in url:
            return 200, {"state": "active"}
        if "/teams/" in url:
            return 404, {}
        return (204, {}) if url.endswith("/members/member1") else (404, {})

    monkeypatch.setenv("SPP_GITHUB_ORG", "acme")
    monkeypatch.setenv("SPP_GITHUB_ADMIN_TEAM", "spp-admins")
    monkeypatch.setattr(identity, "_github_get", fake)
    tok = {"X-MS-TOKEN-GITHUB-ACCESS-TOKEN": "tok"}
    assert gh.get("/api/me", headers=_h("admin1", **tok)).json()["role"] == "admin"
    assert gh.get("/api/me", headers=_h("member1", **tok)).json()["role"] == "viewer"
    assert gh.get("/api/me", headers=_h("outsider", **tok)).status_code == 403
    assert gh.get("/api/me", headers=_h("member1")).status_code == 403  # no token -> cannot verify -> deny
    assert any(c == "https://api.github.com/orgs/acme/teams/spp-admins/memberships/admin1" for c in calls)


def test_team_check_requires_active_state_and_does_not_cache_network_failure():
    seen: list[int] = []

    def get(url, token):
        seen.append(1)
        return 599, {}

    identity._cache.clear()
    assert identity.github_team_member("o", "t", "u", "tok", get=get) is False
    assert identity.github_team_member("o", "t", "u", "tok", get=get) is False
    assert len(seen) == 2
    assert (
        identity.github_team_member("o", "t", "u2", "tok", get=lambda u, t: (200, {"state": "pending"}))
        is False
    )
    assert identity.github_team_member("o", "t", "u3", "", get=get) is False


def test_entra_path_still_works(gh, monkeypatch):
    monkeypatch.setenv("SPP_ADMIN_GROUP", "g")
    p = base64.b64encode(
        json.dumps({"auth_typ": "aad", "claims": [{"typ": "groups", "val": "g"}]}).encode()
    ).decode()
    r = gh.get("/api/me", headers={NAME: "bob@acme.com", "X-MS-CLIENT-PRINCIPAL": p})
    assert r.json()["role"] == "admin"
