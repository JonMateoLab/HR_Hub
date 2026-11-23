"""The answers that carry no engine figure (design 18 §9, P4 minimum): honest-no, clarification, refusal, definition and
the meta sources v3 does not build yet. Every one is an `OutputDoc` made of template ids + slots, so it goes through the
same `build_answer_doc` -> `render_answer` -> `verify` chain as a data answer and the text is fixed, never improvised.

What each is allowed to say:
  - `sin_fuente`   only what the catalog proves (HN-1 topic, HN-2 period, HN-3 comparison, HN-4 unknown entity, HN-6 unit):
                   the answer carries the rule id that produced it (`TextAnswer.rule`), which VC-08 reads (HN-7).
  - `aclarar`      one question and at most 3 options, each a bound `Query` stored in `state.pending` (CL-1…CL-3, CL-8).
  - refusal        the fixed RF text of `policies.yaml`.
  - `definicion`   the glossary answer or the KPI formula of the catalog, no figures.
  - meta           «aún no disponible en v3»: outcome `unavailable`, never a fake «no hay».

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §9.1-§9.3, §7.2, §8.6; ADR-0038 (D-V3-7, D-V3-8)
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.agents.consulta.v4.answer.doc import OutputDoc, Sentence
from app.agents.consulta.v4.outputs.base import Labels
from app.agents.consulta.v4.policy import policies as P
from app.agents.consulta.v4.policy.rules import missing_combos
from app.agents.consulta.v4.qpl.bind import _atom as binding_perimeter
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import (
    Axis,
    ClarifySpec,
    MeasureSpec,
    NoSource,
    Order,
    PAll,
    Perimeter,
    Query,
    Step,
    Vs,
)
from app.agents.consulta.v4.resolve.mentions import Mention, MentionTable, Unknown

log = logging.getLogger(__name__)

CLIENT_DIM = "Master Client Level 1 Name"
LENSES = ("cg-lead", "top-clients", "clusters", "mid-market", "responsable")


@dataclass(frozen=True)
class ClarifyOption:
    id: str
    label: str
    query: Query


@dataclass(frozen=True)
class TextAnswer:
    """A figure-free answer: its `OutputDoc`, the outcome it ends in and the policy rule that produced it."""

    od: OutputDoc
    outcome: str  # honest_no | clarify | verified (a definition) | refused | unavailable
    rule: str | None = None  # HN-n | RF-n | CL-n
    options: tuple[ClarifyOption, ...] = ()
    slot: str | None = None


def _doc(
    output: str, headline: Sentence, body: Sequence[Sentence] = (), labels: Mapping[str, str] | None = None
) -> OutputDoc:
    return OutputDoc(output=output, headline=headline, body=tuple(body), labels=dict(labels or {}))


# ---------------------------------------------------------------- refusal (§9.3)
def refusal_answer(rule_id: str, message: str, offer: str) -> TextAnswer:
    body = [Sentence(template="refusal.offer", slots={"texto": offer})] if offer else []
    od = _doc("refusal", Sentence(template="refusal.message", slots={"texto": message}), body)
    return TextAnswer(od, "refused", rule_id)


# ---------------------------------------------------------------- honest-no (§9.1)
def unknown_entity_answer(unknowns: Sequence[Unknown]) -> TextAnswer:
    """HN-4: «No encuentro {tipo} llamado "{texto}"» with the closest names, NEVER «este extracto no incluye ese dato»."""
    cfg = P.honest_no()
    u = unknowns[0]
    lab = Labels()
    tipo = cfg["entity_types"].get(u.hint, "una entidad")
    if getattr(u, "kind", None):  # «bloque ZZ»: the noun the user used («No encuentro un bloque llamado «ZZ»»)
        tipo = f"un {u.kind}"
    body: list[Sentence] = []
    near = [n.label for n in u.near][: int(cfg.get("max_near", 3))]
    if near:
        body.append(Sentence(template="sin_fuente.near", slots={"cercanas": lab.add("; ".join(near))}))
    head = Sentence(template="sin_fuente.entity", slots={"tipo": tipo, "nombre": lab.add(u.text)})
    return TextAnswer(_doc("sin_fuente", head, body, lab.map), "honest_no", "HN-4")


def sin_fuente_answer(
    step: Step, cat: Catalog, no_source: Mapping[str, str], period_label: str, metric_label: str | None = None
) -> TextAnswer:
    """The answer of a `sin_fuente` step the validator (QV-22) already proved; the rule id follows the reason."""
    ns = step.no_source or NoSource(reason="topic")
    cfg = P.honest_no()
    alt: Sentence | None = None
    if ns.reason == "topic":
        text, rule = no_source.get(ns.topic or "", "Sin fuente para este tema."), "HN-1"
    elif ns.reason == "period":
        asked = step.time.asked or "ese periodo"
        text, rule = cfg["period"].format(asked=asked, period_label=period_label), "HN-2"
    elif ns.reason == "measure_combo":
        reasons, alts = [], []
        for m in missing_combos(step.measures, cat):  # HN-3: the predicate lives in policy/rules.py
            reasons.append(
                cat.comparison_no_source(m.key)
                or cfg["combo_default"].format(
                    medida=m.key, base="plan" if m.vs.base == "plan" else "año pasado"
                )
            )
            alts.append(cfg["alternative"].format(medida=m.key))
        text = cfg["combo"].format(
            motivo=" ".join(dict.fromkeys(reasons)) or "esa combinación no existe en Book1."
        )
        rule = "HN-3"
        if alts:
            alt = Sentence(template="sin_fuente.alt", slots={"alternativa": " y ".join(dict.fromkeys(alts))})
    else:  # metric / unit: a column without a documented unit (HN-6)
        text = cfg["metric_default"].format(
            motivo=metric_label or "la unidad de esa columna no está documentada."
        )
        rule = "HN-6"
    od = _doc(
        "sin_fuente", Sentence(template="sin_fuente.headline", slots={"texto": text}), [alt] if alt else []
    )
    return TextAnswer(od, "honest_no", rule)


# ---------------------------------------------------------------- definition (catalog text, no figures)
def definition_answer(term: str, cat: Catalog, glossary: Mapping[str, Any]) -> TextAnswer | None:
    """The glossary answer of `term`, or the formula of a KPI; None when the catalog has neither (the caller asks)."""
    from app.agents.consulta.semantic import fold

    # a metric's own definition is the glossary entry named «<metric> (definición)» (B2B, Backlog Months): a glossary
    # term spelled like the metric would be read as a second reading of the word and break the single-metric lookup
    g = (
        glossary.get(term)
        or glossary.get(f"{term} (definición)")
        or next((x for k, x in glossary.items() if fold(k) == fold(term)), None)
    )
    if g is not None:
        text = g.answer
    elif term in cat.kpi_formulas:
        text = f"{term} se calcula así: {cat.kpi_formulas[term]}."
    elif fold(term) == "bps":
        text = "bps son puntos básicos: una centésima de punto porcentual. Es una unidad de diferencia entre porcentajes, no un importe."
    else:
        return None
    return TextAnswer(
        _doc("definicion", Sentence(template="definicion.headline", slots={"texto": text})), "verified"
    )


def definitions_answer(terms: Sequence[str], cat: Catalog, glossary: Mapping[str, Any]) -> TextAnswer | None:
    """«Diferencia entre X y Y»: each term's own definition, in the order asked, no figures (hold-out WHY). None if one has none."""
    parts = [definition_answer(x, cat, glossary) for x in terms]
    if any(p is None for p in parts):
        return None
    texts = [p.od.headline.slots["texto"] for p in parts if p is not None]
    labelled = [f"{x}: {tx}" for x, tx in zip(terms, texts, strict=True)]
    head = Sentence(template="definicion.headline", slots={"texto": labelled[0]})
    body = [Sentence(template="definicion.also", slots={"texto": tx}) for tx in labelled[1:]]
    return TextAnswer(_doc("definicion", head, body), "verified")


