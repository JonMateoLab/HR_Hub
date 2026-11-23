"""Semantic layer loader (config/semantic_layer.yaml): the single source of truth for Consulta.

Consumed by the MCP tools (catalog.py: validation, synonyms, refusals) and by the system prompt
(render_vocabulary: the vocabulary section of prompts/v1/system.md), so they cannot drift.

TRACE: REQ FR-11 (TDS §7); K-030..K-032, K-050..K-061; ADR-0006
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from app.paths import CONFIG_DIR

SEMANTIC_PATH = CONFIG_DIR / "semantic_layer.yaml"


class Hierarchy(BaseModel):
    kind: Literal["nested", "cross", "flat"] = "flat"
    parent: str | None = None
    note: str | None = None


class Dimension(BaseModel):
    column: str
    es: list[str] = Field(default_factory=list)
    en: list[str] = Field(default_factory=list)
    cardinality: int | None = None
    values: list[str] = Field(default_factory=list)  # valores medidos (solo dimensiones de baja cardinalidad)
    hierarchy: Hierarchy = Field(default_factory=Hierarchy)
    requires_filter: dict[str, str] = Field(default_factory=dict)
    groupable: bool = True
    kind: str | None = None


class Measure(BaseModel):
    column: str
    unit: str
    additive: bool
    queryable: bool
    row_type: list[str] = Field(default_factory=list)
    kpi: str | None = None
    derived_from: str | None = None
    refuse_reason: str | None = None
    es: list[str] = Field(default_factory=list)


class Kpi(BaseModel):
    key: str
    unit: str
    formula: str
    synonyms: list[str] = Field(default_factory=list)


class NoSource(BaseModel):
    topic: str
    synonyms: list[str]
    answer: str


class GlossaryEntry(BaseModel):
    """A term of the product's vocabulary (pequeñas cuentas, Not Assigned…) and its answer: no figures."""

    term: str
    synonyms: list[str]
    answer: str


class IndustryWord(BaseModel):
    """User words for an industry -> the Sub-CG value(s) the portal lenses use (never the Industry field)."""

    sub_cg: str | list[str]
    words: list[str]


