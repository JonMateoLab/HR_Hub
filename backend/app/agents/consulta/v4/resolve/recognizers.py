"""Step 4 of Consulta v3, the part that does not need the QPL schema: deterministic recognisers (design §4.5).

A recogniser reads the `MentionTable` and either names the answer path without any LLM or returns None. They never
guess: two readings means None and the question goes on to the translator. This module ships the two that depend only
on the lexicon:
  - **definition**: «qué es / qué significa / en qué se diferencia» + a glossary term (or one metric, or a bps number);
  - **meta direct**: «qué alertas…», «cuánto cuadra con el PRD», «calidad del dato», «de dónde sale…» when the only
    non-meta mentions are a perimeter.
The short-patch recogniser (§6.3) needs the QPL and the conversation state: it lands in wave 2 through the same
`Recognizer` interface (`DEFAULT_RECOGNIZERS` is the ordered list; the guard, RF-*, is `ingress.guard`, step 1).

Output is a `Recognition`: a schema-free description (which output, which term / meta source, which mentions it used).
Wave 2 turns it into a `TurnPlan` and runs it through the same validation as an LLM plan.

TRACE: REQ FR-11 (TDS §7); design 18 §4.5; ADR-0038; v2/glossary.py glossary_answer
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.agents.consulta.v4.ingress.normalize import NormQuestion, fold_text
from app.agents.consulta.v4.resolve.lexicon import Lexicon, phrase_key
from app.agents.consulta.v4.resolve.mentions import Mention, MentionTable

_DEFINITION_Q = re.compile(
    r"^\s*¿?\s*(?:que\s+(?:es|son|significa|significan|quiere\s+decir|quieren\s+decir)|a\s+que\s+se\s+refiere|"
    r"defin[eei]\w*|expl[ií]came|explicame|dime\s+que\s+(?:es|son|significa)|que\s+entiendes?\s+por|"
    r"como\s+se\s+define|en\s+que\s+consiste|que\s+incluye)\b"
)
# questions that do not open like a definition («¿Por qué hay k$ y k€?», «Diferencia entre Sub-CG y Sub-Ind»)
_DIRECT = (
    re.compile(r"k\$\s*(?:y|vs\.?|/|o)\s*k€|k€\s*(?:y|vs\.?|/|o)\s*k\$"),
    re.compile(r"diferencia\s+entre\s+(?:un\s+)?sub-?cg\s+y\s+(?:un\s+)?sub-?ind"),
)
# «¿X y Y son lo mismo?», «¿en qué se diferencian X e Y?»: the relation between two terms of the vocabulary (qset P14)
_RELATION = re.compile(
    r"\blo\s+mismo\b|\bse\s+diferencian?\b|\bdiferencia(?:s)?\s+(?:hay\s+)?(?:entre|de)\b|\bdistingu\w+|\bes\s+igual\b|\bson\s+iguales\b"
    r"|\bson\s+distint\w+|\bse\s+parec\w+|\bsame\s+(?:as|thing)\b"
    r"|\bno\s+(?:vale|valen|sirve|sirven|equivale|equivalen|es\s+(?:valido|equivalente|el\s+mismo)|son\s+equivalentes)\s+(?:como|a|al|con|que)\b"
)
_PROVENANCE = re.compile(
    r"de\s+donde\s+(?:salen|sale|vienen|viene|sacas|has\s+sacado)\s+(?:(?:esta|esa|estas|esas|la|las|el|los|este|ese|estos|esos)\s+)?"
    r"(?:cifras?|datos?|numeros?|informacion|valor(?:es)?|importes?)\b"
    r"|^\s*¿?\s*(?:y\s+)?(?:eso\s+)?de\s+donde\s+(?:sale|salen|viene|vienen|lo\s+sacas|sacas)(?:\s+(?:eso|esto))?\s*\??\s*$"
)

_FILLER_TYPES = frozenset({"filler", "output_cue", "form_cue"})
_PERIMETER_TYPES = frozenset({"client", "dim_value", "block", "set", "lens"})


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Recognition(_Frozen):
    """What a deterministic recogniser decided. `output` is a QPL output name (`definicion`, `meta`)."""

    recognizer: str
    output: Literal["definicion", "meta", "aclarar", "sin_fuente", "acciones"]
    term: str | None = None  # definicion: a glossary term, a metric key, or "bps" (a unit definition)
    term_kind: Literal["glossary", "metric", "unit"] | None = None
    terms: tuple[str, ...] = ()  # definicion: the OTHER terms of «diferencia entre X y Y» (hold-out WHY): each gets its own definition
    meta_source: str | None = (
        None  # meta: alerts | alert_rules | reconciliation | data_quality | provenance | load | missing_rev_tracking | owners
    )
    severity: str | None = None
    rule: str | None = None  # meta: an alert rule id (config/alerts.yaml)
    sheet: str | None = None  # meta: a reconciliation sheet
    slot: str | None = None  # aclarar: the slot asked about (CL-3: `metric`)
    asked: str | None = None  # sin_fuente(period): the period the user asked for
    policy_rule: str | None = None  # the policy rule id behind the decision (CL-3, ...)
    metrics: tuple[
        str, ...
    ] = ()  # meta: the metric keys the question names (they select an alert rule): consumed by the plan
    bases: tuple[str, ...] = ()  # meta: «vs plan» / «vs año pasado» cues the rule question carries
    mentions: tuple[str, ...] = ()  # the mention ids it consumed (perimeter of a meta question)
    numbers: tuple[str, ...] = ()  # number ids it consumed (a bps definition)
    consumes: tuple[
        str, ...
    ] = ()  # mention ids the plan names without a slot (a sheet word): VC-03 counts them used
    reason: str = ""


@dataclass(frozen=True)
class RecognizerContext:
    nq: NormQuestion
    table: MentionTable
    lexicon: Lexicon
    state: Any | None = None  # ConversationState, wave 2


Recognizer = Callable[[RecognizerContext], Recognition | None]


# ---------------------------------------------------------------- definition
class Bm25:
    """A tiny deterministic BM25 (ties broken by document id) over glossary text; no external index."""

    def __init__(self, docs: dict[str, str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = {d: Counter(phrase_key(t)) for d, t in docs.items()}
        self.len = {d: sum(c.values()) for d, c in self.tf.items()}
        self.avg = (sum(self.len.values()) / len(self.len)) if self.len else 0.0
        df: Counter[str] = Counter()
        for c in self.tf.values():
            df.update(c.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def rank(self, query: str) -> list[tuple[str, float]]:
        q = [t for t in phrase_key(query) if t in self.idf]
        out = []
        for d, c in self.tf.items():
            s = 0.0
            for t in q:
                f = c.get(t, 0)
                if f:
                    s += (
                        self.idf[t]
                        * f
                        * (self.k1 + 1)
                        / (f + self.k1 * (1 - self.b + self.b * self.len[d] / (self.avg or 1)))
                    )
            if s > 0:
                out.append((d, s))
        return sorted(out, key=lambda x: (-x[1], x[0]))


def rank_glossary(question: str, lex: Lexicon) -> list[tuple[str, float]]:
    """BM25 over `glossary.term + synonyms + answer`: (term, score), best first. The acceptance threshold is fixed in
    P4 (design §4.5.2): until then `recognize_definition(min_bm25=None)` does not use it."""
    docs = {g.term: " ".join([g.term, *g.synonyms, g.answer]) for g in lex.glossary.values()}
    return Bm25(docs).rank(question)


def _definition_form(folded: str) -> bool:
    return bool(
        _DEFINITION_Q.match(folded) or any(rx.search(folded) for rx in _DIRECT) or _RELATION.search(folded)
    )


_PAIR_FILLER = _FILLER_TYPES | {"vs_cue", "time"}


def _relation_terms(folded: str, table: MentionTable) -> tuple[list[str], tuple[str, ...]] | None:
    """«diferencia entre Sales y Revenue», «¿Contract CI y CCI% son lo mismo?»: TWO vocabulary terms (metrics or glossary entries) and
    nothing else in the question -> (terms in order, mention ids). Anything else (a client, a block, a number) is a data question."""
    if not _RELATION.search(folded):
        return None
    terms: list[str] = []
    ids: list[str] = []
    for m in table.mentions:
        if m.weak or m.type in _PAIR_FILLER:
            continue
        r = next((x for x in m.candidates if x.binding.kind == "glossary" and x.binding.name), None)
        if r is not None:
            key = r.binding.name
        elif m.type == "metric" and m.first.binding.key and not m.ambiguous:
            key = m.first.binding.key
        else:
            return None
        if key not in terms:
            terms.append(key)
        ids.append(m.id)
    if len(terms) != 2 or table.numbers or table.unknown:
        return None
    return terms, tuple(ids)


_SCOPE_BEFORE = re.compile(r"\b(?:en|de|del|para|sobre)\s+(?:el\s+|la\s+)?$")


def _scoped_metric(folded: str, table: MentionTable) -> bool:
    """«diferencia entre A y B en Revenue»: a metric that comes AFTER another term and is introduced by a scope word is what the
    difference is measured on, not a second thing to define. A relation with such a scope is a data question (golden G08)."""
    seen = False
    for m in table.mentions:
        if m.weak or m.type in _PAIR_FILLER:
            continue
        if m.type == "metric" and seen and _SCOPE_BEFORE.search(folded[: m.span[0]]):
            return True
        seen = True
    return False


def recognize_definition(ctx: RecognizerContext, min_bm25: float | None = None) -> Recognition | None:
    """«¿Qué es X?» with X a glossary term: the term's catalog answer; with one metric, its definition; with a
    «203 bps» number, the unit definition. Two different terms of the same length, or a B/(W) variant question
    (it has its own reading), -> None."""
    nq, table, lex = ctx.nq, ctx.table, ctx.lexicon
    if not _definition_form(nq.folded):
        return None
    if table.unknown:
        return None
    bps = [n for n in table.numbers if n.unit_hint == "bps"]
    if bps:
        return Recognition(recognizer="definition", output="definicion", term="bps", term_kind="unit",
                           numbers=(bps[0].id,), reason="definition form + a bps number")  # fmt: skip
    if any(
        r.binding.kind == "form" and (r.binding.key or "").startswith("variant:")
        for m in table.mentions
        for r in m.candidates[:1]
    ):
        return None
    if _RELATION.search(nq.folded) and _scoped_metric(nq.folded, table):
        return None  # the difference of a measure between two readings: the translator plans the figures
    pair = _relation_terms(nq.folded, table)
    if pair is not None:
        return Recognition(recognizer="definition", output="definicion", term=pair[0][0], term_kind="metric",
                           terms=tuple(pair[0][1:]), mentions=pair[1], reason="difference between two terms")  # fmt: skip
    best: dict[str, int] = {}
    used: list[str] = []
    for m in table.mentions:
        for r in m.candidates:
            if r.binding.kind == "glossary" and r.binding.name:
                best[r.binding.name] = max(best.get(r.binding.name, 0), len(m.text))
                used.append(m.id)
    if best:
        top = max(best.values())
        winners = sorted(t for t, ln in best.items() if ln == top)
        if len(winners) != 1:
            return None  # two readings: the translator decides
        return Recognition(recognizer="definition", output="definicion", term=winners[0], term_kind="glossary",
                           mentions=tuple(dict.fromkeys(used)), reason="glossary term")  # fmt: skip
    metrics = {
        r.binding.key
        for m in table.mentions
        for r in m.candidates[:1]
        if r.type == "metric" and r.binding.key
    }
    others = [m for m in table.mentions if m.type not in _FILLER_TYPES and m.type != "metric"]
    if len(metrics) == 1 and not others and not table.numbers:
        key = next(iter(metrics))
        return Recognition(recognizer="definition", output="definicion", term=key, term_kind="metric",
                           mentions=tuple(m.id for m in table.mentions if m.type == "metric"), reason="one metric")  # fmt: skip
    if min_bm25 is not None:
        ranked = rank_glossary(nq.folded, lex)
        if ranked and ranked[0][1] >= min_bm25 and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]):
            return Recognition(recognizer="definition", output="definicion", term=ranked[0][0], term_kind="glossary",
                               reason=f"bm25 {ranked[0][1]:.2f}")  # fmt: skip
    return None


# ---------------------------------------------------------------- meta direct
def _meta_sources(table: MentionTable) -> tuple[set[str], list[Mention]]:
    srcs: set[str] = set()
    ms: list[Mention] = []
    for m in table.mentions:
        for r in m.candidates:
            if r.binding.kind == "output" and r.binding.key == "meta" and r.binding.name:
                srcs.add(r.binding.name)
                ms.append(m)
    return srcs, ms


# Meta cues the lexicon does not carry (design §4.5.4): the question names a product source in ordinary words. Each is a
# folded-text pattern; the FIRST source that matches decides and a second matching source means two readings -> None.
_META_TEXT: dict[str, re.Pattern[str]] = {
    "alert_rules": re.compile(
        r"\bumbral(?:es)?\b|\breglas?\s+de\s+alertas?\b|\bcuando\s+(?:salta|saltan|se\s+dispara|se\s+activa)\b"
        r"|\ba\s+partir\s+de\s+que\b[^?]{0,40}\balerta"
    ),
    "reconciliation": re.compile(
        r"\bcuadr\w+|\bconcilia\w*|\breconcilia\w*|\bhojas?\b[^?]{0,40}\b(?:100|lleg\w+|prd)\b|\bprd\s+oficial\b"
    ),
    "data_quality": re.compile(
        r"\bcalidad\s+(?:del?|de\s+los)\s+datos?\b|\bantes\s+de\s+distribuir\b|\blisto\s+para\s+distribuir\b"
        r"|\bproblemas?\s+(?:de|en)\s+(?:los\s+)?datos\b"
    ),
    "load": re.compile(
        r"\b(?:que|cual)\s+(?:mes|periodo|cierre)\b[^?]{0,30}\bcargad\w+|\bcierre\s+cargado\b"
        r"|\bperiodo\s+cargado\b|\bultima\s+carga\b|\bfecha\s+de\s+(?:la\s+)?carga\b|\bcuando\s+se\s+(?:cargo|subio)\b"
        r"|\bque\s+carga\b|\bde\s+que\s+mes\s+es\b"
    ),
    "missing_rev_tracking": re.compile(
        r"\bmissing\s+rev\w*\b[^?]{0,60}\b(?:recuperad\w+|recuperabl\w+|en\s+revision|revisad\w+|seguimiento|fecha\s+prevista|comentarios?|estado)\b"
        r"|\b(?:recuperad\w+|recuperabl\w+|seguimiento|estado)\b[^?]{0,40}\bmissing\s+rev\w*"
    ),
    "owners": re.compile(
        r"\bquien\s+(?:lleva|es\s+el\s+responsable|es\s+la\s+responsable|gestiona|dirige|manda|esta\s+(?:al\s+frente|a\s+cargo))\b"
        r"|\bnombre\s+(?:y\s+apellidos?|del?\s+responsable)\b|\bresponsable\s+(?:del?|de\s+la)\s+bloque\b"
        r"|\ba\s+quien\s+(?:le\s+)?(?:pido|pedimos|pedir|reclamo|exijo|toca\s+pedir)\b[^?]{0,20}\bcuentas?\b"  # ISSUE-086
    ),
    "alerts": re.compile(r"\balertas?\b|\bavisos?\b|\ben\s+rojo\b|\bcausas?\s+raiz\b"),
}
# non-perimeter mentions each source may carry without losing the plan's coverage (a metric the rule is read from)
_FOCUS_SOURCES = frozenset({"alerts", "missing_rev_tracking"})
OWNERS_PERIMETER = "owners_perimeter"  # `Recognition.slot` / `PendingClarification.slot` of «¿De qué perímetro?» (ISSUE-089)
_OWNER_NOUNS = frozenset({"sub-cg", "sub cg", "subcg", "bloque", "cliente", "cartera", "cuenta"})
_FOCUS_REF = re.compile(
    r"\b(?:tiene|tienen|su|sus|de\s+(?:eso|esto|ese|esa|ellos|ellas)|de\s+cada(?:\s+(?:uno|una|lado))?|cada\s+(?:uno|una)"
    r"|ambos|ambas|los\s+dos|las\s+dos)\b"
)
_NO_PERIMETER = frozenset({"reconciliation", "data_quality", "load", "alert_rules"})
_PRODUCT_WORDS = frozenset({"prd", "portal", "spp", "cierre", "book1", "todo el cierre"})
_RULE_FAMILY = (
    ("rev-vs-plan", re.compile(r"\brevenue\b|\bingresos\b")),
    ("sales-vs-plan", re.compile(r"\bsales\b|\bventas\b")),
    ("missing-rev", re.compile(r"\bmissing\b")),
)
_LFY = re.compile(r"\blfy\b|\bano\s+(?:pasado|anterior)\b|\bvs\.?\s*py\b")
_MARGIN = re.compile(r"\bcci\b|\bmargen\b")


def _rule_of(folded: str) -> str | None:
    """The alert rule a question names («alerta de CCI% vs año pasado» -> cci-vs-lfy), or None."""
    if _MARGIN.search(folded):
        return "cci-vs-lfy" if _LFY.search(folded) else "cci-vs-plan"
    hits = [r for r, rx in _RULE_FAMILY if rx.search(folded)]
    return hits[0] if len(hits) == 1 else None


def _text_source(folded: str, lex_srcs: set[str]) -> str | None:
    """The meta source of the question: the lexicon's cue, else the ordinary-words patterns. Two sources -> None."""
    found = set(lex_srcs)
    for src, rx in _META_TEXT.items():
        if src != "alerts" and rx.search(folded):
            found.add(src)
    if not found and _META_TEXT["alerts"].search(folded):
        found.add("alerts")
    if "alert_rules" in found and "alerts" in found:
        found.discard("alerts")  # «umbral de la alerta»: the rule book, not the list
    if "owners" in found:
        found.discard("alerts")
    if len(found) != 1:
        return None
    return next(iter(found))


