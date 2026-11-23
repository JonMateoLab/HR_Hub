"""Single point of user identity (ADR-0009). The browser never decides who the user is.

Local: SPP_USER or the OS login (source "local"). Azure: SPP_AUTH_MODE=easy-auth reads the Easy Auth headers
(source "easy-auth"); missing header -> 401. The identity provider is GitHub SSO (ADR-0030): user = GitHub login
(lower-case), key = GitHub numeric user id, role from the user store (ADR-0036; seeded from config/users.yaml) or GitHub org/team membership, DENY BY
DEFAULT (403 "No tienes acceso a SPP Monitor"). Entra ("aad") claims parsing stays for ADR-0027's group check.
Nothing is ever read from the query string or the body.

TRACE: REQ FR-14 (TDS §7 Historial por usuario, §8 /api/me); ADR-0009
"""

from __future__ import annotations

import base64
import getpass
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Literal

import yaml
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from app.paths import CONFIG_DIR
from app.users import get_user

EASY_AUTH_HEADER = "X-MS-CLIENT-PRINCIPAL-NAME"
EASY_AUTH_PRINCIPAL = "X-MS-CLIENT-PRINCIPAL"
USERS_YAML = CONFIG_DIR / "users.yaml"
GITHUB_TOKEN_HEADER = "X-MS-TOKEN-GITHUB-ACCESS-TOKEN"
IDP_HEADER = "X-MS-CLIENT-PRINCIPAL-IDP"
NO_ACCESS = "No tienes acceso a SPP Monitor"
NOT_ADMIN = "Solo los administradores pueden cambiar la configuración"


