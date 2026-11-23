"""Missing Rev rows (Book1 'Missing Revenues') per (Master Client, Service Group) + their tracking status.

Rows come from repo.aggregate (no fact in memory); tracking from data/missing_rev_tracking.sqlite, keyed
(period, contract) exactly like the Missing Rev page, so a task closed there shows closed here.

TRACE: REQ FR-08; K-019; ADR-0026
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from app.api import missing_rev as MR
from app.engine.views import FilterDef
from app.lenses.common import LensCtx, lab

CLIENT_NO, CLIENT, SG = "Master Client Level 1#", "Master Client Level 1 Name", "Service Group"


@dataclass(frozen=True)
class MissingRow:
    contract: str
    client: str
    missing_revenue: float
    missing_cci: float
    recoverable: bool | None
    date: str | None
    comment: str | None
    recoverability: str | None = None

    @property
    def status(self) -> str:
        """sin_revisar | recuperable | parcial | no_recuperable (same vocabulary as /missing-rev `estado`)."""
        return MR.ESTADO_OF[self.recoverability]


def read_tracking(db: Path, period: str) -> dict[str, MR.Tracked]:
    """Read-only reuse of the store: never creates the file, understands the pre-B6 schema."""
    return MR.read_tracking(db, period)


def missing_rows(ctx: LensCtx, view_id: str, extra: dict[str, FilterDef] | None = None) -> list[MissingRow]:
    """Missing Rev rows under the view's perimeter, biggest first (same ordering as /api/missing-rev)."""
    tracked = read_tracking(ctx.state.tracking_db, ctx.data.period_key)
    out = []
    for g in ctx.groups(view_id, [CLIENT_NO, CLIENT, SG], extra=extra, measures=["Missing CCI"]):
        mr = float(g.sums.get("Missing Revenues", 0.0))
        if mr == 0:
            continue
        key = MR.contract_key(g.labels[0], g.labels[2])
        t = tracked.get(key) or MR.Tracked()
        out.append(
            MissingRow(
                key,
                lab(g.labels[1]),
                mr,
                float(g.sums.get("Missing CCI", 0.0)),
                t.recoverable,
                t.date,
                t.comment,
                t.recoverability,
            )  # fmt: skip
        )
    return sorted(out, key=lambda r: (-r.missing_revenue, r.contract))
