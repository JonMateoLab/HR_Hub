"""Consulta v3 sections of config/semantic_layer.yaml (design §3.2): measure kinds, derived measures,
comparisons, named sets, measure axes, populations, ambiguities and lexicon extras.

The v2 loader (agents/consulta/semantic.py) ignores these keys; this module ignores nothing: every section is
validated against the EXISTING catalog (base measures, KPIs, dimensions) when it loads, so a dangling reference or a
formula that mixes k$ with k€ fails start-up and its test, never a user's question. The file holds names, formulas
and references only; figures never live in the catalog.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.2; K-013, K-030, K-058, K-059, K-060, ADR-0003, ADR-0038
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from app.paths import CONFIG_DIR
from app.semantic import expr as X
from app.semantic.errors import SemanticError

SEMANTIC_PATH = CONFIG_DIR / "semantic_layer.yaml"
BASES = ("plan", "lfy")
FORMS = ("abs", "pct", "pp", "bps", "attainment")
BUILTIN_KIND_BY_UNIT = {
    "k$": "amount",
    "k€": "amount",
    "ratio": "pct_ratio",
}  # fallback when a KPI is not listed in `keys`


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MeasureKind(_S):
    units: tuple[str, ...]
    forms: tuple[str, ...]
    keys: tuple[
        str, ...
    ] = ()  # base KPIs that belong to this kind regardless of their unit (B2B -> multiple)


class DerivedMeasure(_S):
    key: str
    kind: str
    unit: str
    expr: str
    phrases: tuple[str, ...] = ()  # the words a user says for it («meses de backlog»); the lexicon reads them


class NamedSetSpec(_S):
    dim: str | None = None
    values: tuple[str, ...] = ()
    label: str | None = None
    from_lenses: str | None = None  # responsable_block: members and Sub-Ind come from the lens + its views
    members: tuple[str, ...] = ()
    extra_member: dict[str, str] | None = None
    # the words a user says for it. None = the reader's fallback (the name and label); () = none on purpose: its words
    # already live elsewhere (`industrial` = industry_words, which binds the same Sub-CG values as ONE reading)
    phrases: tuple[str, ...] | None = None


class MeasureAxisSpec(_S):
    label: str
    unit: str
    members: dict[str, str]
    # the measure whose columns the members are («backlog por trimestre» breaks down Current FY Backlog): the reader
    # reads a family word («backlog») next to the axis as THIS measure (ambiguities: backlog_eje)
    measure: str | None = None
    phrases: tuple[str, ...] = ()  # the words a user says for the axis («por trimestre»)


class PopulationSpec(_S):
    axis: dict[str, str] | None = None
    universe: str | None = None
    exclude: tuple[str, ...] = ()
    requires: str | None = None
    source: str | None = None


class AmbiguitySpec(_S):
    id: str
    match: dict[str, Any]
    readings: tuple[dict[str, Any], ...]
    default: Any
    note: str | None = None


class V3Sections(_S):
    """Parsed, cross-checked v3 sections. ``comparisons`` is {measure: {base: {form: target}}}."""

    measure_kinds: dict[str, MeasureKind]
    derived_measures: tuple[DerivedMeasure, ...]
    comparisons: dict[str, dict[str, dict[str, str]]]
    no_source_reasons: dict[str, str]
    named_sets: dict[str, NamedSetSpec]
    measure_axes: dict[str, MeasureAxisSpec]
    populations: dict[str, PopulationSpec]
    ambiguities: tuple[AmbiguitySpec, ...]
    lexicon_extras: dict[str, Any] = Field(default_factory=dict)
    # units of every formula target used by `comparisons` (expressions included), checked at load
    target_units: dict[str, str | None] = Field(default_factory=dict)

    def derived(self, key: str) -> DerivedMeasure | None:
        return next((d for d in self.derived_measures if d.key == key), None)


def block_sub_inds(members: tuple[str, ...], config_dir: Path = CONFIG_DIR) -> dict[str, tuple[str, ...]]:
    """Responsable block -> Sub-Ind values, read from config/views/responsable-<code>.yaml (the lenses' definition, D6)."""
    out: dict[str, tuple[str, ...]] = {}
    for m in members:
        f = config_dir / "views" / f"responsable-{m.lower()}.yaml"
        if not f.exists():
            raise SemanticError(f"named_sets.responsable_block: no view for block {m!r} ({f.name})")
        view = yaml.safe_load(f.read_text(encoding="utf-8"))
        out[m] = tuple((view.get("filters") or {}).get("Sub-Ind", {}).get("include") or ())
    return out


def _fail(msg: str) -> SemanticError:
    return SemanticError(f"semantic_layer.yaml (v3): {msg}")


@lru_cache(maxsize=2)
def load_v3_sections(path: Path | None = None) -> V3Sections:
    p = path or SEMANTIC_PATH
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    dims = {d["column"] for d in raw.get("dimensions", [])}
    base_unit: dict[str, str] = {
        m["column"]: m["unit"] for m in raw.get("measures", []) if m.get("queryable")
    }
    kpi_unit: dict[str, str] = {k["key"]: k["unit"] for k in raw.get("kpis", [])}

    kinds = {k: MeasureKind.model_validate(v) for k, v in (raw.get("measure_kinds") or {}).items()}
    derived = tuple(DerivedMeasure.model_validate(d) for d in raw.get("derived_measures") or [])
    dkeys = {d.key for d in derived}
    if len(dkeys) != len(derived):
        raise _fail("duplicate derived_measures key")
    clash = dkeys & (set(base_unit) | set(kpi_unit))
    if clash:
        raise _fail(f"derived_measures redefine existing measures/KPIs: {sorted(clash)}")

    # ---- derived measures: references exist, no cycles, units agree
    by_key = {d.key: d for d in derived}

    def known(name: str) -> bool:
        return name in base_unit or name in kpi_unit or name in by_key

    for d in derived:
        if d.kind not in kinds:
            raise _fail(f"derived {d.key!r}: unknown kind {d.kind!r}")
        if d.unit not in kinds[d.kind].units:
            raise _fail(f"derived {d.key!r}: unit {d.unit!r} not allowed for kind {d.kind!r}")
        try:
            node = X.parse(d.expr)
        except X.ExprError as e:
            raise _fail(f"derived {d.key!r}: {e}") from e
        for n in X.leaves(node):
            if not known(n):
                raise _fail(f"derived {d.key!r} references unknown measure {n!r}")

    def derived_deps(key: str, seen: tuple[str, ...] = ()) -> None:
        if key in seen:
            raise _fail(f"derived_measures cycle: {' -> '.join((*seen, key))}")
        for n in X.leaves(X.parse(by_key[key].expr)):
            if n in by_key:
                derived_deps(n, (*seen, key))

    for k in by_key:
        derived_deps(k)

    def unit_of_name(name: str) -> str | None:
        if name in by_key:
            return by_key[name].unit
        return kpi_unit.get(name) or base_unit.get(name)

    for d in derived:
        try:
            X.check_unit(d.expr, unit_of_name, d.unit)
        except X.ExprError as e:
            raise _fail(f"derived {d.key!r}: {e}") from e

    def kind_of(key: str) -> str | None:
        if key in by_key:
            return by_key[key].kind
        for kn, spec in kinds.items():
            if key in spec.keys:
                return kn
        return BUILTIN_KIND_BY_UNIT.get(unit_of_name(key) or "")

    # ---- comparisons
    comp_raw: dict[str, Any] = dict(raw.get("comparisons") or {})
    reasons: dict[str, str] = dict(comp_raw.pop("no_source_reasons", None) or {})
    comparisons: dict[str, dict[str, dict[str, str]]] = {}
    target_units: dict[str, str | None] = {}
    for key, bases in comp_raw.items():
        if not known(key):
            raise _fail(f"comparisons: unknown measure {key!r}")
        kind = kind_of(key)
        comparisons[key] = {}
        for base, forms in (bases or {}).items():
            if base not in BASES:
                raise _fail(f"comparisons[{key}]: base {base!r} not in {BASES}")
            comparisons[key][base] = {}
            for form, target in (forms or {}).items():
                if form not in FORMS:
                    raise _fail(f"comparisons[{key}][{base}]: form {form!r} not in {FORMS}")
                if kind is None or form not in kinds[kind].forms:
                    raise _fail(f"comparisons[{key}]: form {form!r} not admitted for kind {kind!r}")
                try:
                    if known(target):
                        u = unit_of_name(target)
                    else:
                        u = X.check_unit(target, unit_of_name, None)
                except X.ExprError as e:
                    raise _fail(f"comparisons[{key}][{base}][{form}]: {e}") from e
                target_units[target] = u
                comparisons[key][base][form] = target
    stray = set(reasons) - set(comparisons)
    if stray:
        raise _fail(f"no_source_reasons for measures without a comparisons entry: {sorted(stray)}")

    # ---- named sets
    sets = {k: NamedSetSpec.model_validate(v) for k, v in (raw.get("named_sets") or {}).items()}
    for name, s in sets.items():
        if s.from_lenses:
            if not s.members:
                raise _fail(f"named_sets[{name}]: from_lenses needs members")
            block_sub_inds(s.members)  # raises if a block has no view
        else:
            if s.dim not in dims:
                raise _fail(f"named_sets[{name}]: unknown dimension {s.dim!r}")
            if not s.values:
                raise _fail(f"named_sets[{name}]: no values")

    # ---- measure axes
    axes = {k: MeasureAxisSpec.model_validate(v) for k, v in (raw.get("measure_axes") or {}).items()}
    for name, a in axes.items():
        for label, col in a.members.items():
            if not known(col):
                raise _fail(f"measure_axes[{name}][{label}]: unknown measure {col!r}")
            if unit_of_name(col) != a.unit:
                raise _fail(
                    f"measure_axes[{name}][{label}]: {col!r} is {unit_of_name(col)}, axis is {a.unit}"
                )

    for name, a in axes.items():
        if a.measure and (not known(a.measure) or unit_of_name(a.measure) != a.unit):
            raise _fail(f"measure_axes[{name}]: measure {a.measure!r} is unknown or not in {a.unit}")

    # ---- populations
    pops = {k: PopulationSpec.model_validate(v) for k, v in (raw.get("populations") or {}).items()}
    for name, pp in pops.items():
        if pp.axis:
            k, n = pp.axis.get("kind"), pp.axis.get("name")
            if (k == "dim" and n not in dims) or (k == "set" and n not in sets) or k not in ("dim", "set"):
                raise _fail(f"populations[{name}]: bad axis {pp.axis}")
        elif not pp.source:
            raise _fail(f"populations[{name}]: needs axis or source")
        for s in (*pp.exclude, *([pp.requires] if pp.requires else [])):
            if s not in sets:
                raise _fail(f"populations[{name}]: unknown named set {s!r}")

    # ---- ambiguities
    amb = tuple(AmbiguitySpec.model_validate(a) for a in raw.get("ambiguities") or [])
    if len({a.id for a in amb}) != len(amb):
        raise _fail("duplicate ambiguities id")
    for a in amb:
        for r in a.readings:
            if "dim" in r and r["dim"] not in dims:
                raise _fail(f"ambiguities[{a.id}]: unknown dimension {r['dim']!r}")
            if "set" in r and r["set"] not in sets:
                raise _fail(f"ambiguities[{a.id}]: unknown named set {r['set']!r}")
            if "with" in r and r["with"] not in sets:
                raise _fail(f"ambiguities[{a.id}]: unknown named set {r['with']!r}")
            if "measure" in r and not known(r["measure"]):
                raise _fail(f"ambiguities[{a.id}]: unknown measure {r['measure']!r}")

    return V3Sections(
        measure_kinds=kinds,
        derived_measures=derived,
        comparisons=comparisons,
        no_source_reasons=reasons,
        named_sets=sets,
        measure_axes=axes,
        populations=pops,
        ambiguities=amb,
        lexicon_extras=dict(raw.get("lexicon_extras") or {}),
        target_units=target_units,
    )


@lru_cache(maxsize=1)
def multiple_ratio_keys() -> frozenset[str]:
    """Measures of kind `multiple` whose engine unit is a ratio (B2B, B2B Plan): shown as a plain number, never as a %
    (ISSUE-181). The catalog decides, not each page. Backlog Months is a multiple too (unit months) and stays as it is."""
    sec = load_v3_sections()
    keys = set(sec.measure_kinds["multiple"].keys)
    keys |= {d.key for d in sec.derived_measures if d.kind == "multiple" and d.unit == "ratio"}
    return frozenset(keys)
