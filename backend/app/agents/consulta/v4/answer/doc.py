"""`AnswerDoc` (design §7.1) and the facts it may show (§5.7), as pydantic models; plus the assembly of a
constructor's `OutputDoc` into one.

`AnswerDoc` has EXACTLY the fields of §7.1. Everything else a constructor produces and the renderer needs (the
bodies of the chosen components, the labels the sentence slots point at) travels next to it in `BuiltAnswer`, never
inside it, so rendering stays a pure function of (AnswerDoc, labels, component data) and the doc stays the object the
verifier and the caches reason about.

A `Fact` is the only way a figure reaches the answer: `display` is the string the renderer quotes, `provenance` says
which requests made it (VC-01 rejects a number with no fact or a fact with no requests) and `formula` which
executable measure (or derivation) it is. Same schema as `analysis.contracts.Fact` plus the §5.7 provenance fields.

The template catalog (`answer/templates.py`, another part) is injected as two callables, `line` and `choose`, so
this module has no import-time dependency on it and tests can run the assembly with the real catalog or a stub.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.7, §7.1; VC-01, VC-09
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.analysis.contracts import ComponentChoice, Finding


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Provenance(_M):
    """§5.7: the requests behind a figure. `request_hashes[i]` entered with sign `term_signs[i]` (inclusion-exclusion)."""

    load_id: str
    request_hashes: tuple[str, ...] = ()
    term_signs: tuple[int, ...] = ()
    row_types: tuple[str, ...] = ()
    n_rows: int = 0


class Fact(_M):
    id: str
    label: str  # business words (fenced: data labels are untrusted)
    path: str  # "Revenue | Sub-CG=LS" / "Revenue | por Sub-CG | LS"
    metric: str
    value: float | None  # display-scaled (ratio x100 -> %, pp x100): the number the user reads
    unit: str  # k$ | k€ | % | pp | pb | x | meses | count | text
    display: str  # the ONLY way a figure may be quoted
    provenance: Provenance
    formula: str | None = None  # executable measure, or the derivation of a derived figure
    flags: tuple[
        str, ...
    ] = ()  # ("n/s",): the value is kept and marked, never dropped (§5.3 step 2); the verifier reads it


class Sentence(_M):
    template: str  # id in templates.es.yaml
    slots: dict[str, str]  # slot -> fact_id | label_id | fixed catalog text


class AnswerDoc(_M):
    understood: (
        str  # "He entendido: Revenue frente a plan (k$ y %) de Cliente AIRBUS en todos los Sub-CG · Sep FY27"
    )
    headline: Sentence
    body: tuple[Sentence, ...]  # fixed order per output
    assumptions: tuple[str, ...]  # "Asumo …" (CL-4 / CL-5)
    caveats: tuple[str, ...]  # small accounts, n/s, materiality, dominant node, near reading
    components: tuple[ComponentChoice, ...]
    footer: str  # perimeter_text: "*Perímetro: …*"
    facts: tuple[Fact, ...]  # the only figures that may be shown


# ---------------------------------------------------------------- what a constructor returns (§5.4 OutputDoc)
class Note(_M):
    """A one-line assumption / exclusion / caveat: a template id and its slots (fact ids resolved at assembly)."""

    template: str
    slots: dict[str, str] = Field(default_factory=dict)


class VisualRequest(_M):
    """What the visual policy (§7.3) needs to pick the components: the output and how many points it would draw."""

    output: str
    n_points: int = 0
    n_groups: int = 0
    shares: bool = True
    meta_source: str | None = None


class OutputDoc(_M):
    """`OutputDoc{facts[], findings[], data}` of §5.4, with the sentences already built from templates + fact ids."""

    output: str
    headline: Sentence
    body: tuple[Sentence, ...] = ()
    notes: tuple[Note, ...] = ()  # exclusions / caveats, in display order
    facts: tuple[Fact, ...] = ()
    findings: tuple[Finding, ...] = ()
    data: dict[str, Any] = Field(
        default_factory=dict
    )  # component bodies by type ("kpi" | "chart" | "table"), identities
    labels: dict[str, str] = Field(
        default_factory=dict
    )  # label id -> text (data labels the sentences point at)
    visual: VisualRequest | None = None
    perimeter_text: str = ""
    understood: str = ""  # default "He entendido: …"; the pipeline may override with qpl/describe.py
    # the components the user ASKED for (answer/presentation.py, ADR-0043): {rule, type, kind, reason, data_key}; empty =
    # the visual policy (§7.3) chooses
    presentation: tuple[dict[str, Any], ...] = ()


class BuiltAnswer(_M):
    """An `AnswerDoc` and what the renderer needs next to it."""

    doc: AnswerDoc
    labels: dict[str, str]
    component_data: dict[str, Any]  # ComponentChoice.id -> body (figures are fact ids)


LineFn = Callable[..., str]
ChooseFn = Callable[..., list[dict[str, Any]]]


def _default_line() -> LineFn:
    from app.agents.consulta.v4.answer.templates import line

    return line


def _default_choose() -> ChooseFn:
    from app.agents.consulta.v4.answer.templates import choose_components

    return choose_components


def build_answer_doc(
    od: OutputDoc,
    *,
    understood: str | None = None,
    assumptions: Sequence[str] = (),
    footer: str | None = None,
    period_label: str | None = None,
    line: LineFn | None = None,
    choose: ChooseFn | None = None,
) -> BuiltAnswer:
    """`OutputDoc` -> `AnswerDoc` (+ labels + component bodies). Pure: same input, same bytes."""
    line = line or _default_line()
    choose = choose or _default_choose()
    display = {f.id: f.display for f in od.facts}

    def fill(n: Note) -> str:
        slots = {k: (display[v] if v in display else v) for k, v in n.slots.items()}
        return line(n.template, **slots)

    caveats = tuple(fill(n) for n in od.notes)
    if {"k$", "k€"} <= {f.unit for f in od.facts} and not any(
        "sin convertir" in s for s in (*assumptions, *caveats)
    ):  # ISSUE-087: a k€ figure (last year) beside k$ amounts always says it is not converted, on every path
        caveats += (line("note.k_eur_unconverted"),)
    scope = od.perimeter_text + (f" · {period_label} (mes)" if period_label and od.perimeter_text else "")
    foot = footer if footer is not None else (_footer(line, scope) if scope else "")
    comps: list[ComponentChoice] = []
    cdata: dict[str, Any] = {}
    if od.visual is not None:
        chosen = list(od.presentation) or choose(od.visual.output, **_visual_kwargs(od.visual))
        for i, c in enumerate(chosen, 1):
            cid = f"c{i}"
            comps.append(
                ComponentChoice(
                    id=cid,
                    type=c["type"],
                    kind=c.get("kind"),
                    title=_title(od, c),
                    reason=c["reason"],
                    rule=c["rule"],
                )
            )
            cdata[cid] = od.data.get(c.get("data_key") or c["type"], {})
    doc = AnswerDoc(
        understood=understood if understood is not None else od.understood,
        headline=od.headline,
        body=od.body,
        assumptions=tuple(assumptions),
        caveats=caveats,
        components=tuple(comps),
        footer=foot,
        facts=od.facts,
    )
    return BuiltAnswer(doc=doc, labels=dict(od.labels), component_data=cdata)


def _visual_kwargs(v: VisualRequest) -> dict[str, Any]:
    kw: dict[str, Any] = {"n_points": v.n_points, "n_groups": v.n_groups, "shares": v.shares}
    if v.meta_source:
        kw["meta_source"] = v.meta_source
    return kw


def _footer(line: LineFn, scope: str) -> str:
    return line("footer.perimeter", perimetro=scope)


def _title(od: OutputDoc, c: Mapping[str, Any]) -> str:
    return str(od.data.get("title") or od.output)
