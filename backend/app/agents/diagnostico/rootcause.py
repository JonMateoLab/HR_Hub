"""Root-cause grouping of alerts (g20 #3): the same finding seen at 3-4 levels is ONE card.

Deterministic, no LLM, no figure is recomputed: every input alert ends up in exactly one group
(`members`), the group's `carrier` is the deepest node that carries the gap and its ancestors /
roll-ups (other levels or lenses of the same rule) are `also_in`.

Rules (same rule id only):
1. Depth rank: client/cluster/sub-ind/segment/MM cluster (1) < Sub CG (2) < responsable block (3)
   < summary / top-clients roll-ups (4). Controls and anything unknown never merge.
2. Alerts are processed deepest first (engine urgency order inside a rank); each one attaches to the
   best earlier alert of the same rule with a lower rank, or the same rank in ANOTHER lens (peers of
   one lens are different nodes / owners), or starts a group.
3. Match score = contributors shared by label (case-insensitive) + 2 if the anchor's own node label
   (last path segment) is among the alert's contributors or equals the alert's own node label;
   roll-ups with no match fall back to the anchor with the most owner blocks in common.
   (+1 when it is the alert's top contributor.) Ties: larger |value|, then input order.

TRACE: REQ FR-09; review g20 #3
"""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel

from app.agents.diagnostico.models import Alert, Severity

_RANK = {
    "client": 1,
    "cluster": 1,
    "sub_ind": 1,
    "segment": 1,
    "mm_cluster": 1,
    "sub_cg": 2,
    "responsable_block": 3,
    "summary": 4,
    "summary_operations": 4,
    "top_clients": 4,
}
_SEV = {"ALERTA": 0, "REVISAR": 1, "OK": 2}


class AlsoIn(BaseModel):
    """A roll-up / sibling-lens view of the group's finding (a chip on the card)."""

    id: str
    lens: str
    level: str
    location: str | None = None
    severity: Severity
    value_display: str | None = None
    drill_link: str


class AlertGroup(BaseModel):
    id: str  # id of the carrier
    rule: str
    rule_id: str
    severity: Severity  # worst of the members
    carrier: Alert
    also_in: list[AlsoIn]
    member_ids: list[str]
    lenses: list[str]  # every lens label where any member appears


class RuleCount(BaseModel):
    rule: str
    rule_id: str
    groups: int
    alerts: int
    alerta: int  # groups whose worst severity is ALERTA
    revisar: int


class GroupSummary(BaseModel):
    n_alerts: int  # flat findings before grouping
    n_groups: int
    alerta: int  # groups
    revisar: int
    by_rule: list[RuleCount]


class GroupedAlerts(BaseModel):
    groups: list[AlertGroup]
    summary: GroupSummary


def _rule_id(a: Alert) -> str:
    parts = a.id.split(":")
    return parts[1] if len(parts) > 1 else a.rule


def _lens_id(a: Alert) -> str:
    return a.id.split(":", 1)[0]


def _norm(s: str | None) -> str:
    return (s or "").strip().casefold()


def _node(a: Alert) -> str:
    return _norm(a.path.split("›")[-1]) if a.path and a.path != "total" else ""


def _score(x: Alert, y: Alert) -> float:
    xc = {_norm(c.label) for c in x.contributors}
    yc = {_norm(c.label) for c in y.contributors}
    s = float(len(xc & yc))
    ynode = _node(y)
    if ynode and (ynode in xc or ynode == _node(x)):
        s += 2
        if x.contributors and _norm(x.contributors[0].label) == ynode:
            s += 1  # the anchor is the roll-up's biggest contributor: it is the cause
    if s == 0 and _RANK.get(x.level, 0) >= 3:
        s = 0.5 * len(set(x.owner_blocks) & set(y.owner_blocks))
    return s


def group_alerts(alerts: list[Alert], lens_labels: dict[str, str] | None = None) -> GroupedAlerts:
    """`alerts` is the engine-ranked list (urgency first). Nothing is dropped or re-valued."""
    labels = lens_labels or {}
    order = {a.id: i for i, a in enumerate(alerts)}
    parent: dict[str, str] = {}
    # deepest first; the engine's urgency order inside a rank
    seq = sorted(alerts, key=lambda a: (_RANK.get(a.level, 99), order[a.id]))
    placed: list[Alert] = []
    for a in seq:
        parent[a.id] = a.id
        rk = _RANK.get(a.level)
        if rk is not None:
            best: tuple[float, float, int, Alert] | None = None
            for y in placed:
                ry = _RANK.get(y.level, 99)
                if _rule_id(y) != _rule_id(a) or ry > rk:
                    continue
                if ry == rk and _lens_id(y) == _lens_id(a):
                    continue  # peers of one lens are different nodes / people, never one cause
                sc = _score(a, y)
                if sc <= 0:
                    continue
                key = (sc, abs(y.value or 0.0), -order[y.id], y)
                if best is None or key[:3] > best[:3]:
                    best = key
            if best is not None:
                parent[a.id] = parent[best[3].id]
        placed.append(a)

    by_id = {a.id: a for a in alerts}
    members: dict[str, list[Alert]] = {}
    for a in seq:
        members.setdefault(parent[a.id], []).append(a)

    groups: list[AlertGroup] = []
    for cid, ms in members.items():
        carrier = by_id[cid]
        rest = sorted((m for m in ms if m.id != cid), key=lambda m: order[m.id])
        sev = min((m.severity for m in ms), key=lambda s: _SEV[s])
        lenses = list(
            dict.fromkeys(n for m in ms for n in ([*m.lenses] or [labels.get(_lens_id(m), _lens_id(m))]))
        )
        groups.append(
            AlertGroup(
                id=cid,
                rule=carrier.rule,
                rule_id=_rule_id(carrier),
                severity=sev,
                carrier=carrier,
                also_in=[
                    AlsoIn(
                        id=m.id,
                        lens=labels.get(_lens_id(m), _lens_id(m)),
                        level=m.level,
                        location=m.location,
                        severity=m.severity,
                        value_display=m.value_display,
                        drill_link=m.drill_link,
                    )
                    for m in rest
                ],
                member_ids=[m.id for m in ms],
                lenses=lenses,
            )
        )
    groups.sort(key=lambda g: (_SEV[g.severity], min(order[i] for i in g.member_ids)))

    per: dict[str, list[AlertGroup]] = {}
    for g in groups:
        per.setdefault(g.rule_id, []).append(g)
    by_rule = [
        RuleCount(
            rule=gs[0].rule,
            rule_id=rid,
            groups=len(gs),
            alerts=sum(len(g.member_ids) for g in gs),
            alerta=sum(g.severity == "ALERTA" for g in gs),
            revisar=sum(g.severity == "REVISAR" for g in gs),
        )
        for rid, gs in per.items()
    ]
    sev_count = Counter(g.severity for g in groups)
    return GroupedAlerts(
        groups=groups,
        summary=GroupSummary(
            n_alerts=len(alerts),
            n_groups=len(groups),
            alerta=sev_count["ALERTA"],
            revisar=sev_count["REVISAR"],
            by_rule=by_rule,
        ),
    )
