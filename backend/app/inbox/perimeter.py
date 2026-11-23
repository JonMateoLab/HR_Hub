"""Perimeter of a user: which ALERTA alerts are "theirs". Grammar of one entry (config/users.yaml `perimeter`):

    all | lens:<lens id> | block:<Responsable block> | cluster:<label> | client:<label> | path:<label>

`cluster`, `client` and `path` match any segment of the alert's breadcrumb (case-insensitive). users.yaml keeps the
ADR-0029/0030 shape: `users.<login>.{role,email,lens,block,perimeter}`; without `perimeter`, `lens` / `block` are the
default perimeter. Nobody listed = empty perimeter = no items (deny by default).

TRACE: REQ FR-15; ADR-0033; ADR-0029 §3; ADR-0030
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import yaml

from app.paths import CONFIG_DIR

USERS_YAML = CONFIG_DIR / "users.yaml"
KINDS = ("lens", "block", "cluster", "client", "path")
_SEGMENT_KINDS = ("cluster", "client", "path")
_ENTRY = re.compile(r"^(?:all|(?:lens|block|cluster|client|path):[^\r\n:]+)$", re.IGNORECASE)


@dataclass(frozen=True)
class Scope:
    """Where an alert lives: the lens ids it appears in, its Responsable blocks and every breadcrumb segment."""

    lenses: tuple[str, ...] = ()
    blocks: tuple[str, ...] = ()
    segments: tuple[str, ...] = ()


def parse_entry(raw: str) -> str:
    """Normalised entry or ValueError."""
    s = str(raw).strip()
    if not _ENTRY.match(s):
        raise ValueError(f"Perímetro no válido: {raw!r}")
    if s.lower() == "all":
        return "all"
    kind, value = s.split(":", 1)
    kind, value = kind.lower(), value.strip()
    if not value:
        raise ValueError(f"Perímetro no válido: {raw!r}")
    if kind == "block":
        return f"block:{value.upper()}"
    return f"{kind}:{value.lower()}"


def parse_entries(raw: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(parse_entry(e) for e in raw))


def covers(perimeter: Iterable[str], scope: Scope) -> bool:
    """True if any entry of `perimeter` reaches the alert."""
    segments = {s.casefold() for s in scope.segments}
    blocks = {b.upper() for b in scope.blocks}
    lenses = {x.lower() for x in scope.lenses}
    for e in perimeter:
        if e == "all":
            return True
        kind, value = e.split(":", 1)
        if kind == "lens" and value in lenses:
            return True
        if kind == "block" and value in blocks:
            return True
        if kind in _SEGMENT_KINDS and value in segments:
            return True
    return False


def _users() -> dict[str, Any]:
    cfg = yaml.safe_load(USERS_YAML.read_text(encoding="utf-8")) or {}
    return {str(k).lower(): (v or {}) for k, v in (cfg.get("users") or {}).items()}


def yaml_perimeter(login: str) -> list[str]:
    """What config/users.yaml grants `login`. Invalid entries are ignored (never widen on a typo)."""
    entry = _users().get(login.lower())
    if not isinstance(entry, dict):
        return []
    raw = entry.get("perimeter")
    if raw is None:  # ADR-0029 default perimeter: users.<login>.lens / .block
        raw = [f"lens:{entry['lens']}"] if entry.get("lens") and not entry.get("block") else []
        if entry.get("block"):
            raw = [f"block:{entry['block']}"]
    if isinstance(raw, str):
        raw = [raw]
    out: list[str] = []
    for e in raw:
        try:
            out.append(parse_entry(e))
        except ValueError:
            continue
    return list(dict.fromkeys(out))


def granted_perimeter(login: str) -> list[str]:
    """What `login` may follow. Adapter: the admin user store (app.users, g9) when it exists, else config/users.yaml."""
    try:
        from app.users import perimeters_of  # type: ignore[import-not-found]  # noqa: PLC0415
    except ImportError:
        return yaml_perimeter(login)
    raw = perimeters_of(login)
    if isinstance(raw, str):
        raw = [raw]
    out: list[str] = []
    for e in raw or []:
        try:
            out.append(parse_entry(e))
        except ValueError:
            continue
    return list(dict.fromkeys(out))


def effective(allowed: list[str], chosen: list[str] | None) -> list[str]:
    """The user's own subscription, never wider than what users.yaml grants. None = the whole grant."""
    if chosen is None:
        return list(allowed)
    if "all" in allowed:
        return list(chosen)
    return [e for e in chosen if e in allowed]


def is_within(allowed: list[str], chosen: list[str]) -> bool:
    return "all" in allowed or all(e in allowed for e in chosen)
