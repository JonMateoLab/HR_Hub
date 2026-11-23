"""Perimeter algebra as a signed normal form (design §5.2).

A perimeter compiles to `P = Σ sᵢ · Tᵢ`, `sᵢ ∈ {+1, −1}`, each `Tᵢ` an AND of one `DimCond` per dimension
(include / exclude label sets). It is exactly the algebra of row indicators:

    1_{A∩B} = 1_A·1_B        1_{A∪B} = 1_A + 1_B − 1_A·1_B        1_{W∖A} = 1_W − 1_W·1_A

Every base measure is additive (`additive: true`, enforced by the semantic compiler), so `Σ sᵢ · sum(Tᵢ)` is the sum
over the union / complement, EXACT, and KPIs are computed afterwards on those combined sums (K-013): no KPI is ever
combined across perimeters. Counts combine `_n_rows` with the same signs.

Labels are stored case-folded: requests use `match="raw"` (Excel-pivot matching, ADR-0012), whose key columns are
case-folded raw labels. A `not` of a one-dimension filter simplifies to an `exclude` (one request instead of two).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.2; ADR-0012, ADR-0024
"""

from __future__ import annotations

import itertools
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from app.agents.consulta import catalog as C
from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import (
    PAll,
    Perimeter,
    PFilter,
    PIntersect,
    PLens,
    PMention,
    PNot,
    PRef,
    PSet,
    PUnion,
    ResultRef,
)

Label = str | None
MAX_TERMS = 8  # QV-25
SUB_IND = "Sub-Ind"
OUT_OF_PORTFOLIO = "fuera_de_portfolio"  # the catalog's `extra_member` of responsable_block (K-078)
OUT_OF_PORTFOLIO_LABEL = "Fuera de portfolio"


def block_member_label(code: object) -> str:
    """The text a block member is SHOWN as: codes (NS, JMP, JC…) stay, the extra member's id becomes its words.
    The one place an id of `responsable_block` turns into visible text (keys stay ids)."""
    return OUT_OF_PORTFOLIO_LABEL if code == OUT_OF_PORTFOLIO else str(code)
_INTERMEDIATE_CAP = 256  # guard against a pathological product before simplification


def fold(v: Label) -> Label:
    return None if v is None else v.casefold()


def _lab_key(v: Label) -> tuple[int, str]:
    return (0, "") if v is None else (1, v)


@dataclass(frozen=True)
class DimCond:
    """Restriction on ONE dimension: `include` (None = unrestricted) and `exclude` (only when include is None)."""

    dim: str
    include: frozenset[Label] | None = None
    exclude: frozenset[Label] = frozenset()

    @property
    def void(self) -> bool:
        return self.include is not None and not self.include

    @property
    def trivial(self) -> bool:
        return self.include is None and not self.exclude

    def intersect(self, o: DimCond) -> DimCond:
        inc = (
            self.include
            if o.include is None
            else o.include
            if self.include is None
            else self.include & o.include
        )
        return _norm(self.dim, inc, self.exclude | o.exclude)

    def sort_key(self) -> tuple:
        inc = None if self.include is None else tuple(sorted(self.include, key=_lab_key))
        return (self.dim, inc is not None, inc or (), tuple(sorted(self.exclude, key=_lab_key)))


def _norm(dim: str, include: frozenset[Label] | None, exclude: frozenset[Label]) -> DimCond:
    if include is not None:
        return DimCond(dim, include - exclude, frozenset())
    return DimCond(dim, None, exclude)


@dataclass(frozen=True)
class Term:
    sign: int
    conds: tuple[DimCond, ...] = ()  # sorted by dim, one per dim, none trivial

    def key(self) -> tuple:
        return tuple(c.sort_key() for c in self.conds)

    def filters(self) -> dict[str, tuple[tuple[Label, ...] | None, tuple[Label, ...] | None]]:
        """dim -> (include, exclude) as sorted label tuples, the shape of `semantic.request.DimFilter`."""
        out = {}
        for c in self.conds:
            inc = None if c.include is None else tuple(sorted(c.include, key=_lab_key))
            exc = tuple(sorted(c.exclude, key=_lab_key)) if c.exclude else None
            out[c.dim] = (inc, exc)
        return out


NF = tuple[Term, ...]
ALL: NF = (Term(1, ()),)


def _merge(a: tuple[DimCond, ...], b: tuple[DimCond, ...]) -> tuple[DimCond, ...] | None:
    """AND of two condition tuples; None when the intersection is empty."""
    by = {c.dim: c for c in a}
    for c in b:
        by[c.dim] = by[c.dim].intersect(c) if c.dim in by else c
    out = []
    for dim in sorted(by):
        c = by[dim]
        if c.void:
            return None
        if not c.trivial:
            out.append(c)
    return tuple(out)


