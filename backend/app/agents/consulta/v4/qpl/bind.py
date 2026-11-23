"""Binding (design §3.1, §4.1 layer 4): `TurnPlan` (ids the LLM emitted) + `MentionTable` -> `BoundTurn`.

The LLM only ever names mention ids and number ids. This module is the only place where an id becomes a label or a
figure:
  - `PMention` -> the perimeter atom of the chosen reading (`PFilter` / `PSet` / `PLens` / `PAll`; a reading with
    `with_` filters, e.g. MM-Cluster + Segment = MM-PRD, becomes an intersection of filters);
  - `Threshold.number` -> `Threshold.value` + `unit` in ENGINE units, through `units.to_engine` and
    `catalog.effective_unit` (k$ and k€ never blur: a currency mismatch is a QV-07, never a conversion);
  - `DefinitionSpec.term` given as a mention id -> the glossary term / metric key / dimension the reading names.
Ids that must survive (`swap.new`, `ResultRef.mention`, `clarify.mention`, `no_source.mention`) stay ids and the
`BoundTurn.mentions` side table carries what they resolve to, so a cached BoundTurn never needs the question again.

`bind()` validates the TurnPlan (QV-01…QV-29 with the table as evidence) before it binds and the bound plan after,
and raises `BindError(errors)` with the `QVError`s the repair prompt needs. An ambiguous mention with no default
reading and no `reading` from the LLM is `CL-AMB`: the policy (clarify or assume), not the binder, decides.

`validation_context()` is the one place that maps the reader's mention types to the validator's (`MentionInfo`).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.1, §3.3 (QV-03, QV-04, QV-09), §4.2, §4.8; ADR-0038
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.agents.consulta.v4.ingress.normalize import fold_text
from app.agents.consulta.v4.qpl.canonical import canonical_json, plan_hash
from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.schema import (
    AddMeasure,
    Axis,
    Cmp,
    DefinitionSpec,
    MeasureSpec,
    PAll,
    Patch,
    Perimeter,
    PFilter,
    PIntersect,
    Plan,
    PLens,
    PMention,
    PNot,
    PSet,
    PUnion,
    Query,
    Refusal,
    ResultRef,
    SetVs,
    Step,
    SwapMention,
    Threshold,
    Vs,
    parse_turn_plan,
)
from app.agents.consulta.v4.qpl.units import NumberInfo, UnitError, to_engine
from app.agents.consulta.v4.qpl.validate import (
    MentionInfo,
    QVError,
    ValidationContext,
    _requires_met,
    validate,
)
from app.agents.consulta.v4.resolve.lexicon import Binding
from app.agents.consulta.v4.resolve.mentions import Mention, MentionTable, Reading

_ENTITY_KINDS = ("filter", "set", "lens", "all")


class BindError(Exception):
    """The plan cannot be bound: carries the findings in the shape the repair prompt expects."""

    def __init__(self, errors: list[QVError]):
        super().__init__("; ".join(f"{e.code} {e.path}: {e.message_es}" for e in errors))
        self.errors = errors


class BoundMention(BaseModel):
    """What a mention id that survives in the bound plan resolves to (the plan refers to ids; this is the key)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    type: str  # the reader's mention type
    text: str
    label: str
    reading: str
    match: str
    perimeter: Perimeter | None = None  # entity readings only
    key: str | None = None  # glossary term / metric key / dimension, for the readings that name one


