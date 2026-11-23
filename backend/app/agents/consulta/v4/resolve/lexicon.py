"""The compiled lexicon of Consulta v3 (design §4.3): every word the resolver can recognise, with what it binds to.

`Lexicon.build(catalog, data)` compiles, once per load (`load_id`) and deterministically:
  - measures and their synonyms (`kpis`, queryable `measures`, `derived_measures`), metric families;
  - dimensions (`es`/`en`), the VALUES of every groupable dimension of the loaded close (`data.dimension_values`,
    cardinality <= 500), clients with curated + automatic aliases (`client_alias_index`), Responsable blocks,
    named sets, lenses, `industry_words`, `measure_axes`;
  - glossary terms, `no_source` topics, `lexicon_extras` (vs / form / output / reference cues), the period words of
    the load, severities, meta-source cues and the refusal cues of `policies.yaml`.

The design §3.2 sections (`named_sets`, `measure_axes`, `derived_measures`, `ambiguities`, `populations`,
`lexicon_extras`) come from ONE place in every build path: the validated `load_v3_sections()` of the catalog, in its
real shapes. `sections=` overrides or adds sections by name (the seam for tests). `_defaults.py` holds only what those
shapes have no field for (user words of a set / axis / derived measure, resolver cue lists).

A phrase is keyed by `phrase_key`: folded, punctuation-insensitive tokens («sub-cg» = «sub cg», «b/(w)» = «b w»), the
same tokenisation the question gets, so spans map back to the text exactly. Every phrase keeps ALL its entries: the
resolver ranks them, it never drops a reading.

TRACE: REQ FR-11 (TDS §7); design 18 §3.2, §4.3; ADR-0038; v2/pairs.py _mentions, semantic.client_alias_index
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict

from app.agents.consulta.semantic import SemanticLayer, client_alias_index, load_semantic_layer, simplify_name
from app.agents.consulta.v4.ingress.guard import load_refusal_policy
from app.agents.consulta.v4.ingress.normalize import fold_text
from app.agents.consulta.v4.resolve import _defaults as D
from app.agents.consulta.v4.state import back as B
from app.semantic.catalog_v3 import block_sub_inds, load_v3_sections

log = logging.getLogger(__name__)

CLIENT_DIM = "Master Client Level 1 Name"
MAX_VALUE_CARDINALITY = 500
LEXICON_VERSION = "1"

MentionType = Literal[
    "client", "dim_value", "block", "set", "lens", "metric", "axis", "vs_cue", "form_cue", "output_cue", "ordinal",
    "anaphora", "time", "glossary", "no_source_topic", "refusal_cue", "severity", "filler", "unknown_term",
]  # fmt: skip
BindingKind = Literal[
    "filter", "set", "all", "lens", "measure", "axis", "axis_member", "vs", "form", "output", "ordinal", "anaphora",
    "time", "glossary", "no_source", "refusal", "severity", "filler", "unknown",
]  # fmt: skip


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Binding(_Frozen):
    """The atom a reading binds to: a `PFilter` (kind=filter: dim + values), a `PSet` (kind=set: name + member), a
    `MeasureSpec` piece (kind=measure: key + variant), a cue... `bind.py` maps it to the QPL node of its level; this
    module owns no QPL type. `with_` are filters that must travel with it (MM-Cluster needs Segment = MM-PRD)."""

    kind: BindingKind
    dim: str | None = None
    values: tuple[str | None, ...] = ()
    name: str | None = None  # set / lens / axis / glossary term / no_source topic / rule id
    member: str | None = None  # set member (NS, fuera_de_portfolio) or axis member (Q2)
    key: str | None = None  # measure key, cue value (plan|lfy|pct|conteo|...), time (loaded|other)
    variant: str | None = None  # B/(W) Plan variant: estandar | operations
    family: str | None = None  # margin | b2b | backlog | missing | sales | revenue
    queryable: bool = True  # False: a refused column (HN-6)
    with_: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class Entry:
    """One thing a phrase can mean. `rank` orders the entries of ONE span (lower first); `source` names where it came
    from (trace, tie-breaks); the flags are conditions the resolver checks on the raw text."""

    mtype: MentionType
    binding: Binding
    label: str
    match: Literal["exact", "alias"]
    rank: int
    source: str
    order: int = 0  # catalog order: the deterministic tie-break
    upper_only: bool = False  # short code: only when written in capitals (or in a block context)
    raw_exact: str | None = None  # accent-sensitive: «él» is a reference, «el» is the article
    gate: str | None = None  # a metric family that must be named in the question
    weak: bool = False  # connectors and fillers: never required to be consumed
    fallback: bool = False  # a lower-grade reading kept for later patches (industry FIELD values...)


class LexiconData(Protocol):
    """What the lexicon needs from the loaded close. `EngineDataAccess` satisfies it; tests use a fake."""

    def dimension_values(self, dim: str, limit: int = ...) -> list[str]: ...

    def period_tokens(self) -> set[str]: ...


class GlossaryTerm(_Frozen):
    term: str
    synonyms: tuple[str, ...]
    answer: str


# ---------------------------------------------------------------- catalog access
def _plain(x: Any) -> Any:
    if isinstance(x, BaseModel):
        return x.model_dump()
    if isinstance(x, Mapping):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    return x


def v3_sections(overrides: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The catalog's §3.2 sections as plain data (validated by `load_v3_sections`), `overrides` replacing by name."""
    out = _plain(load_v3_sections().model_dump())
    out.update({k: _plain(v) for k, v in (overrides or {}).items()})
    return out


