"""A share is never 100 % of itself (hold-out SHARE, ISSUE-094).

«¿Qué % del revenue es X?» / «¿cuánto pesa X?» reach the planner as a `composicion` whose perimeter IS the entity and that
has no axis: the one row is X over X, 100 %. The weight of X is X over a WIDER perimeter, split by X's own axis. This module
is the single place that repairs such a plan, pure and deterministic (no LLM, no engine):

  - the ENTITY is the finest single-valued atom of the perimeter (a client, then a Sub-CG / cluster / Sub-Ind value, then a
    set or block); the axis is its own dimension, the focus its label(s);
  - the DENOMINATOR is what the perimeter keeps besides it (the wider perimeter the question names), else the whole close,
    and the answer says which («Calculo el peso sobre …»);
  - two atoms of the same rank and nothing to tell them apart are ASKED (options built here), never guessed.

TRACE: hold-out v4p-promotion (SHARE: S152, S177, S178, C12-4); CLAUDE.md non-negotiable #6
"""

from __future__ import annotations

from dataclasses import dataclass

from app.agents.consulta.v4.compile.perimeter import perimeter_text
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import Axis, PAll, Perimeter, PFilter, PIntersect, PSet, Query, Step

CLIENT_DIM = "Master Client Level 1 Name"
_RANK_CLIENT, _RANK_VALUE, _RANK_SET = 3, 2, 1


@dataclass(frozen=True)
class ShareFix:
    query: Query | None  # the repaired plan; None when the entity is ambiguous (ask)
    focus: tuple[str, ...]  # the labels of the entity: the answer lists their rows whatever their size
    note: str  # the denominator, said: «Calculo el peso sobre todo el cierre (sin filtros).»
    consumes: tuple[str, ...] = ()  # the names of the entity atom: the mentions that read as them are used by the new axis
    options: tuple[tuple[str, str, Query], ...] = ()  # (id, label, plan) when `query` is None


@dataclass(frozen=True)
class _Cand:
    atom: Perimeter
    axis: Axis
    focus: tuple[str, ...]
    rank: int
    label: str


def _atoms(p: Perimeter) -> list[Perimeter]:
    return list(p.args) if isinstance(p, PIntersect) else [p]


def _cand(atom: Perimeter, cat: Catalog) -> _Cand | None:
    if isinstance(atom, PFilter) and all(v is not None for v in atom.values):
        rank = _RANK_CLIENT if atom.dim == CLIENT_DIM else _RANK_VALUE
        vals = tuple(str(v) for v in atom.values)
        return _Cand(atom, Axis(kind="dim", name=atom.dim), vals, rank, ", ".join(vals))
    if isinstance(atom, PSet):
        info = cat.named_set(atom.name)
        if info is None:
            return None
        if atom.member is not None and info.members:  # a block: the axis is the block set itself
            return _Cand(atom, Axis(kind="set", name=atom.name), (atom.member,), _RANK_SET, atom.member)
        if atom.member is None and info.dim:  # Top Client, Mid Market…: the dimension the set is a value of
            return _Cand(atom, Axis(kind="dim", name=info.dim), tuple(info.values), _RANK_SET, info.label)
    return None


def _wider(atoms: list[Perimeter], skip: Perimeter) -> Perimeter:
    rest = [a for a in atoms if a is not skip]
    return PAll() if not rest else rest[0] if len(rest) == 1 else PIntersect(args=tuple(rest))


def _with(q: Query, step: Step, perimeter: Perimeter, axis: Axis) -> Query:
    new = step.model_copy(update={"perimeter": perimeter, "group_by": (axis,)})
    return q.model_copy(update={"steps": tuple(new if s.id == step.id else s for s in q.steps)})


def degenerate(step: Step) -> bool:
    """A composition with no axis to split by: one row, 100 % of itself."""
    return step.output == "composicion" and not step.group_by


def share_fix(q: Query, cat: Catalog) -> ShareFix | None:
    """The repair of the FIRST degenerate composition of the plan, or None when there is none or nothing to build it from
    (the verifier then rejects it: VC-05 `composition_without_axis`)."""
    step = next((s for s in q.steps if degenerate(s)), None)
    if step is None:
        return None
    atoms = _atoms(step.perimeter)
    cands = [c for a in atoms if (c := _cand(a, cat)) is not None]
    if not cands:
        return None
    top = max(c.rank for c in cands)
    best = [c for c in cands if c.rank == top]
    if len(best) > 1:  # two entities of the same rank: which one is the whole is the user's to say
        opts = tuple(
            (f"peso_{i}", f"El peso de {c.label} sobre el resto del perímetro", _with(q, step, _wider(atoms, c.atom), c.axis))
            for i, c in enumerate(best, 1)
        )
        return ShareFix(None, (), "", options=opts)
    c = best[0]
    wider = _wider(atoms, c.atom)
    names = tuple(
        dict.fromkeys(
            [*c.focus, *(a for a in (getattr(c.atom, "name", None), getattr(c.atom, "member", None)) if a)]
        )
    )
    return ShareFix(
        _with(q, step, wider, c.axis), c.focus, f"Calculo el peso sobre {perimeter_text(wider, cat)}.", names
    )
