"""The plan: the only thing a model is ever allowed to emit (ADR-0059 D-1, design §3.2).

A plan names identifiers and nothing else -- an area, metric ids, a dimension to break down by, filter values, a
period. It carries no figure, no formula and no prose. An invented area, an invented metric or a cross the
crosswalk does not declare is a VALIDATION ERROR, not a wrong answer: the plan never reaches the engines.

Two failures, deliberately different:

- `PlanError` -- the plan is malformed or names something the catalogue has not. The model wrote it wrong and may
  be asked to repair it once (etapa 2).
- `Refused` -- the plan is well formed and the contract says no (a forbidden cross, an area out of scope, a
  breakdown no request serves). It carries the words the agent says, and there is nothing to repair.

One deviation from the design §3.2, written down rather than hidden: a filter takes ONE value per dimension, not a
list. Every declared query takes one value per parameter, so a list would be several requests pretending to be one
reading. Several values are several steps.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.hr_semantic.catalog import Catalog, CatalogError, crosswalk, load

PLAN_VERSION = "1.0"
INTENTS = ("state", "compare", "trend", "anomaly", "cause", "definition")
MAX_STEPS = 4


class PlanError(ValueError):
    """The plan names something that does not exist, or contradicts itself. One repair is allowed."""


class Refused(Exception):
    """The plan is well formed and the contract refuses it. ``words`` is what the agent says, verbatim."""

    def __init__(self, reason: str, words: str):
        super().__init__(reason)
        self.reason = reason
        self.words = words


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


StepId = Annotated[str, Field(pattern=r"^s[1-4]$")]
Ident = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,39}$")]


class Step(_M):
    """One reading of one area. Every field is an identifier the catalogue knows, or nothing."""

    id: StepId
    area: Ident
    metrics: tuple[Ident, ...] = Field(min_length=1, max_length=8)
    breakdown: Ident | None = None
    filters: dict[Ident, str] = Field(default_factory=dict, max_length=6)
    period: str | None = Field(default=None, max_length=24)
    ref: StepId | None = None


class Cross(_M):
    """A cross between areas. ``on`` is the id of a join the crosswalk declares; narrative is the only kind."""

    on: Ident
    areas: tuple[Ident, ...] = Field(min_length=2, max_length=4)
    kind: Literal["narrative"] = "narrative"


class Plan(_M):
    intent: Literal[INTENTS]  # type: ignore[valid-type]
    steps: tuple[Step, ...] = Field(min_length=1, max_length=MAX_STEPS)
    cross: Cross | None = None


def parse(raw: Any) -> Plan:
    """A plan from whatever the model handed over. Any schema failure is a `PlanError` naming the field."""
    try:
        return Plan.model_validate(raw)
    except ValidationError as err:
        bad = "; ".join(".".join(str(x) for x in e["loc"]) + ": " + e["msg"] for e in err.errors()[:4])
        raise PlanError("the plan does not fit the schema -- " + bad) from err


# ---------------------------------------------------------------- against the catalogue
def _area(name: str) -> Catalog:
    cross = crosswalk()
    for x in cross["areas"]["out_of_scope"]:
        if x["area"] == name:
            raise Refused(f"area {name!r} is out of scope", x["answer"])
    if name not in cross["areas"]["in_scope"]:
        raise PlanError(f"unknown area {name!r}: the areas are {sorted(cross['areas']['in_scope'])}")
    try:
        return load(name)
    except CatalogError as err:  # pragma: no cover -- crosswalk() already loads every area in scope
        raise PlanError(f"area {name!r} has no catalogue: {err}") from err


def _applies(f: dict[str, Any], plan: Plan) -> bool:
    """Does this forbidden ask touch the plan at all: both sides of one of its pairs actually read?

    An entry with no `metrics` names an area that has no catalogue (Supply & Demand), so reading the area at all
    is enough. An entry WITH metrics is about a calculation, so it only applies when a metric of each side is read.
    """
    read: dict[str, set[str]] = {}
    for s in plan.steps:
        read.setdefault(s.area, set()).update(s.metrics)
    for a, b in (p for p in f["pairs"] if len(set(p)) == 2):
        if a not in read or b not in read:
            continue
        mets = f.get("metrics")
        if not mets:
            return True
        if read[a] & set(mets.get(a, ())) and read[b] & set(mets.get(b, ())):
            return True
    return False


def forbidden(plan: Plan) -> list[dict[str, Any]]:
    """The forbidden asks this plan touches, in the crosswalk's order. Whether they REFUSE is `_forbidden`'s call."""
    return [f for f in crosswalk()["forbidden"] if _applies(f, plan)]


def _forbidden(plan: Plan) -> None:
    """Refuse, in the crosswalk's own words, the questions it refuses.

    A `forbidden` entry describes a QUESTION, not a pair of areas that may never meet: its own answer offers the
    two figures separately. That distinction is what `metrics` buys. Headcount from HC Plan beside headcount from
    Attrition is a legitimate reading of the declared `by-country` join; the two ATTRITION RATES, which look alike
    and divide by different denominators, are the question that is refused. Banning the pair outright would have
    made five of the six pairs of that join unusable, which is not what the crosswalk says.
    """
    for f in forbidden(plan):
        raise Refused(f"{f['id']}: {f['why']}", f["answer"])


def _check_filters(step: Step, cat: Catalog, qids: set[str]) -> None:
    for dim, value in step.filters.items():
        if dim not in cat.dimensions:
            raise PlanError(f"{step.id}: {cat.area} has no dimension {dim!r}")
        if not str(value).strip():
            raise PlanError(f"{step.id}: filter {dim!r} has no value")
        if not any(dim in cat.filters_of(q) for q in cat.queries):
            raise Refused(
                f"{cat.area} cannot be narrowed by {dim!r}",
                f"No request of {cat.area} accepts a filter by {dim}, so I would have to recompute the figure "
                "myself, and I do not.",
            )
        wanted = set(qids) | ({cat.query_for_breakdown(step.breakdown)} if step.breakdown else set())
        if not any(dim in cat.filters_of(q) for q in wanted if q):
            raise PlanError(
                f"{step.id}: none of the requests this step needs ({sorted(q for q in wanted if q)}) "
                f"accepts a filter by {dim!r}"
            )


def _step(step: Step, cat: Catalog, seen: set[str]) -> None:
    served = set(cat.served_metrics())
    for mid in step.metrics:
        if mid not in cat.metrics:
            raise PlanError(f"{step.id}: {cat.area} has no metric {mid!r}")
        if mid not in served:
            raise PlanError(f"{step.id}: {cat.area}.{mid} is not served: {cat.binding(mid)['internal']}")

    qids = {cat.binding(m)["query"] for m in step.metrics}

    if step.breakdown is not None:
        if step.breakdown not in cat.dimensions:
            raise PlanError(f"{step.id}: {cat.area} has no dimension {step.breakdown!r}")
        if cat.query_for_breakdown(step.breakdown) is None:
            raise Refused(
                f"{cat.area} declares no query broken down by {step.breakdown!r}",
                f"I cannot break {cat.area} down by {step.breakdown}: no request of that area returns it, and I "
                "do not group figures myself.",
            )

    _check_filters(step, cat, qids)

    if step.period is not None:
        allowed: set[str] = set()
        for q in qids:
            p = (cat.queries[q].get("params") or {}).get("period")
            allowed |= set(p.get("values") or ()) if p else set()
        if allowed and step.period not in allowed:
            raise PlanError(f"{step.id}: period {step.period!r} is not one of {sorted(allowed)}")

    if step.ref is not None and step.ref not in seen:
        raise PlanError(f"{step.id}: ref {step.ref!r} is not an earlier step")


def _cross(cross: Cross, areas: list[str]) -> None:
    doc = crosswalk()
    joins = {j["id"]: j for j in doc["joins"]}
    j = joins.get(cross.on)
    if j is None:
        raise Refused(
            f"no join {cross.on!r} is declared",
            "That cross is not one we have checked, so I will not make it. The crosses that hold today are: "
            + ", ".join(sorted(joins))
            + ".",
        )
    unknown = set(cross.areas) - set(j["areas"])
    if unknown:
        excluded = {x["area"]: x["why"] for x in j.get("excluded", [])}
        why = "; ".join(f"{a}: {excluded[a]}" for a in sorted(unknown) if a in excluded)
        raise Refused(
            f"join {cross.on!r} does not hold for {sorted(unknown)}",
            f"I cannot put {', '.join(sorted(unknown))} into that comparison. "
            + (why or "That area is not part of the declared join."),
        )
    missing = set(cross.areas) - set(areas)
    if missing:
        raise PlanError(f"cross names {sorted(missing)}, which no step reads")


def validate(plan: Plan) -> dict[str, Catalog]:
    """Check a plan against the catalogue and the crosswalk; returns the catalogue of each area it reads.

    Order matters. A refusal the contract has already written down beats a schema complaint, because the user gets
    words instead of an error, so the areas and the forbidden pairs are checked before anything else.
    """
    areas = list(dict.fromkeys(s.area for s in plan.steps))
    cats = {a: _area(a) for a in areas}
    _forbidden(plan)
    seen: set[str] = set()
    for step in plan.steps:
        if step.id in seen:
            raise PlanError(f"step id {step.id!r} is used twice")
        _step(step, cats[step.area], seen)
        seen.add(step.id)
    if plan.cross is not None:
        _cross(plan.cross, areas)
    elif len(areas) > 1:
        raise PlanError(f"{sorted(areas)} are read together but the plan declares no cross (ADR-0059 D-3)")
    return cats