# ---------------------------------------------------------------- meta sources (P4)
def meta_answer(
    step: Step, data: Any, cat: Catalog, *, load_id: str, period_label: str | None, focus: Query | None = None
) -> TextAnswer:
    """A meta step answered from the engine functions behind the portal pages (`v3/meta/sources.py`); the figures are
    facts with the request that produced them, so VC-01 verifies them like any other answer. A perimeter the portal
    functions cannot be scoped to is said («unavailable», never a wider perimeter passed off as the asked one)."""
    from app.agents.consulta.v4.meta.scope import scope_of, side_scopes
    from app.agents.consulta.v4.meta.sources import MetaError, MetaSources
    from app.agents.consulta.v4.outputs.meta import build_meta, build_meta_sides

    spec = step.meta
    if spec is None:
        return meta_unavailable_answer("alerts")
    scope = scope_of(step.perimeter, cat)
    if not scope.supported and spec.source in ("alerts", "missing_rev_tracking", "owners"):
        sides = side_scopes(
            step.perimeter, cat
        )  # «de cada uno» over a comparison: one scope per side, shown together
        if sides is not None:
            try:
                mds = [
                    MetaSources(data).read(
                        spec.source, sc, severity=spec.severity, rule=spec.rule, lens=spec.lens, sheet=spec.sheet,
                        focus=focus, cat=cat, limit=step.limit,
                    )
                    for sc in sides
                ]  # fmt: skip
                return TextAnswer(build_meta_sides(mds, load_id, period_label), "verified", mds[0].rule)
            except (
                MetaError,
                ValueError,
            ) as e:  # a side with no figures (owners): said, never half an answer
                log.warning("per-side meta answer not built (%s): %s", spec.source, e, exc_info=True)
        return meta_unavailable_answer(spec.source, P.unavailable()["meta_scope"])
    try:
        md = MetaSources(data).read(
            spec.source, scope, severity=spec.severity, rule=spec.rule, lens=spec.lens, sheet=spec.sheet,
            focus=focus, cat=cat, limit=step.limit,
        )  # fmt: skip
    except MetaError as e:
        return meta_unavailable_answer(spec.source, str(e))
    return TextAnswer(build_meta(md, load_id, period_label), "verified", md.rule)


