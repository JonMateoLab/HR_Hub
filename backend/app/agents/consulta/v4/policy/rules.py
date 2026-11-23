"""The policy rules of design 18 §9 as pure, testable functions: HN-1…HN-7 (honest-no), CL-1…CL-8 (clarification) and
RF-1…RF-8 (refusal, evaluated by `ingress/guard.py`). Each takes plain evidence (the mention table, the question, the
catalog) and returns a `Decision` whose `rule` is the id the answer carries (`AskResult.meta["rule"]`), or None when the
rule does not apply. `REGISTRY` maps every id of `policies.yaml` (`rules:` section) to its function, and
`tests/consulta/v4/policy/test_policy_rules.py` has an accept and a reject case per id.

Why a module apart: before this the rules were scattered over the pipeline, the validator and the constructors, and a
rule that "exists" could not be tested by id. The pipeline still ASKS the questions where it always did; the decision
(and its wording parameters) lives here and in `policies.yaml`, so changing a rule is one place plus its test.

Also here: `ignorable_mentions`, the policy of which mentions need not be consumed by a plan (a product word on a meta
question; a «en %» cue on a measure that already is a ratio, S219).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §9.1-§9.3; ADR-0038 (D-V3-7); qset2 design half S036 S083 S197 S206 S219
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.agents.consulta.v4.ingress.guard import guard
from app.agents.consulta.v4.ingress.normalize import NormQuestion, fold_text
from app.agents.consulta.v4.policy import policies as P
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.resolve.mentions import MentionTable, Unknown


@dataclass(frozen=True)
class Decision:
    rule: str  # HN-n | CL-n | RF-n
    action: str  # sin_fuente | clarify | assume | list_all | no_shares | refuse | zero_with_note | violation
    detail: Mapping[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------- HN: honest-no (§9.1), the catalog decides
def hn1_topic(table: MentionTable) -> Decision | None:
    """A mention of a `no_source` topic of the catalog (pipeline, EBIT, NPS, competitors…): `sin_fuente(topic)`.
    A word the question asks FOR and the reader knows nothing about (`unknown_term`, F8) is the same honest-no with no
    catalog text: the plan never drops it and assumes Revenue."""
    for m in table.mentions:
        for r in m.candidates:
            if r.type == "no_source_topic" and r.binding.name:
                return Decision("HN-1", "sin_fuente", {"topic": r.binding.name})
    for m in table.mentions:
        if m.type == "unknown_term" and not m.weak:
            return Decision("HN-1", "sin_fuente", {"unknown": m.text, "near": [n.label for n in m.near]})
    return None


def unknown_items(table: MentionTable) -> tuple[Unknown, ...]:
    """What the question names that the close does not have: entity-like phrases (HN-4) and unknown terms (HN-1)."""
    terms = tuple(
        Unknown(id=m.id, span=m.span, text=m.text, hint="term", near=m.near)
        for m in table.mentions
        if m.type == "unknown_term" and not m.weak
    )
    return (*table.unknown, *terms)


def hn2_period(table: MentionTable) -> Decision | None:
    """A period other than the loaded one («octubre»); «este mes» IS the loaded period and is not a denial."""
    for m in table.mentions:
        if m.type == "time" and m.first.binding.key == "other":
            return Decision("HN-2", "sin_fuente", {"asked": m.text})
    return None


def missing_combos(measures: Sequence[Any], cat: Catalog) -> list[Any]:
    """The measures compared with a base the catalog has no source for. Single predicate of HN-3: `policy/answers.py`
    (the live wording) and `hn3_combo` both read it."""
    return [
        ms
        for ms in measures
        if getattr(ms, "vs", None) is not None
        and cat.comparison_target(ms.key, ms.vs.base, ms.vs.form) is None
    ]


def hn3_combo(measures: Sequence[Any], cat: Catalog) -> Decision | None:
    """A measure compared with a base the catalog has no source for («backlog frente a plan»)."""
    miss = missing_combos(measures, cat)
    return Decision("HN-3", "sin_fuente", {"measure": miss[0].key, "base": miss[0].vs.base}) if miss else None


def hn4_unknown_entity(table: MentionTable) -> Decision | None:
    """A phrase that looks like a named entity and resolves to nothing: «No encuentro…», with the closest names."""
    for u in table.unknown:
        if u.hint in ("client", "entity", "compound"):
            return Decision("HN-4", "sin_fuente", {"text": u.text, "near": [n.label for n in u.near]})
    return None


def hn5_no_activity(sums: Sequence[float | None], *, entity_exists: bool = True) -> Decision | None:
    """The entity exists and every sum is 0: the answer is 0 «sin actividad en {periodo}», never a `sin_fuente`."""
    vals = [s for s in sums if s is not None]
    if entity_exists and vals and all(abs(v) < 1e-9 for v in vals):
        return Decision("HN-5", "zero_with_note")
    return None


def hn5_step(sr: Any) -> Decision | None:
    """HN-5 on an executed `valor` step without axes: the level measures shown are all 0 and the perimeter has rows.
    The single predicate of the rule: `data_rule` (the `meta["rule"]`) and `outputs/valor.py` (the sentence) both read
    it. `detail["case"]` is what may be SAID: "no_entry" when the measure lives in its own sheet (Missing Revenues), the
    perimeter has activity in Book1 and no entry there (qset2 S142); "no_activity" only when the executor's probe found every base measure of
    the perimeter at 0 («no tiene actividad»); otherwise "measure_zero" (only the shown measure is 0: Sales, plan or
    backlog may exist), also when the probe could not run (never claim more than was checked)."""
    vals = [
        sr.total[m.id].value for m in sr.compiled.measures if m.id in sr.compiled.shown and m.spec.vs is None
    ]
    other = getattr(sr, "other_activity", None)
    no_entry = bool(sr.provenance and sr.provenance.n_rows == 0 and other is True)  # separate source, perimeter in Book1
    d = hn5_no_activity(vals, entity_exists=bool(sr.provenance and sr.provenance.n_rows) or no_entry)
    if d is None:
        return None
    case = "no_entry" if no_entry else "no_activity" if other is False else "measure_zero"
    return Decision(d.rule, d.action, {"case": case})


def hn6_unit(measure_key: str, cat: Catalog) -> Decision | None:
    """A `queryable: false` measure with a `refuse_reason` (Forecast, `* CCI % Backlog`)."""
    reason = cat.refused.get(measure_key)
    return Decision("HN-6", "sin_fuente", {"reason": reason}) if reason else None


_DENY = re.compile(
    r"\bno\s+(?:hay|trae|incluye|dispongo|puedo|tengo|figura|viene|existe|he\s+podido)\b|\bsin\s+(?:dato|fuente)\b"
    r"|\bel\s+(?:paquete|extracto|cierre)\s+no\b",
    re.I,
)


def hn7_no_denial(text: str, rule: str | None) -> Decision | None:
    """No template or wording may deny data outside HN-1…HN-6: a denial whose answer carries no HN rule is a violation."""
    if _DENY.search(text) and not (rule and re.fullmatch(r"HN-[1-6]", rule)):
        return Decision("HN-7", "violation", {"text": text[:80]})
    return None


# ---------------------------------------------------------------- CL: clarification (§9.2)
def cl1_readings_differ(table: MentionTable) -> Decision | None:
    """A mention with ≥ 2 primary readings and no declared default: ONE question, ≤ 3 options."""
    for m in table.mentions:
        if m.ambiguous and m.default_reading is None and not m.weak:
            return Decision("CL-1", "clarify", {"slot": "reading", "mention": m.id})
    return None


def is_vague(table: MentionTable) -> bool:
    """CL-2's predicate, the single one: nothing the question could be about («¿cómo vamos?»). The pipeline's
    `_is_vague` must be this function (see the H5 report diff)."""
    return (
        not table.unknown
        and not table.numbers
        and all(m.weak or m.type in ("filler", "courtesy") for m in table.mentions)
    )


# words a vague question is made of: greetings, connectors, «qué tal», «qué me cuentas»: none of them is a subject
_VAGUE_WORDS = frozenset(
    "a al algo ante ayudame bien buenas buenos como con cual cuales cuanto cuenta cuentas de del desde dia dias dime dame "
    "donde el ella ellos en entre era es esta estamos estan este esto eso esa ese estas esos esas fue ha han hay hola la las "
    "le les lo los me mi mis muy nada no nos novedades o oye pasa pasando para pero por porque porfa pls please que quiero "
    "quien se si sin sobre su sus tal tardes te tengo tienes tiene tenemos todo todos tu un una uno unas unos va vale vamos "
    "van ver vas voy y ya yo gracias ok "
    # «dame los datos»: a request for the data in general (the verb and the noun) names no subject: still vague
    "datos dato cifras cifra informacion numeros resultados pasame ensename muestrame muestra ensenar".split()
)


def unread_content(nq: NormQuestion, table: MentionTable) -> list[str]:
    """Words of the question that no mention covers and that are not part of a vague phrase («hace un año», «esta
    semana», «cola larga», «k$»): the question says something the lexicon does not read. CL-2 must not answer such a
    question with the menu: it may carry a metric or a perimeter in words the catalog lacks, so the translator reads it."""
    covered = [m.span for m in table.mentions]
    out: list[str] = []
    for tk in nq.tokens:
        if any(a <= tk.start < b for a, b in covered):
            continue
        w = tk.folded
        if w in _VAGUE_WORDS or not any(ch.isalnum() or ch in "$€%" for ch in w):
            continue
        out.append(w)
    return out


def cl2_vague(table: MentionTable, lens: str | None) -> Decision | None:
    """No measure, no perimeter and no output signal: with a lens the lens overview, without it three options."""
    if not is_vague(table):
        return None
    if lens and P.clarify().get("overview_with_lens", True):
        return Decision("CL-2", "assume", {"lens": lens})
    return Decision("CL-2", "clarify", {"slot": "output"})


def cl3_superlative(nq: NormQuestion, table: MentionTable) -> Decision | None:
    """«el mejor cliente», «los peores», «dime el top» with no measure: ask which measure, deterministically."""
    from app.agents.consulta.v4.resolve.recognizers import recognize_superlative

    class _Ctx:
        pass

    ctx = _Ctx()
    ctx.nq, ctx.table, ctx.lexicon, ctx.state = nq, table, None, None  # type: ignore[attr-defined]
    rec = recognize_superlative(ctx)  # type: ignore[arg-type]
    return Decision("CL-3", "clarify", {"slot": "metric"}) if rec else None


def cl4_measure_default(
    *, named_metric: bool, shown_measures: Sequence[str], non_data: bool = False
) -> Decision | None:
    """The question named no metric and the plan shows only the default one («¿cómo va Airbus?»): Revenue, and the
    answer says «Asumo Revenue». The same condition the pipeline's `_assumptions` applies."""
    default = P.clarify().get("default_measure", "Revenue")
    if not non_data and not named_metric and shown_measures and all(k == default for k in shown_measures):
        return Decision("CL-4", "assume", {"measure": default})
    return None


