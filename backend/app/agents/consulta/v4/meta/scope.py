"""A bound perimeter, as the engine functions behind the portal pages take it (design 18 §5.1).

The portal's alert / Missing Rev functions are scoped by a lens, a Responsable block or a `{dimension: value}` filter,
not by the QPL algebra. This reads the bound perimeter and says which of those it is; anything that is not exactly one
of them (a union, a complement, a set of values) is `supported=False`, and the answer says so instead of widening the
perimeter without telling (K-013: never a figure for a perimeter the user did not ask for).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.1, §5.2; v2/adapter.py scoped_alerts / _lens_of_perimeter
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.agents.consulta.v4.compile.perimeter import OUT_OF_PORTFOLIO, perimeter_text
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import PAll, Perimeter, PFilter, PIntersect, PLens, PSet, PUnion

BLOCK_SET = "responsable_block"
NO_BLOCK_LABEL = "Fuera de portfolio"


@dataclass(frozen=True)
class Scope:
    label: str
    filters: dict[str, str] = field(default_factory=dict)  # dimension -> ONE value
    block: str | None = None  # Responsable block code, or NO_BLOCK_LABEL
    lens: str | None = None
    supported: bool = True

    @property
    def whole(self) -> bool:
        return not (self.filters or self.block or self.lens)


def scope_of(p: Perimeter, cat: Catalog) -> Scope:
    label = "todo el cierre" if isinstance(p, PAll) else perimeter_text(p, cat)
    if isinstance(p, PAll):
        return Scope(label)
    if isinstance(p, PLens):
        return Scope(label, lens=p.lens)
    if isinstance(p, PSet) and p.name == BLOCK_SET and p.member:
        return Scope(label, block=NO_BLOCK_LABEL if p.member == OUT_OF_PORTFOLIO else p.member)
    if (
        isinstance(p, PSet) and p.member is None
    ):  # a named set with ONE dimension and ONE value (Top Client, Mid Market)
        info = cat.named_set(p.name)
        if info and info.dim and len(info.values) == 1:
            return Scope(label, filters={info.dim: info.values[0]})
    filters = _filters(p)
    if filters is not None:
        return Scope(label, filters=filters)
    return Scope(label, supported=False)


def side_scopes(p: Perimeter, cat: Catalog) -> tuple[Scope, ...] | None:
    """The scopes of a union whose every arm the sources CAN scope (the plan of «de cada uno» over a comparison: one arm
    per side), in order; None for anything else. The caller answers each arm on its own and shows them labelled: a
    union is never read as ONE perimeter (an alert of both sides would count once, a figure nobody asked for), and an
    arm that cannot be scoped (or is the whole close) leaves the whole answer unavailable instead of dropping a side."""
    if not isinstance(p, PUnion):
        return None
    scopes = tuple(scope_of(a, cat) for a in p.args)
    if any(not s.supported or s.whole for s in scopes):
        return None
    return scopes


def _filters(p: Perimeter) -> dict[str, str] | None:
    if isinstance(p, PFilter) and len(p.values) == 1:
        return {p.dim: p.values[0]}
    if isinstance(p, PIntersect):
        out: dict[str, str] = {}
        for a in p.args:
            sub = _filters(a)
            if sub is None or set(sub) & set(out):
                return None
            out |= sub
        return out
    return None