def acciones_answer(
    step: Step, data: Any, cat: Catalog, *, load_id: str, period_label: str | None
) -> TextAnswer:
    """`acciones` of a perimeter (a block, a Sub-CG, a client or the whole close): the engine's own to-do list."""
    from app.agents.consulta.v4.meta.scope import scope_of
    from app.agents.consulta.v4.meta.sources import MetaError, MetaSources
    from app.agents.consulta.v4.outputs.acciones import build_acciones

    try:
        md = MetaSources(data).read("acciones", scope_of(step.perimeter, cat), limit=step.limit)
    except MetaError as e:
        return meta_unavailable_answer("acciones", str(e))
    return TextAnswer(build_acciones(md, load_id, period_label), "verified", None)


def meta_unavailable_answer(source: str, reason: str | None = None) -> TextAnswer:
    cfg = P.unavailable()
    names = {
        "alerts": "las alertas", "alert_rules": "las reglas de alerta", "reconciliation": "el cuadre con el PRD",
        "data_quality": "la calidad del dato", "provenance": "la procedencia de una cifra", "load": "la carga",
        "missing_rev_tracking": "el seguimiento de Missing Rev", "owners": "el responsable", "headline": "el resumen de KPI", "acciones": "las acciones de la semana",
    }  # fmt: skip
    head = Sentence(
        template="unavailable.headline", slots={"texto": cfg["meta"].format(fuente=names.get(source, source))}
    )
    body = [Sentence(template="unavailable.alt", slots={"texto": reason or cfg["meta_alt"]})]
    return TextAnswer(_doc("meta", head, body), "unavailable", "UN-META")