def cl5_declared_default(table: MentionTable) -> Decision | None:
    """The catalog's `ambiguities` declared a default (Transportation outside MM -> Cluster): answer with it, say so."""
    for m in table.mentions:
        if m.ambiguous and m.default_reading is not None and m.defaulted:
            return Decision("CL-5", "assume", {"mention": m.id, "reading": m.default_reading})
    return None


def cl6_complete(*, has_condition: bool, asked_top_n: bool) -> Decision | None:
    """A condition with no top-N asked lists EVERY member that meets it (up to 50) and does not ask."""
    return Decision("CL-6", "list_all") if has_condition and not asked_top_n else None


def cl7_mixed_signs(values: Sequence[float]) -> Decision | None:
    """A composition with mixed signs (or a non-positive total) is answered without shares, and does not ask."""
    vals = [v for v in values if v is not None]
    if vals and (any(v < 0 for v in vals) and any(v > 0 for v in vals) or sum(vals) <= 0):
        return Decision("CL-7", "no_shares")
    return None


def cl8_one_clarification(*, pending_slot: str | None, picked: bool) -> Decision | None:
    """After a clarification whose answer picks no option and brings no slot: the CL-2 default, never the same question."""
    if pending_slot is not None and not picked:
        return Decision("CL-8", "assume", {"slot": pending_slot})
    return None