_ASKS_ACCOUNTS = re.compile(r"\ba\s+quien\s+(?:le\s+)?(?:pido|pedimos|pedir|reclamo|exijo|toca\s+pedir)\b[^?]{0,20}\bcuentas?\b")


def recognize_meta(ctx: RecognizerContext) -> Recognition | None:
    """A question about the product's own sources (alerts, rules, reconciliation, data quality, provenance, the load,
    Missing Rev tracking, who owns a block) whose only other mentions are ONE perimeter, a severity, a period word or,
    for the sources that read them, the metric that names an alert rule / Missing Rev. Anything else (a number, an
    ordinal, an unknown name, two perimeters, a second meta source) goes on to the translator."""
    nq, table = ctx.nq, ctx.table
    lex_srcs, meta_ms = _meta_sources(table)
    src = _text_source(nq.folded, lex_srcs)
    unknown = [u for u in table.unknown if not (src == "reconciliation" and _is_sheet_word(u.text))]
    if src is None or unknown or (table.numbers and src != "reconciliation"):
        return None
    meta_ids = {m.id for m in meta_ms}
    perimeter: list[str] = []
    metrics: list[str] = []
    bases: list[str] = []
    severity: str | None = None
    owners_focus = False  # «¿quién lleva ESA Sub-CG?»: the entity in force is the one asked about
    owner_words: list[str] = []
    for m in table.mentions:
        if m.id in meta_ids or m.weak:
            continue
        t = m.type
        if (
            src == "owners"
            and getattr(ctx.state, "focus", None) is not None
            and (t == "anaphora" or (t == "axis" and fold_text(m.text) in _OWNER_NOUNS))
        ):
            owners_focus = True
            owner_words.append(m.id)
            continue
        if (
            src == "owners"
            and _ASKS_ACCOUNTS.search(nq.folded)
            and getattr(ctx.state, "focus", None) is not None
            and t in {"metric", "vs_cue", "axis", "output_cue", "anaphora"}
        ):  # ISSUE-086 «¿a quién le pido cuentas por el gap de Revenue?»: who answers for what is in force; the words are read
            owners_focus = True
            owner_words.append(m.id)
            continue
        if (
            src == "owners"
            and getattr(ctx.state, "focus", None) is None
            and (
                t == "anaphora"
                or (t == "axis" and fold_text(m.text) in _OWNER_NOUNS)
                or (_ASKS_ACCOUNTS.search(nq.folded) and t in {"metric", "vs_cue", "axis", "output_cue"})
            )
        ):  # ISSUE-089: «¿quién lleva esto?» with nothing in force: the words point at nothing, the perimeter is asked
            continue
        if t in _PERIMETER_TYPES:
            if src in _NO_PERIMETER and fold_text(m.text) in _PRODUCT_WORDS:
                continue  # «el portal», «el PRD»: the product itself, not a perimeter (policy.rules.ignorable_mentions)
            if m.ambiguous and m.default_reading is None:
                return None
            perimeter.append(m.id)
        elif t == "severity":
            severity = m.first.binding.key
        elif t == "time" and m.first.binding.key == "loaded":
            continue
        elif t == "no_source_topic" and src == "owners":
            continue  # «nombre y apellido»: the names are not in the data, which the answer says
        elif t == "axis" and src == "load":
            continue  # «¿de qué mes es el cierre cargado?»: «mes» names the period, not a grouping
        elif t in {"filler", "form_cue"} or (t == "output_cue" and src == "reconciliation"):
            continue  # «y por qué» on a reconciliation: its causes are part of the answer
        elif t == "metric" and src in {"alerts", "alert_rules", "missing_rev_tracking"}:
            metrics.append(m.first.binding.key or "")
        elif t == "vs_cue" and src in {"alerts", "alert_rules"}:
            bases.append(m.first.binding.key or "")
        else:
            return None
    if len(perimeter) > 1:
        return None  # two perimeters = two readings; the translator composes them
    if _PROVENANCE.search(nq.folded) and src != "provenance":
        return None
    if src == "owners" and not perimeter and not owners_focus:
        if getattr(ctx.state, "focus", None) is None:  # ISSUE-089: nothing in force and no perimeter named: ASK which one
            return Recognition(recognizer="meta", output="aclarar", slot=OWNERS_PERIMETER, policy_rule="CL-1",
                               reason="owners cue, no perimeter, no data focus")  # fmt: skip
        return None  # «¿quién lleva…?» without a block or Sub-CG named: nothing to name the code of
    rule = _rule_of(nq.folded) if src in {"alerts", "alert_rules"} else None
    if (
        src == "alerts"
        and rule
        and not (_MARGIN.search(nq.folded) or _RULE_FAMILY[2][1].search(nq.folded))
        and not _asks_rule_alerts(nq.folded)
    ):
        rule = None  # «alertas de Revenue de LS»: a perimeter, not a rule filter
    if src == "alert_rules" and rule is None and any(m.type == "metric" for m in table.mentions):
        return None  # a metric with no rule behind it: two readings
    sheet = _sheet_of(nq.folded) if src == "reconciliation" else None
    slot = None
    focus = getattr(ctx.state, "focus", None)
    if not perimeter and focus is not None and src in _FOCUS_SOURCES and _FOCUS_REF.search(nq.folded):
        slot = "focus"  # «¿qué alertas tiene?»: of the perimeter in force, not of the whole close
    if not perimeter and focus is not None and owners_focus:
        slot = "focus"
    if (bases and not metrics) or len(set(metrics)) > 1:
        return None
    return Recognition(recognizer="meta", output="meta", meta_source=src, severity=severity, rule=rule, sheet=sheet,
                       slot=slot, mentions=tuple(perimeter), metrics=tuple(dict.fromkeys(metrics)), bases=tuple(dict.fromkeys(bases)),
                       consumes=tuple(owner_words), reason="meta cue + perimeter only")  # fmt: skip


