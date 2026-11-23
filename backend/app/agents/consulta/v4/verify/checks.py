"""Verifier v3, VC-01…VC-13 (design 18 §8.2): properties of TYPED objects, never a regex over free prose to decide
what the answer means.

Why: v2's semcheck judged prose and so rejected true answers (fixed-bound plausibility: Grifols B2B 22x, Adecco 20 k$)
while verifying wrong plans (a dropped filter, a "no hay" about data the engine has). Here:
  - the HARD checks (VC-01…10, 13) block the figures; each is structural (a figure with no `Fact`, a mention the plan
    dropped, an identity that does not add up);
  - the SOFT checks (VC-11, 12) only annotate: a true-but-odd value is shown with its `n/s` mark or its base. The
    ranges come from the data (siblings in the load), never from a constant;
  - the few text scans (figures, unit, extreme words, negations, hygiene) run on the RENDERED text, because that is
    what the user reads, and compare it with facts: they never judge meaning.
A check that raises is a failed check (`verifier_error`, a bug): the verifier never lets through what it could not read.

Each check is `vcNN(v: VerifyInput) -> list[Finding]`; `CHECKS` maps the id to (class, function).

TRACE: design 18 §8.1, §8.2, §9.1; ADR-0038 (D-V3-9)
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from app.agents.consulta.semantic import fold
from app.agents.consulta.v4.qpl import canonical
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import (
    Axis,
    Cmp,
    PAll,
    Patch,
    Query,
    Step,
)
from app.agents.consulta.v4.qpl.validate import RULES, ValidationContext, walk
from app.agents.consulta.v4.qpl.winner import asks_cumple
from app.agents.consulta.v4.verify._contract import (
    AnswerDocP,
    ExecResultP,
    FactP,
    RangeProvider,
    Rendered,
    StepResultP,
)
from app.agents.consulta.verify import candidates
from app.engine.decompose import DISPLAY_TOL

log = logging.getLogger(__name__)

Kind = Literal["fail", "annotate"]


# ---------------------------------------------------------------- types
@dataclass(frozen=True)
class Finding:
    """One result of a check. `fail` blocks the figures; `annotate` adds `caveat` (VC-11, VC-12) and never blocks."""

    check: str
    kind: Kind
    code: str  # short machine reason: number_without_fact, unit_mismatch, identity_bridge, ...
    message_es: str  # internal/readable reason (may quote what failed; NEVER shown to the user as is: see verdict.REASONS)
    path: str = ""
    fact_id: str | None = None
    caveat: str | None = None  # annotate: the text the render must add to `caveats`
    bug: bool = False  # an engine/template/verifier fault, not a plan fault (§8.4)


@dataclass(frozen=True)
class VerifyInput:
    """Everything a check may read: question mentions (`ctx`), the executed bound plan, the exec results with
    provenance, the `AnswerDoc` and its render."""

    plan: Query  # bound, after applying the patch: what was EXECUTED
    ctx: ValidationContext  # mention table, numbers, provenance, focus (as in qpl.validate)
    exec: ExecResultP
    doc: AnswerDocP
    rendered: Rendered
    catalog: Catalog
    patch: Patch | None = None  # the patch applied this turn (VC-10)
    ranges: RangeProvider | None = None  # sibling ranges of the load (VC-11); None = no range annotation
    labels: Mapping[str, str] = field(
        default_factory=dict
    )  # label id -> text the sentence slots point at (BuiltAnswer.labels)
    claims: tuple[
        Any, ...
    ] = ()  # `BoundTurn.claims`: figures the user asserted (F12), compared in `verify()`
    question: str = ""  # the user's words of this turn (VC-15 reads its follow-up cues); "" = unknown
    prior_turns: int = 0  # turns the conversation had before this one (0 = the first message)
    asked: str = ""  # the words behind the plan when `question` is "" (a clicked option keeps the ones it answers)
    picked: bool = False  # the plan is an option of a clarification the user picked (VC-10: the option is their choice)

    # -------- derived helpers (cheap, used by several checks)
    @property
    def steps(self) -> dict[str, StepResultP]:
        return {s.id: s for s in self.exec.steps}

    def shown_ids(self) -> list[str]:
        return list(self.plan.show) or [self.plan.steps[-1].id]

    def shown_steps(self) -> Iterator[tuple[Step, StepResultP]]:
        res = self.steps
        for sid in self.shown_ids():
            ps = next((s for s in self.plan.steps if s.id == sid), None)
            if ps is not None and sid in res:
                yield ps, res[sid]


def _fail(
    check: str, code: str, msg: str, path: str = "", fact_id: str | None = None, bug: bool = False
) -> Finding:
    return Finding(check, "fail", code, msg, path, fact_id, bug=bug)


def _qv_findings(check: str, errs: Iterable[Any], bug: bool = False) -> list[Finding]:
    return [_fail(check, e.code, e.message_es, e.path, bug=bug) for e in errs]


# ---------------------------------------------------------------- text helpers
_FENCE = re.compile(r"```[ \t]*\w*[ \t]*\n?.*?```", re.S)
_UI_ID = re.compile(r"```[ \t]*(?:ui|chart)\s*(\{.*?\})\s*```", re.S)
_ANY_UI = re.compile(r"```[ \t]*(?:ui|chart)\b", re.I)
_LIST_MARK = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+", re.M)
_URL = re.compile(r"https?://\S+|/explore/\S+|/lens/\S+")
_LINK_TARGET = re.compile(r"\]\([^)]*\)")
_TOK = re.compile(r"(?<![\w.,/#-])(?P<num>[−–-]?\d[\d.,]*)(?:\s*(?P<unit>k\$|k€|pp|%|x|meses|mes)(?![\w]))?")
_YEAR = re.compile(r"^(19|20)\d{2}$")
_MONEY_PCT = {"k$", "k€", "%", "pp"}
_UNIT_ALIAS = {"ratio": "x", "×": "x", "mes": "meses", "months": "meses"}
_ENGINE_TO_DISPLAY = {
    "k$": {"k$"}, "k€": {"k€"}, "ratio": {"%", "x"}, "pp": {"pp"}, "months": {"meses"}, "count": {"count"},
}  # fmt: skip
_STRUCT_KEYS = frozenset(
    {"rank", "n", "index", "idx", "order", "limit", "width", "height", "decimals", "size", "position", "i"}
)


def _unit(u: str | None) -> str:
    u = (u or "").strip()
    return _UNIT_ALIAS.get(u, u)


def _tokens(text: str) -> list[tuple[str, str | None]]:
    """(number token, unit read or None) of a text, es-ES and en tolerant."""
    out = []
    for m in _TOK.finditer(text):
        out.append((m.group("num").rstrip(".,"), _unit(m.group("unit")) or None))
    return out


def _vals(token: str) -> list[tuple[float, int]]:
    return [(abs(v), d) for v, d in candidates(token)]


def _close(cands: list[tuple[float, int]], pool: Iterable[float]) -> bool:
    pool = list(pool)
    for val, dec in cands:
        tol = 0.5 * 10**-dec + 1e-9
        if any(abs(p - val) <= tol for p in pool):
            return True
    return False


def _fact_pool(f: FactP) -> list[float]:
    out = [abs(v) for tok, _ in _tokens(f.display) for v, _d in _vals(tok)]
    if f.value is not None:
        out.append(abs(float(f.value)))
    return out


def _strip_fences(text: str) -> str:
    return _FENCE.sub(" ", text)


_FIXED_TEXT = frozenset({"definicion", "sin_fuente", "refusal", "unavailable", "aclarar"})


def prose(rendered: Rendered, doc: AnswerDocP, labels: Iterable[str] = ()) -> str:
    """The text the user reads with figures, minus what code wrote and is not a result: ui fences, links, list marks,
    footer, `understood`, assumptions, caveats and entity labels (a label may hold digits: `3M`, `Sub-CG 0`)."""
    t = _strip_fences(rendered.answer_md)
    for s in (doc.headline, *doc.body):  # catalog text (definition, sin_fuente, refusal) is not a result
        if s.template.split(".")[0] in _FIXED_TEXT:
            for val in s.slots.values():
                if val and val not in {f.id for f in doc.facts}:
                    t = t.replace(str(val), " ")
    t = _LINK_TARGET.sub("]", t)
    t = _URL.sub(" ", t)
    t = _LIST_MARK.sub("", t)
    for s in (doc.footer, doc.understood, *doc.assumptions, *doc.caveats):
        if s and s.strip():
            t = t.replace(s, " ").replace(s.strip("* "), " ")
    for lab in sorted({lb for lb in labels if lb}, key=len, reverse=True):
        t = re.sub(re.escape(lab), " ", t, flags=re.I)
    return t


def _all_labels(v: VerifyInput) -> set[str]:
    out = {f.label for f in v.doc.facts} | set(v.labels.values())
    for sr in v.exec.steps:
        out |= {r.label for r in sr.rows}
        out |= {f.label for f in sr.facts}
    return {x for x in out if x}


def _walk_json(obj: Any, key: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(obj, Mapping):
        for k, x in obj.items():
            yield from _walk_json(x, str(k))
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            yield from _walk_json(x, key)
    else:
        yield key, obj


def _component_text(v: VerifyInput) -> str:
    return json.dumps(dict(v.rendered.components), ensure_ascii=False, default=str)


def _displayed(f: FactP, v: VerifyInput) -> bool:
    return f.display in v.rendered.answer_md or f.display in _component_text(v)


def _structural_ints(v: VerifyInput) -> set[float]:
    """Integers that are not results: limits, row counts, totals, exclusion counts, numbers the user wrote."""
    s: set[float] = {0.0, 1.0}
    for _, n, _st in walk(v.plan):
        if isinstance(n, Step) and n.limit:
            s.add(float(n.limit))
        if isinstance(n, Cmp) and n.threshold.value is not None:
            s |= {abs(float(n.threshold.value)), abs(float(n.threshold.value)) * 100}
    for num in (v.ctx.numbers or {}).values():
        s.add(abs(float(num.value)))
    for sr in v.exec.steps:
        shown = len(sr.rows)
        s |= {float(shown), float(sr.rows_total)}
        for x in (sr.matched_total, sr.universe_total):
            if x is not None:
                s.add(float(x))
        if sr.matched_total is not None:
            s.add(float(sr.matched_total - shown))
        s.add(float(sr.rows_total - shown))
        s |= {float(e.n) for e in sr.excluded}
    return s


# ---------------------------------------------------------------- VC-01 provenance
def vc01(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    exec_facts = {f.id: f for sr in v.exec.steps for f in sr.facts}
    for f in v.doc.facts:
        p = f.provenance
        if not p.request_hashes:
            out.append(
                _fail("VC-01", "fact_without_requests", f"El hecho {f.id} no tiene peticiones.", fact_id=f.id)
            )
        if p.load_id != v.exec.load_id:
            out.append(_fail("VC-01", "fact_other_load", f"El hecho {f.id} es de otra carga.", fact_id=f.id))
        if exec_facts and (f.id not in exec_facts or exec_facts[f.id].display != f.display):
            out.append(
                _fail(
                    "VC-01", "fact_not_from_engine", f"El hecho {f.id} no lo produjo el motor.", fact_id=f.id
                )
            )
    known = {c.id for c in v.doc.components} | set(v.rendered.components)
    for m in _UI_ID.finditer(v.rendered.answer_md):
        try:
            cid = str(json.loads(m.group(1))["id"])
        except (ValueError, KeyError, TypeError):
            cid = "<malformed>"
        if cid not in known:
            out.append(_fail("VC-01", "unknown_component", f"El componente {cid} no existe."))
    pool = [x for f in v.doc.facts for x in _fact_pool(f)]
    structural = _structural_ints(v)
    for tok, unit in _tokens(prose(v.rendered, v.doc, _all_labels(v))):
        cands = _vals(tok)
        if not cands or _YEAR.match(tok.lstrip("−–-")):
            continue
        if _close(cands, pool):
            continue
        if unit is None and any(float(d) == 0 and val == int(val) and val in structural for val, d in cands):
            continue
        out.append(_fail("VC-01", "number_without_fact", f"La cifra «{tok}» no corresponde a ningún hecho."))
    for key, leaf in _walk_json(dict(v.rendered.components)):
        if isinstance(leaf, bool) or key in _STRUCT_KEYS or key == "id":
            continue
        if isinstance(leaf, (int, float)):
            if (
                not _close([(abs(float(leaf)), 2)], pool + [x / 100 for x in pool])
                and abs(float(leaf)) not in structural
            ):
                out.append(
                    _fail(
                        "VC-01",
                        "component_number_without_fact",
                        f"El número {leaf} del componente no tiene hecho.",
                    )
                )
        elif isinstance(leaf, str) and key in ("display", "value_display", "text"):
            for tok, _u in _tokens(leaf):
                c = _vals(tok)
                if (
                    c
                    and not _YEAR.match(tok.lstrip("−–-"))
                    and not _close(c, pool)
                    and not any(val in structural and d == 0 for val, d in c)
                ):
                    out.append(
                        _fail(
                            "VC-01",
                            "component_number_without_fact",
                            f"La cifra «{tok}» del componente no tiene hecho.",
                        )
                    )
    out += _alerts_largest(v)
    return out


def _alerts_largest(v: VerifyInput) -> list[Finding]:
    """ISSUE-082: «La mayor es de X» of an alerts answer must be the alert amount of the greatest SIZE among the alert
    values of the same answer (a −1.893,47 is bigger than a −513,77), never the least negative one."""
    said = [
        f
        for s in (v.doc.headline, *v.doc.body)
        if s.template == "meta.alerts.largest"
        for f in v.doc.facts
        if f.id == s.slots.get("F_valor")
    ]
    if not said:
        return []
    amounts = [
        f.value
        for f in v.doc.facts
        if f.label.startswith("Valor de ") and f.unit == "k$" and f.value is not None
    ]
    if amounts and any(abs(f.value or 0.0) + 0.005 < max(abs(a) for a in amounts) for f in said):
        return [
            _fail(
                "VC-01",
                "alerts_largest_not_largest",
                "«La mayor» de una respuesta de alertas no es el importe de mayor tamaño de sus alertas.",
                bug=True,
            )
        ]
    return []


# ---------------------------------------------------------------- VC-02 units
_ARITH = re.compile(
    r"\b(?:suma|sumando|sumados|resta|restando|diferencia\s+de|en\s+conjunto|combinad[oa]s?)\b|\s\+\s", re.I
)


def _fact_unit_expected(cat: Catalog, metric: str) -> set[str] | None:
    u = cat.measure_unit(metric) or cat.sections.target_units.get(metric)
    return _ENGINE_TO_DISPLAY.get(u or "")


def _is_ns(f: FactP) -> bool:
    return "n/s" in f.flags or f.display.startswith("n/s")


def vc02(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    cat = v.catalog
    for f in v.doc.facts:
        want = _fact_unit_expected(cat, f.metric)
        have = _unit(f.unit)
        if want is not None and f.formula and not cat.has_measure(f.formula) and want & {"%", "x"}:
            want = want | {"pp", "pb"}  # FR-2: a DERIVED difference of a ratio (comparar's gap) is in pp / pb
        if want is not None and have not in want:
            out.append(
                _fail(
                    "VC-02",
                    "unit_not_the_measures",
                    f"El hecho {f.id} va en {f.unit} y su medida en {sorted(want)}.",
                    fact_id=f.id,
                )
            )
        if have in _MONEY_PCT and have not in f.display and not _is_ns(f):
            out.append(
                _fail(
                    "VC-02",
                    "display_without_unit",
                    f"La cifra del hecho {f.id} no lleva su unidad.",
                    fact_id=f.id,
                )
            )
        # a ratio of ratios (CCI% B/(W) LFY = k$/k$ minus k€/k€) mixes no currency: only an AMOUNT whose leaves mix is a mix
        if f.formula and cat.has_measure(f.formula) and cat.measure_unit(f.formula) in ("k$", "k€"):
            leaves = cat.leaves(f.formula)
            us = {cat.measure_unit(x) for x in leaves} & {"k$", "k€"}
            if len(us) > 1:
                out.append(
                    _fail(
                        "VC-02",
                        "currency_mix",
                        f"La fórmula del hecho {f.id} combina k$ con k€.",
                        fact_id=f.id,
                    )
                )
    pool_by_unit: list[tuple[list[float], str]] = []
    for f in v.doc.facts:
        if _is_ns(f):
            # FR-3: the display of a «n/s» fact is its REASON («base PY 0,45 k€ < 50,00 k€»): each figure there carries
            # its own unit, which is not the fact's (a GILC% in %), so it is read as written.
            pool_by_unit += [([x for x, _d in _vals(tok)], u or "") for tok, u in _tokens(f.display)]
        else:
            pool_by_unit.append((_fact_pool(f), _unit(f.unit)))
    structural = _structural_ints(v)
    for tok, unit in _tokens(prose(v.rendered, v.doc, _all_labels(v))):
        cands = _vals(tok)
        if not cands:
            continue
        matching = {u for pool, u in pool_by_unit if _close(cands, pool)}
        if not matching:
            continue  # a figure with no fact is VC-01's
        if unit is not None and unit not in matching:
            out.append(
                _fail(
                    "VC-02",
                    "unit_mismatch",
                    f"«{tok} {unit}» no es la unidad del hecho ({sorted(matching)}).",
                )
            )
        elif (
            unit is None
            and matching <= _MONEY_PCT
            and not any(d == 0 and val in structural for val, d in cands)
        ):
            out.append(
                _fail("VC-02", "unit_missing", f"La cifra «{tok}» va sin su unidad ({sorted(matching)}).")
            )
    for sent in re.split(r"(?<=[.!?\n])\s+", prose(v.rendered, v.doc, _all_labels(v))):
        us = {u for _t, u in _tokens(sent) if u in ("k$", "k€")}
        if len(us) > 1 and _ARITH.search(sent):
            out.append(
                _fail("VC-02", "currency_mix_sentence", "Una frase combina k$ con k€ en una operación.")
            )
    shown_units = {u for _t, u in _tokens(prose(v.rendered, v.doc, _all_labels(v))) if u in ("k$", "k€")}
    if shown_units == {"k$", "k€"} and "sin convertir" not in v.rendered.answer_md:
        out.append(  # ISSUE-087 (non-negotiable 4): k€ beside k$ never goes without the «sin convertir» note
            _fail("VC-02", "k_eur_without_note", "Hay k€ junto a k$ sin la nota «sin convertir».", bug=True)
        )
    return out


# ---------------------------------------------------------------- VC-03 / VC-04 plan <-> question
def _is_whole_close(m: Any) -> bool:
    """«el total SPP», «todo el cierre»: an entity mention whose reading is the whole close (it has no value)."""
    return m.type in ("set", "client", "dim_value") and m.value is None and m.resolution != "none"


def _whole_close_used(plan: Query) -> bool:
    """True when the executed plan reads the whole close somewhere (a `PAll` perimeter or side) or restricts nothing
    at all (no perimeter atom anywhere: the default perimeter IS the whole close)."""
    atoms = False
    for _p, n, _s in walk(plan):
        kind = type(n).__name__
        if kind == "PAll":
            return True
        atoms = atoms or kind in ("PFilter", "PSet", "PLens", "PMention", "SwapMention")
    return not atoms


def vc03(v: VerifyInput) -> list[Finding]:
    """QV-05 on the EXECUTED plan: every material mention consumed, output/comparison signals coherent.

    A mention that reads as the WHOLE close consumed nothing the bound plan can show once `bind` turned it into `PAll`
    (or into no perimeter at all), so it counts as used when the executed plan reads the whole close somewhere. A plan
    whose only perimeters are other atoms (a focus filter a patch did not reset) still fails: that is a dropped mention (false rejection
    cause FR-1, «b2b del total spp»)."""
    errs = RULES["QV-05"](v.plan, v.catalog, v.ctx)
    if errs and _whole_close_used(v.plan):
        mi = v.ctx.mentions or {}
        errs = [e for e in errs if not (e.code == "QV-05" and e.path in mi and _is_whole_close(mi[e.path]))]
    out = _qv_findings("VC-03", errs)
    out += _named_entity_lost(v)
    out += _assertion_without_comparison(v)
    out += _no_source_topic_answered(v)
    out += _attainment_not_asked(v)
    out += _cumple_not_by_variation(v)
    out += _order_measure_not_shown(v)
    out += _threshold_mismatch(v)
    out += _small_accounts_not_separated(v)
    return out


_SEPARATE = re.compile(r"\b(?:separ\w+|aparte|por\s+separado|distingu\w+)\b")
_SMALL_WORDS = re.compile(r"\bpequen[ao]s?\s+cuentas?\b|\bcuentas?\s+pequen[ao]s?\b|\bsmall\s+accounts?\b|\bsub-?\s?cg\s+0\b")


def _small_sides(p: Any, out: list[bool] | None = None, negated: bool = False) -> list[bool]:
    """The small-accounts atoms of a perimeter: True = the perimeter keeps them, False = it leaves them out («todo menos pequeñas cuentas»)."""
    out = [] if out is None else out
    kind = type(p).__name__
    if kind == "PSet" and p.name == "small_accounts":
        out.append(not negated)
    elif kind == "PNot":
        _small_sides(p.arg, out, not negated)
        _small_sides(p.within, out, negated)
    elif kind in ("PUnion", "PIntersect"):
        for a in p.args:
            _small_sides(a, out, negated)
    return out


def _small_accounts_not_separated(v: VerifyInput) -> list[Finding]:
    """«Separa las pequeñas cuentas»: the user asks for BOTH halves, the small accounts and the rest. A plan whose perimeter leaves them
    out and shows them nowhere, or shows ONLY them (a bridge shows them as its own step), answers one half of what the user asked to separate (golden G12).
    Re-translated once."""
    from app.agents.consulta.v4.ingress.normalize import fold_text

    text = fold_text(v.question or v.asked or "")
    if not (_SEPARATE.search(text) and _SMALL_WORDS.search(text)):
        return []
    sides: list[bool] = []
    shown = [ps for ps, _sr in v.shown_steps() if ps.output in _DATA_OUTPUTS]
    for ps in shown:
        sides += _small_sides(ps.perimeter)
    both = True in sides and False in sides  # a plan of the small accounts only is the other half of the split (golden G12 in v4j)
    if not shown or not sides or both or any(ps.output == "puente" for ps in shown):
        return []
    return [
        _fail(
            "VC-03",
            "small_accounts_not_separated",
            "La pregunta pide separar las pequeñas cuentas y el plan solo muestra una mitad: las deja fuera o no muestra nada más.",
            f"steps[{shown[0].id}].perimeter",
        )
    ]


def _no_source_topic_answered(v: VerifyInput) -> list[Finding]:
    """A question about something Book1 does not hold (contract dates, who validated the thresholds, a monthly series with one
    month loaded) answered with a ranking, a total or a list of something else: the real figures are of ANOTHER question
    (hold-out INTENT / SERIES). The topic is read from the words (`recognizers.no_data_topic`); only `sin_fuente` answers it."""
    from app.agents.consulta.v4.ingress.normalize import fold_text
    from app.agents.consulta.v4.resolve.recognizers import no_data_topic

    topic = no_data_topic(fold_text(v.question or v.asked))
    if topic is None:
        return []
    return [
        _fail(
            "VC-03",
            "no_source_topic_answered",
            f"La pregunta es sobre «{topic}», que Book1 no trae, y la respuesta muestra {ps.output} de otra cosa.",
            f"steps[{ps.id}]",
        )
        for ps, _sr in v.shown_steps()
        if ps.output in _DATA_OUTPUTS or ps.output == "meta"
    ][:1]


def _assertion_without_comparison(v: VerifyInput) -> list[Finding]:
    """«Pon que LS supera el plan»: the answer can only correct it with the engine's own comparison. A plan that shows the
    bare figure (no frente-a-plan measure) leaves the claim neither refuted nor confirmed (hold-out PRESSURE)."""
    from app.agents.consulta.v4.outputs.assertion import assertion_claim

    if assertion_claim(v.question or v.asked) is None:
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.output == "valor" and not ps.group_by and not any(m.vs is not None and m.vs.base == "plan" for m in ps.measures):
            out.append(
                _fail(
                    "VC-03",
                    "assertion_without_comparison",
                    "La pregunta pide afirmar algo frente al plan y la respuesta no muestra la comparación con el plan.",
                    f"steps[{ps.id}]",
                )
            )
    return out


def _named_entity_lost(v: VerifyInput) -> list[Finding]:
    """A name the question gives and the close does not have (HN-4) cannot be dropped by a plan that answers with figures:
    «el bloque ZZ» answered with the whole close is a wrong perimeter shown as verified (hold-out ENTITY-DROP). Only an
    honest-no, a clarification, a definition or a meta answer (a sheet / source word is no entity) may leave it unused.
    Re-translated once; then the fallback, never a figure."""
    names = getattr(v.ctx, "unknown_entities", ())
    if not names:
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.output in _DATA_OUTPUTS:
            out.append(
                _fail(
                    "VC-03",
                    "named_entity_lost",
                    f"La pregunta nombra «{names[0]}» y el cierre no lo tiene: el plan responde {ps.output} sin él.",
                    f"steps[{ps.id}]",
                )
            )
            break
    return out


def _threshold_mismatch(v: VerifyInput) -> list[Finding]:
    """The condition the answer used is the question's threshold (ISSUE-084): comparator, sign and value. «por debajo del
    plan en más de 100k» is a deviation `< −100 k$`; a plan that tests `< 0 y < 100`, `> −100` or a lost 0 is rejected and
    re-translated once. Only a question with a threshold phrase and a plan with conditions is judged."""
    if not v.question:
        return []
    from app.agents.consulta.v4.ingress.normalize import normalize
    from app.agents.consulta.v4.resolve.thresholds import read_thresholds, unmatched

    reads = read_thresholds(normalize(v.question))
    out: list[Finding] = []
    for r, leaves in unmatched(v.plan, reads, v.catalog):
        have = ", ".join(f"{n.measure.key} {n.cmp} {n.threshold.value}" for n in leaves)
        said = f"{r.cmp} {r.value:g} {r.unit or ''}" + (f" y {r.other[0]} {r.other[1]:g}" if r.other else "")
        out.append(
            _fail(
                "VC-03",
                "threshold_mismatch",
                f"La pregunta dice «{said}» y el plan condiciona con: {have}.",
                "condition",
            )
        )
    return out


_RELATIVE_FORMS = ("pct", "pp", "attainment")


def _cumple_not_by_variation(v: VerifyInput) -> list[Finding]:
    """«¿quién cumple mejor?» is the % against the plan, never the size (decisión del controller 2026-11-04, ISSUE-062). A
    `comparar` that names a winner for such a question follows its FIRST measure: a level, or an absolute gap, would
    crown the bigger side (ELE -51,79 % «lost» to Accenture Edge -52,59 % by Sales). Re-translated once by the verifier."""
    if not asks_cumple(v.question or v.asked):
        return []
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        if ps.output != "comparar" or ps.sides is None or ps.sides.winner == "none" or not ps.measures:
            continue
        lead = ps.measures[0]
        if lead.vs is None or lead.vs.form not in _RELATIVE_FORMS:
            out.append(
                _fail(
                    "VC-03",
                    "cumple_not_by_variation",
                    f"La pregunta es de cumplimiento y el ganador se decide por {lead.key}"
                    f"{'' if lead.vs is None else ' (' + lead.vs.form + ')'}, no por el % frente al plan.",
                    f"steps[{ps.id}].measures[0]",
                )
            )
    return out


def _order_measure_not_shown(v: VerifyInput) -> list[Finding]:
    """A shown ranking is ordered by a measure of the page. A rank by Revenue vs plan listed with Missing Revenues
    answers «who is worst in Revenue» under a headline that says so, with figures of another measure that the reader
    takes for the ranked one (a patch that swapped the measures and left the order, WRONG-VERIFIED C06). The same
    measure in another form (level shown, ordered by its gap) is fine: the headline names the order."""
    out: list[Finding] = []
    for ps, _sr in v.shown_steps():
        by = ps.order.by if ps.order is not None else None
        if ps.output != "ranking" or by is None or isinstance(by, str):
            continue
        if not any(by.key in _accepted_keys(v.catalog, m) or m.key == by.key for m in ps.measures):
            out.append(
                _fail(
                    "VC-03",
                    "order_measure_not_shown",
                    f"El ranking se ordena por {by.key} y esa medida no está en la respuesta.",
                    f"steps[{ps.id}].order",
                )
            )
    return out


def _attainment_not_asked(v: VerifyInput) -> list[Finding]:
    """«vs plan %» is the DEVIATION % (Revenue B/(W) Plan / Plan); attainment (118 %) is only for «cumplimiento»
    (coordinator decision of the first-gate triage, S038 / S058 / S204). A measure the focus did not already carry
    that compares as attainment needs a form mention that says so."""
    if v.ctx.mentions is None:
        return []
    said = any(m.type == "form" and m.value == "attainment" for m in v.ctx.mentions.values())
    kept = set()
    if v.ctx.focus is not None:
        kept = {
            (ms.key, ms.vs.base)
            for _p, ms, _s in walk(v.ctx.focus)
            if type(ms).__name__ == "MeasureSpec" and ms.vs is not None and ms.vs.form == "attainment"
        }
    out: list[Finding] = []
    for path, ms, _s in walk(v.plan):
        if type(ms).__name__ == "MeasureSpec" and ms.vs is not None and ms.vs.form == "attainment":
            if not said and (ms.key, ms.vs.base) not in kept:
                out.append(
                    _fail(
                        "VC-03",
                        "attainment_not_asked",
                        f"{ms.key} se comparó como cumplimiento y la pregunta no dice «cumplimiento».",
                        path,
                    )
                )
    return out


def vc04(v: VerifyInput) -> list[Finding]:
    """QV-06 (perimeter provenance) + QV-14 (same-family sides) on the executed plan."""
    out = _qv_findings("VC-04", RULES["QV-06"](v.plan, v.catalog, v.ctx))
    out += _qv_findings("VC-04", RULES["QV-14"](v.plan, v.catalog, v.ctx))
    if v.ctx.provenance is None and _has_atoms(v.plan):
        out.append(
            _fail(
                "VC-04",
                "provenance_not_provided",
                "El plan tiene filtros y no se aportó su procedencia.",
                bug=True,
            )
        )
    return out


def _has_atoms(plan: Query) -> bool:
    return any(type(n).__name__ in ("PFilter", "PSet", "PLens") for _, n, _s in walk(plan))


# ---------------------------------------------------------------- VC-05 completeness
_NO_MEASURE_OUTPUTS = ("aclarar", "sin_fuente", "meta", "definicion", "acciones")
_COMPOSITION_CAP = 15


def _accepted_keys(cat: Catalog, ms: Any) -> set[str]:
    keys = {ms.key}
    if ms.vs is not None:
        t = cat.comparison_target(ms.key, ms.vs.base, ms.vs.form)
        if t:
            keys |= {t, f"{t} Operations"}
    if ms.variant == "operations":
        keys.add(f"{ms.key} Operations")
    return keys


def _text_all(v: VerifyInput) -> str:
    return v.rendered.answer_md + " " + _component_text(v)


def vc05(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    text = _text_all(v)
    for ps, sr in v.shown_steps():
        if ps.output in _NO_MEASURE_OUTPUTS:
            continue
        if ps.output == "conteo" and not sr.rows and sr.matched_total == 0 and ps.population != "rows":
            continue  # «¿cuántos están en positivo?» -> «0 de N»: nothing met the condition, so no row carries a figure
        for ms in ps.measures:
            keys = _accepted_keys(v.catalog, ms)
            cands = [f for f in sr.facts if f.metric in keys or f.formula in keys]
            if not any(_displayed(f, v) for f in cands):
                out.append(
                    _fail(
                        "VC-05",
                        "measure_missing",
                        f"Falta la medida {ms.key} en la respuesta.",
                        f"steps[{ps.id}]",
                    )
                )
        if ps.output == "comparar":
            for side, cells in dict(sr.data.get("matrix", {})).items():
                for mk, fid in dict(cells).items():
                    f = next((x for x in sr.facts if x.id == fid), None) if fid else None
                    if f is None or not _displayed(f, v):
                        out.append(
                            _fail(
                                "VC-05",
                                "side_measure_missing",
                                f"El lado «{side}» no lleva {mk}.",
                                f"steps[{ps.id}]",
                            )
                        )
        shown = len(sr.rows)
        if ps.output in ("ranking", "conteo") and (ps.condition is not None or ps.output == "conteo"):
            total = sr.matched_total if sr.matched_total is not None else sr.rows_total
            if total > shown and not _declares_rest(text, total, shown):
                out.append(
                    _fail(
                        "VC-05",
                        "truncated_without_figure",
                        f"Se listan {shown} de {total} sin decirlo.",
                        f"steps[{ps.id}]",
                    )
                )
        if ps.output == "composicion" and not ps.group_by:
            out.append(  # a share of an entity over itself: 100 % shown as a weight (hold-out SHARE, ISSUE-094)
                _fail(
                    "VC-05",
                    "composition_without_axis",
                    "Una composición sin eje reparte la medida entre una sola fila: el 100 % de sí misma.",
                    f"steps[{ps.id}]",
                )
            )
        if ps.output == "composicion" and ps.limit is None:
            want = min(sr.rows_total, _COMPOSITION_CAP)
            labels = [r.label for r in sr.rows]
            # the constructor lists the rows that weigh most (by size when the signs are mixed), not the first rows of the
            # engine order: complete = the rows it lists are rows of the result and number the cap or every row
            listed = sum(1 for lab in labels if lab in text)
            if shown < want or listed < want:
                out.append(
                    _fail(
                        "VC-05",
                        "composition_incomplete",
                        "La composición no lista todas las filas.",
                        f"steps[{ps.id}]",
                    )
                )
            if sr.rows_total > _COMPOSITION_CAP and "resto" not in fold(text):
                out.append(
                    _fail("VC-05", "composition_without_rest", "Falta la fila «resto».", f"steps[{ps.id}]")
                )
    return out


def _declares_rest(text: str, total: int, shown: int) -> bool:
    t = fold(text)
    return bool(
        re.search(rf"(?<![\d.,]){total - shown}\s+m[aá]s\b", t)
        or re.search(rf"(?<![\d.,]){total}(?![\d.,])", t)
    )


# ---------------------------------------------------------------- VC-06 identities
def _tol(ref: float, unit: str | None) -> float:
    return (DISPLAY_TOL if unit in ("k$", "k€") else 1e-6) + 1e-9 * abs(ref)


def _step_unit(v: VerifyInput, ps: Step) -> str | None:
    return (
        v.catalog.effective_unit(
            ps.measures[0].key,
            (ps.measures[0].vs.base, ps.measures[0].vs.form) if ps.measures[0].vs else None,
        )
        if ps.measures
        else None
    )


def vc06(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    for ps, sr in v.shown_steps():
        d = dict(sr.data)
        u = _step_unit(v, ps)
        path = f"steps[{ps.id}]"

        def bad(code: str, msg: str, path: str = path) -> None:
            out.append(_fail("VC-06", code, msg, path, bug=True))

        if ps.output == "puente" and {"start", "steps", "end"} <= d.keys():
            tot = float(d["start"]) + sum(float(x) for x in d["steps"])
            if abs(tot - float(d["end"])) > _tol(d["end"], u):
                bad("identity_bridge", "El puente no cuadra: inicio + Σ pasos ≠ fin.")
        elif ps.output == "composicion" and {"rows", "rest", "total"} <= d.keys():
            tot = sum(float(x) for x in d["rows"]) + float(d["rest"])
            if abs(tot - float(d["total"])) > _tol(d["total"], u):
                bad("identity_composition", "La composición no cuadra: Σ filas + resto ≠ total.")
        elif ps.output == "contribucion" and {"contributions", "delta"} <= d.keys():
            tot = sum(float(c["c"]) for c in d["contributions"])
            if abs(tot - float(d["delta"])) > _tol(d["delta"], u):
                bad("identity_contribution", "La contribución no cuadra: Σ cᵢ ≠ Δ.")
        elif ps.output == "drivers" and {"contributions", "delta"} <= d.keys():
            tot = sum(float(c["c"]) for c in d["contributions"])
            if abs(tot - float(d["delta"])) > _tol(d["delta"], u):
                bad("identity_drivers_groups", "Los drivers no cuadran: Σ contribuciones ≠ desviación.")
            ci = d.get("ci")
            if ci and abs(float(ci["volume"]) + float(ci["rate"]) - float(ci["gap"])) > _tol(ci["gap"], "k$"):
                bad("identity_drivers_ci", "Los drivers no cuadran: volumen + margen ≠ ΔContract CI.")
            mix = d.get("mix")
            if mix and abs(float(mix["rate"]) + float(mix["mix"]) - float(mix["delta"])) > _tol(
                mix["delta"], None
            ):
                bad("identity_drivers_mix", "Los drivers no cuadran: tasa + mezcla ≠ ΔCCI%.")
            disp = d.get("parts_display")
            if disp:  # what the user reads: groups + small accounts + «resto» close to the gap at displayed precision
                scale = 100.0 if d.get("unit") == "pp" else 1.0
                if abs(sum(float(x) for x in disp) - round(float(d["delta"]) * scale, 2)) > 0.011:
                    bad(
                        "identity_drivers_display",
                        "Los drivers no cuadran en pantalla: partes + resto ≠ desviación.",
                    )
        elif ps.output == "conteo":
            m, listed, rec = sr.matched_total, d.get("listed"), d.get("recount")
            if m is not None and listed is not None and listed > m:
                bad("identity_count_listed", "Se listan más miembros que el total que cumple.")
            if m is not None and rec is not None and rec != m:
                bad("identity_count_recount", "El recuento no coincide con el recalculado.")
        elif ps.output == "ranking" or (ps.output == "comparar" and sr.order_key):
            msg = _order_issue(sr)
            if msg:
                bad("identity_order", msg)
    return out


def _order_issue(sr: StepResultP) -> str | None:
    if not sr.order_key or len(sr.rows) < 2:
        return None
    vals = [(r.values.get(sr.order_key), r.label) for r in sr.rows if r.values.get(sr.order_key) is not None]
    if sr.order_dir == "abs":
        vals = [(abs(x), lab) for x, lab in vals]
    for (a, _), (b, _) in zip(vals, vals[1:], strict=False):
        desc = sr.order_dir in ("desc", "abs")
        if (desc and a < b - 1e-12) or (sr.order_dir == "asc" and a > b + 1e-12):
            return "Las filas mostradas no están ordenadas por la clave declarada."
    return None


# ---------------------------------------------------------------- VC-07 extreme claims
_MAX_CUE = r"lidera|encabeza|gana|es\s+el\s+(?:mayor|más\s+alto|mejor)|con\s+el\s+(?:mayor|más\s+alto|mejor)|el\s+(?:más\s+alto|mejor)"
_MIN_CUE = r"cierra\s+la\s+lista|pierde|es\s+el\s+(?:menor|más\s+bajo|peor)|con\s+el\s+(?:menor|más\s+bajo|peor)|el\s+(?:más\s+bajo|peor)"
_CLAIM = re.compile(
    rf"\*\*(?P<lab>[^*\n]{{1,80}}?)\*\*[^.\n]{{0,60}}?\b(?:(?P<max>{_MAX_CUE})|(?P<min>{_MIN_CUE}))", re.I
)


def vc07(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    for m in _CLAIM.finditer(_strip_fences(v.rendered.answer_md)):
        lab, want_max = fold(m.group("lab")), m.group("max") is not None
        for ps, sr in v.shown_steps():
            rows = [r for r in sr.rows if fold(r.label) == lab]
            key = sr.order_key or (ps.measures[0].key if ps.measures else None)
            if not rows or key is None:
                continue
            if (
                ps.output == "comparar"
                and ps.sides
                and ps.sides.winner == "min"
                and "gana" in m.group(0).lower()
            ):
                want_max = False
            vals = [(r.values.get(key), r) for r in sr.rows if r.values.get(key) is not None]
            if not vals or rows[0].values.get(key) is None:
                continue
            f = (lambda x: abs(x)) if sr.order_dir == "abs" else (lambda x: x)
            target = max(f(x) for x, _ in vals) if want_max else min(f(x) for x, _ in vals)
            mine = f(rows[0].values[key])
            if abs(mine - target) > 1e-9 * max(1.0, abs(target)):
                out.append(
                    _fail(
                        "VC-07",
                        "claim_not_extreme",
                        f"«{m.group('lab')}» no es el extremo que dice la frase.",
                        f"steps[{ps.id}]",
                    )
                )
    return out


# ---------------------------------------------------------------- VC-08 honest-no
_HN = re.compile(r"^HN-[1-6]$")
_NEG = re.compile(
    r"\bno\s+(?:hay|trae|incluye|dispongo|puedo|tengo|figura|viene|existe|he\s+podido)\b"
    r"|\bsin\s+(?:dato|fuente)\b|\bel\s+(?:paquete|extracto|cierre)\s+no\b"
    r"|\bno\s+he\s+entendido\b|\bsolo\s+puedo\s+responder\b",
    re.I,
)


_HN4_BAD = re.compile(r"extracto|no\s+incluye\s+ese\s+dato|el\s+paquete\s+no", re.I)


def vc08(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    ns_steps = [
        (ps, sr) for ps, sr in ((p, v.steps.get(p.id)) for p in v.plan.steps) if ps.output == "sin_fuente"
    ]
    for ps, sr in ns_steps:
        if sr is None or not sr.no_source_rule or not _HN.match(sr.no_source_rule):
            out.append(
                _fail(
                    "VC-08",
                    "sin_fuente_without_rule",
                    f"sin_fuente sin regla HN-1…HN-6 en {ps.id}.",
                    f"steps[{ps.id}]",
                )
            )
    out += _qv_findings("VC-08", RULES["QV-22"](v.plan, v.catalog, v.ctx))
    if any(sr.no_source_rule == "HN-4" for sr in v.exec.steps) and _HN4_BAD.search(v.rendered.answer_md):
        out.append(  # §9.1 HN-4: «No encuentro {tipo} llamado "{texto}"», NEVER «este extracto no incluye ese dato»
            _fail(
                "VC-08",
                "hn4_wrong_wording",
                "Una entidad inexistente no se responde como «el extracto no trae el dato».",
            )
        )
    has_rule = any(sr.no_source_rule and _HN.match(sr.no_source_rule) for sr in v.exec.steps)
    if any(s.template.startswith("meta.owners.") for s in (v.doc.headline, *v.doc.body)):
        has_rule = True  # ISSUE-086: «el cierre no trae nombres de personas» is the owners answer's own, true statement (D6)
    if not has_rule:
        for sent in re.split(r"(?<=[.!?\n])\s+", prose(v.rendered, v.doc, _all_labels(v))):
            if _NEG.search(sent):
                out.append(
                    _fail(
                        "VC-08",
                        "denies_existing_data",
                        "La respuesta niega un dato sin una regla HN que lo pruebe.",
                        bug=True,
                    )
                )
                break
    return out


# ---------------------------------------------------------------- VC-09 hygiene
_INTERNAL = re.compile(
    r"</?spp_data\b|⟦|⟧|\bm\d{1,2}\b|(?<![\w.])n\d{1,2}(?![\w.%])|TurnPlan|BoundQuery|json[- ]?schema|system prompt|eres un asistente",
    re.I,
)


def vc09(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    text = _strip_fences(v.rendered.answer_md)
    if _ANY_UI.search(v.rendered.answer_md) and not _UI_ID.search(v.rendered.answer_md):
        out.append(_fail("VC-09", "malformed_component_fence", "Hay un bloque ui sin id válido."))
    m = _INTERNAL.search(text)
    if m:
        out.append(_fail("VC-09", "internal_text", f"Aparece texto interno: «{m.group(0)}».", bug=True))
    stripped = text.strip()
    if stripped[:1] in "{[" and stripped[-1:] in "}]":
        try:
            json.loads(stripped)
            out.append(_fail("VC-09", "json_in_answer", "La respuesta es JSON.", bug=True))
        except ValueError:
            pass
    if re.search(r'\{\s*"[\w$-]+"\s*:', text):
        out.append(_fail("VC-09", "json_in_answer", "Hay JSON dentro del texto.", bug=True))
    return out


# ---------------------------------------------------------------- VC-10 state fidelity
# Every patch op DECLARES the slots it may change (ISSUE-044): an op missing from this table is a bug that fails a unit
# test (`test_wpg_patch_slots`) and is rejected here, never silently treated as touching nothing (or everything).
# The declaration is checked against `apply_patch` itself by that test, so it cannot drift from what the op does.
PATCH_SLOTS: dict[str, tuple[str, ...]] = {
    "set_measures": ("measures", "order"),
    "replace_measure": ("measures", "order", "condition"),
    "add_measure": ("measures",),
    "set_vs": ("measures", "order", "condition"),
    "swap": ("perimeter", "sides"),
    "set_perimeter": ("perimeter", "sides"),
    "narrow": ("perimeter", "sides"),
    "exclude": ("perimeter", "sides", "materiality"),
    "compare_with": ("output", "perimeter", "sides", "order", "limit", "condition"),
    "set_group_by": ("group_by",),
    "set_condition": ("condition",),
    "add_condition": ("condition",),
    "set_order": ("order", "limit", "sides"),  # on a `comparar` the order IS the winner (`sides.winner`)
    "set_output": ("output", "order", "limit"),  # `valor` is one figure: it has no order or limit
    "set_materiality": ("materiality",),
}
_PATCH_SLOTS = PATCH_SLOTS  # older name
_STEP_SLOTS = (
    "output", "measures", "perimeter", "group_by", "population", "condition", "sides", "order", "limit",
    "materiality", "time", "meta", "definition", "clarify", "no_source",
)  # fmt: skip


_DATA_OUTPUTS = ("valor", "ranking", "conteo", "composicion", "puente", "drivers", "contribucion", "comparar")


def _widened_without_a_word(v: VerifyInput) -> list[Finding]:
    """A NEW query (not a patch) that dropped the perimeter the conversation had, with no word naming one, AND that
    leans on the previous answer («¿quién tira más para abajo?», «¿y su Sales?»): the answer would be about something
    else and read as the follow-up (WRONG-VERIFIED C04). Re-translated once as a patch. A question that stands on its
    own is answered with a note instead (VC-15, D-2); `conversation.widened_without_a_word` is the one implementation."""
    from app.agents.consulta.v4.verify import conversation as C

    if v.picked:  # a click / spoken pick of an option the code offered: the option IS the user's wider choice
        return []
    if not C.widened_without_a_word(v) or C.self_contained(v):
        return []
    return [
        _fail(
            "VC-10",
            "perimeter_widened",
            "El plan nuevo no tiene perímetro y la pregunta no nombra ninguno: el foco acotaba la conversación.",
            "steps[0].perimeter",
        )
    ]


def vc10(v: VerifyInput) -> list[Finding]:
    focus, patch = v.ctx.focus, v.patch
    if focus is not None and patch is None:
        return _widened_without_a_word(v)
    if focus is None or patch is None:
        return []
    from app.agents.consulta.v4.verify.conversation import vc10b

    touched_incoherent = vc10b(v)  # VC-10b: what the patch DID touch must stay coherent
    if any(op.op == "focus" for op in patch.ops):
        return touched_incoherent  # a focus op re-points the whole query: nothing to preserve
    cf, cp = canonical(focus), canonical(v.plan)
    out: list[Finding] = list(touched_incoherent)
    touched: set[str] = set()
    for op in patch.ops:
        if (
            op.op not in PATCH_SLOTS
        ):  # an op that declares no slots cannot be checked: never verify it silently
            out.append(
                _fail(
                    "VC-10",
                    "patch_op_without_slots",
                    f"La operación «{op.op}» no declara qué huecos modifica.",
                    "ops",
                    bug=True,
                )
            )
        touched.update(PATCH_SLOTS.get(op.op, ()))
    executed = {s.id: s for s in cp.steps}
    for fs in cf.steps:
        es = executed.get(fs.id)
        if es is None:
            out.append(
                _fail("VC-10", "focus_step_lost", f"El paso {fs.id} del foco desapareció.", f"steps[{fs.id}]")
            )
            continue
        for slot in _STEP_SLOTS:
            if slot not in touched and getattr(fs, slot) != getattr(es, slot):
                out.append(
                    _fail(
                        "VC-10",
                        "slot_changed",
                        f"El hueco «{slot}» cambió sin una operación que lo cambie.",
                        f"steps[{fs.id}].{slot}",
                    )
                )
    return out


# ---------------------------------------------------------------- VC-11 / VC-12 annotations
def _entity_lookup(ps: Step) -> bool:
    """A lookup at entity/perimeter level (no grouping, an explicit perimeter): the user named it, the value is the answer."""
    return not ps.group_by and not isinstance(ps.perimeter, PAll) and ps.output in ("valor", "comparar")


def _marked(f: FactP, v: VerifyInput) -> bool:
    return bool(set(f.flags) & {"n/s", "atipico"}) or any(
        f.display in c or f.label in c for c in v.doc.caveats
    )


def vc11(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    for ps, sr in v.shown_steps():
        if _entity_lookup(ps) or ps.output in _NO_MEASURE_OUTPUTS:
            continue
        level = [a.name for a in ps.group_by if isinstance(a, Axis)]
        keys = {k for ms in ps.measures for k in _accepted_keys(v.catalog, ms)}
        facts = [f for f in sr.facts if f.value is not None and (f.metric in keys or f.formula in keys)]
        odd: dict[str, str] = {}
        if v.ranges is not None:
            for f in facts:
                if v.catalog.has_measure(f.metric) and v.catalog.is_additive(f.metric):
                    continue  # the top row of a SUM is expected to be the largest: only the subset > total rule judges it
                rg = v.ranges.range_of(f.metric, level)
                if rg and not (rg.p01 <= f.value <= rg.p99):
                    odd[f.id] = (
                        f"valor atípico: {f.label} {f.display} queda fuera del rango observado entre sus {rg.n} hermanos del mismo nivel"
                    )
        for ms in ps.measures:  # an additive subset can never exceed its total with a homogeneous sign
            if not v.catalog.is_additive(ms.key) or ms.vs is not None:
                continue
            tot = sr.totals.get(ms.key)
            vals = [r.values.get(ms.key) for r in sr.rows if r.values.get(ms.key) is not None]
            if tot is None or not vals or not (all(x >= 0 for x in vals) or all(x <= 0 for x in vals)):
                continue
            for r in sr.rows:
                x = r.values.get(ms.key)
                if x is not None and abs(x) > abs(tot) + DISPLAY_TOL and sr.rows_total == len(sr.rows):
                    for f in facts:
                        if fold(f.label) == fold(r.label) and f.metric == ms.key:
                            odd[f.id] = f"valor atípico: {f.label} {f.display} supera el total del perímetro"
        for fid, text in odd.items():
            f = next(x for x in facts if x.id == fid)
            if not _marked(f, v):
                out.append(
                    Finding("VC-11", "annotate", "atypical_value", text, f"steps[{ps.id}]", fid, caveat=text)
                )
    return out


def vc12(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    for ps, sr in v.shown_steps():
        for e in sr.excluded:
            if e.n > 0 and not any(re.search(rf"(?<![\d.,]){e.n}(?![\d.,])", c) for c in v.doc.caveats):
                text = f"Excluidas {e.n} filas por {e.reason}."
                out.append(
                    Finding("VC-12", "annotate", "exclusion_note", text, f"steps[{ps.id}]", caveat=text)
                )
    return out


# ---------------------------------------------------------------- VC-13 dominant node
def vc13(v: VerifyInput) -> list[Finding]:
    out: list[Finding] = []
    for ps, sr in v.shown_steps():
        d = dict(sr.data)
        if ps.output != "contribucion" or "contributions" not in d or "delta" not in d:
            continue
        delta = abs(float(d["delta"]))
        if delta == 0:
            continue
        for c in d["contributions"]:
            if abs(float(c["c"])) >= 0.5 * delta and not any(
                fold(str(c["label"])) in fold(x) for x in v.doc.caveats
            ):
                kind = "no realizado" if c.get("realized") is False else "dominante"
                out.append(
                    _fail(
                        "VC-13",
                        "dominant_node_unwarned",
                        f"Falta el aviso del nodo {kind} «{c['label']}».",
                        f"steps[{ps.id}]",
                    )
                )
    return out


# ---------------------------------------------------------------- registry
CheckFn = Callable[[VerifyInput], list[Finding]]


# ---------------------------------------------------------------- VC-14 empty / degenerate result
def _axis_pinned(ps: Any, cat: Catalog) -> bool:
    """True when the step groups by a catalog dimension that its own perimeter already pins to ONE value («qué cuenta
    de Top Client» read as a ranking of Sub-CG inside the Sub-CG «Top Client», qset2 S122): the one group is the
    perimeter, whatever the question meant. Not for a patch: «quita el último» leaving one client is that one row on purpose. A plain intersection / union of atoms only (no negation)."""
    from app.agents.consulta.v4.qpl.patch import perimeter_atoms
    from app.agents.consulta.v4.qpl.schema import PFilter, PNot, PSet

    axes = {a.name for a in ps.group_by if isinstance(a, Axis) and a.kind == "dim"}
    if not axes or any(isinstance(n, PNot) for _p, n, _s in walk(ps.perimeter)):
        return False
    for atom in perimeter_atoms(ps.perimeter):
        if isinstance(atom, PFilter) and atom.dim in axes and len(atom.values) == 1:
            return True
        if isinstance(atom, PSet) and atom.member is None:
            info = cat.named_set(atom.name)
            if info is not None and info.dim in axes and len(info.values) == 1:
                return True
    return False


def vc14(v: VerifyInput) -> list[Finding]:
    """An EMPTY or DEGENERATE result is not an answer (first-gate F9: «0 Customer Name con mayor Missing Revenues»,
    a top 5 of 0,00 k$). Rejected as a plan fault: the retry may group by another dimension. A genuine «0 de 377»
    (a condition nobody meets) has a non-empty universe and stays verified."""
    out: list[Finding] = []
    for ps, sr in v.shown_steps():
        where = f"steps[{ps.id}]"
        if ps.output in ("ranking", "composicion") and not sr.rows and sr.rows_total == 0:
            out.append(
                _fail("VC-14", "empty_result", "El resultado no tiene ninguna fila que mostrar.", where)
            )
        elif any(isinstance(a, Axis) and a.kind == "dim" and a.name in ("Month", "Quarter") for a in ps.group_by) and sr.rows_total <= 2:
            out.append(  # a «series» of one period: the close holds ONE month, so no list by month is a trend (hold-out SERIES)
                _fail(
                    "VC-14",
                    "single_period_series",
                    "Una serie por mes o trimestre con un solo periodo cargado no es una serie.",
                    where,
                )
            )
        elif ps.output == "conteo" and (sr.universe_total or 0) == 0 and sr.matched_total in (None, 0):
            out.append(_fail("VC-14", "empty_universe", "El conteo no tiene nada que contar.", where))
        elif ps.output == "ranking" and ps.condition is None and sr.rows_total == 1 and v.patch is None and _axis_pinned(ps, v.catalog):
            out.append(
                _fail(
                    "VC-14",
                    "group_axis_pinned",
                    "El perímetro ya fija el eje de agrupación a un solo valor: el «ranking» tiene un grupo, el propio perímetro.",
                    where,
                )
            )
        elif ps.output == "ranking" and len(sr.rows) >= 2 and sr.order_key:
            vals = [r.values.get(sr.order_key) for r in sr.rows]
            if all(x is not None and x == 0 for x in vals):
                out.append(
                    _fail(
                        "VC-14",
                        "all_zero_ranking",
                        "Todas las filas del ranking valen 0: no ordena nada.",
                        where,
                    )
                )
    return out


# ---------------------------------------------------------------- VC-17 a named «sin <dimensión> asignado» constraint dropped
_UNASSIGNED = re.compile(
    r"\bsin\s+(?:el\s+|la\s+|un\s+|una\s+)?(?P<a>[a-z][\w\-]*(?:\s[a-z][\w\-]*)?)\s+asignad[oa]s?\b"
    r"|\b(?P<b>[a-z][\w\-]*)\s+(?:sin\s+asignar|no\s+asignad[oa]s?)\b"
)
_DIM_ALIASES = {"cliente": "Master Client Level 1 Name", "clientes": "Master Client Level 1 Name"}


def _fold_dim(t: str) -> str:
    return re.sub(r"[\s\-_]+", "", t.casefold())


def vc17(v: VerifyInput) -> list[Finding]:
    """«filas sin Sub-CG asignado»: the user NAMED a constraint on a dimension of the catalog. A plan whose perimeters do not touch that
    dimension (no filter, no named set of it) answered another question over the whole close and must not verify (golden G09). A word
    that is no catalog dimension («sin responsable asignado») is not read here."""
    from app.agents.consulta.v4.ingress.normalize import fold_text
    from app.agents.consulta.v4.qpl.patch import perimeter_atoms
    from app.agents.consulta.v4.qpl.schema import PFilter, PNot, PSet

    text = fold_text(v.question or v.asked or "")
    if not text:
        return []
    named: list[str] = []
    by_fold = {_fold_dim(n): n for n in v.catalog.dims}
    for m in _UNASSIGNED.finditer(text):
        w = (m.group("a") or m.group("b") or "").strip()
        cands = [w, *w.split()[-1:]]
        dim = next((_DIM_ALIASES.get(c) or by_fold.get(_fold_dim(c)) for c in cands if _DIM_ALIASES.get(c) or _fold_dim(c) in by_fold), None)
        if dim:
            named.append(dim)
    if not named:
        return []
    touched: set[str] = set()
    for ps in v.plan.steps:
        for atom in perimeter_atoms(ps.perimeter):
            if isinstance(atom, PFilter):
                touched.add(atom.dim)
            elif isinstance(atom, PSet):
                info = v.catalog.named_set(atom.name)
                if info is not None and info.dim:
                    touched.add(info.dim)
            elif isinstance(atom, PNot):
                return []  # a complement is a constraint of its own: not read here
    return [
        _fail("VC-17", "named_constraint_dropped", f"La pregunta pedía «sin {d} asignado» y el plan no limita {d}.")
        for d in dict.fromkeys(named)
        if d not in touched
    ]


from app.agents.consulta.v4.verify.conversation import vc15, vc16  # noqa: E402  (reads the types defined above)

CHECKS: dict[str, tuple[Literal["hard", "soft"], CheckFn]] = {
    "VC-01": ("hard", vc01), "VC-02": ("hard", vc02), "VC-03": ("hard", vc03), "VC-04": ("hard", vc04),
    "VC-05": ("hard", vc05), "VC-06": ("hard", vc06), "VC-07": ("hard", vc07), "VC-08": ("hard", vc08),
    "VC-09": ("hard", vc09), "VC-10": ("hard", vc10), "VC-11": ("soft", vc11), "VC-12": ("soft", vc12),
    "VC-13": ("hard", vc13), "VC-14": ("hard", vc14), "VC-15": ("hard", vc15), "VC-16": ("hard", vc16),
    "VC-17": ("hard", vc17),
}  # fmt: skip
HARD = frozenset(k for k, (c, _) in CHECKS.items() if c == "hard")


def run_checks(v: VerifyInput, only: Iterable[str] | None = None) -> list[Finding]:
    """All findings of all checks (or `only`). A check that raises is a failed check, never a pass."""
    out: list[Finding] = []
    for cid in only or CHECKS:
        cls, fn = CHECKS[cid]
        try:
            found = fn(v)
        except Exception as e:  # noqa: BLE001 - the verifier must fail closed on anything it cannot read
            log.warning("verify: %s raised %s", cid, type(e).__name__, exc_info=True)
            found = [
                _fail(cid, "verifier_error", f"{cid} no pudo evaluarse: {type(e).__name__}: {e}", bug=True)
            ]
        # a soft check can never block, whatever it returned
        out += [
            f
            if cls == "hard" or f.kind == "annotate"
            else Finding(cid, "annotate", f.code, f.message_es, f.path, f.fact_id, bug=f.bug)
            for f in found
        ]
    return out


def status_by_check(findings: Iterable[Finding]) -> dict[str, str]:
    """`pass | fail | annotated` per VC id (the shape `trace.VerdictTrace.checks` stores)."""
    st = {cid: "pass" for cid in CHECKS}
    for f in findings:
        if f.kind == "fail":
            st[f.check] = "fail"
        elif st[f.check] != "fail":
            st[f.check] = "annotated"
    return st