# ---------------------------------------------------------------- keys
_KEY_TOKEN = re.compile(r"[^\W_]+|[&$€%]")


def phrase_key(s: str) -> tuple[str, ...]:
    """Folded, punctuation-insensitive tokens of a phrase; the SAME tokenisation `normalize` gives a question."""
    return tuple(_KEY_TOKEN.findall(fold_text(" ".join(str(s).split()))))


def _plural_phrases(phrase: str) -> list[str]:
    """Plural spellings of an axis word («cluster» -> «clusters»; «país» -> «paíss» is not made: only words that end in
    a vowel or a consonant other than s/x/z take it). Only the LAST word of a phrase pluralises."""
    parts = " ".join(str(phrase).split()).split(" ")
    last = fold_text(parts[-1])
    if len(last) < 4 or not last.isalpha() or last[-1] in "sxz":
        return []
    suffixes = ("s",) if last[-1] in "aeiou" else ("s", "es")
    return [" ".join([*parts[:-1], parts[-1] + x]) for x in suffixes]


def family_of(key: str) -> str | None:
    f = fold_text(key)
    if "backlog" in f:
        return "backlog"
    if "missing" in f:
        return "missing"
    if re.search(r"\bcci\b|contract ci|margen|\bcoci\b", f):
        return "margin"
    if "b2b" in f:
        return "b2b"
    if "sales" in f:
        return "sales"
    if "revenue" in f or re.search(r"\brev\b", f):
        return "revenue"
    return None


# ---------------------------------------------------------------- ambiguity rules (design §3.2 `ambiguities`)
class AmbiguityRule(_Frozen):
    id: str
    match: tuple[tuple[str, Any], ...]
    readings: tuple[tuple[tuple[str, str], ...], ...]
    default: tuple[tuple[str, Any], ...]
    note: str | None = None

    def get(self, field: str) -> Any:
        return dict(self.match).get(field)

    def dflt(self, field: str, default: Any = None) -> Any:
        return dict(self.default).get(field, default)


def _freeze_rule(r: Mapping[str, Any]) -> AmbiguityRule | None:
    match = dict(r.get("match") or {})
    if not set(match) <= {"mention_type", "values_in", "mention_label", "with"}:
        return None  # measure_family / lemma / pattern rules belong to the policy layer, not to a mention
    default = r.get("default")
    return AmbiguityRule(
        id=str(r["id"]),
        match=tuple((k, tuple(v) if isinstance(v, list) else v) for k, v in match.items()),
        readings=tuple(tuple((k, str(v)) for k, v in rd.items()) for rd in r.get("readings") or []),
        default=tuple(default.items()) if isinstance(default, Mapping) else (),
        note=r.get("note"),
    )