def simplify(terms: list[Term]) -> NF:
    """Merge identical terms (signs add), drop zeros, canonical order."""
    acc: dict[tuple, list] = defaultdict(lambda: [0, ()])
    for t in terms:
        k = t.key()
        acc[k][0] += t.sign
        acc[k][1] = t.conds
    out = [Term(s, c) for k, (s, c) in acc.items() if s != 0]
    return tuple(sorted(out, key=lambda t: (t.key(), -t.sign)))


def scale(a: NF, s: int) -> NF:
    return tuple(Term(t.sign * s, t.conds) for t in a)


def product(a: NF, b: NF) -> NF:
    out: list[Term] = []
    for x, y in itertools.product(a, b):
        conds = _merge(x.conds, y.conds)
        if conds is not None:
            out.append(Term(x.sign * y.sign, conds))
    if len(out) > _INTERMEDIATE_CAP:
        raise CompileError(
            "QV-25", "El perímetro es demasiado complejo.", "aclarar(output): parte la pregunta"
        )
    return simplify(out)


def add(a: NF, b: NF) -> NF:
    return simplify([*a, *b])


def union(args: list[NF]) -> NF:
    u = args[0]
    for b in args[1:]:
        u = add(add(u, b), scale(product(u, b), -1))  # A + B − A·B
    return u


def complement(arg: NF, within: NF) -> NF:
    """`not(A) within W = W − W·A`; one pure `include` filter simplifies to `W ∧ exclude` (one request)."""
    if len(arg) == 1 and arg[0].sign == 1 and len(arg[0].conds) == 1:
        c = arg[0].conds[0]
        if c.include is not None and not c.exclude:
            return product(within, (Term(1, (DimCond(c.dim, None, c.include),)),))
        if c.include is None and c.exclude:  # not(everything but X) = X
            return product(within, (Term(1, (DimCond(c.dim, c.exclude, frozenset()),)),))
    return add(within, scale(product(within, arg), -1))


# ---------------------------------------------------------------- perimeter tree -> NF
@dataclass
class RefRows:
    """Rows a `ResultRef` selects: their group dimensions and (raw) key labels, in shown order."""

    dims: tuple[str, ...]
    keys: tuple[tuple[Label, ...], ...]


RefResolver = Callable[[ResultRef], RefRows]


def _cond_in(dim: str, labels) -> DimCond:
    return DimCond(dim, frozenset(fold(v) for v in labels), frozenset())


def _block_sub_inds(info, member: str | None) -> list[str]:
    by = dict(info.sub_inds)
    if member is None:
        return [s for m in info.members for s in by[m]]
    if member not in by:
        raise CompileError("QV-02", f"El bloque {member!r} no existe en {info.name}.", path="perimeter")
    return list(by[member])


def _set_nf(p: PSet, cat: Catalog) -> NF:
    info = cat.named_set(p.name)
    if info is None:
        raise CompileError("QV-02", f"El conjunto {p.name!r} no existe en el catálogo.", path="perimeter")
    if info.members:  # responsable_block: Sub-Ind sets of the lenses (D6)
        if p.member == OUT_OF_PORTFOLIO:
            owned = frozenset(fold(s) for s in _block_sub_inds(info, None))
            return (Term(1, (DimCond(SUB_IND, None, owned),)),)
        return (Term(1, (_cond_in(SUB_IND, _block_sub_inds(info, p.member)),)),)
    return (Term(1, (_cond_in(info.dim, info.values),)),)


_LENS_SETS = {"top-clients": "top_client", "mid-market": "mid_market"}


def normal_form(p: Perimeter, cat: Catalog, refs: RefResolver | None = None) -> NF:
    """The signed normal form of a BOUND perimeter. Raises CompileError (QV-25 above 8 terms)."""
    nf = _nf(p, cat, refs)
    if len(nf) > MAX_TERMS:
        raise CompileError(
            "QV-25",
            f"El perímetro supera {MAX_TERMS} términos en forma normal ({len(nf)}).",
            "aclarar(output): parte la pregunta",
            "perimeter",
        )
    return nf