# «y lo del cluster al 98?» right after a reconciliation answer: the same meta, narrowed to the sheet the user names.
_META_FOLLOW = re.compile(
    r"^\s*(?:(?:vale|ok|bien|y)\s+)*(?:y\s+)?(?:lo|la|el|las|los)\s+(?:de|del|de\s+la|de\s+los|de\s+las)\b"
)
_META_FOLLOW_MAX_TOKENS = 8


def recognize_meta_followup(ctx: RecognizerContext) -> Recognition | None:
    """A follow-up of the META answer the user was just shown (design 20 §3 T16): «y lo del cluster al 98?» after
    «¿cuadra con el PRD?» re-emits that meta with the sheet it names; «y lo de missing rev» after an alerts answer, with
    the rule. It only fires when the LAST turn was the meta one (`meta_focus` is the freshest thing on screen) and the
    phrase is the short «y lo de <algo>» shape, so a data question never lands here."""
    st = ctx.state
    mf = getattr(st, "meta_focus", None)
    if mf is None or mf.turn_seq != getattr(st, "turn_seq", -1) or ctx.table.unknown:
        return None
    nq = ctx.nq
    if len(nq.folded.split()) > _META_FOLLOW_MAX_TOKENS or not _META_FOLLOW.search(nq.folded):
        return None
    step = mf.query.steps[-1] if mf.query.steps else None
    spec = getattr(step, "meta", None)
    if step is None or step.output != "meta" or spec is None:
        return None
    if spec.source == "reconciliation":
        sheet = _sheet_of(nq.folded)
        if sheet is None:
            return None
        words, other = [], False
        for m in ctx.table.mentions:
            if m.weak or m.type in {"filler", "courtesy", "form_cue", "output_cue"}:
                continue
            if _SHEETS.search(fold_text(m.text)):
                words.append(m.id)  # «cluster»: the sheet the plan now names
            else:
                other = True  # a perimeter or metric of its own: two readings -> the translator
        if other:
            return None
        return Recognition(recognizer="meta_followup", output="meta", meta_source="reconciliation", sheet=sheet,
                           consumes=tuple(words), reason="follow-up of a reconciliation answer")  # fmt: skip
    if spec.source in {"alerts", "alert_rules"}:
        rule = _rule_of(nq.folded)
        metrics = [m for m in ctx.table.mentions if m.type == "metric" and not m.weak]
        if rule is None or len(metrics) > 1:
            return None
        return Recognition(recognizer="meta_followup", output="meta", meta_source=spec.source, rule=rule, slot="meta_focus",
                           metrics=tuple(m.first.binding.key or "" for m in metrics),
                           reason="follow-up of an alerts answer")  # fmt: skip
    return None


