"""`Catalog`: the read view of semantic_layer.yaml that QPL validation (and, later, bind and the compiler) use.

One immutable object built from the v2 layer (dimensions, KPIs, base measures, no_source, glossary, lenses) plus the
v3 sections (`app/semantic/catalog_v3.py`). Validation receives it as an argument, never through a global, so tests can
swap in a doctored copy (`dataclasses.replace`) to exercise the negative path of a rule.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.2, §3.3
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

import yaml

from app.agents.consulta.semantic import SemanticLayer, fold, load_semantic_layer
from app.engine.kpis import KPI_SPECS
from app.paths import CONFIG_DIR
from app.semantic import expr as X
from app.semantic.catalog_v3 import (
    BUILTIN_KIND_BY_UNIT,
    V3Sections,
    block_sub_inds,
    load_v3_sections,
)

MONEY = ("k$", "k€")


@dataclass(frozen=True)
class DimInfo:
    name: str
    groupable: bool = True
    requires_filter: tuple[tuple[str, str], ...] = ()
    hierarchy_kind: str = "flat"  # nested | cross | flat
    parent: str | None = None
    note: str | None = None


@dataclass(frozen=True)
class SetInfo:
    name: str
    dim: str | None  # None for responsable_block (several Sub-Ind per member)
    values: tuple[str, ...]
    label: str
    members: tuple[str, ...] = ()  # blocks only
    sub_inds: tuple[tuple[str, tuple[str, ...]], ...] = ()  # blocks only: member -> Sub-Ind values
    groupable: bool = False


@dataclass(frozen=True)
class Catalog:
    sections: V3Sections
    dims: dict[str, DimInfo]
    units: dict[str, str]  # every measure key (base column, KPI, derived) -> engine unit
    additive: frozenset[str]
    row_types: dict[str, frozenset[str]]
    refused: dict[str, str]
    no_source_topics: frozenset[str]
    glossary_terms: frozenset[str]  # folded
    kpi_formulas: dict[str, str]
    lenses: frozenset[str]
    alert_rules: frozenset[str]
    sets: dict[str, SetInfo]
    time_loaded: dict[str, str] = field(default_factory=dict)

    # ---------------------------------------------------------------- measures
    def has_measure(self, key: str) -> bool:
        return key in self.units

    def measure_unit(self, key: str) -> str | None:
        return self.units.get(key)

    def measure_kind(self, key: str) -> str | None:
        d = self.sections.derived(key)
        if d:
            return d.kind
        for name, k in self.sections.measure_kinds.items():
            if key in k.keys:
                return name
        return BUILTIN_KIND_BY_UNIT.get(self.units.get(key, ""))

    def kind_forms(self, kind: str | None) -> tuple[str, ...]:
        k = self.sections.measure_kinds.get(kind or "")
        return k.forms if k else ()

    def is_additive(self, key: str) -> bool:
        return key in self.additive

    def operations_variant(self, target: str) -> bool:
        """ADR-0003: only the B/(W) Plan family has an `operations` variant."""
        return f"{target} Operations" in self.units

    def comparison_target(self, key: str, base: str, form: str) -> str | None:
        return self.sections.comparisons.get(key, {}).get(base, {}).get(form)

    def threshold_kind(self, key: str, vs: tuple[str, str] | None, unit: str | None) -> str | None:
        """The kind a threshold on ``key`` (or on its comparison ``vs``) is converted under: one place for bind, the
        validator and the threshold reader. A multiple (B2B) stays a multiple in its deviation («multiple_dev»: x only)."""
        kind = self.measure_kind(key)
        if vs is None:
            return kind
        if unit in ("ratio", "pp"):
            return "multiple_dev" if kind == "multiple" else "pct_ratio"
        return "amount"

    def comparison_sources(self, key: str) -> frozenset[tuple[str, str]]:
        """(metric, base) pairs whose comparison IS the executable measure ``key``: «Revenue B/(W) Plan» = Revenue vs plan."""
        return frozenset(
            (metric, base)
            for metric, bases in self.sections.comparisons.items()
            for base, forms in bases.items()
            if key in forms.values()
        )

    def comparison_no_source(self, key: str) -> str | None:
        return self.sections.no_source_reasons.get(key)

    def effective_unit(self, key: str, vs: tuple[str, str] | None = None) -> str | None:
        """Engine unit of ``key``, or of the executable measure its (base, form) comparison maps to."""
        if vs is None:
            return self.units.get(key)
        target = self.comparison_target(key, *vs)
        if target is None:
            return None
        return self.units.get(target) or self.sections.target_units.get(target)

    def leaves(self, key: str) -> list[str]:
        """Base Book1 columns a measure reads (derived formulas are expanded; KPIs via kpis.py)."""
        d = self.sections.derived(key)
        if d:
            out: list[str] = []
            for n in X.leaves(X.parse(d.expr)):
                out += [c for c in self.leaves(n) if c not in out]
            return out
        spec = next((s for s in KPI_SPECS if s.key == key), None)
        return list(spec.inputs) if spec else [key]

    def measure_row_types(self, key: str) -> frozenset[str]:
        out: set[str] = set()
        for c in self.leaves(key):
            out |= self.row_types.get(c, frozenset())
        return frozenset(out)

    # ---------------------------------------------------------------- dimensions, sets, axes, populations
    def dimension(self, name: str) -> DimInfo | None:
        return self.dims.get(name)

    def named_set(self, name: str) -> SetInfo | None:
        return self.sets.get(name)

    def measure_axis(self, name: str):
        return self.sections.measure_axes.get(name)

    def population(self, name: str):
        return self.sections.populations.get(name)

    def population_axes(self) -> set[tuple[str, str]]:
        return {(p.axis["kind"], p.axis["name"]) for p in self.sections.populations.values() if p.axis}

    def sets_matching(self, requires: dict[str, str]) -> set[str]:
        """Named sets equivalent to a dimension's `requires_filter` (MM-Cluster -> Segment = MM-PRD -> mid_market)."""
        return {
            n
            for n, s in self.sets.items()
            if s.dim is not None and all(s.dim == d and v in s.values for d, v in requires.items())
        }

    # ---------------------------------------------------------------- other vocabularies
    def has_lens(self, name: str) -> bool:
        return name in self.lenses

    def has_alert_rule(self, rule: str) -> bool:
        return rule in self.alert_rules

    def has_no_source_topic(self, topic: str) -> bool:
        return topic in self.no_source_topics

    def has_glossary_term(self, term: str) -> bool:
        return fold(term) in self.glossary_terms

    def ambiguity(self, amb_id: str):
        return next((a for a in self.sections.ambiguities if a.id == amb_id), None)

    def definable(self, term: str) -> str | None:
        """What a `definicion` term resolves to: glossary | kpi | dimension | None."""
        if self.has_glossary_term(term):
            return "glossary"
        if term in self.kpi_formulas:
            return "kpi"
        if term in self.dims:
            return "dimension"
        return None