class SemanticLayer(BaseModel):
    version: int
    time: dict[str, Any]
    rules: list[str]
    entities: dict[str, Any]
    lenses: dict[str, str]
    leaders: dict[str, Any]
    no_source: list[NoSource]
    dimensions: list[Dimension]
    ignored_columns: list[dict[str, str]]
    measures: list[Measure]
    kpis: list[Kpi]
    industry_words: list[IndustryWord] = Field(default_factory=list)
    glossary: list[GlossaryEntry] = Field(
        default_factory=list
    )  # optional section (bank baseline 2026-10-28, P6)

    # ---- lookups
    def dimension(self, column: str) -> Dimension | None:
        return next((d for d in self.dimensions if d.column == column), None)

    def dimension_synonyms(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for d in self.dimensions:
            for s in [d.column, *d.es, *d.en]:
                out.setdefault(fold(s), d.column)
        return out

    def industry_word_map(self) -> dict[str, str | list[str]]:
        """folded industry word -> Sub-CG value (or list of values)."""
        return {fold(w): e.sub_cg for e in self.industry_words for w in e.words}

    def classified_columns(self) -> set[str]:
        return (
            {d.column for d in self.dimensions}
            | {m.column for m in self.measures}
            | {i["column"] for i in self.ignored_columns}
        )

    def extra_additive(self) -> dict[str, str]:
        """Queryable additive measures with no KPI of their own (plan lines, Restated, PY...)."""
        return {m.column: m.unit for m in self.measures if m.queryable and m.kpi is None}

    def refused(self) -> dict[str, str]:
        return {m.column: m.refuse_reason for m in self.measures if not m.queryable and m.refuse_reason}

    def metric_synonyms(self) -> dict[str, str]:
        out = {fold(s): k.key for k in self.kpis for s in k.synonyms}
        out.update({fold(s): m.column for m in self.measures if m.queryable and m.kpi is None for s in m.es})
        return out


def fold(s: str) -> str:
    return " ".join(str(s).split()).casefold()


@lru_cache(maxsize=1)
def load_semantic_layer(path: Path | None = None) -> SemanticLayer:
    return SemanticLayer.model_validate(yaml.safe_load((path or SEMANTIC_PATH).read_text(encoding="utf-8")))


# ---------------------------------------------------------------- client aliases (entity resolution)
_LEGAL = re.compile(
    r"\b(s\.?\s?a\.?,\s*e|s\.?\s?a\.?u?|s\.?l\.?u?|s\.?a\.?, e|ltd|limited|gmbh|b\.?v|n\.?v|inc|plc|corp|grupo|group)\b\.?",
    re.I,
)


def simplify_name(name: str) -> str:
    """'GRUPO FERROVIAL, S.A' -> 'ferrovial' (accents, punctuation and legal suffixes removed)."""
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = _LEGAL.sub(" ", s)
    s = re.sub(r"[^a-z0-9& ]+", " ", s)
    return " ".join(s.split())


def client_alias_index(names: list[str], layer: SemanticLayer | None = None) -> dict[str, str]:
    """alias (folded / simplified) -> canonical Book1 name. Curated aliases win; automatic ones only when unique."""
    layer = layer or load_semantic_layer()
    canon = {fold(n): n for n in names}
    idx: dict[str, str] = {}
    simple: dict[str, set[str]] = {}
    for n in names:
        simple.setdefault(simplify_name(n), set()).add(n)
    for k, targets in simple.items():
        if k and len(targets) == 1:
            idx[k] = next(iter(targets))
    for alias, target in layer.entities["master_client_l1"]["aliases"].items():
        if fold(target) in canon:
            idx[simplify_name(alias)] = canon[fold(target)]
            idx[fold(alias)] = canon[fold(target)]
    return idx


# ---------------------------------------------------------------- prompt vocabulary
def render_vocabulary(layer: SemanticLayer | None = None) -> str:
    """Spanish markdown for the business-vocabulary section of the system prompt (generated, never hand-typed)."""
    L = layer or load_semantic_layer()
    out = [
        "### Reglas de negocio",
        *[f"- {r}" for r in L.rules],
        "",
        "### Dimensiones (nombre exacto -> sinónimos)",
    ]
    for d in L.dimensions:
        if not d.groupable and d.hierarchy.kind == "flat":
            continue
        syn = ", ".join([*d.es, *d.en])
        extra = []
        if d.hierarchy.kind == "nested":
            extra.append(f"cuelga de {d.hierarchy.parent}")
        if d.hierarchy.kind == "cross":
            extra.append("agrupación TRANSVERSAL (no suma otra vista)")
        if d.requires_filter:
            extra.append("solo válida con " + ", ".join(f"{k} = {v}" for k, v in d.requires_filter.items()))
        if d.values:
            extra.append("valores: " + ", ".join(d.values))
        if not d.groupable:
            extra.append("no agrupable")
        out.append(
            f"- `{d.column}`" + (f": {syn}" if syn else "") + (f" ({'; '.join(extra)})" if extra else "")
        )
    out += ["", "### Medidas y KPIs (nombre exacto, unidad)"]
    for k in L.kpis:
        syn = f" · sinónimos: {', '.join(k.synonyms)}" if k.synonyms else ""
        out.append(f"- `{k.key}` [{'%' if k.unit == 'ratio' else k.unit}]{syn}")
    for col, unit in L.extra_additive().items():
        out.append(f"- `{col}` [{unit}] (suma de la columna)")
    out += ["", "### Columnas que NUNCA se consultan"]
    out += [f"- `{c}`: {why}" for c, why in L.refused().items()]
    out += [
        "",
        "### Clientes",
        "Nombres de cliente de Book1 en mayúsculas con sufijo legal; acepta alias habituales:",
    ]
    out.append(", ".join(f'"{a}"' for a in L.entities["master_client_l1"]["aliases"]))
    out += [
        "",
        "### Periodo",
        L.time["note"],
        f"Para otros periodos responde: {L.time['other_period_answer']}",
    ]
    out += ["", "### Temas sin fuente (responde 'Sin fuente', sin cifras)"]
    out += [f"- {n.topic} ({', '.join(n.synonyms)}): «{n.answer}»" for n in L.no_source]
    out += ["", "### Perímetros del portal"] + [f"- `{k}`: {v}" for k, v in L.lenses.items()]
    out += ["", "### Líderes", L.leaders["note"] + " Códigos: " + ", ".join(L.leaders["codes"]) + "."]
    return "\n".join(out)