def _nf(p: Perimeter, cat: Catalog, refs: RefResolver | None) -> NF:
    if isinstance(p, PAll):
        return ALL
    if isinstance(p, PFilter):
        return (Term(1, (_cond_in(p.dim, p.values),)),)
    if isinstance(p, PSet):
        return _set_nf(p, cat)
    if isinstance(p, PLens):
        if p.lens in _LENS_SETS:
            return _set_nf(PSet(name=_LENS_SETS[p.lens]), cat)
        if p.lens == "responsable":
            return _set_nf(PSet(name="responsable_block"), cat)
        return ALL  # cg-lead, clusters: the whole close
    if isinstance(p, PIntersect):
        out = _nf(p.args[0], cat, refs)
        for a in p.args[1:]:
            out = product(out, _nf(a, cat, refs))
        return out
    if isinstance(p, PUnion):
        return union([_nf(a, cat, refs) for a in p.args])
    if isinstance(p, PNot):
        return complement(_nf(p.arg, cat, refs), _nf(p.within, cat, refs))
    if isinstance(p, PRef):
        if refs is None:
            raise CompileError("CP-02", "La referencia a un resultado no tiene fuente.", path="perimeter")
        return rows_nf(refs(p.ref))
    if isinstance(p, PMention):
        raise CompileError(
            "QV-03", f"La mención {p.id} no está ligada: un BoundQuery no lleva menciones.", path="perimeter"
        )
    raise CompileError("QV-02", f"Nodo de perímetro desconocido: {type(p).__name__}")


def rows_nf(rows: RefRows) -> NF:
    """Filter of the group keys of the selected rows. One dimension: a single include; two: a disjoint sum."""
    if not rows.keys:
        return ()  # an empty selection is an empty perimeter: zero requests, zero sums
    if len(rows.dims) == 1:
        return (Term(1, (_cond_in(rows.dims[0], [k[0] for k in rows.keys]),)),)
    terms = []
    for key in rows.keys:  # rows are distinct groups: disjoint, so their sum is their union
        conds = tuple(
            sorted((_cond_in(d, [v]) for d, v in zip(rows.dims, key, strict=True)), key=lambda c: c.dim)
        )
        terms.append(Term(1, conds))
    return simplify(terms)


# ---------------------------------------------------------------- words
_DIM_WORDS = {"Master Client Level 1 Name": "Cliente"}


def dim_word(dim: str) -> str:
    return _DIM_WORDS.get(dim, dim)


def _exclusions_text(p: PNot, cat: Catalog) -> str:
    """«Cluster = Pharma sin Cliente A ni Cliente B»: the exclusions stacked by successive «sin X» (earliest first), each
    named once even when a later one repeats it. Label only: the normal form (what is computed) is untouched."""
    chain: list[PNot] = []
    base: Perimeter = p
    while isinstance(base, PNot):
        chain.append(base)
        base = base.within
    names: list[str] = []
    for n in reversed(chain):
        for a in n.arg.args if isinstance(n.arg, PUnion) else (n.arg,):
            t = perimeter_text(a, cat)
            if t not in names:
                names.append(t)
    if isinstance(base, PAll):
        return "todo menos " + " y ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return f"{perimeter_text(base, cat)} sin " + " ni ".join(
        [", ".join(names[:-1]), names[-1]] if len(names) > 1 else names
    )


def perimeter_text(p: Perimeter, cat: Catalog) -> str:
    """The perimeter in business words, from the BOUND tree (the footer `*Perímetro: …*` and `He entendido`)."""
    if isinstance(p, PAll):
        return "todo el cierre (sin filtros)"
    if isinstance(p, PFilter):
        vals = ", ".join(C.label_display(v) for v in p.values)
        if p.dim == "Master Client Level 1 Name":
            return f"Cliente {vals} en todos los Sub-CG"
        return f"{dim_word(p.dim)} = {vals}"
    if isinstance(p, PSet):
        info = cat.named_set(p.name)
        if info and info.members:
            if p.member == OUT_OF_PORTFOLIO:
                return "Fuera de portfolio (Sub-Ind sin responsable)"
            subs = _block_sub_inds(info, p.member)
            who = f"Responsable {p.member}" if p.member else "Responsables (todos los bloques)"
            return f"{who} (Sub-Ind: {', '.join(subs[:8])}{' …' if len(subs) > 8 else ''})"
        return info.label if info else p.name
    if isinstance(p, PLens):
        return f"lente {p.lens}"
    if isinstance(p, PIntersect):
        return " y ".join(perimeter_text(a, cat) for a in p.args)
    if isinstance(p, PUnion):
        return " ∪ ".join(perimeter_text(a, cat) for a in p.args) + " (sin contar dos veces el solape)"
    if isinstance(p, PNot) and (isinstance(p.arg, PUnion) or isinstance(p.within, PNot)):
        return _exclusions_text(
            p, cat
        )  # cumulative exclusions read as a list, never as «todo menos A ∪ B dentro de …»
    if isinstance(p, PNot):
        inner = perimeter_text(p.arg, cat)
        within = "" if isinstance(p.within, PAll) else f" dentro de {perimeter_text(p.within, cat)}"
        return f"todo menos {inner}{within}"
    if isinstance(p, PRef):
        return "las filas seleccionadas del resultado anterior"
    return "perímetro sin describir"
