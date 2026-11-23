"""Inside Mid Market the grouping is the MM-Cluster, never the Cluster (hold-out MMCLUSTER, ISSUE-096).

`Cluster` is the all-close grouping; `MM-Cluster` exists only inside Segment = MM-PRD (K-059) and is Mid Market's own. A plan
that reads Cluster INSIDE a Mid Market perimeter («Transportation» ∩ Mid Market, «por cluster» over Mid Market) answers a
different figure from the one the user's MM-Cluster names, and says «Cluster» in the footer so it looks verified. This
module is the single place that re-reads such a plan as the MM-Cluster, on the plan that is EXECUTED (after a patch):

  - an axis `Cluster` over a Mid Market perimeter becomes `MM-Cluster`;
  - a `Cluster` value filter next to Mid Market becomes the same value as `MM-Cluster` when that value IS an MM-Cluster
    (one that only exists in Cluster stays as it is: nothing is invented).

A name that exists in both and was asked with no Mid Market in sight is NOT decided here: it is asked (D-AMBIG).

TRACE: hold-out v4p-promotion (MMCLUSTER: MM-06, MM-16, C05, C15, S048); K-059
"""

from __future__ import annotations

from collections.abc import Collection

from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import Axis, Perimeter, PFilter, PIntersect, PSet, Query

CLUSTER, MM_CLUSTER = "Cluster", "MM-Cluster"


def _requires(cat: Catalog) -> dict[str, str]:
    d = cat.dimension(MM_CLUSTER)
    return dict(d.requires_filter) if d is not None else {}


def _atoms(p: Perimeter) -> list[Perimeter]:
    return list(p.args) if isinstance(p, PIntersect) else [p]


def _in_mid_market(p: Perimeter, cat: Catalog, req: dict[str, str]) -> bool:
    sets = cat.sets_matching(req)
    return any(
        (isinstance(a, PSet) and a.name in sets and a.member is None)
        or (isinstance(a, PFilter) and a.dim in req and req[a.dim] in a.values)
        for a in _atoms(p)
    )


def mm_cluster_family(query: Query, cat: Catalog, mm_values: Collection[str]) -> Query:
    """The plan with every Cluster read inside Mid Market re-read as MM-Cluster (unchanged when there is none)."""
    req = _requires(cat)
    if not req:
        return query
    want = {v.casefold() for v in mm_values}
    steps = []
    for s in query.steps:
        if not _in_mid_market(s.perimeter, cat, req):
            steps.append(s)
            continue
        per = s.perimeter
        if isinstance(per, PIntersect):
            args = tuple(
                a.model_copy(update={"dim": MM_CLUSTER})
                if isinstance(a, PFilter) and a.dim == CLUSTER and all(str(v).casefold() in want for v in a.values)
                else a
                for a in per.args
            )
            per = per.model_copy(update={"args": args})
        axes = tuple(Axis(kind="dim", name=MM_CLUSTER) if a.kind == "dim" and a.name == CLUSTER else a for a in s.group_by)
        steps.append(s.model_copy(update={"perimeter": per, "group_by": axes}))
    return query.model_copy(update={"steps": tuple(steps)})