class User(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user: str  # login: local OS/SPP_USER, or the GitHub login (lower-case)
    source: Literal["local", "easy-auth"]
    role: Literal["admin", "viewer"] = "viewer"
    key: str | None = (
        None  # stable identity (GitHub numeric id); None locally. Never reused, unlike a login (ADR-0030)
    )
    display: str | None = None  # display name when the provider gives one
    idp: str = "local"


def _users_yaml() -> dict[str, Any]:
    return yaml.safe_load(USERS_YAML.read_text(encoding="utf-8")) or {}


def local_admins() -> set[str]:
    """Admins of a local run: SPP_ADMINS (comma list) replaces config/users.yaml. Case-insensitive."""
    env = os.environ.get("SPP_ADMINS")
    names = env.split(",") if env is not None else _users_yaml().get("admins", [])
    return {str(n).strip().lower() for n in names if str(n).strip()}


def yaml_role(login: str) -> Literal["admin", "viewer"] | None:
    """Role of `login` in config/users.yaml (`users.<login>.role`, or listed under `admins`); None = not listed."""
    cfg = _users_yaml()
    entry = {str(k).lower(): v for k, v in (cfg.get("users") or {}).items()}.get(login.lower())
    admins = {str(n).strip().lower() for n in cfg.get("admins", [])}
    if entry is None and login.lower() not in admins:
        return None
    role = (entry or {}).get("role")
    if role in ("admin", "viewer"):
        return role
    return "admin" if login.lower() in admins else "viewer"


def _principal(header: str) -> dict[str, Any]:
    try:
        data = json.loads(base64.b64decode(header))
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def principal_groups(header: str) -> set[str]:
    """Group / app-role claim values of an Easy Auth X-MS-CLIENT-PRINCIPAL header (base64 JSON); empty if malformed."""
    return {
        str(c.get("val"))
        for c in _principal(header).get("claims", [])
        if isinstance(c, dict)
        and c.get("typ")
        in ("groups", "roles", "http://schemas.microsoft.com/ws/2008/06/identity/claims/role")
    }


def principal_claim(header: str, *types: str) -> str | None:
    for c in _principal(header).get("claims", []):
        if isinstance(c, dict) and c.get("typ") in types and c.get("val"):
            return str(c["val"])
    return None


# --- GitHub org / team membership (typed stub; the network call is injectable, tests never touch the network) -------

GithubGet = Callable[[str, str], tuple[int, dict[str, Any]]]
_TTL = 300.0
_cache: dict[tuple[str, str, str], tuple[float, bool]] = {}


def _github_get(url: str, token: str) -> tuple[int, dict[str, Any]]:
    req = urllib.request.Request(  # noqa: S310 - fixed https://api.github.com host
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (urllib.error.URLError, TimeoutError, ValueError):
        return 599, {}


def github_team_member(org: str, team: str, login: str, token: str, *, get: GithubGet | None = None) -> bool:
    """GET /orgs/{org}/teams/{team}/memberships/{login} with the user's Easy Auth GitHub token: 200 + state "active"."""
    if not (org and team and login and token):
        return False
    key = (org.lower(), team.lower(), login.lower())
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    status, body = (get or _github_get)(
        f"https://api.github.com/orgs/{org}/teams/{team}/memberships/{login}", token
    )
    ok = status == 200 and body.get("state") == "active"
    if status != 599:  # do not cache a network failure
        _cache[key] = (time.monotonic(), ok)
    return ok


def github_org_member(org: str, login: str, token: str, *, get: GithubGet | None = None) -> bool:
    """GET /orgs/{org}/members/{login}: 204 = member."""
    if not (org and login and token):
        return False
    key = (org.lower(), "", login.lower())
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    status, _ = (get or _github_get)(f"https://api.github.com/orgs/{org}/members/{login}", token)
    ok = status == 204
    if status != 599:
        _cache[key] = (time.monotonic(), ok)
    return ok


def _github_user(request: Request, login: str) -> User:
    login = login.lower()
    principal = request.headers.get(EASY_AUTH_PRINCIPAL) or ""
    key = request.headers.get("X-MS-CLIENT-PRINCIPAL-ID") or principal_claim(
        principal, "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/nameidentifier", "urn:github:id"
    )
    display = principal_claim(principal, "urn:github:name", "name")
    rec = get_user(login)  # the admin-managed store wins over users.yaml (ADR-0036)
    if rec is not None and not rec.active:
        raise HTTPException(403, NO_ACCESS)  # deactivated: history is kept, access is not
    role = rec.role if rec is not None else yaml_role(login)
    if role is None:
        org = os.environ.get("SPP_GITHUB_ORG", "").strip()
        token = request.headers.get(GITHUB_TOKEN_HEADER) or ""
        admin_team = os.environ.get("SPP_GITHUB_ADMIN_TEAM", "").strip()
        member_team = os.environ.get("SPP_GITHUB_MEMBER_TEAM", "").strip()
        if org and admin_team and github_team_member(org, admin_team, login, token):
            role = "admin"
        elif org and member_team and github_team_member(org, member_team, login, token):
            role = "viewer"
        elif org and not member_team and github_org_member(org, login, token):
            role = "viewer"
    if role is None:
        raise HTTPException(403, NO_ACCESS)  # deny by default
    return User(user=login, source="easy-auth", role=role, key=key, display=display, idp="github")


def current_user(request: Request) -> User:
    if os.environ.get("SPP_AUTH_MODE", "").strip().lower() == "easy-auth":
        name = (request.headers.get(EASY_AUTH_HEADER) or "").strip()
        if not name:
            raise HTTPException(401, "Usuario no autenticado")
        principal = request.headers.get(EASY_AUTH_PRINCIPAL) or ""
        idp = (
            (request.headers.get(IDP_HEADER) or str(_principal(principal).get("auth_typ") or ""))
            .strip()
            .lower()
        )
        if idp == "github":
            return _github_user(request, name)
        # Legacy Entra ("aad"): admin = member of the security group (SPP_ADMIN_GROUP) or holder of the app role.
        group = os.environ.get("SPP_ADMIN_GROUP", "").strip()
        groups = principal_groups(principal)
        return User(
            user=name,
            source="easy-auth",
            role="admin" if group and group in groups else "viewer",
            idp=idp or "aad",
        )
    name = os.environ.get("SPP_USER", "").strip() or getpass.getuser()
    return User(user=name, source="local", role=_local_role(name))


def _local_role(name: str) -> Literal["admin", "viewer"]:
    """Local role: SPP_ADMINS (explicit env override) > the user store (ADR-0036) > config/users.yaml admins."""
    if os.environ.get("SPP_ADMINS") is None:
        rec = get_user(name)
        if rec is not None:
            return rec.role if rec.active else "viewer"
    return "admin" if name.lower() in local_admins() else "viewer"


def require_admin(user: User = Depends(current_user)) -> User:
    """Dependency of every /api/config endpoint: 403 for anyone who is not an admin."""
    if user.role != "admin":
        raise HTTPException(403, NOT_ADMIN)
    return user