def _asks_rule_alerts(folded: str) -> bool:
    """«alertas de missing rev», «alerta de CCI vs año pasado»: the alert RULE, not a perimeter."""
    return bool(
        re.search(r"\balertas?\s+(?:de|del|por)\s+(?:cci|margen|missing|sales|ventas|revenue)", folded)
    )


_SHEETS = re.compile(r"\b(summary|sg|cluster|mm|sub\s*cg|sub\s*ind)\b")


def _is_sheet_word(text: str) -> bool:
    """«Summary» of «¿cuadra con el Summary?»: a sheet of the PRD, not an entity the close does not know (HN-4)."""
    m = _SHEETS.fullmatch(fold_text(text).strip())
    return m is not None


def _sheet_of(folded: str) -> str | None:
    hits = {m.group(1) for m in _SHEETS.finditer(folded)}
    return next(iter(hits)) if len(hits) == 1 else None


def _provenance_as_meta(ctx: RecognizerContext) -> Recognition | None:
    """«¿de dónde sale esa cifra?» without a catalog cue phrase still names the provenance source."""
    if _PROVENANCE.search(ctx.nq.folded) and not ctx.table.unknown:
        others = [m for m in ctx.table.mentions if m.type in _PERIMETER_TYPES or m.type == "metric"]
        if not others:
            return Recognition(
                recognizer="meta", output="meta", meta_source="provenance", reason="provenance question"
            )
    return None


