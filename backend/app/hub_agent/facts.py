"""A Fact: one figure, and everything needed to say where it came from (ADR-0059 D-2, design §3.1 step 2).

A Fact is the ONLY thing that may become a number in an answer. It is made here, by the code, out of a response
the engine gave, and it carries its own provenance: which area, which metric of the catalogue, which request with
which parameters, and the cut that request answered for. Nothing else in the agent may invent one -- when the
writer model arrives in etapa 2 it will receive Facts and be forbidden to type a digit.

`display` is the text the answer shows. It is derived from the unit the CATALOGUE declares, never guessed from
the value, so a ratio can never be printed as if it were a count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.cargable.fmt import kusd, num, pct, pp

NO_DATA = "No data"


def show(value: float | None, unit: str) -> str:
    """The text of a figure, by the unit the catalogue declares for its metric."""
    if value is None:
        return NO_DATA
    if unit == "pct":
        return pct(value)
    if unit == "pp":
        return pp(value)
    if unit == "kusd":
        return kusd(value)
    if unit == "fte":
        return num(float(value), 1)
    if unit in ("hours", "positions"):
        return num(float(value), 0)
    return str(value)


@dataclass(frozen=True)
class Call:
    """One request the executor made, as it was made. A failed call is kept: a refusal is an answer too."""

    area: str
    query: str
    path: str
    params: dict[str, str]
    status: int
    detail: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == 200


@dataclass(frozen=True)
class Fact:
    """One figure with its provenance. ``label`` is the row it belongs to, or the selection it describes."""

    id: str
    step: str
    area: str
    metric: str
    label: str
    value: float | None
    unit: str
    display: str
    query: str
    path: str
    params: dict[str, str] = field(default_factory=dict)
    as_of: str | None = None
    #: the engine itself said this figure is an apportionment, not a reading (Attrition with a level chosen)
    estimated: bool = False
    #: the row is below the area's declared minimum base, so it must not be compared (design §3.4, check 5)
    below_materiality: bool = False

    def cite(self) -> str:
        """How this figure is cited: metric, area and the request that produced it."""
        q = ", ".join(f"{k}={v}" for k, v in sorted(self.params.items()))
        return f"{self.area}.{self.metric} = {self.display} ({self.path}{'?' + q if q else ''})"


def as_dict(fact: Fact) -> dict[str, Any]:
    """The Fact as the API serves it (the shape `kit.fact` uses, plus where it came from)."""
    return {
        "id": fact.id,
        "value": fact.value,
        "unit": fact.unit,
        "display": fact.display,
        "label": fact.label,
        "area": fact.area,
        "metric": fact.metric,
        "source": {"query": fact.query, "path": fact.path, "params": fact.params, "as_of": fact.as_of},
        "estimated": fact.estimated,
        "below_materiality": fact.below_materiality,
    }
