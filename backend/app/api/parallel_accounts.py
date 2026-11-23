"""Cuentas paralelas of the current load, derived from the data (never typed): the Sub-Ind values that no Responsable
block owns (config/lenses.yaml parts -> views) minus the "0" small-accounts bucket. K-078, ISSUE-027.

TRACE: REQ FR-09; ISSUE-027; ADR-0036; K-078
"""

from __future__ import annotations

from app import parallel as PAR
from app.agents.diagnostico import owners
from app.api import schemas as S
from app.api.state import LoadedData
from app.users import UserRecord, parallel_label

SUB_IND = "Sub-Ind"
SMALL_ACCOUNTS_VALUE = "0"  # "Pequeñas cuentas (sin cliente)": a portfolio plan bucket, not an account


def derive(d: LoadedData | None) -> list[str]:
    """Sub-Ind values of the load that belong to no block, alphabetical."""
    if d is None:
        return []
    owned, _ = owners.block_map()
    vals = {str(v).strip() for v in d.distinct_frame([SUB_IND])[SUB_IND]}
    return sorted(
        (v for v in vals if v and v != SMALL_ACCOUNTS_VALUE and v.casefold() not in owned), key=str.casefold
    )


def rows(d: LoadedData | None, users: list[UserRecord]) -> list[S.ParallelOut]:
    out = []
    for v in derive(d):
        ms = sorted(
            (
                u
                for u in users
                if u.active
                and any(
                    p.key == PAR.PERIMETER_KEY and p.value.strip().casefold() == v.casefold()
                    for p in u.perimeters
                )
            ),
            key=lambda u: u.display_name.casefold(),
        )
        out.append(
            S.ParallelOut(
                value=v, label=parallel_label(v),
                managers=[S.Manager(login=u.login, display_name=u.display_name) for u in ms],
                has_manager=bool(ms),
            )
        )  # fmt: skip
    return out