# ---------------------------------------------------------------- acciones: «¿qué hago esta semana?»
_ACTIONS = re.compile(
    r"\bque\s+(?:hago|hacemos|llevo|llevamos|toca\s+hacer|tengo\s+que\s+hacer|tenemos\s+que\s+hacer|hay\s+que\s+hacer)\b"
    r"[^?]{0,40}\b(?:semana|comite|con\s+(?:eso|esto|ello)|hoy|primero|ahora|lunes)\b"
    r"|\b(?:agenda|temas|puntos)\s+(?:del|para\s+el|de\s+la)\s+comite\b|\bque\s+hacer\s+esta\s+semana\b"
    r"|\bque\s+(?:hago|hacemos)\s*\??\s*$"
)


_CHASE = re.compile(
    r"\bque\s+(?:(?:deberia|debo|debemos|deberiamos|tengo\s+que|tenemos\s+que|hay\s+que)\s+)?(?:perseguir|persigo|perseguimos)\b"
)  # «¿qué debería perseguir?», «¿qué persigo?» (decision of the controller 2026-11-05, D-ACTION)


def recognize_actions(ctx: RecognizerContext) -> Recognition | None:
    """«¿qué hago esta semana?», «¿qué llevo al comité?», «ok y qué hago con eso»: the portal's to-do list of the perimeter
    (the one in focus, else the whole close). A metric, an unknown name or two perimeters means another question.
    «¿qué debería perseguir?» is the same step with `limit` = the clients per list: only Missing Rev and gaps, with their owner."""
    nq, table = ctx.nq, ctx.table
    chase = bool(_CHASE.search(nq.folded))
    if not (_ACTIONS.search(nq.folded) or chase) or table.unknown:
        return None
    perimeter: list[str] = []
    for m in table.mentions:
        if m.weak or m.type in {"filler", "output_cue", "time", "form_cue", "anaphora", "ordinal"}:
            continue
        if m.type in _PERIMETER_TYPES and not (m.ambiguous and m.default_reading is None):
            perimeter.append(m.id)
        else:
            return None
    if len(perimeter) > 1:
        return None
    return Recognition(recognizer="actions", output="acciones", mentions=tuple(perimeter), slot="chase" if chase else "focus",
                       reason="what to chase" if chase else "what to do this week")  # fmt: skip


