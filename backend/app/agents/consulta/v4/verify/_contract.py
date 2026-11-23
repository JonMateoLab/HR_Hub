"""What the verifier reads from its neighbours: the real `AnswerDoc` / step view, plus `Rendered` and `Range` (design 18 §5.7, §7.1, §8.2).

It started as minimal Protocols because the answer layer and the executor were built in parallel; at the final
integration they became aliases of the real models (`answer.doc`, `outputs.view`). What stays defined here is what
no other module owns: `Rendered` (the render of an `AnswerDoc`: `answer_md` + component payloads) and `Range` /
`RangeProvider` (sibling ranges of the load for VC-11).

`StepView.data` carries what each identity of VC-06 reads (engine values, no display text):
  puente        {"start", "steps": [..], "end"}
  composicion   {"rows": [..], "rest": float, "total": float}
  contribucion  {"contributions": [{"label", "c", "realized": bool}], "delta"}
  conteo        {"listed": int, "recount": int}
  comparar      {"matrix": {side_label: {measure_key: fact_id | None}}}

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.7, §7.1, §8.2; ADR-0038
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agents.consulta.v4.answer.doc import AnswerDoc, Fact, Provenance, Sentence
from app.agents.consulta.v4.outputs.view import ExcludedView, ExecView, RowView, StepView
from app.analysis.contracts import ComponentChoice

# The verifier reads the REAL models (reconciled at the final integration): `Fact` / `AnswerDoc` from `answer/doc.py`
# and the per-step view the executor result + `OutputDoc` are joined into (`outputs/view.py`). The `*P` names stay as
# aliases so `checks.py` and the verifier tests read the same as before; nothing here is a Protocol any more.
ProvenanceP = Provenance
FactP = Fact
SentenceP = Sentence
ComponentChoiceP = ComponentChoice
AnswerDocP = AnswerDoc
RowP = RowView
ExcludedP = ExcludedView
StepResultP = StepView
ExecResultP = ExecView


@dataclass(frozen=True)
class Rendered:
    """The render of an `AnswerDoc` (§7.1): the markdown the user reads and the payload of each component it embeds."""

    answer_md: str
    components: Mapping[str, Any] = field(default_factory=dict)  # component id -> JSON payload


@dataclass(frozen=True)
class Range:
    """Observed range of a measure among its siblings of the same level in the load (§8.2 VC-11), in the DISPLAY scale
    of the facts. `n` is the number of siblings (the "base" quoted in the annotation)."""

    lo: float
    hi: float
    p01: float
    p99: float
    n: int


class RangeProvider(Protocol):
    """Reads ranges from the load. ASSUMED signature; `None` = no siblings to compare with (no annotation)."""

    def range_of(self, measure: str, level: Sequence[str]) -> Range | None: ...