# ---------------------------------------------------------------- clarification (§9.2)
def _slug(s: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_") or "opcion"


def _m(key: str, vs: tuple[str, str] | None = None) -> MeasureSpec:
    return MeasureSpec(key=key, vs=Vs(base=vs[0], form=vs[1]) if vs else None)  # type: ignore[arg-type]


def overview_query(cat: Catalog, perimeter: Perimeter | None = None) -> Query:
    """`OVERVIEW_METRICS` of v2 (Revenue, B/(W) Plan, Sales, CCI%) over a perimeter."""
    ms = (_m("Revenue"), _m("Revenue", ("plan", "abs")), _m("Sales"), _m("CCI%"))
    return Query(steps=(Step(id="s1", output="valor", measures=ms, perimeter=perimeter or PAll()),))


def lens_from(context: Mapping[str, Any] | None, state_lens: Mapping[str, str] | None = None) -> str | None:
    """The lens the portal was in when the question was asked (context `lens`), when it is one we know."""
    for src in (context or {}, state_lens or {}):
        lens = src.get("lens") if hasattr(src, "get") else None
        if lens in LENSES:
            return str(lens)
    return None


def _ranking(measure: MeasureSpec, axis: Axis, direction: str, extra: Sequence[MeasureSpec] = ()) -> Query:
    st = Step(id="s1", output="ranking", measures=(measure, *extra), group_by=(axis,),
              order=Order(by=measure, dir=direction), limit=5)  # type: ignore[arg-type]  # fmt: skip
    return Query(steps=(st,))


def _opts(*pairs: tuple[str, str, Query]) -> tuple[ClarifyOption, ...]:
    return tuple(ClarifyOption(i, lab, q) for i, lab, q in pairs)


def output_options(cat: Catalog) -> tuple[ClarifyOption, ...]:
    """CL-2 without a lens: the closing summary, the deviations by Sub-CG, the worst clients vs plan."""
    t = P.clarify()["options"]
    plan = _m("Revenue", ("plan", "abs"))
    return _opts(
        ("resumen", t["overview"], overview_query(cat)),
        ("desviaciones", t["deviations"], _ranking(plan, Axis(kind="dim", name="Sub-CG"), "asc")),
        ("clientes", t["worst_clients"], _ranking(plan, Axis(kind="dim", name=CLIENT_DIM), "asc")),
    )


def metric_options(cat: Catalog) -> tuple[ClarifyOption, ...]:
    """CL-3 («el mejor cliente»): Revenue, margin (CCI%) or growth (Rev GILC%), each a ranking of clients."""
    t = P.clarify()["options"]
    c = Axis(kind="dim", name=CLIENT_DIM)
    out = [("revenue", t["by_revenue"], _ranking(_m("Revenue"), c, "desc"))]
    if cat.has_measure("CCI%"):
        out.append(("margen", t["by_margin"], _ranking(_m("CCI%"), c, "desc", (_m("Revenue"),))))
    if cat.has_measure("Rev GILC%"):
        out.append(("crecimiento", t["by_growth"], _ranking(_m("Rev GILC%"), c, "desc", (_m("Revenue"),))))
    return _opts(*out)


def reading_options(m: Mention, with_plan: bool = False) -> tuple[ClarifyOption, ...]:
    """CL-1: one option per primary reading of the ambiguous mention, each the question answered under that reading."""
    out: list[tuple[str, str, Query]] = []
    for r in m.candidates:
        if r.fallback or len(out) >= int(P.clarify().get("max_options", 3)):
            continue
        per = binding_perimeter(r.binding)
        if per is None:
            continue
        ms = (_m("Revenue"), _m("Revenue", ("plan", "abs"))) if with_plan else (_m("Revenue"),)
        q = Query(steps=(Step(id="s1", output="valor", measures=ms, perimeter=per),))
        out.append((_slug(r.label), r.label, q))
    return _opts(*out)


def clarify_answer(
    slot: str, options: Sequence[ClarifyOption], *, question: str | None = None, rule: str = "CL-2",
    limit: int | None = None,
) -> TextAnswer:
    cfg = P.clarify()
    pregunta = question or cfg["questions"].get(slot, cfg["questions"]["output"])
    opts = tuple(options)[: limit or int(cfg.get("max_options", 3))]
    body = [Sentence(template="aclarar.option", slots={"label": o.label}) for o in opts]
    if "¿" in pregunta or pregunta.rstrip().endswith(("?", ":", ".")):  # worded in full by the code («¿…?», «Por X, ¿…?», «…:»): never wrap it twice
        head = Sentence(template="aclarar.text", slots={"texto": pregunta})
    else:
        head = Sentence(template="aclarar.headline", slots={"pregunta": pregunta})
    od = _doc("aclarar", head, body)
    return TextAnswer(od, "clarify", rule, opts, slot)


def unit_choice_answer(measure: str, perimeter: Perimeter, cat: Catalog) -> TextAnswer | None:
    """RF-4 on a CONVERSION request («revenue de X en k€»): k€ does not exist for a k$ measure (no exchange rate in
    Book1), so the user is asked which of the two figures that DO exist they want: the measure in k$, or its Restated
    in k€ (never a conversion). None when the measure has no Restated: the plain refusal stands."""
    cfg = P.clarify()["unit_choice"]
    restated = f"{measure} Restated"
    if cat.measure_unit(measure) != "k$" or cat.measure_unit(restated) != "k€":
        return None
    opts = _opts(
        ("k_usd", cfg["in_dollars"].format(medida=measure), Query(steps=(Step(id="s1", output="valor", measures=(_m(measure),), perimeter=perimeter),))),
        ("k_eur", cfg["in_euros"].format(medida=measure), Query(steps=(Step(id="s1", output="valor", measures=(_m(restated),), perimeter=perimeter),))),
    )  # fmt: skip
    return clarify_answer("metric", opts, question=cfg["question"].format(medida=measure), rule="RF-4")


def bare_follow_up_answer(text: str, options: Sequence[ClarifyOption]) -> TextAnswer:
    """«¿Y el año pasado?» as the FIRST turn: it refers to an answer that does not exist, so it is asked about (S259, S267)."""
    opts = tuple(options)[: int(P.clarify().get("max_options", 3))]
    body = [Sentence(template="aclarar.option", slots={"label": o.label}) for o in opts]
    od = _doc("aclarar", Sentence(template="aclarar.text", slots={"texto": text}), body)
    return TextAnswer(od, "clarify", "CL-8", opts, "output")


def clarify_for(step: Step, table: MentionTable | None, cat: Catalog, with_plan: bool = False) -> TextAnswer:
    """The `aclarar` step the translator planned, with the options the CODE builds (the LLM only names the slot)."""
    spec = step.clarify or ClarifySpec(slot="output")
    m = table.get(spec.mention) if table is not None and spec.mention else None
    if spec.slot == "reading" and m is not None:
        opts = reading_options(m, with_plan)
        if len(opts) >= 2:
            return clarify_answer("reading", opts, rule="CL-1")
    if spec.slot == "metric":
        return clarify_answer("metric", metric_options(cat), rule="CL-3")
    return clarify_answer(spec.slot, output_options(cat))