# ---------------------------------------------------------------- RF: refusal (§9.3), evaluated by the guard
def refusal(nq: NormQuestion, rule_id: str) -> Decision | None:
    """`guard()` applied to the question: the rule id when it is `rule_id`."""
    r = guard(nq)
    return (
        Decision(r.rule_id, "refuse", {"policy": r.policy})
        if r is not None and r.rule_id == rule_id
        else None
    )


def data_rule(
    query: Any, res: Any, *, table: MentionTable | None = None, patch: bool = False, lens: str | None = None
) -> str | None:
    """The policy rule behind an answer that DOES carry figures (HN-5, CL-7, CL-6, CL-4), so `meta["rule"]` is not
    None for them. Evaluated on the executed query and its result, with the very functions above.
    Priority: the most specific consequence first (a zero, then shares, then a complete list, then the assumption)."""
    from app.agents.consulta.v4.state.model import shown_step  # noqa: PLC0415

    st = shown_step(query)
    sr = res.result(res.shown[-1]) if res is not None and res.shown else None
    if sr is None:
        return None
    if st.output == "valor" and not sr.compiled.axes:
        d = hn5_step(sr)
        if d:
            return d.rule
    if st.output == "composicion":
        vals = [r.cells[sr.compiled.measures[0].id].value for r in sr.universe]
        nz = [v for v in vals if v is not None and abs(v) > 0.005]
        if len(nz) > 1 and cl7_mixed_signs(nz):
            return "CL-7"
    if st.output in ("ranking", "conteo") and cl6_complete(
        has_condition=st.condition is not None, asked_top_n=st.limit is not None
    ):
        return "CL-6"
    if table is not None and lens and (d2 := cl2_vague(table, lens)) is not None and is_vague(table):
        return d2.rule  # the lens overview of a vague question
    if table is not None and not patch:
        named = any(m.type == "metric" for m in table.mentions)
        d4 = cl4_measure_default(
            named_metric=named, shown_measures=[m.key for m in st.measures], non_data=st.output in NON_DATA
        )
        if d4:
            return d4.rule
    return None