# ---------------------------------------------------------------- HN-1 / HN-2: the catalog decides «sin fuente»
_OPEN_TOPICS = frozenset(
    {"otros periodos"}
)  # «año pasado» is also a comparison cue: never a denial on its own


# Questions about something Book1 does not hold, in the many ways people ask them: the catalog topic that answers each (the
# text lives in `config/semantic_layer.yaml::no_source`; the cues here only RECOGNISE the question, they decide nothing).
# A phrase list cannot hold «cuándo se cerró / vence / renueva el contrato» or «quién validó / aprobó / fijó los umbrales».
_NO_DATA_CUES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("serie temporal", re.compile(
        r"\b(?:mes|trimestre|ano)\s+(?:a|por)\s+(?:mes|trimestre|ano)\b"
        r"|\b(?:evolucion|evoluciona|evolucionado|tendencia|serie|historico|historial)\b\s+(?:\w+\s+){0,2}?"
        r"(?:mensual\w*|trimestral\w*|temporal\w*|historic[oa]\w*|por\s+(?:meses|trimestres)|a\s+lo\s+largo\s+del\s+tiempo)\b"
        r"|\b(?:por|cada)\s+(?:meses|mes)\b(?!\s+(?:de|del)\b)"
    )),
    ("fechas de contrato", re.compile(
        r"\b(?:fecha|fechas|vigencia|vencimiento|renovacion|duracion|plazo)s?\s+(?:\w+\s+){0,2}?contratos?\b"
        r"|\bcontratos?\s+(?:\w+\s+){0,4}?(?:vence|vencen|caduca|caducan|se\s+(?:cerro|cerraron|firmo|firmaron|renueva|renovo|inicio|termina))\b"
        r"|\bcuando\s+(?:se\s+)?(?:cerro|cerraron|firmo|firmaron|renueva|renovo|vence|inicio|empezo|termina)\s+(?:\w+\s+){0,3}?contratos?\b"
    )),
    ("validación de umbrales", re.compile(
        r"\b(?:quien|quienes|alguien|nadie|que\s+(?:responsable|persona|equipo|area|departamento))\b[^.?!]{0,30}?"
        r"\b(?:valido|validaron|aprobo|aprobaron|fijo|fijaron|definio|definieron|establecio|decidio|puso|configuro|valida|aprueba|fija|define)\b"
        r"[^.?!]{0,30}?\b(?:umbral|umbrales|reglas?|limites?|parametros?)\b"
        r"|\b(?:umbral|umbrales|reglas?\s+de\s+alerta|limites?)\b[^.?!]{0,30}?\b(?:validad\w+|aprobad\w+)\s+por\b"
    )),
)


