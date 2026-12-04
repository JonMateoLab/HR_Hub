"""Loader of ``config/hr_semantic/<area>/*.yaml``.

The layer DESCRIBES; the engines compute. It holds no figures. Every cross reference is checked when the catalogue loads,
so a broken one stops the start-up and never a question (tests/hr_semantic also compare it with the engine).

Files of an area: ``metrics.yaml``, ``dimensions.yaml``, ``vocabulary.yaml`` (Ask keywords), ``rules.yaml`` and
``queries.yaml`` (which request returns each metric, and where the cut comes from: ADR-0059). The cross-area contract
-- which joins hold, which words are homonyms, which crosses are refused -- is ``crosswalk.yaml``, one file for the
whole layer, loaded by ``crosswalk()``.

The five things an area must declare for an agent to be able to use it, all checked here (ADR-0059 D-4):
``api`` on every metric, ``as_of``, ``materiality``, ``route_to`` on every ``no_source`` topic, and -- across areas --
its place in ``crosswalk.yaml``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from app.paths import CONFIG_DIR

HR_SEMANTIC_DIR = CONFIG_DIR / "hr_semantic"
CROSSWALK_PATH = HR_SEMANTIC_DIR / "crosswalk.yaml"
KINDS = {"sum", "ratio", "derived", "label"}
UNITS = {"fte", "hours", "pct", "pp", "kusd", "text", "positions"}
GRAINS = {"fortnightly", "monthly", "quarterly"}
JOIN_KINDS = {"narrative"}  # ADR-0059 D-3: no arithmetic join is declared, and none may be without an owner


class CatalogError(ValueError):
    """The catalogue is inconsistent: fix the YAML."""


def _read(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise CatalogError(f"{path.name}: expected a mapping")
    return data


@dataclass(frozen=True)
class Catalog:
    area: str
    metrics: dict[str, dict[str, Any]]
    dimensions: dict[str, dict[str, Any]]
    vocabulary: dict[str, Any]
    rules: dict[str, Any]
    queries: dict[str, dict[str, Any]] = field(default_factory=dict)  # id -> the request that serves it
    as_of: dict[str, Any] = field(default_factory=dict)  # which query and field carry the cut, and its grain
    dimensions_doc: dict[str, Any] = field(default_factory=dict, compare=False)  # the whole dimensions.yaml (segments, orders…)
    _compiled: dict[str, re.Pattern[str]] = field(default_factory=dict, repr=False, compare=False)

    # ---------------------------------------------------------------- the agent's contract (ADR-0059)
    def binding(self, mid: str) -> dict[str, Any]:
        """``api`` of a metric: ``{query, field, at?, with?}`` or ``{internal: why}``. Never guessed."""
        return self.metrics[mid]["api"]

    def served_metrics(self) -> list[str]:
        """The metrics an agent can actually ask for (the ones a request returns)."""
        return [mid for mid, m in self.metrics.items() if "internal" not in m["api"]]

    def locus(self, qid: str) -> tuple[str, str, str]:
        """Where a query's metric fields live: ``("object"|"rows", path, under)``.

        ``path`` is dotted from the response root (``"."`` is the root itself); ``under`` is a further path INSIDE
        each row, for a response whose rows hold several readings side by side (HC Plan's `cur` / `prior`)."""
        r = self.queries[qid]["returns"]
        kind = "rows" if "rows" in r else "object"
        return (kind, r[kind], str(r.get("under") or ""))

    def filters_of(self, qid: str) -> dict[str, str]:
        """``{dimension id: query parameter}``: how this query is narrowed. Empty when it cannot be narrowed at all."""
        return dict(self.queries[qid].get("filters") or {})

    def breakdowns_of(self, qid: str) -> dict[str, tuple[str, str]]:
        """``{dimension id: (parameter, value)}``: the breakdowns this query serves.

        A query that always returns the same breakdown declares no parameter, and both strings are empty.
        """
        by = self.queries[qid].get("by") or {}
        param = str(by.get("param") or "")
        return {d: (param, str(v)) for d, v in (by.get("values") or {}).items()}

    def query_for_breakdown(self, dim: str) -> str | None:
        """Which query returns this area broken down by ``dim``; ``None`` when no declared query does."""
        return next((qid for qid in self.queries if dim in self.breakdowns_of(qid)), None)

    def materiality(self) -> dict[str, Any]:
        return self.rules["materiality"]

    def route_of(self, topic: str) -> str | None:
        """Where a «no source» topic should be forwarded to; ``None`` when nowhere holds it."""
        for n in self.rules.get("no_source", []):
            if n["topic"] == topic:
                return None if n["route_to"] == "none" else str(n["route_to"])
        raise CatalogError(f"{self.area}: no «no source» topic {topic!r}")

    def pattern(self, pid: str) -> str:
        """A keyword pattern of the vocabulary, as written (for the engines that already ``re.search`` strings)."""
        return self.vocabulary["patterns"][pid]

    def intents(self) -> list[tuple[str, str]]:
        return [(i["id"], i["pattern"]) for i in self.vocabulary.get("intents", [])]

    def by_dimension(self) -> list[tuple[str, str]]:
        return [(i["id"], i["pattern"]) for i in self.vocabulary.get("by_dimension", [])]

    def dimension_labels(self) -> dict[str, str]:
        return {i["id"]: i["label"] for i in self.vocabulary.get("by_dimension", [])}

    def breakdowns(self) -> list[tuple[str, str, str]]:
        """(keyword pattern, dimension id, name) for «by country», «by industry»..."""
        return [(self.pattern(b["pattern"]), b["id"], b["label"]) for b in self.vocabulary.get("ask_breakdowns", [])]

    def hours_measures(self) -> list[tuple[str, str, str]]:
        return [(h["pattern"], h["column"], h["label"]) for h in self.vocabulary.get("hours_measures", [])]

    def metric_by_engine(self, column: str) -> dict[str, Any] | None:
        return next((m for m in self.metrics.values() if m.get("engine") == column), None)


def _validate(cat: Catalog) -> None:
    for mid, m in cat.metrics.items():
        if m.get("kind") not in KINDS:
            raise CatalogError(f"metric {mid}: unknown kind {m.get('kind')!r}")
        if m.get("unit") not in UNITS:
            raise CatalogError(f"metric {mid}: unknown unit {m.get('unit')!r}")
        if m["kind"] == "ratio" and m.get("additive"):
            raise CatalogError(f"metric {mid}: a ratio is never additive")
        for ref in ("numerator", "denominator"):
            if ref in m and m[ref] not in cat.metrics:
                raise CatalogError(f"metric {mid}: {ref} {m[ref]!r} is not a metric")
    pats = cat.vocabulary.get("patterns", {})
    for src in (cat.vocabulary.get("ask_breakdowns", []),):
        for b in src:
            if b["pattern"] not in pats:
                raise CatalogError(f"vocabulary: pattern {b['pattern']!r} is not defined")
    for key in ("intents", "by_dimension", "hours_measures"):
        for e in cat.vocabulary.get(key, []):
            re.compile(e["pattern"])
    for pid, p in pats.items():
        try:
            re.compile(p)
        except re.error as err:
            raise CatalogError(f"vocabulary: pattern {pid!r} does not compile: {err}") from err
    seen: set[str] = set()
    for d in cat.dimensions.values():
        if d["column"] in seen:
            raise CatalogError(f"dimension column {d['column']!r} is declared twice")
        seen.add(d["column"])
    _validate_contract(cat)


def _validate_contract(cat: Catalog) -> None:
    """ADR-0059 D-4: without these an agent cannot use the area, so a missing one stops the start-up.

    This checks that the contract is COMPLETE and internally consistent. That a declared field actually comes back
    from the declared request is the gate test's job (``tests/hr_semantic/test_queries_bind.py``): only a live engine
    can say that, and a catalogue must load without one.
    """
    a = cat.area
    for qid, q in cat.queries.items():
        if not str(q.get("path", "")).startswith("/api/"):
            raise CatalogError(f"{a}: query {qid}: path must be an /api/ route, not {q.get('path')!r}")
        r = q.get("returns") or {}
        if ("rows" in r) == ("object" in r):
            raise CatalogError(f"{a}: query {qid}: returns needs exactly one of rows / object")
        if set(r) - {"rows", "object", "under"}:
            raise CatalogError(f"{a}: query {qid}: returns has keys nobody reads: {sorted(set(r) - {'rows', 'object', 'under'})}")
        if "under" in r and "rows" not in r:
            raise CatalogError(f"{a}: query {qid}: `under` only makes sense inside rows")
        params = q.get("params") or {}
        for dim, param in (q.get("filters") or {}).items():
            if dim not in cat.dimensions:
                raise CatalogError(f"{a}: query {qid}: filter {dim!r} is not a dimension of the area")
            if param not in params:
                raise CatalogError(f"{a}: query {qid}: filter {dim!r} names parameter {param!r}, which the query has not")
        by = q.get("by") or {}
        if by:
            values = by.get("values") or {}
            if not values:
                raise CatalogError(f"{a}: query {qid}: `by` with no values breaks down by nothing")
            for dim in values:
                if dim not in cat.dimensions:
                    raise CatalogError(f"{a}: query {qid}: breakdown {dim!r} is not a dimension of the area")
            if "param" in by:
                if by["param"] not in params:
                    raise CatalogError(f"{a}: query {qid}: `by` names parameter {by['param']!r}, which the query has not")
                allowed = params[by["param"]].get("values")
                unknown = {str(v) for v in values.values()} - set(map(str, allowed or ()))
                if allowed and unknown:
                    raise CatalogError(f"{a}: query {qid}: `by` values {sorted(unknown)} are not values of {by['param']!r}")
            elif set(map(str, values.values())) != {""}:
                raise CatalogError(f"{a}: query {qid}: `by` without a parameter takes exactly one breakdown and no value")
            elif len(values) != 1:
                raise CatalogError(f"{a}: query {qid}: `by` without a parameter takes exactly one breakdown and no value")
        for pid, p in (q.get("params") or {}).items():
            if p.get("required") and "example" not in p:
                raise CatalogError(f"{a}: query {qid}: required param {pid} has no example to call it with")
            if "values" in p and "example" in p and p["example"] not in p["values"]:
                raise CatalogError(f"{a}: query {qid}: param {pid}: example is not one of its values")

    for mid, m in cat.metrics.items():
        api = m.get("api")
        if not isinstance(api, dict):
            raise CatalogError(f"{a}: metric {mid} has no `api`: nobody knows what to call to get it")
        if "internal" in api:
            if len(api) != 1 or not str(api["internal"]).strip():
                raise CatalogError(f"{a}: metric {mid}: `internal` must be the only key, and say why")
            continue
        if api.get("query") not in cat.queries:
            raise CatalogError(f"{a}: metric {mid}: query {api.get('query')!r} is not declared")
        if not api.get("field"):
            raise CatalogError(f"{a}: metric {mid}: no field")
        if cat.queries[api["query"]].get("metrics") is False:
            raise CatalogError(f"{a}: metric {mid}: query {api['query']} is declared to serve no metric")

    ao = cat.as_of
    if ao.get("query") not in cat.queries:
        raise CatalogError(f"{a}: as_of.query {ao.get('query')!r} is not declared: the cut cannot be cited")
    if not ao.get("field") or not str(ao.get("text", "")).strip():
        raise CatalogError(f"{a}: as_of needs a field and a text saying where the cut comes from")
    if ao.get("grain") not in GRAINS:
        raise CatalogError(f"{a}: as_of.grain {ao.get('grain')!r} is not one of {sorted(GRAINS)}")

    mat = cat.rules.get("materiality")
    if not isinstance(mat, dict) or "min_base" not in mat or not str(mat.get("text", "")).strip():
        raise CatalogError(f"{a}: rules.yaml needs a `materiality` block with min_base and a text")
    if mat["min_base"] is not None and mat.get("base_metric") not in cat.metrics:
        raise CatalogError(f"{a}: materiality.base_metric {mat.get('base_metric')!r} is not a metric")

    for n in cat.rules.get("no_source", []):
        if "route_to" not in n:
            raise CatalogError(f"{a}: «no source» topic {n.get('topic')!r} has no route_to (use `none`)")


@cache
def crosswalk(path: Path | None = None) -> dict[str, Any]:
    """The cross-area contract (``crosswalk.yaml``), validated against the areas it names.

    Every join is narrative (ADR-0059 D-3). Loading it checks that the areas, dimensions and metrics it mentions
    exist, so a rename in one area cannot leave a silent, wrong join behind.
    """
    doc = _read(path or CROSSWALK_PATH)
    scope = doc["areas"]["in_scope"]
    out = {str(x["area"]) for x in doc["areas"]["out_of_scope"]}
    if set(scope) & out:
        raise CatalogError(f"crosswalk: {sorted(set(scope) & out)} is both in and out of scope")
    cats = {}
    for a in scope:
        try:
            cats[a] = load(a)
        except CatalogError as err:
            raise CatalogError(f"crosswalk: area {a!r} is in scope but has no catalogue: {err}") from err
    for x in doc["areas"]["out_of_scope"]:
        if not str(x.get("why", "")).strip() or not str(x.get("answer", "")).strip():
            raise CatalogError(f"crosswalk: out of scope {x.get('area')!r} needs a why and an answer")

    trees = doc["org_trees"]
    if trees["joinable"]:
        raise CatalogError("crosswalk: org_trees cannot become joinable without a signed equivalence table")
    for a, decl in trees["trees"].items():
        if a not in cats:
            raise CatalogError(f"crosswalk: org_trees names {a!r}, which is not an area in scope")
        unknown = set(decl["columns"]) - {d["column"] for d in cats[a].dimensions.values()}
        if unknown:
            raise CatalogError(f"crosswalk: org_trees: {a} has no columns {sorted(unknown)}")

    for j in doc["joins"]:
        if j["kind"] not in JOIN_KINDS:
            raise CatalogError(f"crosswalk: join {j['id']}: kind {j['kind']!r} is not allowed (ADR-0059 D-3)")
        if not j.get("caveats"):
            raise CatalogError(f"crosswalk: join {j['id']}: a join with no caveats is a join nobody checked")
        for a in j["areas"]:
            if a not in cats:
                raise CatalogError(f"crosswalk: join {j['id']}: {a!r} is not an area in scope")
            dim = j["dimension_of"].get(a)
            if dim not in cats[a].dimensions:
                raise CatalogError(f"crosswalk: join {j['id']}: {a} has no dimension {dim!r}")
        for a, m in (j.get("mapping") or {}).items():
            if a not in j["areas"]:
                raise CatalogError(f"crosswalk: join {j['id']}: mapping for {a!r}, which is not in the join")
            unknown = {v for v in m.values() if v is not None} - set(j.get("canonical") or ())
            if unknown:
                raise CatalogError(f"crosswalk: join {j['id']}: mapping targets {sorted(unknown)} are not canonical")

    for h in doc["homonyms"]:
        if len(h["readings"]) < 2:
            raise CatalogError(f"crosswalk: homonym {h['term']!r} with fewer than two readings is not a homonym")
        for r in h["readings"]:
            if r["area"] not in cats or r["metric"] not in cats[r["area"]].metrics:
                raise CatalogError(f"crosswalk: homonym {h['term']!r}: {r['area']}.{r['metric']} does not exist")

    known = set(scope) | out
    for f in doc["forbidden"]:
        if not str(f.get("answer", "")).strip():
            raise CatalogError(f"crosswalk: forbidden {f['id']}: needs the words the agent says")
        for area, mids in (f.get("metrics") or {}).items():
            if area not in cats:
                raise CatalogError(f"crosswalk: forbidden {f['id']}: names {area!r}, which is not an area in scope")
            unknown = set(mids) - set(cats[area].metrics)
            if unknown:
                raise CatalogError(f"crosswalk: forbidden {f['id']}: {area} has no metrics {sorted(unknown)}")
        if f.get("metrics") and not all(set(f["metrics"]) & set(p) for p in f["pairs"]):
            raise CatalogError(f"crosswalk: forbidden {f['id']}: a pair with no metric on either side never fires")
        for pair in f["pairs"]:
            if len(pair) != 2 or not set(pair) <= known:
                raise CatalogError(f"crosswalk: forbidden {f['id']}: {pair} is not a pair of known areas")
    return doc


@cache
def load(area: str, root: Path | None = None) -> Catalog:
    base = (root or HR_SEMANTIC_DIR) / area
    if not base.is_dir():
        raise CatalogError(f"no semantic catalogue for area {area!r} in {base}")
    metrics = _read(base / "metrics.yaml")
    dims = _read(base / "dimensions.yaml")
    queries = _read(base / "queries.yaml")
    cat = Catalog(
        area=area,
        metrics={m["id"]: m for m in metrics["metrics"]},
        dimensions={d["id"]: d for d in dims["dimensions"]},
        vocabulary=_read(base / "vocabulary.yaml"),
        rules=_read(base / "rules.yaml"),
        queries={q["id"]: q for q in queries["queries"]},
        as_of=queries.get("as_of") or {},
        dimensions_doc=dims,
    )
    if len(cat.queries) != len(queries["queries"]):
        raise CatalogError(f"{area}: a query id is repeated")
    if len(cat.metrics) != len(metrics["metrics"]):
        raise CatalogError("a metric id is repeated")
    _validate(cat)
    return cat