# ---------------------------------------------------------------- construction
def _dim(d: Any) -> DimInfo:
    return DimInfo(
        name=d.column,
        groupable=d.groupable,
        requires_filter=tuple(sorted(d.requires_filter.items())),
        hierarchy_kind=d.hierarchy.kind,
        parent=d.hierarchy.parent,
        note=d.hierarchy.note,
    )


def build_catalog(layer: SemanticLayer, sections: V3Sections) -> Catalog:
    units: dict[str, str] = {m.column: m.unit for m in layer.measures if m.queryable}
    units.update({k.key: k.unit for k in layer.kpis})
    units.update({d.key: d.unit for d in sections.derived_measures})
    additive = frozenset(m.column for m in layer.measures if m.queryable and m.additive)
    rts = {m.column: frozenset(m.row_type) for m in layer.measures}
    sets: dict[str, SetInfo] = {}
    for name, s in sections.named_sets.items():
        if s.from_lenses:
            sub = block_sub_inds(s.members)
            sets[name] = SetInfo(
                name, None, (), s.label or name, s.members, tuple(sub.items()), groupable=True
            )
        else:
            sets[name] = SetInfo(name, s.dim, s.values, s.label or name)
    alerts = yaml.safe_load((CONFIG_DIR / "alerts.yaml").read_text(encoding="utf-8"))
    return Catalog(
        sections=sections,
        dims={d.column: _dim(d) for d in layer.dimensions},
        units=units,
        additive=additive,
        row_types=rts,
        refused=layer.refused(),
        no_source_topics=frozenset(n.topic for n in layer.no_source),
        glossary_terms=frozenset(fold(s) for g in layer.glossary for s in (g.term, *g.synonyms)),
        kpi_formulas={k.key: k.formula for k in layer.kpis},
        lenses=frozenset(layer.lenses),
        alert_rules=frozenset(r["id"] for r in alerts.get("rules", [])),
        sets=sets,
        time_loaded=dict(layer.time.get("loaded", {})),
    )


@lru_cache(maxsize=1)
def load_catalog() -> Catalog:
    """The catalog of the checked-in config (cached; tests build doctored copies with ``dataclasses.replace``)."""
    return build_catalog(load_semantic_layer(), load_v3_sections())