def no_data_topic(folded: str) -> str | None:
    """The catalog topic a question about something Book1 does not hold is, read from the words (HN-1)."""
    return next((topic for topic, rx in _NO_DATA_CUES if rx.search(folded)), None)


def recognize_no_source(ctx: RecognizerContext) -> Recognition | None:
    """HN-1: a mention of a `no_source` topic of the catalog (pipeline, EBIT, NPS, competitors, forecast, BAU, CoPQ,
    overhead, the CCI% of the backlog) is `sin_fuente(topic)` with the catalog's text, whatever else the question names:
    the first gate answered «Asumo Revenue» to «dame el NPS de Airbus». Two different topics -> two readings -> None.
    HN-2: a period other than the loaded one («octubre») with no topic is `sin_fuente(period)`."""
    table = ctx.table
    topics = {
        r.binding.name
        for m in table.mentions
        for r in m.candidates
        if r.type == "no_source_topic" and r.binding.name and r.binding.name not in _OPEN_TOPICS
    }
    if len(topics) == 1 and not table.unknown:
        topic = next(iter(topics))
        ids = tuple(m.id for m in table.mentions if m.has("no_source"))
        return Recognition(recognizer="no_source", output="sin_fuente", term=topic, mentions=ids,
                           policy_rule="HN-1", reason="no_source topic")  # fmt: skip
    if not topics and not table.unknown and not table.numbers and (cue := no_data_topic(ctx.nq.folded)) is not None:
        if cue in ctx.lexicon.no_source:  # the catalog proves it: no topic there, no denial (QV-22)
            return Recognition(recognizer="no_source", output="sin_fuente", term=cue, mentions=(), policy_rule="HN-1",
                               reason="no_source cue")  # fmt: skip
    other = [m for m in table.mentions if m.type == "time" and m.first.binding.key == "other"]
    if len(other) == 1 and not topics and not table.unknown and not table.numbers:
        return Recognition(recognizer="no_source", output="sin_fuente", asked=other[0].text, mentions=(other[0].id,),
                           policy_rule="HN-2", reason="period not loaded")  # fmt: skip
    return None


# ---------------------------------------------------------------- CL-3: a superlative with no measure asks which
_SUPERLATIVE = re.compile(
    r"\b(?:el|la|los|las)\s+(?:mejor(?:es)?|peor(?:es)?)\s+(?:cliente|clientes|cuenta|cuentas|sub-?cg|cluster|clusters|bloque|bloques|responsable|responsables)\b"
    r"|^\s*¿?\s*(?:dime\s+|dame\s+)?(?:el|los)\s+top\s*\d*\s*\??\s*$|\bel\s+top\s*\d+\b[^?]{0,15}$"
    r"|^\s*¿?\s*(?:cuales?\s+(?:son|es)\s+)?(?:los\s+)?(?:mejores|peores)\s*\??\s*$"
)
_MEASURE_TYPES = frozenset({"metric", "vs_cue", "form_cue", "glossary"})


def _focus_has_measure(state: Any | None) -> bool:
    """True when the data focus in force already carries a measure (a ranking, a comparison…): a measure-less
    superlative then inherits it, it does not reopen CL-3."""
    focus = getattr(state, "focus", None)
    if focus is None or not focus.query.steps:
        return False
    sid = focus.query.show[-1] if focus.query.show else focus.query.steps[-1].id
    step = next((x for x in focus.query.steps if x.id == sid), None)
    return bool(step is not None and step.measures)


def recognize_superlative(ctx: RecognizerContext) -> Recognition | None:
    """CL-3, deterministic: «el mejor cliente», «los peores», «dime el top» with no measure in the question asks which
    measure, with no LLM involved (the first gate's LLM answered «Asumo Revenue»). Any measure, comparison or output
    mention means the question is not measure-less and goes on."""
    nq, table = ctx.nq, ctx.table
    if not _SUPERLATIVE.search(nq.folded) or table.unknown:
        return None
    if any(m.type in _MEASURE_TYPES and not m.weak for m in table.mentions):
        return None
    if any(m.type == "output_cue" and m.first.binding.key not in {"ranking", None} for m in table.mentions):
        return None
    # TODO(D-6, design 20 §6): the default axis of a superlative inside a perimeter below Sub-CG is still the translator's
    # (rule 17: Sub-CG); the controller has not confirmed «one level below the focus». Nothing is decided here.
    if _focus_has_measure(ctx.state):
        return (
            None  # «dame solo el top 3» over a ranking in force: the measure is the focus's, nothing to ask
        )
    return Recognition(recognizer="superlative", output="aclarar", slot="metric", policy_rule="CL-3",
                       reason="superlative without a measure")  # fmt: skip


