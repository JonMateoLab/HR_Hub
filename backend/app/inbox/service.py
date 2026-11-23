"""Inbox evaluation: after each alerts evaluation of a load, turn the ALERTA findings into per-user "new" items.

Digest-free by design (users asked "cero emails" / "que no sea otro recordatorio más"): an item is created ONCE per
(user, load, alert) and never re-announced; read / dismissed are the user's own state; a muted rule stays silent.
Cross-lens twins (same finding in several lenses, `dedupe_findings`) are ONE item whose scope is the union of lenses.

TRACE: REQ FR-15; ADR-0033; ADR-0026 (lens alerts)
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal

from app.agents.diagnostico import models as D
from app.api import lenses as L
from app.api.state import AppState
from app.inbox import perimeter as P
from app.inbox.store import InboxStore, Status, StoredItem

PATH_SEP = " › "
StatusFilter = Literal["active", "unread", "read", "dismissed", "all"]


@dataclass(frozen=True)
class Candidate:
    """One ALERTA finding as the engine reports it, plus where it lives (for perimeters)."""

    alert_id: str
    rule_id: str
    rule: str
    severity: str
    location: str | None
    path: str
    detail: str
    drill_link: str
    lens_ids: tuple[str, ...]
    blocks: tuple[str, ...]
    segments: tuple[str, ...]
    rank: int = 0
    extra: dict = field(default_factory=dict, compare=False)

    @property
    def scope(self) -> P.Scope:
        return P.Scope(lenses=self.lens_ids, blocks=self.blocks, segments=self.segments)


def item_id(load_id: str, alert_id: str) -> str:
    return hashlib.sha256(f"{load_id}\x1f{alert_id}".encode()).hexdigest()[:16]


def only_alerta(cands: list[Candidate]) -> list[Candidate]:
    """REVISAR stays in the portal's alerts page; the inbox is for ALERTA only (ADR-0029 §1, kept)."""
    return [c for c in cands if c.severity == "ALERTA"]


def candidates(state: AppState) -> list[Candidate]:
    """ALERTA findings of the current load, ranked, one per finding across lenses. Cached with the load's lens cache."""
    d = state.current()
    return state.cached_lens((d.load_id, "__inbox__", ""), lambda: _evaluate(state))


def _evaluate(state: AppState) -> list[Candidate]:
    flat: list[tuple[str, D.Alert]] = []
    for lid in L.load_lenses():
        try:
            flat += [(lid, a) for a in L.build_lens(state, lid, {}).alerts if a.severity == "ALERTA"]
        except LookupError:
            continue
    flat.sort(key=lambda t: (-abs(t[1].value or 0.0), t[1].id))  # all ALERTA: engine rank = size, then id
    groups: dict[tuple, list[tuple[str, D.Alert]]] = {}
    for lid, a in flat:
        groups.setdefault(L._finding_key(a), []).append((lid, a))  # noqa: SLF001 - the one finding identity
    out: list[Candidate] = []
    for g in groups.values():
        first = g[0][1]
        lens_ids = tuple(dict.fromkeys(lid for lid, _ in g))
        blocks = tuple(
            dict.fromkeys(a.path.split(PATH_SEP)[0] for lid, a in g if lid == "responsable" and a.path)
        )
        segs = tuple(dict.fromkeys(s.strip() for _, a in g for s in a.path.split(PATH_SEP) if s.strip()))
        out.append(
            Candidate(
                alert_id=first.id, rule_id=first.id.split(":")[1] if ":" in first.id else first.rule,
                rule=first.rule, severity=first.severity, location=first.location, path=first.path,
                detail=first.action, drill_link=first.drill_link, lens_ids=lens_ids, blocks=blocks, segments=segs,
            )
        )  # fmt: skip
    return [
        Candidate(**{**c.__dict__, "rank": i}) for i, c in enumerate(out)
    ]  # groups keep first-seen = ranked order


# ---------------------------------------------------------------------- per-user sync / views
def sync(
    store: InboxStore,
    user: str,
    load_id: str,
    period_label: str,
    cands: list[Candidate],
    perimeter: list[str],
) -> int:
    """Creates the items of `user` for this load that do not exist yet. Idempotent. Returns the number of NEW items."""
    rows = [
        {
            "item_id": item_id(load_id, c.alert_id), "load_id": load_id, "period_label": period_label,
            "alert_id": c.alert_id, "rule_id": c.rule_id, "rank": c.rank,
            "payload": {
                "rule": c.rule, "severity": c.severity, "location": c.location, "path": c.path,
                "detail": c.detail, "drill_link": c.drill_link, "lens_ids": list(c.lens_ids),
                "block": c.blocks[0] if c.blocks else None,
            },
            "scope": {"lenses": list(c.lens_ids), "blocks": list(c.blocks), "segments": list(c.segments)},
        }
        for c in only_alerta(cands)
        if P.covers(perimeter, c.scope)
    ]  # fmt: skip
    return store.insert_items(user, rows)


def visible_items(
    store: InboxStore,
    user: str,
    perimeter: list[str],
    *,
    status: StatusFilter = "active",
    rule: str | None = None,
    block: str | None = None,
) -> list[StoredItem]:
    """Items the user may see now: inside the current perimeter, rule not muted, then the status / rule / block filter."""
    muted = set(store.get_prefs(user).muted_rules)
    out = []
    for it in store.list_items(user):
        if it.rule_id in muted or not P.covers(
            perimeter, P.Scope(**{k: tuple(v) for k, v in it.scope.items()})
        ):
            continue
        if not _status_ok(it.status, status):
            continue
        if rule and it.rule_id != rule:
            continue
        if block and (it.payload.get("block") or "").upper() != block.upper():
            continue
        out.append(it)
    return out


def _status_ok(have: Status, want: StatusFilter) -> bool:
    return want == "all" or (want == "active" and have != "dismissed") or have == want


def unread_count(store: InboxStore, user: str, perimeter: list[str]) -> int:
    return len(visible_items(store, user, perimeter, status="unread"))