NON_DATA = frozenset({"sin_fuente", "aclarar", "definicion", "meta", "acciones"})

REGISTRY: dict[str, Callable[..., Decision | None]] = {
    "HN-1": hn1_topic, "HN-2": hn2_period, "HN-3": hn3_combo, "HN-4": hn4_unknown_entity, "HN-5": hn5_no_activity,
    "HN-6": hn6_unit, "HN-7": hn7_no_denial,
    "CL-1": cl1_readings_differ, "CL-2": cl2_vague, "CL-3": cl3_superlative, "CL-4": cl4_measure_default,
    "CL-5": cl5_declared_default, "CL-6": cl6_complete, "CL-7": cl7_mixed_signs, "CL-8": cl8_one_clarification,
}  # fmt: skip
REGISTRY.update({f"RF-{n}": (lambda nq, _n=n: refusal(nq, f"RF-{_n}")) for n in range(1, 9)})


def declared_rules() -> tuple[str, ...]:
    """The ids `policies.yaml` declares (`rules:`); a test proves each has an implementation here."""
    return tuple(P.section("rules"))


# ---------------------------------------------------------------- mentions a plan need not consume
# the measure each alert rule is read from: naming it in «alertas de missing rev» selects the rule, it is not a second slot
_RULE_MEASURE = {
    "rev-vs-plan": "Revenue", "sales-vs-plan": "Sales", "cci-vs-plan": "CCI%", "cci-vs-lfy": "CCI%",
    "missing-rev": "Missing Revenues", "missing-rev-client": "Missing Revenues",
}  # fmt: skip


def ignorable_mentions(plan: Any, table: MentionTable, cat: Catalog) -> set[str]:
    """Mention ids the policy lets the plan leave unused.

    - a meta question about the product itself («¿cuadra el portal con el PRD?»): the product words are not a perimeter;
    - a definition («¿qué significa X?», «¿por qué X no vale como Y?»): the other metric / glossary words and the question
      words («por qué», «frente a») are what it explains; entities and axes still need their slot;
    - «en %» on a measure that is already a ratio (S219, «el B2B de LS en %»): the display unit is the measure's own.
    """
    from app.agents.consulta.v4.qpl.schema import Query

    out: set[str] = set()
    if not isinstance(plan, Query):
        return out
    cfg = P.section("meta")
    product = {fold_text(w) for w in cfg.get("product_words", ())}
    no_perimeter = set(cfg.get("sources_without_perimeter", ()))
    for st in plan.steps:
        if st.output == "meta" and st.meta is not None and st.meta.source in no_perimeter:
            out |= {m.id for m in table.mentions if fold_text(m.text) in product}
        if st.output == "definicion":
            out |= {m.id for m in table.mentions if m.type in ("metric", "glossary", "output_cue")}
        if st.output == "acciones":
            out |= {
                m.id for m in table.mentions if m.type in ("anaphora", "ordinal")
            }  # «con eso»: the perimeter in force
        if st.output == "meta" and st.meta is not None and st.meta.source == "owners":
            out |= {m.id for m in table.mentions if m.type == "no_source_topic"}
        if st.output == "meta" and st.meta is not None and st.meta.source == "load":
            out |= {m.id for m in table.mentions if m.type == "axis"}
        if st.output == "meta" and st.meta is not None and st.meta.source == "alerts":
            out |= {
                m.id for m in table.mentions if m.type == "output_cue" and m.first.binding.key == "conteo"
            }  # «¿cuántas alertas de X hay?»: the alerts answer states how many
        if st.output == "meta" and st.meta is not None and st.meta.source == "alerts" and st.meta.rule in _RULE_MEASURE:
            out |= {
                m.id for m in table.mentions
                if m.type == "metric" and (m.first.binding.key or "").split(" B/(W)")[0] == _RULE_MEASURE[st.meta.rule]
            }  # a plan that names the rule but leaves `measures` empty (S126): the metric word IS the rule filter
        if st.output == "meta" and st.meta is not None and st.meta.source == "reconciliation":
            out |= {
                m.id for m in table.mentions if m.type == "output_cue"
            }  # «¿y por qué?»: the causes are in the answer
        if st.output in ("valor", "ranking", "comparar") and st.measures:
            ratio = all(
                cat.measure_unit(ms.key) == "ratio" and getattr(ms, "vs", None) is None for ms in st.measures
            )
            if ratio:
                out |= {m.id for m in table.mentions if m.type == "form_cue" and m.first.binding.key == "pct"}
    return out