# ---------------------------------------------------------------- «¿cómo vamos?»: the four headline KPIs
_HEADLINE = re.compile(
    r"^(?:y\s+)?(?:"
    r"como\s+(?:vamos|va|llevamos|nos\s+va|me\s+va|nos\s+esta\s+yendo|esta|estamos|estan|anda|andamos|andan)\b"
    r"|que\s+tal\s+(?:vamos|va|esta|estamos|anda|el\s+mes|el\s+cierre|este\s+mes|todo|spp)\b"
    r"|(?:(?:dame|dime|ponme|quiero|necesito)\s+)?(?:un\s+|el\s+)?resumen\b"
    r")"
)
HEADLINE_CUE = _HEADLINE  # public: the plan-level reading of the same cue (qpl/asked.py)
_HEADLINE_MAX_TOKENS = 8
_HEADLINE_OK_TYPES = frozenset({"filler", "courtesy", "time"})


def _headline_perimeter(m: Mention) -> bool:
    """A perimeter the four-KPI answer has: a Responsable block, a named set (Top Client, Mid Market: the lens cards, with
    severity), and ONE value of a dimension, a client or a cluster or a Sub-CG (the engine's four KPIs, no severity: ISSUE-075,
    decisión del controller 2026-11-04). A union, a set of values or an ambiguity with no default reading is another question."""
    if m.ambiguous and m.default_reading is None:
        return False
    b = m.first.binding
    if m.type == "block":
        return True
    if m.type == "set":
        return b.name in {"top_client", "mid_market"} and b.member is None
    return m.type in {"client", "dim_value"} and b.kind == "filter" and bool(b.dim) and len(b.values) == 1


_HEADLINE_AXIS_WORDS = frozenset({"cluster", "clusters", "cliente", "sub-cg", "subcg", "sub cg"})


def recognize_headline(ctx: RecognizerContext) -> Recognition | None:
    """«¿cómo vamos?», «¿qué tal el mes?», «resumen», «¿cómo va SPP?»: no metric named, so the answer is the four headline
    KPIs of the perimeter (Revenue, Sales, CCI%, Missing Rev) with their deviation frente a plan (and their severity when the
    perimeter is a lens), never an assumed Revenue (decisión del controller 2026-11-04). The only other mentions it takes are ONE perimeter, the period word
    («este mes») and the product itself («SPP»); a metric, a vs cue, an output, a number or an unknown name is another
    question and goes on."""
    nq, table = ctx.nq, ctx.table
    folded = re.sub(r"[¿?¡!.,;:]", " ", nq.folded).strip()
    folded = re.sub(r"\s+", " ", folded)
    if not _HEADLINE.search(folded) or len(folded.split()) > _HEADLINE_MAX_TOKENS or table.unknown or table.numbers:
        return None
    perimeter: list[str] = []
    consumed: list[str] = []
    axis_words = 0
    for m in table.mentions:
        if m.weak or m.type in {"filler", "courtesy"}:
            continue
        txt = fold_text(m.text)
        if m.type == "time" and m.first.binding.key in {"loaded", "this_month"} or txt in {"este mes", "el mes", "cierre", "el cierre", "mes"}:
            consumed.append(m.id)
        elif m.type == "axis" and txt == "mes":
            consumed.append(m.id)
        elif m.type == "axis" and txt in _HEADLINE_AXIS_WORDS:
            consumed.append(m.id)  # «el cluster OEMs», «el cliente Airbus»: the word names the kind of the perimeter
            axis_words += 1
        elif m.type in _PERIMETER_TYPES and txt in _PRODUCT_WORDS:
            consumed.append(m.id)  # «SPP», «el cierre»: the product itself, not a perimeter
        elif _headline_perimeter(m):
            perimeter.append(m.id)
        else:
            return None
    if len(perimeter) > 1 or (axis_words and not perimeter):
        return None
    return Recognition(recognizer="headline", output="meta", meta_source="headline", mentions=tuple(perimeter),
                       consumes=tuple(consumed), reason="how-are-we-doing with no metric")  # fmt: skip


DEFAULT_RECOGNIZERS: tuple[Recognizer, ...] = (
    recognize_definition,
    recognize_no_source,
    recognize_actions,
    recognize_headline,
    recognize_superlative,
    recognize_meta_followup,
    recognize_meta,
    _provenance_as_meta,
)


def recognize(
    nq: NormQuestion,
    table: MentionTable,
    lexicon: Lexicon,
    state: Any | None = None,
    recognizers: Sequence[Recognizer] = DEFAULT_RECOGNIZERS,
) -> Recognition | None:
    """The first recogniser that is sure, in order; None sends the question on (cache, then translator)."""
    ctx = RecognizerContext(nq=nq, table=table, lexicon=lexicon, state=state)
    for rec in recognizers:
        out = rec(ctx)
        if out is not None:
            return out
    return None


__all__ = [
    "DEFAULT_RECOGNIZERS", "Recognition", "Recognizer", "RecognizerContext", "rank_glossary", "recognize",
    "recognize_actions", "recognize_definition", "recognize_headline", "recognize_meta", "recognize_meta_followup", "recognize_no_source",
    "recognize_superlative",
]  # fmt: skip