class BoundClaim(BaseModel):
    """A figure the user quoted as a premise (`NumberMention.claim`): the plan never consumes it, the verifier compares
    it with the engine's figure. `value` is as written (-16 for «-16%»), `unit` the unit the user wrote."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str
    value: float
    unit: str | None = None
    text: str = ""


class BoundTurn(BaseModel):
    """The only thing that is executed, persisted and cached (§3.1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    plan: Annotated[Query | Patch | Refusal, Field(discriminator="type")]
    mentions: tuple[BoundMention, ...] = ()
    assumptions: tuple[str, ...] = ()  # «Leo «Transportation» como Cluster…», in mention order
    claims: tuple[BoundClaim, ...] = ()  # figures the user asserted (F12), in question order

    @property
    def plan_hash(self) -> str:
        return plan_hash(self.plan)

    def canonical_json(self) -> str:
        """Stable text: the canonical plan + the side table sorted by id (cache value and `state_digest` input)."""
        side = sorted((m.model_dump(mode="json") for m in self.mentions), key=lambda d: d["id"])
        import json

        return (
            canonical_json(self.plan)
            + "\n"
            + json.dumps(side, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            + "\n"
            + json.dumps(list(self.assumptions), ensure_ascii=False)
            + (
                "\n"
                + json.dumps(
                    [c.model_dump(mode="json") for c in self.claims], sort_keys=True, ensure_ascii=False
                )
                if self.claims
                else ""
            )
        )

    @property
    def bound_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()


# ---------------------------------------------------------------- reader types -> validator types
_VS_TYPE = {"plan": "vs_plan", "lfy": "vs_lfy"}


def _mention_info(m: Mention) -> MentionInfo:
    r = (m.reading(m.default_reading) if m.default_reading else None) or m.first
    b, t = r.binding, r.type
    value: str | None = None
    family: str | None = None
    vtype = t
    if t in ("client", "dim_value"):
        value = b.values[0] if b.values and b.values[0] is not None else None
        family = b.dim
        if b.kind == "set":  # a dimension word that reads as a named set
            value, family = b.name, None
        elif b.kind == "all":
            value = None
    elif t == "block":
        value, family = b.name, "responsable_block"
    elif t in ("set", "lens"):
        value = b.name
    elif t == "metric":
        value = b.key
    elif t == "axis":
        value = b.dim or b.name
    elif t == "vs_cue":
        vtype, value = _VS_TYPE.get(b.key or "", "vs_other"), b.key
    elif t == "form_cue":
        if (b.key or "").startswith("variant:"):
            vtype, value = "variant", b.key
        else:
            vtype, value = "form", b.key
    elif t == "output_cue":
        vtype, value = "output", b.key
    elif t == "anaphora" and b.key == "back":
        vtype, value = (
            "back_cue",
            "back",
        )  # «volviendo a lo de antes»: consumed by a patch with pop >= 1 (§6.4)
    elif t in ("ordinal", "anaphora"):
        vtype, value = "ref", b.key
    elif t == "glossary":
        value = b.name
    elif t == "no_source_topic":
        vtype, value = "topic", b.name
    elif t == "severity":
        value = b.key
    elif t == "unknown_term":
        # F8 contract: a METRIC the reader could not resolve (resolution «none»). QV-05 then forces the plan to either
        # consume it (impossible: no measure has that key) or be sin_fuente, and QV-22 reason=metric proves the
        # sin_fuente. The LLM can no longer drop the word and «asumo Revenue».
        vtype, value = "metric", f"unknown:{b.key}"
    return MentionInfo(
        id=m.id,
        type=vtype,
        value=value,
        label=r.label,
        family=family,
        resolution=r.match,  # «none» for unknown_term: what QV-22 reads as «the reader found nothing»
        ambiguity=None,
        ignorable=m.weak or t == "filler",
    )


def _number_info(n: Any) -> NumberInfo:
    unit = None if n.unit_hint in ("none", "count") else n.unit_hint
    return NumberInfo(n.id, n.value, unit, "count" if n.unit_hint == "count" else "quantity")


def _atom_keys(b: Binding) -> set[str]:
    keys: set[str] = set()
    if b.kind == "filter":
        keys |= {f"filter:{b.dim}={v}" for v in b.values}
        keys |= {f"filter:{d}={v}" for d, v in b.with_}
    elif b.kind == "set":
        keys.add(f"set:{b.name}:{b.member}" if b.member else f"set:{b.name}")
    elif b.kind == "lens":
        keys.add(f"lens:{b.name}")
    return keys


# «¿en cuántas filas se compone?», «número de partidas»: the unit asked to count is the ROW of the extract, not a group
_ROWS_ASKED = re.compile(
    r"\b(?:cuant[oa]s|numero|cantidad)\s+(?:de\s+)?(?:\w+\s+){0,2}?(?:filas|lineas|partidas|registros|apuntes)\b"
)


def _asks_rows(text: str) -> bool:
    return _ROWS_ASKED.search(fold_text(text)) is not None


def validation_context(
    table: MentionTable | None,
    *,
    level: str = "turn",
    extra_provenance: frozenset[str] = frozenset(),
    **kw: Any,
) -> ValidationContext:
    """The validator's evidence for THIS turn from the reader's table. `kw` passes state evidence through (focus,
    results, guard_signal, clarify_allowed...). At `bound` level the table is not evidence any more (the plan has no
    ids left to check) but its atoms remain the provenance of the perimeter."""
    ctx = ValidationContext(level=level, **kw)
    if table is None:
        return ctx
    ctx = dataclasses.replace(
        ctx,
        rows_asked=ctx.rows_asked or _asks_rows(table.text),
        unknown_entities=tuple(u.text for u in table.unknown if u.hint in ("client", "entity", "compound")),
    )
    prov: set[str] = set(extra_provenance) | set(ctx.provenance or ())
    for m in table.mentions:
        for r in m.candidates:
            prov |= _atom_keys(r.binding)
    axis_sets = _filtered_axis_sets(table)
    prov |= {f"set:{x}" for x in axis_sets}  # the axis the user named brings its filter (K-059)
    ctx = dataclasses.replace(ctx, provenance=frozenset(prov), load_id=ctx.load_id or table.load_id or None)
    if level == "bound":
        return ctx
    claims = frozenset(
        n.id for n in table.numbers if n.claim
    )  # a quoted premise is no threshold (F12): never required
    return dataclasses.replace(
        ctx,
        mentions={m.id: _mention_info(m) for m in table.mentions},
        numbers={n.id: _number_info(n) for n in table.numbers},
        ignored=ctx.ignored | claims,
        mm_context=ctx.mm_context or bool(axis_sets),
    )


def _filtered_axis_sets(table: MentionTable) -> frozenset[str]:
    """Named sets the user's own axis words bring with them («mm-clusters» -> mid_market, K-059); empty when none."""
    cat = load_catalog()
    out: set[str] = set()
    for m in table.mentions:
        r = m.candidates[0] if m.candidates and not m.weak else None
        d = cat.dimension(r.binding.dim) if r is not None and r.type == "axis" and r.binding.dim else None
        if d is not None and d.requires_filter:
            out |= cat.sets_matching(dict(d.requires_filter))
    return frozenset(out)


# ---------------------------------------------------------------- binding
def _atom(b: Binding) -> Perimeter | None:
    if b.kind == "filter":
        main: Perimeter = PFilter(dim=b.dim or "", values=tuple(b.values))
        if not b.with_:
            return main
        extra = tuple(PFilter(dim=d, values=(v,)) for d, v in b.with_)
        return PIntersect(args=(main, *extra))
    if b.kind == "set":
        return PSet(name=b.name or "", member=b.member)
    if b.kind == "lens":
        return PLens(lens=b.name)  # type: ignore[arg-type]
    if b.kind == "all":
        return PAll()
    return None


class _Binder:
    def __init__(self, table: MentionTable, cat: Catalog):
        self.table, self.cat = table, cat
        self.numbers = {n.id: n for n in table.numbers}
        self.errors: list[QVError] = []
        self.used: dict[str, Reading] = {}  # mention id -> reading chosen (for notes and the side table)
        self.kept: set[str] = set()  # ids that stay ids in the bound plan
        self.unit_notes: list[str] = []  # «Leo 100 k$.»: a bare amount read in the measure's unit (§4.2)

    def err(self, code: str, path: str, msg: str, hint: str = "") -> None:
        self.errors.append(QVError(code, path, msg, hint))

    # -- readings
    def reading(self, mid: str, rid: str | None, path: str) -> Reading | None:
        m = self.table.get(mid)
        if m is None:
            self.err("QV-04", path, f"La mención {mid} no existe en la tabla de menciones.")
            return None
        if rid is not None:
            r = m.reading(rid)
            if r is None:
                self.err(
                    "QV-04",
                    path,
                    f"La lectura {rid} no es una candidata de {mid}.",
                    f"candidatas: {', '.join(c.id for c in m.candidates)}",
                )
            return r
        if m.default_reading:
            return m.reading(m.default_reading)
        primary = [c for c in m.candidates if not c.fallback]
        if len({c.binding for c in primary}) == 1:
            return primary[0]
        self.err(
            "CL-AMB",
            path,
            f"La mención {mid} («{m.text}») tiene {len(primary)} lecturas y ninguna por defecto.",
            "la política aclara o supone; no se adivina",
        )
        return None

    # -- tree
    def tx(self, node: Any, path: str = "") -> Any:
        if isinstance(node, tuple):
            return tuple(self.tx(x, f"{path}[{i}]") for i, x in enumerate(node))
        if not isinstance(node, BaseModel):
            return node
        if isinstance(node, PMention):
            r = self.reading(node.id, node.reading, path)
            if r is None:
                return PAll()
            atom = _atom(r.binding)
            if atom is None or r.binding.kind not in _ENTITY_KINDS:
                self.err(
                    "QV-04",
                    path,
                    f"La mención {node.id} es de tipo «{r.type}» y aquí hace falta una entidad.",
                )
                return PAll()
            self.used[node.id] = r
            return atom
        if isinstance(node, Cmp):
            meas = self.tx(node.measure, f"{path}.measure")
            return node.model_copy(update={"measure": meas, "threshold": self.threshold(node, path)})
        if isinstance(node, DefinitionSpec):
            return node.model_copy(update={"term": self.term(node.term, path)})
        if isinstance(node, SwapMention):
            r = self.reading(node.new, node.reading, path)
            if r is not None:
                self.used[node.new] = r
                self.kept.add(node.new)
            return node
        if isinstance(node, ResultRef):
            if node.mention:
                m = self.table.get(node.mention)
                if m is not None:
                    self.used[node.mention] = (
                        m.reading(m.default_reading) if m.default_reading else None
                    ) or m.first
                    self.kept.add(node.mention)
            return node
        if isinstance(node, (PUnion, PIntersect, PNot)):
            self.one_reading_per_mention(node, path)
        updates = {}
        for name in type(node).model_fields:
            v = getattr(node, name)
            nv = self.tx(v, f"{path}.{name}" if path else name)
            if nv is not v:
                updates[name] = nv
        for name in ("mention",):  # clarify.mention / no_source.mention stay ids
            mid = getattr(node, name, None)
            if isinstance(mid, str) and not isinstance(node, ResultRef):
                m = self.table.get(mid)
                if m is not None:
                    self.used[mid] = (m.reading(m.default_reading) if m.default_reading else None) or m.first
                    self.kept.add(mid)
        return node.model_copy(update=updates) if updates else node

    def one_reading_per_mention(self, node: Any, path: str) -> None:
        """Two readings of ONE ambiguous mention are alternatives, never parts (S025: «IE» as Sub-CG AND Cluster is an
        intersection nobody asked for). A perimeter that uses a mention under two readings is a plan error."""
        seen: dict[str, str] = {}

        def walk(n: Any) -> None:
            if isinstance(n, PMention):
                m = self.table.get(n.id)
                rid = n.reading or (m.default_reading if m is not None else None) or ""
                if seen.setdefault(n.id, rid) != rid:
                    self.err(
                        "QV-04",
                        path,
                        f"La mención {n.id} se usa con dos lecturas ({seen[n.id] or 'por defecto'} y {rid}) en un mismo perímetro.",
                        "una mención ambigua es UNA entidad con lecturas alternativas: elige una",
                    )
            for name in getattr(type(n), "model_fields", ()):
                v = getattr(n, name)
                for x in v if isinstance(v, tuple) else (v,):
                    if isinstance(x, BaseModel):
                        walk(x)

        walk(node)

    def term(self, term: str, path: str) -> str:
        m = self.table.get(term)
        if m is None:
            return term  # a catalog key written as such
        r = (m.reading(m.default_reading) if m.default_reading else None) or m.first
        b = r.binding
        name = b.name or b.key or b.dim
        if name is None:
            self.err("QV-04", path, f"La mención {term} no nombra un término definible.")
            return term
        self.used[term] = r
        return name

    def threshold(self, cmp: Cmp, path: str) -> Threshold:
        t = cmp.threshold
        mk = cmp.measure
        vs = (mk.vs.base, mk.vs.form) if mk.vs else None
        unit = self.cat.effective_unit(mk.key, vs)
        if unit is None:
            self.err("QV-02", f"{path}.measure", f"No hay unidad de motor para {mk.key}.")
            return t
        kind = self.cat.threshold_kind(mk.key, vs, unit)
        if t.number is None:  # value 0 (QV-03): only the unit is added
            return Threshold(value=t.value, unit=unit)  # type: ignore[arg-type]
        n = self.numbers.get(t.number)
        if n is None:
            self.err("QV-04", f"{path}.threshold.number", f"El número {t.number} no existe en la tabla.")
            return t
        read = None if n.unit_hint in ("none", "count") else n.unit_hint
        try:
            v = to_engine(n.value, read, unit, kind)
        except UnitError as e:
            self.err(e.code, f"{path}.threshold", e.message, e.hint)
            return t
        if read is None and unit in ("k$", "k€"):
            self.unit_notes.append(f"Leo {n.value:g} {unit}: el importe no traía unidad.")
        return Threshold(value=v, unit=unit)  # type: ignore[arg-type]


def _bound_mention(m: Mention, r: Reading) -> BoundMention:
    b = r.binding
    return BoundMention(
        id=m.id,
        type=r.type,
        text=m.text,
        label=r.label,
        reading=r.id,
        match=r.match,
        perimeter=_atom(b) if b.kind in _ENTITY_KINDS else None,
        key=(b.name or b.key or b.dim) if b.kind in ("glossary", "measure", "axis", "no_source") else None,
    )


def _notes(table: MentionTable, used: dict[str, Reading]) -> tuple[str, ...]:
    out: list[str] = []
    for m in table.mentions:
        r = used.get(m.id)
        if r is None or r.type not in ("client", "dim_value", "block", "set", "lens"):
            continue
        if r.note:
            out.append(r.note)
        elif r.match == "near":
            out.append(f"Leo «{m.text}» como {r.label}.")
        elif m.defaulted:
            out.append(f"Leo «{m.text}» como {r.label}.")
    return tuple(dict.fromkeys(out))


def claims_of(table: MentionTable) -> tuple[BoundClaim, ...]:
    """The figures THIS question asserts. Read from the table at use time, never from a cached template: a template
    shared by «voy -16 %» and «voy -20 %» must not carry the first one's figure."""
    return tuple(
        BoundClaim(
            id=n.id,
            value=n.value,
            unit=None if n.unit_hint in ("none", "count") else n.unit_hint,
            text=n.text,
        )
        for n in table.numbers
        if n.claim
    )


def bind(
    plan: Plan | dict | str,
    table: MentionTable,
    cat: Catalog,
    ctx: ValidationContext | None = None,
    *,
    check: bool = True,
) -> BoundTurn:
    """`TurnPlan` -> `BoundTurn`. Raises `BindError`. `ctx` carries state evidence (focus, results, guard signal...);
    when it has no mention table the one given is used. `check=False` skips the turn-level validation (the bound plan
    is always validated)."""
    parsed = parse_turn_plan(plan) if not isinstance(plan, (Query, Patch, Refusal)) else plan
    base = ctx or ValidationContext()
    full = validation_context(table, **_state_kw(base))
    if base.mentions is not None:  # the caller supplied its own mention evidence
        full = dataclasses.replace(full, mentions=base.mentions, numbers=base.numbers or full.numbers)
    if check:
        errs = validate(parsed, cat, full)
        if errs:
            raise BindError(errs)
    b = _Binder(table, cat)
    bound_plan = b.tx(parsed)
    if b.errors:
        raise BindError(b.errors)
    added: set[str] = set()
    bound_plan = _complete(bound_plan, table, cat, base, added)
    bound_plan = parse_turn_plan(bound_plan.model_dump(mode="json"))  # re-validated shape, no stale objects
    bctx = dataclasses.replace(
        validation_context(table, level="bound", **_state_kw(base)),
        mentions=None,
        numbers=None,
    )
    if isinstance(bound_plan, Query) and all(x.output in ("sin_fuente", "aclarar") for x in bound_plan.steps):
        # QV-22 proves sin_fuente(metric / entity) FROM the mention it names: that one row of the table stays evidence
        bctx = dataclasses.replace(
            bctx,
            mentions={mid: _mention_info(m) for mid in b.kept if (m := table.get(mid)) is not None},
        )
    if added:
        bctx = dataclasses.replace(bctx, provenance=frozenset(bctx.provenance or ()) | added)
    errs = validate(bound_plan, cat, bctx)
    if errs:
        raise BindError(errs)
    side = tuple(
        _bound_mention(table.get(mid), b.used[mid])  # type: ignore[arg-type]
        for mid in sorted(b.kept, key=lambda x: int(x[1:]))
        if table.get(mid) is not None
    )
    claims = claims_of(table)
    return BoundTurn(
        plan=bound_plan,
        mentions=side,
        assumptions=(*_notes(table, b.used), *dict.fromkeys(b.unit_notes)),
        claims=claims,
    )


# ---------------------------------------------------------------- completion of what a plan implies (F6, F12 siblings)
_DEVIATION_FORMS = (
    "abs",
    "pct",
    "pp",
)  # the forms of «how far from the base»; attainment is a level, asked by name


def _asked_attainment(table: MentionTable, ctx: ValidationContext) -> bool:
    """«cumplimiento» / «% del plan alcanzado» in the question, or already in the conversation's focus: only then is
    attainment (118,27 %) the answer; a bare «vs plan» is the DEVIATION (-7,27 %), as the portal's KPI band shows it."""
    if any(
        c.binding.kind == "form" and c.binding.key == "attainment"
        for m in table.mentions
        for c in m.candidates
    ):
        return True
    foc = ctx.focus
    return foc is not None and any(
        x.vs is not None and x.vs.form == "attainment" for s in foc.steps for x in s.measures
    )


def _deviation_form(cat: Catalog, key: str, base: str) -> str | None:
    return next(
        (
            f
            for f in cat.kind_forms(cat.measure_kind(key))
            if f != "attainment" and cat.comparison_target(key, base, f)
        ),
        None,
    )


def _as_comparison(m: MeasureSpec, cat: Catalog) -> MeasureSpec:
    """«Sales B/(W) Plan» and «Revenue vs Plan %» are the catalog's names for `Sales vs plan abs` / `Revenue vs plan pct`:
    the reader hands the LLM the KPI as a metric, and the figure is the same. One spelling, so the completion sees it."""
    if m.vs is not None or m.variant != "estandar":
        return m
    for key, bases in cat.sections.comparisons.items():
        for base, forms in bases.items():
            for form, target in forms.items():
                if (
                    target == m.key and base == "plan" and form in _DEVIATION_FORMS
                ):  # GILC% (lfy) is a figure of its own
                    return MeasureSpec(key=key, variant="estandar", vs=Vs(base=base, form=form))  # type: ignore[arg-type]
    return m


def complete_valor_measures(
    measures: tuple[MeasureSpec, ...], cat: Catalog, *, attainment_ok: bool
) -> tuple[MeasureSpec, ...]:
    """Portal convention for a single figure against a base: the level, the deviation in abs and the deviation in %
    (E01), whatever subset the plan asked for («vs plan %» alone shows nothing to hold on to). Attainment becomes the
    deviation unless the user asked for it. Returns the input when the result would exceed 6 measures."""
    fixed: list[MeasureSpec] = []
    for m in measures:
        m = _as_comparison(m, cat)
        if m.vs is not None and m.vs.form == "attainment" and not attainment_ok:
            f = _deviation_form(cat, m.key, m.vs.base)
            if f is not None:
                m = m.model_copy(update={"vs": Vs(base=m.vs.base, form=f)})
        fixed.append(m)
    groups: dict[tuple[str, str], list[MeasureSpec]] = {}
    for m in fixed:
        groups.setdefault((m.key, m.variant), []).append(m)
    out: list[MeasureSpec] = []
    for (key, variant), ms in groups.items():
        bases = list(
            dict.fromkeys(m.vs.base for m in ms if m.vs is not None and m.vs.form in _DEVIATION_FORMS)
        )
        have = {(m.vs.base, m.vs.form) if m.vs else None for m in ms}
        ops = variant == "operations"  # only the B/(W) Plan figure has an Operations column: no level, no % to add
        group = [MeasureSpec(key=key, variant=variant)] if None not in have and not ops else []
        group += [m for m in ms if m.vs is None]
        for base in bases:
            for f in _DEVIATION_FORMS:
                if (base, f) in have:
                    group += [m for m in ms if m.vs is not None and (m.vs.base, m.vs.form) == (base, f)]
                elif (target := cat.comparison_target(key, base, f)) and (not ops or cat.operations_variant(target)) and (
                    f != "pp" or "abs" not in {x[1] for x in have if x}
                ):
                    group.append(MeasureSpec(key=key, variant=variant, vs=Vs(base=base, form=f)))
        group += [m for m in ms if m.vs is not None and m not in group]
        out += group
    return tuple(out) if len(out) <= 6 else tuple(fixed)


def _complete_step(
    step: Step, cat: Catalog, table: MentionTable, ctx: ValidationContext, added: set[str]
) -> Step:
    ms = step.measures
    if step.output == "valor" and ms:
        ms = complete_valor_measures(ms, cat, attainment_ok=_asked_attainment(table, ctx))
    perimeter = step.perimeter
    for a in step.group_by:  # an axis that only exists inside a filter brings that filter (K-059)
        d = cat.dimension(a.name) if a.kind == "dim" else None
        if (
            d
            and d.requires_filter
            and not _requires_met(d.requires_filter, [perimeter], cat, ValidationContext())
        ):
            name = next(iter(sorted(cat.sets_matching(dict(d.requires_filter)))), None)
            if name:
                atom = PSet(name=name)
                added.add(f"set:{name}")  # provenance: the AXIS the user named brought it (QV-06)
                perimeter = atom if isinstance(perimeter, PAll) else PIntersect(args=(perimeter, atom))
    group_by = step.group_by
    if step.output in ("drivers", "puente") and not group_by and isinstance(perimeter, PSet) and perimeter.member is None:
        info = cat.named_set(perimeter.name)  # «¿por qué todos los bloques…?» explains by the blocks (qset2 S214), not by clients
        if info is not None and info.groupable:
            group_by = (Axis(kind="set", name=perimeter.name),)
    if ms is step.measures and perimeter is step.perimeter and group_by is step.group_by:
        return step
    return step.model_copy(update={"measures": ms, "perimeter": perimeter, "group_by": group_by})


def _complete_patch(patch: Patch, cat: Catalog, ctx: ValidationContext) -> Patch:
    """«y vs plan?» on a figure: the recognizer asks for ONE form; the portal shows abs and % together (C03#1)."""
    foc = ctx.focus
    if foc is None or not foc.steps:
        return patch
    shown = foc.steps[-1]
    if shown.output != "valor" or not shown.measures:
        return patch
    sv = [o for o in patch.ops if isinstance(o, SetVs) and o.vs is not None and o.vs.form in ("abs", "pct")]
    if len(sv) != 1:
        return patch
    vs = sv[0].vs
    other = "pct" if vs.form == "abs" else "abs"  # type: ignore[union-attr]
    key, variant = shown.measures[0].key, shown.measures[0].variant
    if not cat.comparison_target(key, vs.base, other):  # type: ignore[union-attr]
        return patch
    extra = AddMeasure(measure=MeasureSpec(key=key, variant=variant, vs=Vs(base=vs.base, form=other)))  # type: ignore[union-attr, arg-type]
    if extra in patch.ops or len(patch.ops) >= 6:
        return patch
    return patch.model_copy(update={"ops": (*patch.ops, extra)})


def _complete(plan: Any, table: MentionTable, cat: Catalog, ctx: ValidationContext, added: set[str]) -> Any:
    if isinstance(plan, Query):
        steps = tuple(_complete_step(s, cat, table, ctx, added) for s in plan.steps)
        return plan.model_copy(update={"steps": steps}) if steps != plan.steps else plan
    if isinstance(plan, Patch):
        return _complete_patch(plan, cat, ctx)
    return plan


def _state_kw(ctx: ValidationContext) -> dict[str, Any]:
    """The state evidence of a ValidationContext (everything but what the table derives)."""
    skip = {"level", "mentions", "numbers"}
    return {f.name: getattr(ctx, f.name) for f in dataclasses.fields(ctx) if f.name not in skip}


__all__ = [
    "BindError",
    "BoundClaim",
    "BoundMention",
    "BoundTurn",
    "bind",
    "complete_valor_measures",
    "validation_context",
]