# ---------------------------------------------------------------- the lexicon
class Lexicon:
    """Immutable after `build`. Satisfies `normalize.TypoVocabulary` (`fold_targets`, `known_words`)."""

    def __init__(self) -> None:
        self.index: dict[tuple[str, ...], list[Entry]] = defaultdict(list)
        self.max_len = 1
        self.degraded: list[str] = []  # data reads that failed (not 'column absent'): the engine never caches such a lexicon
        self.load_id = ""
        self.period_label = ""
        self.period_tokens: frozenset[str] = frozenset()
        self.glossary: dict[str, GlossaryTerm] = {}
        self.no_source: dict[str, str] = {}  # topic -> catalog answer
        self.blocks: tuple[str, ...] = ()
        self.block_sub_inds: dict[
            str, tuple[str, ...]
        ] = {}  # block -> Sub-Ind values (the lenses' perimeter)
        self.populations: dict[str, dict[str, Any]] = {}  # what `conteo` counts (design §3.2)
        self.client_names: frozenset[str] = frozenset()
        self.dim_info: dict[str, dict[str, Any]] = {}
        self.dim_labels: dict[str, tuple[str, ...]] = {}
        self.ambiguities: tuple[AmbiguityRule, ...] = ()
        self.named_sets: dict[str, dict[str, Any]] = {}
        self.measure_axes: dict[str, dict[str, Any]] = {}  # axis -> {label, unit, measure, members}
        self.measure_units: dict[str, str] = {}  # KPI / derived measure -> unit (k$, k€, ratio, months)
        self.entity_cue_words: frozenset[str] = D.ENTITY_CUE_WORDS
        self.near_pool: dict[int, list[tuple[str, tuple[Entry, ...]]]] = {}
        self._fold_targets: frozenset[str] = frozenset()
        self._known_words: frozenset[str] = frozenset()
        self.common_words: frozenset[str] = (
            frozenset()
        )  # tokens of product words only (no client / value names)
        self.hash = ""
        self._counter = 0

    # ---- TypoVocabulary
    @property
    def fold_targets(self) -> Collection[str]:
        return self._fold_targets

    @property
    def known_words(self) -> Collection[str]:
        return self._known_words

    def lookup(self, key: tuple[str, ...]) -> list[Entry]:
        return self.index.get(key, [])

    # ---- build
    @classmethod
    def build(
        cls,
        catalog: Any,
        data: LexiconData,
        policies: Any | None = None,
        sections: Mapping[str, Any] | None = None,
    ) -> Lexicon:
        """Compile the lexicon of `catalog` + the loaded close `data`.

        `catalog=None` loads the shipped layer. The §3.2 sections always come from the validated v3 catalog
        (`load_v3_sections`), whatever `catalog` is; `sections` overrides or adds them by name (the seam for tests).
        `policies` is a parsed `RefusalPolicy` (default: config/consulta_v3/policies.yaml)."""
        lx = cls()
        lx._build(catalog or load_semantic_layer(), v3_sections(sections), data, policies)
        return lx

    def _add(self, phrase: str, mtype: MentionType, binding: Binding, label: str, *, match: str = "alias",
             rank: int = 50, source: str = "", **flags: Any) -> None:  # fmt: skip
        key = phrase_key(phrase)
        if not key or (len(key) == 1 and len(key[0]) < 2 and key[0] not in "&"):
            return
        self._counter += 1
        e = Entry(mtype=mtype, binding=binding, label=label, match=match, rank=rank,  # type: ignore[arg-type]
                  source=source, order=self._counter, **flags)  # fmt: skip
        lst = self.index[key]
        if any(x.binding == e.binding and x.mtype == e.mtype and x.source == e.source for x in lst):
            return
        lst.append(e)
        self.max_len = max(self.max_len, len(key))

    def _build(self, catalog: Any, raw: Mapping[str, Any], data: LexiconData, policies: Any | None) -> None:
        layer: SemanticLayer = catalog if isinstance(catalog, SemanticLayer) else load_semantic_layer()
        self.load_id = str(_val(getattr(data, "load_id", "")))
        self.period_label = str(_val(getattr(data, "period_label", "")))
        self.period_tokens = frozenset(fold_text(t) for t in data.period_tokens())
        self.blocks = tuple(
            str(c) for c in (layer.leaders.get("codes") or ())
        )  # overridden by named_sets members
        self.dim_info = {d.column: {"requires_filter": dict(d.requires_filter), "kind": d.kind,
                                    "hierarchy": d.hierarchy.kind, "groupable": d.groupable,
                                    "es": tuple(d.es)} for d in layer.dimensions}  # fmt: skip
        self.named_sets = dict(raw["named_sets"])
        self.measure_axes = dict(raw["measure_axes"])
        self.measure_units = {k.key: k.unit for k in layer.kpis} | {
            d["key"]: d["unit"] for d in raw["derived_measures"]
        }
        rb = self.named_sets.get("responsable_block") or {}
        if rb.get(
            "members"
        ):  # the blocks and their Sub-Ind come from the lenses' views (D6), not a second list
            self.blocks = tuple(rb["members"])
            self.block_sub_inds = block_sub_inds(tuple(rb["members"]))
        self.populations = dict(raw["populations"])
        self.ambiguities = tuple(r for r in (_freeze_rule(x) for x in raw["ambiguities"]) if r)

        self._add_measures(raw, layer)
        self._add_dimensions(layer, data)
        self._add_clients(layer, data)
        self._add_sets_blocks_lenses(layer)
        self._add_industry_words(layer)
        self._add_measure_axes(raw)
        self._add_glossary_and_sources(layer)
        self._add_cues(raw)
        self._add_time()
        self._add_misc(policies)
        self._finalize()

    # ---------------------------------------------------------------- sources
    def _add_measures(self, raw: Mapping[str, Any], layer: SemanticLayer) -> None:
        def b(key: str, **kw: Any) -> Binding:
            variant = None
            if key.endswith(
                " Operations"
            ):  # «Revenue B/(W) Plan Operations» = the Operations variant of the KPI
                key, variant = key[: -len(" Operations")], "operations"
            return Binding(kind="measure", key=key, variant=variant, family=family_of(key), **kw)

        for k in layer.kpis:
            bd = b(k.key)
            self._add(k.key, "metric", bd, k.key, match="exact", rank=10, source="kpi")
            for s in k.synonyms:
                self._add(s, "metric", bd, k.key, rank=11, source="kpi_syn")
        kpi_keys = {k.key for k in layer.kpis}
        for m in layer.measures:
            if m.column in kpi_keys:
                continue
            bd = b(m.column, queryable=m.queryable)
            self._add(m.column, "metric", bd, m.column, match="exact", rank=12, source="measure")
            for s in m.es:
                self._add(s, "metric", bd, m.column, rank=13, source="measure_es")
        for d in raw["derived_measures"]:
            bd = b(str(d["key"]))
            self._add(d["key"], "metric", bd, d["key"], match="exact", rank=10, source="derived")
            for s in d.get("phrases") or ():
                self._add(s, "metric", bd, d["key"], rank=11, source="derived_syn")

    def _add_dimensions(self, layer: SemanticLayer, data: LexiconData) -> None:
        for d in layer.dimensions:
            if d.kind == "id" or (not d.groupable and d.hierarchy.kind == "flat"):
                continue
            bd = Binding(kind="axis", dim=d.column)
            self._add(d.column, "axis", bd, d.column, match="exact", rank=30, source="dim")
            for s in [*d.es, *d.en]:
                self._add(s, "axis", bd, d.column, rank=31, source="dim_syn")
            for s in [
                d.column,
                *d.es,
                *d.en,
            ]:  # «mm-clusters»: the plural of a COMPOUND axis name is the axis too
                if len(phrase_key(s)) < 2:
                    continue  # a bare «clientes» / «clusters» stays unread, as before: the plan groups by it anyway
                for pl in _plural_phrases(s):
                    self._add(pl, "axis", bd, d.column, rank=31, source="dim_syn")
        industry_words = {fold_text(w) for e in layer.industry_words for w in e.words}
        client_simple: set[str] = set()
        try:
            names = list(data.dimension_values(CLIENT_DIM, MAX_VALUE_CARDINALITY))
        except KeyError:  # the only legitimate case: a close without that column has no clients
            names = []
        except Exception:  # noqa: BLE001 - a failed read must not pass for "no clients": flagged, logged, never cached
            log.warning("lexicon: reading %s failed; the lexicon is degraded", CLIENT_DIM, exc_info=True)
            self.degraded.append(CLIENT_DIM)
            names = []
        client_simple = {simplify_name(n) for n in names}
        for d in layer.dimensions:
            if d.column in D.SKIP_VALUE_DIMS or d.column == CLIENT_DIM or d.kind == "id" or not d.groupable:
                continue
            if (d.cardinality or 0) > MAX_VALUE_CARDINALITY:
                continue
            try:
                labels = list(data.dimension_values(d.column, MAX_VALUE_CARDINALITY))
            except KeyError:  # column absent from this close: the catalog's own values
                labels = list(d.values)
            except Exception:  # noqa: BLE001 - see the clients above
                log.warning("lexicon: reading %s failed; the lexicon is degraded", d.column, exc_info=True)
                self.degraded.append(d.column)
                labels = list(d.values)
            labels = [x for x in labels if x is not None]
            self.dim_labels[d.column] = tuple(labels)
            requires = bool(d.requires_filter)
            fallback = d.column in D.INDUSTRY_FIELD_DIMS
            with_ = tuple((k, v) for k, v in d.requires_filter.items())
            for lab in labels:
                if fold_text(lab) in _SKIP_FOLDED:
                    continue
                if d.column == "Master Client L2 Name" and simplify_name(lab) in client_simple:
                    continue  # the same name as an L1 client is the client, not a second reading
                bd = Binding(kind="filter", dim=d.column, values=(lab,), with_=with_)
                short = len(phrase_key(lab)) == 1 and len(phrase_key(lab)[0]) <= 3
                rank = 40 if not (requires or fallback) else (60 if requires else 70)
                self._add(lab, "dim_value", bd, lab, match="exact", rank=rank, source=f"val:{d.column}",
                          upper_only=short and lab.upper() == lab, fallback=fallback and fold_text(lab) in industry_words)  # fmt: skip
                for alias in self._declared_aliases(d.column, lab):  # «Portugal» for «PRD-Portugal»: declared, never a fragment
                    self._add(alias, "dim_value", bd, lab, rank=rank + 1, source=f"val:{d.column}")

    def _declared_aliases(self, dim: str, label: str) -> tuple[str, ...]:
        """The names the catalog's `ambiguities` DECLARE for this value («portugal» -> MM-Cluster «PRD-Portugal»). A name matches a
        dimension value only as the whole value or a declared alias (D-AMBIG 2, ISSUE-155): the part of «PTF.JMP» after the prefix is
        a fragment of another value, not a name of it."""
        out: list[str] = []
        for rule in self.ambiguities:
            name = rule.get("mention_label")
            if name is None:
                continue
            for spec in rule.readings:
                sp = dict(spec)
                if sp.get("dim") == dim and fold_text(sp.get("value", "")) == fold_text(label):
                    out.append(str(name))
        return tuple(dict.fromkeys(out))

    def _add_clients(self, layer: SemanticLayer, data: LexiconData) -> None:
        try:
            names = [n for n in data.dimension_values(CLIENT_DIM, MAX_VALUE_CARDINALITY) if n]
        except Exception:  # noqa: BLE001
            names = []
        self.client_names = frozenset(names)
        by_fold = {fold_text(n): n for n in names}
        for n in names:
            if fold_text(n) == _SMALL_ACCOUNTS_LABEL:  # the label of the small-accounts bucket is the SET (Sub-CG «0»), not a client
                continue
            bd = Binding(kind="filter", dim=CLIENT_DIM, values=(n,))
            self._add(n, "client", bd, n, match="exact", rank=20, source="client")
        for alias, canon in client_alias_index(names, layer).items():
            bd = Binding(kind="filter", dim=CLIENT_DIM, values=(canon,))
            if phrase_key(alias) and fold_text(canon) in by_fold and fold_text(canon) != _SMALL_ACCOUNTS_LABEL:
                self._add(alias, "client", bd, canon, rank=21, source="client_alias")

    def _add_sets_blocks_lenses(self, layer: SemanticLayer) -> None:
        for code in self.blocks:
            bd = Binding(kind="set", name="responsable_block", member=code)
            self._add(
                code, "block", bd, code, match="exact", rank=0, source="block", upper_only=len(code) <= 3
            )
        out = Binding(kind="set", name="responsable_block", member="fuera_de_portfolio")
        for p in D.OUT_OF_PORTFOLIO_PHRASES:
            self._add(p, "block", out, "Fuera de portfolio", rank=1, source="block_out")
        for name, spec in self.named_sets.items():
            phrases = spec.get("phrases")
            if phrases is None:  # no words in the catalog: the name and the label
                phrases = (name.replace("_", " "), spec.get("label") or "")
            if name == "responsable_block":  # the set as a whole (a member is a `block` mention)
                for p in phrases:
                    self._add(p, "set", Binding(kind="set", name=name), name, rank=5, source="set")
                continue
            wd = tuple((k, v) for k, v in [])  # named sets carry no `with`
            bd = Binding(kind="set", name=name, with_=wd)
            for p in phrases:
                if p:
                    self._add(p, "set", bd, str(spec.get("label") or name), rank=5, source="set")
        for key, text in layer.lenses.items():
            label = str(text).split(":")[0].strip()
            bd = Binding(kind="lens", name=key)
            for pre in ("lente", "vista", "lens"):
                self._add(f"{pre} {label}", "lens", bd, label, rank=6, source="lens")
            if key == "cg-lead":
                self._add("cg lead", "lens", bd, label, rank=6, source="lens")
        self._add(
            "responsable",
            "lens",
            Binding(kind="lens", name="responsable"),
            "Responsable",
            rank=7,
            source="lens",
        )

    def _add_industry_words(self, layer: SemanticLayer) -> None:
        for e in layer.industry_words:
            vals = tuple(e.sub_cg) if isinstance(e.sub_cg, list) else (e.sub_cg,)
            bd = Binding(kind="filter", dim="Sub-CG", values=vals)
            for w in e.words:
                self._add(w, "dim_value", bd, "/".join(vals), rank=10, source="industry_word")

    def _add_measure_axes(self, raw: Mapping[str, Any]) -> None:
        for name, spec in raw["measure_axes"].items():
            bd = Binding(kind="axis", name=name)
            words = spec.get("phrases") or [name.replace("_", " ")]
            for w in words:
                self._add(
                    w,
                    "axis",
                    bd,
                    str(spec.get("label") or name),
                    rank=32,
                    source="measure_axis",
                    gate="backlog",
                )
            for member in spec.get("members") or {}:
                mb = Binding(kind="axis_member", name=name, member=str(member))
                if not re.fullmatch(
                    r"Q[1-4]", str(member)
                ):  # Q1..Q4 are read by regex (period vs axis precedence)
                    self._add(str(member), "axis", mb, f"{spec.get('label', name)}: {member}", rank=33,
                              source="measure_axis_member", gate="backlog")  # fmt: skip

    def _add_glossary_and_sources(self, layer: SemanticLayer) -> None:
        for g in layer.glossary:
            self.glossary[g.term] = GlossaryTerm(term=g.term, synonyms=tuple(g.synonyms), answer=g.answer)
            bd = Binding(kind="glossary", name=g.term)
            for s in [g.term, *g.synonyms]:
                self._add(
                    s,
                    "glossary",
                    bd,
                    g.term,
                    match="exact" if s == g.term else "alias",
                    rank=80,
                    source="glossary",
                )
        for n in layer.no_source:
            self.no_source[n.topic] = n.answer
            if fold_text(n.topic) == "otros periodos":
                continue  # period words are `time` mentions (HN-2), not a topic
            bd = Binding(kind="no_source", name=n.topic)
            for s in [n.topic, *n.synonyms]:
                self._add(s, "no_source_topic", bd, n.topic, rank=45, source="no_source")

    def _add_cues(self, raw: Mapping[str, Any]) -> None:
        ex = raw["lexicon_extras"]
        for base in ("plan", "lfy"):
            for p in ex.get(f"vs_{base}", []):
                self._add(p.strip(), "vs_cue", Binding(kind="vs", key=base), base, rank=90, source="vs")
        for form, words in (ex.get("forms") or {}).items():
            for w in words:
                self._add(w.strip(), "form_cue", Binding(kind="form", key=form), form, rank=90, source="form",
                          weak=fold_text(w) in {"puntos"})  # fmt: skip
        for out, words in (ex.get("outputs") or {}).items():
            for w in words:
                self._add(w.strip(), "output_cue", Binding(kind="output", key=out), out, rank=90, source="output",
                          weak=len(phrase_key(w)) == 1 and fold_text(w) in {"o", "vs", "top"})  # fmt: skip
        for v, words in D.BW_VARIANTS.items():
            for w in words:
                self._add(
                    w,
                    "form_cue",
                    Binding(kind="form", key=f"variant:{v}"),
                    v,
                    rank=5,
                    source="bw_variant",
                    gate="bw",
                )
        for w in D.DEFINITION_CUES:
            self._add(
                w,
                "output_cue",
                Binding(kind="output", key="definicion"),
                "definicion",
                rank=90,
                source="output",
            )
        for src, words in D.META_CUES.items():
            for w in words:
                self._add(
                    w, "output_cue", Binding(kind="output", key="meta", name=src), src, rank=91, source="meta"
                )
        for verb in B.BACK_VERBS:  # «volviendo a lo de antes»: the cue of `state/back.py`, as ONE mention
            for prep in ("", *B.BACK_PREPS):
                for target in B.BACK_TARGETS:
                    self._add(" ".join(x for x in (verb, prep, target) if x), "anaphora",
                              Binding(kind="anaphora", key="back"), "volver a lo de antes", rank=89, source="back")  # fmt: skip
        refs = ex.get("refs") or {}
        for w in refs.get("ordinal", []):
            k = {"ultimo": "last"}.get(fold_text(w), None)
            n = {"primero": 1, "segundo": 2, "tercero": 3, "cuarto": 4, "quinto": 5}.get(fold_text(w))
            self._add(w, "ordinal", Binding(kind="ordinal", key=k or str(n)), w, rank=90, source="ordinal")
        for w, v in D.EXTRA_ORDINALS.items():
            self._add(w, "ordinal", Binding(kind="ordinal", key=str(v)), w, rank=90, source="ordinal")
        for w in [*refs.get("anaphora", []), *D.EXTRA_ANAPHORA]:
            self._add(w, "anaphora", Binding(kind="anaphora"), w, rank=90, source="anaphora")
        for w in D.RAW_EXACT_ANAPHORA:
            self._add(w, "anaphora", Binding(kind="anaphora"), w, rank=90, source="anaphora", raw_exact=w)
        for sev, words in D.SEVERITY.items():
            for w in words:
                self._add(w, "severity", Binding(kind="severity", key=sev), sev, rank=92, source="severity")
        self._add(
            "alerta", "severity", Binding(kind="severity", key="ALERTA"), "ALERTA", rank=92, source="severity"
        )

    def _add_time(self) -> None:
        loaded = Binding(kind="time", key="loaded")
        for w in (*D.LOADED_PHRASES, *self.period_tokens):
            self._add(w, "time", loaded, "periodo cargado", rank=15, source="time_loaded")
        other = Binding(kind="time", key="other")
        for w in (*D.MONTHS_OTHER, *D.OTHER_PERIOD_PHRASES):
            if phrase_key(w) not in {phrase_key(t) for t in self.period_tokens}:
                self._add(w, "time", other, "otro periodo", rank=16, source="time_other")

    def _add_misc(self, policies: Any | None) -> None:
        allb = Binding(kind="all")
        for w in D.SCOPE_ALL:
            self._add(w, "set", allb, "todo el cierre", rank=4, source="scope")
        for w in D.PROVENANCE_WORDS:
            if not self.index.get(phrase_key(w)):
                self._add(w, "filler", Binding(kind="filler"), w, rank=95, source="provenance", weak=True)
        for w in D.FILLER:
            self._add(w, "filler", Binding(kind="filler"), w, rank=95, source="filler", weak=True)
        # a missing policies file fails the build: a lexicon without the refusal cues would let an injection through
        pol = policies if policies is not None else load_refusal_policy()
        for r in getattr(pol, "rules", ()):
            for c in r.cues:
                self._add(
                    c, "refusal_cue", Binding(kind="refusal", name=r.id), r.policy, rank=96, source="refusal"
                )

    # ---------------------------------------------------------------- finish
    def _finalize(self) -> None:
        targets: set[str] = set()
        known: set[str] = set()
        common: set[str] = set()
        near: dict[int, list[tuple[str, tuple[Entry, ...]]]] = defaultdict(list)
        for key, entries in self.index.items():
            known.update(t for t in key if len(t) >= 2 and t not in "&$€%")
            if not ({e.mtype for e in entries} & {"client", "dim_value"}):
                common.update(t for t in key if len(t) >= 2 and t not in "&$€%")
            types = {e.mtype for e in entries}
            if (
                len(key) == 1
                and len(key[0]) >= 4
                and types & {"metric", "axis", "output_cue", "vs_cue", "set"}
            ):
                if not (types & {"client", "dim_value"}):
                    targets.add(key[0])
            if types & {"client", "dim_value"}:
                s = " ".join(key)
                if len(s) >= 5:
                    near[len(s)].append((s, tuple(entries)))
        targets |= {"cliente", "clientes", "cuenta", "cuentas"}
        self._fold_targets = frozenset(targets)
        self._known_words = frozenset(known)
        self.common_words = frozenset(common)
        self.near_pool = dict(near)
        for entries in self.index.values():
            entries.sort(key=lambda e: (e.rank, e.order))
        blob = json.dumps(
            [
                LEXICON_VERSION,
                self.load_id,
                sorted(
                    (list(k), [(e.mtype, e.binding.model_dump_json(), e.rank, e.source) for e in v])
                    for k, v in self.index.items()
                ),
            ],
            sort_keys=True,
            default=str,
        )
        self.hash = hashlib.sha256(blob.encode()).hexdigest()[:16]

    # ---- helpers for the resolver
    def glossary_for(self, term: str) -> GlossaryTerm | None:
        return self.glossary.get(term)


_SMALL_ACCOUNTS_LABEL = fold_text("Pequeñas cuentas (sin cliente)")
_SKIP_FOLDED = frozenset(fold_text(x) for x in D.SKIP_VALUES)  # «Pequeñas…» is folded to «pequenas…» when compared (ISSUE-095)


def _val(x: Any) -> Any:
    return x() if callable(x) else x


__all__ = [
    "Binding",
    "Entry",
    "GlossaryTerm",
    "Lexicon",
    "LexiconData",
    "MentionType",
    "phrase_key",
    "v3_sections",
]
