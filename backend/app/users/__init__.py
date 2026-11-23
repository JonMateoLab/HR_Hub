"""User & block management (ADR-0036). Public functions other modules call:

    get_user(login) -> UserRecord | None        role_of(login) -> "admin" | "viewer" | None (None = not in the store)
    blocks_of(login) -> list[str]               perimeters_of(login) -> list[str]   (inbox grammar, blocks merged)
    owners_of_block(block) -> list[UserRecord]  owner_label(block) -> "NS · María P." (or "NS" when nobody manages it)
    parallel_of(login) -> list[str]             owners_of_parallel(value) -> list[UserRecord]
    owner_label_for(code_or_parallel) -> "NS · María P." | "Fuera de portfolio · Sonae"   (cuentas paralelas, K-078)

TRACE: REQ FR-09, FR-15; ADR-0036
"""

from __future__ import annotations

from app import parallel as PAR
from app.users.models import HistoryEntry, Perimeter, Role, UserError, UserRecord
from app.users.store import UserStore, get_store, valid_blocks

__all__ = [
    "HistoryEntry", "Perimeter", "Role", "UserError", "UserRecord", "UserStore", "blocks_of", "get_store",
    "get_user", "owner_label", "owner_label_for", "owners_of_block", "owners_of_parallel", "parallel_label",
    "parallel_of", "perimeters_of", "role_of", "short_name", "valid_blocks",
]  # fmt: skip

_KINDS = ("cluster", "client", "path")


def get_user(login: str) -> UserRecord | None:
    return get_store().get(login)


def role_of(login: str) -> Role | None:
    """Role in the store; None if the login is not there. A deactivated user keeps its record (see get_user().active)."""
    u = get_user(login)
    return u.role if u else None


def blocks_of(login: str) -> list[str]:
    """Blocks the user manages (active users only), in selector order."""
    u = get_user(login)
    if not u or not u.active:
        return []
    order = valid_blocks()
    return sorted(u.blocks, key=lambda b: order.index(b) if b in order else len(order))


def _entry(p: Perimeter) -> str | None:
    if p.key == "all":
        return "all"
    if (
        p.key == PAR.PERIMETER_KEY and p.value
    ):  # cuenta paralela -> matched against the breadcrumb (Sub-Ind segment)
        return f"path:{p.value.strip().lower()}"
    if p.key == "block" and p.value:
        return f"block:{p.value.upper()}"
    if p.key in _KINDS and p.value:
        return f"{p.key}:{p.value.lower()}"
    if p.key and p.value:  # segment, ... -> matched against the breadcrumb
        return f"path:{p.value.lower()}"
    if p.lens and not p.key:
        return f"lens:{p.lens.lower()}"
    return None


def perimeters_of(login: str) -> list[str]:
    """What the user may follow, in the inbox grammar (all | block:NS | lens:x | cluster:x | client:x | path:x).

    Blocks + extra perimeters of an ACTIVE user. A login the store does not know falls back to config/users.yaml."""
    u = get_user(login)
    if u is None:
        from app.inbox.perimeter import yaml_perimeter  # noqa: PLC0415

        return yaml_perimeter(login)
    if not u.active:
        return []
    out = [f"block:{b}" for b in blocks_of(login)] + [e for p in u.perimeters if (e := _entry(p))]
    return list(dict.fromkeys(out))


def owners_of_block(block: str) -> list[UserRecord]:
    """Active users managing `block`, by display name. Several managers per block are allowed."""
    b = str(block).strip().upper()
    return sorted(
        (u for u in get_store().list() if u.active and b in u.blocks), key=lambda u: u.display_name.casefold()
    )


def short_name(display_name: str) -> str:
    """ "María Pérez López" -> "María P."; a single word stays as is."""
    parts = display_name.split()
    return f"{parts[0]} {parts[1][0]}." if len(parts) > 1 else display_name


def owner_label(block: str) -> str:
    """ "NS · María P." / "NS · María P., Juan G." / "NS" when nobody manages the block yet."""
    owners = owners_of_block(block)
    b = str(block).strip().upper()
    return f"{b} · {', '.join(short_name(u.display_name) for u in owners)}" if owners else b


def parallel_of(login: str) -> list[str]:
    """Cuentas paralelas (Sub-Ind values outside the portfolios) the user manages; active users only."""
    u = get_user(login)
    if not u or not u.active:
        return []
    return list(dict.fromkeys(p.value for p in u.perimeters if p.key == PAR.PERIMETER_KEY and p.value))


def owners_of_parallel(value: str) -> list[UserRecord]:
    """Active users managing the parallel account `value` (case-insensitive), by display name."""
    v = str(value).strip().casefold()
    return sorted(
        (
            u
            for u in get_store().list()
            if u.active
            and any(p.key == PAR.PERIMETER_KEY and p.value.strip().casefold() == v for p in u.perimeters)
        ),
        key=lambda u: u.display_name.casefold(),
    )


def parallel_label(value: str) -> str:
    """ "Fuera de portfolio · Sonae" / "Fuera de portfolio · Sonae · María P." """
    return PAR.label(value, [short_name(u.display_name) for u in owners_of_parallel(value)])


def owner_label_for(code_or_parallel: str) -> str:
    """Owner text of a Responsable block code (NS -> "NS · María P.") or of a parallel account (Sonae ->
    "Fuera de portfolio · Sonae")."""
    c = str(code_or_parallel).strip()
    return owner_label(c) if c.upper() in valid_blocks() else parallel_label(c)
