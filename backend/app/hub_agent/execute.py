"""The executor: a validated plan in, Facts out (ADR-0059, etapa 1; design §3.1 step 2).

It does one thing and refuses to do anything else. For each step it works out, FROM THE CATALOGUE, which request
serves the metrics asked for, builds that request's parameters from the plan's filters, calls it, and reads the
declared field out of the response. It never adds, averages, converts or rounds a figure, and it never falls back
to a second request when the declared one fails: a failure is recorded and said.

Three rules worth knowing before reading the code:

- **The declared request, or nothing.** A metric reaches its figure through the query its `api` names. There is no
  other route, and a 404 or a 500 becomes a refusal that quotes what the engine itself said.
- **A breakdown reads another query, and the executor checks rather than assumes.** `by_dimension` returns the same
  row fields as `report` in Chargeability, but the catalogue does not promise that. So for a breakdown the field of
  the metric's binding is looked for in the first row, and a metric that is not there is refused by name instead of
  coming back empty.
- **Parameters are filled or the step stops.** A required parameter nobody supplied is a plan error, not a default.
  The one exception, and it is declared rather than invented: the cut is read with the parameter `example` the
  contract itself writes down, because which period you ask for does not change which cut answers.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.hr_semantic.catalog import Catalog
from app.hub_agent.facts import Call, Fact, show
from app.hub_agent.plan import Plan, PlanError, Refused, validate

MAX_ROWS = 12


class Client:  # pragma: no cover -- a protocol, written as a class so the type is nameable
    """What the executor needs: `get(path, params) -> response` with `status_code` and `json()`."""

    def get(self, path: str, params: dict[str, Any]) -> Any: ...


@dataclass(frozen=True)
class Note:
    """Something the answer must say out loud: a refusal, an estimate, a caveat of a join."""

    kind: str  # refusal | estimate | caveat | materiality | coverage
    area: str
    text: str


@dataclass
class Outcome:
    """Everything one turn produced: the facts, the calls behind them, the cut of each area and what must be said."""

    facts: list[Fact] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    cuts: dict[str, dict[str, Any]] = field(default_factory=dict)
    notes: list[Note] = field(default_factory=list)

    def by_step(self, step: str) -> list[Fact]:
        return [f for f in self.facts if f.step == step]

    @property
    def values(self) -> dict[str, Fact]:
        return {f.id: f for f in self.facts}


def dig(body: Any, path: str) -> Any:
    """Walk a dotted path; `"."` and `""` are the body itself. Raises KeyError naming the step that failed."""
    cur = body
    for part in (p for p in str(path).split(".") if p and p != "."):
        if not isinstance(cur, dict) or part not in cur:
            raise KeyError(part)
        cur = cur[part]
    return cur


class Executor:
    """Runs plans. Hold one per request; it keeps nothing between turns."""

    def __init__(self, client: Client, max_rows: int = MAX_ROWS):
        self.client = client
        self.max_rows = max_rows

    # ------------------------------------------------------------ calling
    def _call(self, out: Outcome, area: str, cat: Catalog, qid: str, params: dict[str, str]) -> Any | None:
        q = cat.queries[qid]
        res = self.client.get(q["path"], params=params)
        if res.status_code != 200:
            try:
                detail = res.json().get("detail")
            except Exception:  # noqa: BLE001 -- any unparseable body is still a refusal we must report
                detail = None
            detail = str(detail or getattr(res, "text", ""))[:300]
            out.calls.append(Call(area, qid, q["path"], params, res.status_code, detail))
            out.notes.append(
                Note(
                    "refusal",
                    area,
                    f"{area}: {q['path']} answered {res.status_code} -- {detail or 'no detail'}",
                )
            )
            return None
        out.calls.append(Call(area, qid, q["path"], params, 200))
        return res.json()

    def _cut(self, out: Outcome, cat: Catalog, period: str | None) -> None:
        """The cut of an area, read from the query the contract names for it. Once per area per turn."""
        if cat.area in out.cuts:
            return
        ao = cat.as_of
        qid = ao["query"]
        params = self._required(cat, qid, period, {})
        body = self._call(out, cat.area, cat, qid, params)
        value = None
        if body is not None:
            try:
                value = dig(body, ao["field"])
            except KeyError:
                out.notes.append(
                    Note(
                        "refusal",
                        cat.area,
                        f"{cat.area}: the cut did not come back from {cat.queries[qid]['path']}",
                    )
                )
        out.cuts[cat.area] = {"as_of": value, "grain": ao["grain"], "text": ao["text"], "query": qid}

    def _required(self, cat: Catalog, qid: str, period: str | None, given: dict[str, str]) -> dict[str, str]:
        """Fill the required parameters of a query. `period` comes from the plan; the rest must already be given."""
        params = dict(given)
        for pid, p in (cat.queries[qid].get("params") or {}).items():
            if not p.get("required") or pid in params:
                continue
            if pid == "period":
                # the contract's own example when the plan said nothing: the cut does not depend on the period
                params[pid] = period or str(p["example"])
            elif "example" in p and period is None and qid == cat.as_of["query"]:
                params[pid] = str(p["example"])
            else:
                raise PlanError(f"{cat.area}.{qid}: required parameter {pid!r} was not supplied by the plan")
        return params

    # ------------------------------------------------------------ reading
    def _rows(self, body: Any, cat: Catalog, qid: str) -> list[tuple[str, Any]]:
        """(label, sample) of each row of a rows-shaped query, down to `max_rows`."""
        kind, path, under = cat.locus(qid)
        at = dig(body, path)
        if kind == "object":
            return [("", at)]
        if not isinstance(at, list):
            raise KeyError(path)
        out = []
        for row in at[: self.max_rows]:
            sample = dig(row, under) if under else row
            out.append((str(row.get("label", "")), sample))
        return out

    def _materiality(self, cat: Catalog, sample: Any) -> bool:
        """True when this row is below the area's declared minimum base, so it must not be compared."""
        mat = cat.materiality()
        base, minimum = mat.get("base_metric"), mat.get("min_base")
        if minimum is None or base not in cat.metrics or "internal" in cat.binding(base):
            return False
        try:
            value = dig(sample, cat.binding(base)["field"])
        except KeyError:
            return False
        return isinstance(value, int | float) and float(value) < float(minimum)

    # ------------------------------------------------------------ one step
    def _group(self, cat: Catalog, step: Any) -> list[tuple[str, dict[str, str], list[str]]]:
        """(query, extra parameters, metrics): the calls this step needs, one per query and set of `with`."""
        groups: dict[tuple[str, tuple[tuple[str, str], ...]], list[str]] = {}
        for mid in step.metrics:
            api = cat.binding(mid)
            with_ = tuple(sorted((k, str(v)) for k, v in (api.get("with") or {}).items()))
            qid = api["query"]
            if step.breakdown is not None:
                qid = cat.query_for_breakdown(step.breakdown) or qid
            groups.setdefault((qid, with_), []).append(mid)
        return [(qid, dict(with_), mids) for (qid, with_), mids in groups.items()]

    def _step(self, out: Outcome, plan: Plan, cat: Catalog, step: Any, counter: list[int]) -> None:
        for qid, with_, mids in self._group(cat, step):
            q = cat.queries[qid]
            declared = set((q.get("params") or {}).keys())
            missing = set(with_) - declared
            if missing:
                out.notes.append(
                    Note(
                        "refusal",
                        cat.area,
                        f"{cat.area}: {', '.join(sorted(mids))} needs {sorted(missing)}, which "
                        f"{q['path']} does not accept, so that reading is not available broken down.",
                    )
                )
                continue

            params: dict[str, str] = dict(with_)
            filters = cat.filters_of(qid)
            for dim, value in step.filters.items():
                if dim in filters:
                    params[filters[dim]] = value
            if step.breakdown is not None:
                param, value = cat.breakdowns_of(qid).get(step.breakdown, ("", ""))
                if param:
                    params[param] = value
            params = self._required(cat, qid, step.period, params)

            body = self._call(out, cat.area, cat, qid, params)
            if body is None:
                continue

            try:
                rows = self._rows(body, cat, qid)
            except KeyError as err:
                out.notes.append(
                    Note("refusal", cat.area, f"{cat.area}: {q['path']} returned no {err.args[0]!r}")
                )
                continue
            if not rows:
                out.notes.append(
                    Note(
                        "coverage",
                        cat.area,
                        f"{cat.area}: {q['path']} came back with no rows for this selection.",
                    )
                )
                continue

            as_of = out.cuts.get(cat.area, {}).get("as_of")
            for label, sample in rows:
                estimated = bool(isinstance(sample, dict) and sample.get("estimated"))
                below = self._materiality(cat, sample)
                for mid in mids:
                    api = cat.binding(mid)
                    at = api.get("at")
                    target = sample
                    if at:
                        try:
                            target = dig(body, at)
                        except KeyError:
                            target = None
                    try:
                        value = dig(target, api["field"]) if target is not None else None
                    except KeyError:
                        out.notes.append(
                            Note(
                                "refusal",
                                cat.area,
                                f"{cat.area}.{mid} does not come back from {q['path']}: the catalogue binds it to "
                                f"{api['query']}, and this reading needed {qid}.",
                            )
                        )
                        break
                    counter[0] += 1
                    unit = str(cat.metrics[mid]["unit"])
                    num = float(value) if isinstance(value, int | float) else None
                    out.facts.append(
                        Fact(
                            id=f"f{counter[0]}",
                            step=step.id,
                            area=cat.area,
                            metric=mid,
                            label=label,
                            value=num,
                            unit=unit,
                            display=show(num, unit),
                            query=qid,
                            path=q["path"],
                            params=params,
                            as_of=as_of,
                            estimated=estimated,
                            below_materiality=below and unit in ("pct", "pp"),
                        )
                    )

    # ------------------------------------------------------------ the turn
    def run(self, plan: Plan) -> Outcome:
        """Validate the plan, read every step, and return the facts with everything the answer must declare.

        A `Refused` from validation is not caught here: it carries the words the contract wrote and the caller
        turns it straight into the answer.
        """
        cats = validate(plan)
        out = Outcome()
        for step in plan.steps:
            cat = cats[step.area]
            self._cut(out, cat, step.period)
            self._step(out, plan, cat, step, [len(out.facts)])
        self._declare(out, plan, cats)
        return out

    def _declare(self, out: Outcome, plan: Plan, cats: dict[str, Catalog]) -> None:
        """The limits this turn has to carry: estimates, materiality, the caveats of the join it used."""
        for area in sorted({f.area for f in out.facts if f.estimated}):
            out.notes.append(
                Note(
                    "estimate",
                    area,
                    f"{area}: the engine marked these figures an apportionment, not a reading.",
                )
            )
        for area in sorted({f.area for f in out.facts if f.below_materiality}):
            out.notes.append(Note("materiality", area, cats[area].materiality()["text"]))
        if plan.cross is not None:
            from app.hr_semantic.catalog import crosswalk

            join = next(j for j in crosswalk()["joins"] if j["id"] == plan.cross.on)
            for caveat in join["caveats"]:
                out.notes.append(Note("caveat", ", ".join(plan.cross.areas), str(caveat)))


__all__ = ["Client", "Executor", "Note", "Outcome", "PlanError", "Refused", "dig"]
