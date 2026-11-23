"""A block noun with no block name is no perimeter (bank RS-22 / TC-23, ISSUE-161).

«cartera» is the Responsable block (decision of the controller D-CARTERA). Said with no block code it is the set `responsable_block` with NO member:
«all the blocks», the union of the Sub-Inds the lenses give to a Responsable. The translator wrote it as a perimeter atom next to the name or
the segment the question really asks about («la cartera Beta», «Cartera débil: Top Clients con …»), and an intersection with «all the
blocks» drops every row that no block owns: «Cliente Beta … no tiene filas» (a false absence, verified) or a list of one client.

This module is the one place that re-reads such a plan: a bare block atom INSIDE an intersection with another atom is no restriction and goes
(the plan that is left is what the question names). Alone («Revenue por cartera», «de la cartera») it is the all-blocks perimeter the user
asked for, and a real block (`member` set) is never touched. The caller consumes the mention and says it.
"""

from __future__ import annotations

from app.agents.consulta.v4.qpl.schema import Perimeter, PIntersect, PSet, Query

BLOCK_SET = "responsable_block"


def _bare(a: Perimeter) -> bool:
    return isinstance(a, PSet) and a.name == BLOCK_SET and a.member is None


def drop_bare_block(query: Query) -> tuple[Query, bool]:
    """The plan without the bare block atoms that sit in an intersection with another atom, and whether any was dropped."""
    steps, dropped = [], False
    for s in query.steps:
        per = s.perimeter
        if isinstance(per, PIntersect) and any(_bare(a) for a in per.args) and not all(_bare(a) for a in per.args):
            rest = tuple(a for a in per.args if not _bare(a))
            per = rest[0] if len(rest) == 1 else per.model_copy(update={"args": rest})
            s = s.model_copy(update={"perimeter": per})
            dropped = True
        steps.append(s)
    return (query.model_copy(update={"steps": tuple(steps)}) if dropped else query), dropped
