"""Short follow-ups as patches: «¿y JMP?», «¿y por cliente?», «solo los negativos», «el segundo»… (design §6.3, §4.5 #3).

`recognize_patch(question, state) -> Patch | None` is the deterministic front of the conversation: when the question is
short, there is a focus and everything it mentions is the kind of thing a patch is made of, the plan is the patch of the
§6.3 table and no LLM is called. It ports the ~16 patterns of v2's `followup.py`, but they no longer build a whole `Plan`
(v2's source of "the follow-up quietly changed the perimeter / the metric"): each emits the smallest operation, and the
focus keeps everything else (VC-10).

The recognisers NEVER guess (§4.5): a phrase that fits two rows, or a row whose preconditions the state does not meet
(«el segundo» with no shown rows, «¿y por qué?» on a count), returns None and the translator gets the question with the
focus. All of them run against the SAME focus: `state.focus`, or `stack[-1]` after «volviendo a lo de antes» (§6.4).

The reader (`resolve/`, merged separately) is not imported: the input is the small `PatchInput` protocol below, which the
reader's `NormQuestion` + `MentionTable` satisfy through `PatchQuestion` (text, mentions, numbers). Mentions are used
for WHAT is named (an entity, a metric, an axis) and the folded text for HOW it is said (the connector, the verb).

Two recognisers produce a `Query` instead of a `Patch` (a `Patch` cannot carry `sides`): «compáralo con X» and
«ordénalos» over several earlier single-entity answers. They are reached through `recognize_followup`.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §6.3, §4.5, §4.8; v2/followup.py (16 patterns); qset M03 M07 M09 M13 M33 M36
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Protocol

from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.describe import axis_text, dim_name, perimeter_text
from app.agents.consulta.v4.qpl.patch import (
    PatchError,
    apply_patch,
    atom_family,
    families_of,
    is_single_group,
    listable_axis,
    perimeter_atoms,
    resolve_ref,
    rows_atom,
    scoped_rows,
    zero_unit,
)
from app.agents.consulta.v4.qpl.schema import (
    AddCondition,
    AddMeasure,
    Axis,
    ClarifySpec,
    Cmp,
    CompareWith,
    MeasureSpec,
    Narrow,
    Order,
    PAll,
    Patch,
    PFilter,
    PIntersect,
    PLens,
    PMention,
    PNot,
    PRef,
    PSet,
    PUnion,
    Query,
    ReplaceMeasure,
    ResultRef,
    SetCondition,
    SetGroupBy,
    SetMateriality,
    SetMeasures,
    SetOrder,
    SetOutput,
    SetPerimeter,
    SetVs,
    Sides,
    Step,
    SwapMention,
    Threshold,
    Vs,
    Widen,
)
from app.agents.consulta.v4.qpl.schema import Focus as FocusOp
from app.agents.consulta.v4.qpl.validate import MAX_TERMS, perimeter_terms
from app.agents.consulta.v4.resolve.blocks import BLOCK_SET, BlockLookup
from app.agents.consulta.v4.state import back as B
from app.agents.consulta.v4.state.model import (
    DATA_OUTPUTS,
    ConversationState,
    Focus,
    ShownResult,
    shown_step,
)

CLIENT_DIM = "Master Client Level 1 Name"
MAX_TOKENS = (
    8  # design §4.5 #3: «la pregunta tiene ≤ 8 tokens» (the «volviendo a lo de antes» prefix does not count)
)
DEFAULT_RANK_LIMIT = 5  # policy default of a ranking without a limit (QV-12, C1.2)

# Mention types that make a short question something other than a patch: a definition, a period, a refusal, a topic the
# catalog has no source for. Everything else (entities, metrics, axes, cues, ordinals, fillers…) is patch material.
_NOT_PATCH_TYPES = frozenset({"glossary", "no_source_topic", "refusal_cue", "time"})
_PERIMETER_TYPES = frozenset({"client", "dim_value", "block", "set", "lens"})


# ---------------------------------------------------------------- the input contract (reader-agnostic)
class PatchBinding(Protocol):
    kind: str
    dim: str | None
    values: Sequence[str | None]
    name: str | None
    member: str | None
    key: str | None
    variant: str | None


class PatchReading(Protocol):
    id: str
    binding: PatchBinding


class PatchMention(Protocol):
    id: str
    type: str
    text: str
    candidates: Sequence[PatchReading]
    default_reading: str | None


class PatchNumber(Protocol):
    id: str
    value: float
    unit_hint: str | None


class PatchInput(Protocol):
    """What the recognisers read of the question: its text, the resolver's mentions, its numbers."""

    text: str
    mentions: Sequence[PatchMention]
    numbers: Sequence[PatchNumber]


@dataclass(frozen=True)
class PatchQuestion:
    """A concrete `PatchInput`: the adapter between the reader (`NormQuestion` + `MentionTable`) and the recognisers."""

    text: str
    mentions: Sequence[Any] = ()
    numbers: Sequence[Any] = ()


@dataclass(frozen=True)
class Recognized:
    row: str  # the §6.3 row (for the trace and the tests)
    plan: Patch | Query
    assumptions: tuple[str, ...] = ()  # to be said in the answer, and kept in `state.assumptions`
    note_es: str | None = None
    correction: bool = False  # the corrected focus REPLACES the old one (§6.3)
    # perimeter atoms the plan carries that come from a DATA lookup, not from a mention or the focus (QV-06 / VC-04)
    provenance: frozenset[str] = frozenset()
    # a question the code asks instead of answering: (option id, label, the Query that option stands for)
    clarify: tuple[tuple[str, str, Query], ...] = ()
    # mention ids the recogniser read as part of its phrase and no plan slot holds («ese CLIENTE»: the noun, not an axis)
    consumed: frozenset[str] = frozenset()
    # the code ASKS (`note_es` is the question, `clarify` its options, possibly none): no answer is built from `plan`
    ask: bool = False
    # a SUM over the rows shown («¿cuánto suman?»): (the axis of the list, the keys added up). Presentation only: the answer
    # leads with «Suma de … de los N … mostrados» and names the rows in the footer; the plan and the figure are unchanged
    shown_sum: tuple[str, tuple[str, ...]] | None = None


# ---------------------------------------------------------------- text helpers
def norm(text: str) -> str:
    """Lower case, no accents, no question / exclamation marks or commas: how the phrase patterns read a question."""
    t = "".join(
        c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn"
    )
    return " ".join(re.sub(r"[¿?¡!,;:.]", " ", t).split())


_CONNECT = r"(?:y|e|pero|ahora)"
_FUNC = frozenset(
    "y e pero ahora en para con de del a el la los las al solo tambien total terminos mes valor cifra cifras "
    "bloque responsable portfolio cluster cliente grupo segmento pais mercado sub cg nivel por cada".split()
)
_ORDINALS = {"primer": 1, "segund": 2, "tercer": 3, "cuart": 4, "quint": 5, "sext": 6, "septim": 7, "octav": 8,
             "noven": 9, "decim": 10}  # fmt: skip
_ORD_WORD = re.compile(r"(?:primer|segund|tercer|cuart|quint|sext|septim|octav|noven|decim|ultim)[oa]s?")
_COUNT_WORDS = {"un": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
                "nueve": 9, "diez": 10}  # fmt: skip

_LFY = r"(?:ano\s+(?:pasado|anterior)|lfy|py|prior\s+year)"
_PLAN = r"(?:plan|presupuesto|budget)"
_VS_LEAD = (
    rf"(?:{_CONNECT}\s+(?:(?:en|con|contra|frente\s+a|frente\s+al|vs|respecto\s+a|respecto\s+al|comparad\w+\s+con)\s+)?"
    r"|(?:comparal\w+|comparad\w+)\s+(?:con|vs|frente\s+a|frente\s+al)\s+)"
)
RX_LFY = re.compile(rf"^{_VS_LEAD}(?:(?:el|al|del|su)\s+)?{_LFY}$")
RX_PLAN = re.compile(rf"^{_VS_LEAD}(?:(?:el|al|del|su)\s+)?{_PLAN}$")
RX_PLAN_AMOUNT = re.compile(rf"^(?:{_CONNECT}\s+)?(?:su|el)\s+{_PLAN}$")
RX_FORM = re.compile(
    r"^(?:y\s+)?(?:en|como|medido\s+en|expresado\s+en)\s+(?P<f>%|porcentaje|pp|puntos\s+porcentuales|puntos\s+basicos|puntos|bps|k\s*\$|dolares|importes?|cantidades?|valor(?:es)?\s+absolut\w+)$"
)
RX_ATTAIN = re.compile(
    r"^(?:y\s+)?(?:(?:el|en\s+terminos\s+de|como)\s+)?cumplimiento(?:\s+(?:del\s+)?plan)?$"
)
RX_SIGN = re.compile(
    r"^(?:y\s+)?(?P<keep>(?:quedate|dejame|quedame|filtra(?:los)?|quita)\s+(?:solo\s+)?(?:con\s+)?)?(?:(?:solo|solamente|only|just|unicamente)\s+)?(?:(?:los|las|the)\s+)?(?:que\s+)?"
    r"(?:(?:van|estan|quedan|are)\s+)?"
    r"(?:(?P<neg>negativ[oa]s|negatives|en\s+rojo|bajan|caen|restan|por\s+debajo(?:\s+del\s+plan)?|below(?:\s+plan)?"
    r"|no\s+llegan(?:\s+al\s+plan)?)"
    r"|(?P<pos>positiv[oa]s|positives|en\s+verde|suben|crecen|suman|por\s+encima(?:\s+del\s+plan)?|above(?:\s+plan)?))$"
)
RX_OF_THOSE = re.compile(r"\b(?:de|entre)\s+(?:esos|esas|ellos|ellas|los\s+anteriores|las\s+anteriores)\b")
RX_ORDER_THEM = re.compile(
    r"^(?:y\s+)?(?:ordena|clasifica|rankea)(?:los|las|lo|la|melos|melas)?\b|\bponlos\s+en\s+orden\b"
)
RX_ORD_BARE = re.compile(
    r"^(?:y\s+)?(?:(?:cual|que|quien)\s+(?:es\s+)?)?(?:el|la|los|las)?\s*(?P<o>primer|segund|tercer|cuart|quint|sext|septim|"
    r"octav|noven|decim)(?:o|a|os|as)?(?:\s+de\s+(?:la\s+)?(?:lista|ranking|top))?$|^(?:y\s+)?(?:el|la)\s+(?P<last>ultim[oa])$"
)
RX_ORD_METRIC = re.compile(
    r"^(?:y\s+)?(?:el|la)\s+(?:(?P<o>primer|segund|tercer|cuart|quint|sext|septim|octav|noven|decim)(?:o|a)|(?P<last>ultim[oa]))\b\s*(?P<rest>.{3,80})$"
)
# «el último, ¿cuánto es en k$?»: the shown row as an amount (the variation in k$, not the % the list was ranked by)
RX_ORD_AMOUNT = re.compile(
    r"^(?:y\s+)?(?:el|la)\s+(?:(?P<o>primer|segund|tercer|cuart|quint|sext|septim|octav|noven|decim)(?:o|a)|(?P<last>ultim[oa]))\s+"
    r"(?:cuanto\s+(?:es|son|seria|supone)\s+)?en\s+(?:k\$|k€|importe|euros|dolares|valor\s+absoluto|terminos\s+absolutos)$"
)
RX_SUBJECT = re.compile(
    rf"^(?:{_CONNECT}\s+)?(?:(?:que|cuales|quienes)\s+clientes?\s+(?:lo|la|los|las|esto|eso|ello)\s+\w+|que\s+clientes?\s+hay\s+detras)\b"
)
RX_REGROUP = re.compile(
    rf"^(?:{_CONNECT}\s+)?(?:(?:desglosa|baja|agrupa|muestra|ve)(?:lo|la|los|las)?\s+)?(?:y\s+)?"
    r"(?:por(?!\s*que\b)|a\s+nivel\s+de|segun)\s+(?P<x>.+)$"  # «por qué» is a why, never «por <eje>» (hold-out NOCTX)
)
RX_EXCLUDE = re.compile(
    r"^(?:y\s+)?(?:tambien\s+)?(?:(?:quit|exclu|elimin|sac|descart|rest)\w*\s+(?:me\s+)?|sin\s+(?:contar\s+|incluir\s+|considerar\s+|tener\s+en\s+cuenta\s+)?)"
    r"(?:todas\s+)?(?:(?:las?|el)\s+)?(?P<what>pequenas?\s+cuentas?|small\s+accounts?|(?:sub[\s-]*cg\s*)?(?:0|cero)|cartera\s+sin\s+cliente|"
    r"cuentas\s+sin\s+cliente|not\s+assigned|sin\s+asignar)$"
)
RX_WHY = re.compile(
    r"^(?:\S+\s+){0,3}?(?:y\s+)?(?:por\s*que\b|a\s+que\s+(?:se\s+debe|es\s+debid[oa])|que\s+(?:lo|la|esto|eso)\s+(?:explica|causa|provoca|motiva)"
    r"|cual\s+es\s+la\s+causa"
    r"|de\s+donde\s+(?:viene|vienen|sale|salen|procede)\s+(?:el\s+|la\s+|ese\s+|esa\s+)?(?:gap|desviacion|diferencia|brecha|caida|desvio))"
)
# «¿y en total?» / «¿y en todo SPP?» / «¿y SPP entero?» / «¿y en total, con todos los clusters?»: climb to the whole close
RX_ROLLUP = re.compile(
    r"^(?:y\s+)?(?:(?:en|el)\s+total|(?:en\s+)?(?:todo|toda|el|la)\s+(?:spp|cierre|portfolio|song)"
    r"|(?:en\s+)?(?:spp|el\s+cierre)(?:\s+entero|\s+completo)?|(?:en\s+)?total\s+spp|sin\s+filtros?|en\s+global)"
    r"(?P<tail>(?:\s+(?:de\s+)?(?:spp|todo|toda|entero|completo|global|con\s+(?:todos|todas)\s+(?:los|las)\s+\w+(?:\s+\w+)?))*)$"
)
# «suma?» / «¿cuánto suman (de desviación)?» / «el total de esos»: the sum of the rows shown
RX_SUM = re.compile(
    r"^(?:y\s+)?(?:cuanto\s+)?(?:(?:el|la)\s+)?(?:suma|suman|sumas|sumalos|sumalas|total\s+de\s+(?:esos|esas|ellos|ellas|todos|todas))"
    r"(?:\s+(?:estos|estas|esos|esas|ellos|ellas|todos|todas|(?:los|las)\s+(?P<n>\d{1,2}|[a-z]+?)(?:\s+(?P<end>primer[oa]s|ultim[oa]s))?))?"
    r"(?:\s+(?:de|en)\s+(?:la\s+|el\s+)?(?P<m>.+))?$"
)
# «¿cuántos están en positivo / negativo?» / «¿cuántos son negativos?» / «¿y cuántos van en rojo?»: count the shown rows by sign
RX_COUNT_SIGN = re.compile(
    r"^(?:y\s+)?cuantos\s+(?:de\s+(?:esos|ellos|los\s+anteriores)\s+)?(?:(?:son|hay|estan|van|quedan|salen|siguen)\s+)?(?:(?:en|con)\s+)?"
    r"(?:(?P<neg>negativ[oa]s?|rojo|por\s+debajo(?:\s+del\s+plan)?)|(?P<pos>positiv[oa]s?|verde|por\s+encima(?:\s+del\s+plan)?))$"
)
# «¿y cuánto suman los negativos?»: the sum of one side of zero among the rows shown (filter, then aggregate)
RX_SUM_SIGN = re.compile(
    r"^(?:y\s+)?(?:cuanto\s+)?(?:suman|suma|sumas)\s+(?:(?:los|las)\s+)?"
    r"(?:(?P<neg>negativ[oa]s|rojos?)|(?P<pos>positiv[oa]s|verdes?))$"
)
# «quita el último» / «quita el segundo» / «¿y sin el último?» / «los 2 últimos»: cut shown rows
RX_CUT = re.compile(
    r"^(?:y\s+)?(?:(?:quita|quitame|elimina|saca|borra|descarta|quitale)\s+|sin\s+)(?:(?:el|la)\s+)?(?:(?P<o>primer|segund|tercer|cuart|quint|sext|septim|octav|noven|decim)(?:o|a)|(?P<last>ultim[oa]))$"
    r"|^(?:y\s+)?(?:(?:quedate|dejame|muestrame|dame)\s+(?:con\s+)?)?(?:solo\s+)?(?:los|las)\s+(?P<n>\d{1,2}|[a-z]+?)\s+ultim[oa]s$"
)
# «el que más tiene» / «¿cuál es el que menos tiene?» / «el que más suma»: the one shown row at the top / bottom
RX_EXTREME = re.compile(
    r"^(?:y\s+)?(?:cual\s+(?:es\s+)?)?(?:el|la)\s+que\s+(?P<w>mas|menos)\s+(?:tiene|tienen|suma|pesa|aporta|factura|vende|lleva)$"
)
# «¿cuántos son?» / «¿cuántos hay?» / «¿y cuántos?»: count the rows shown
RX_COUNT_LIST = re.compile(
    r"^(?:y\s+)?cuantos\s+(?:son|hay|salen|quedan|fueron|eran|en\s+total)$|^(?:y\s+)?cuantos$"
)
# «¿cuáles?», «¿quiénes son?» after a count
RX_WHICH_COUNT = re.compile(r"^(?:y\s+)?(?:cuales|quienes)(?:\s+(?:son|eran|fueron))?$")
# «¿cuál de esos tiene mejor margen?»
RX_WHICH_OF = re.compile(
    r"^(?:y\s+)?cual\s+de\s+(?:esos|esas|ellos|ellas|los\s+\w+|las\s+\w+)\s+(?:tiene|tienen|va|esta|queda|rinde|sale|es|presenta)\s+"
    r"(?:(?:el|la|un|una)\s+)?(?P<w>mejor|peor|mayor|menor|mas|menos)\b(?P<rest>.*)$"
)
# «¿y ese cliente en Sales?» / «¿y ese cliente?»: the one row shown, as the subject
RX_THAT = re.compile(
    r"^(?:y\s+)?(?:ese|esa|este|esta|dicho|dicha)\s+(?:cliente|bloque|cluster|sub\s*cg|grupo|responsable)\b(?P<rest>.*)$"
)
# «¿mejor o peor que Amadeus?» / «¿y cómo va frente a X?»: the focus against the one named
RX_BETTER_THAN = re.compile(
    r"^(?:y\s+)?(?:(?:mejor|peor)\s+o\s+(?:peor|mejor)|como\s+(?:va|esta|queda|le\s+va)|como\s+se\s+compara)\s+"
    r"(?:que|con|frente\s+a|respecto\s+a|vs)\s+(?P<x>.+)$|^(?:y\s+)?(?P<cmp>comparad[oa]s?)\s+(?:con|frente\s+a|respecto\s+a|vs)\s+(?P<x2>.+)$"
)
RX_TOPN = re.compile(
    r"\b(?:(?:solo|solamente|dame|quedate\s+con|muestrame|muestra)\s+)?(?:(?:el|los|las)\s+)?(?:top\s+\w+|\w+\s+(?:primeros|primeras|mayores|mejores|peores|menores))\b"
)
RX_REFERENT = re.compile(
    r"\b(?:(?:el|la)\s+(?P<w>peor|mejor|primer[oa]?)|(?:los|las)\s+(?:peores|mejores))\b"
)
RX_MONTHS = re.compile(
    r"^(?:y\s+)?(?:(?:cuantos?\s+)?meses(?:\s+de\s+(?:revenue|ingresos|facturacion|cobertura))?"
    r"(?:\s+(?:son|serian|equivale\w*|supone\w*|representa\w*))?|en\s+(?:cuantos\s+)?meses|(?:ex)?presa\w*\s+en\s+meses|pasa\w*\s+a\s+meses)$"
)
RX_COMPARE_WITH = re.compile(
    r"^(?:y\s+)?(?:comparal\w+|comparame\w*)\s+(?:con|contra|vs|frente\s+a)\s+(?P<x>.+)$"
)
RX_WHICH_TWO = re.compile(
    r"^(?:y\s+)?cual\s+(?:de\s+(?:los|las)\s+dos|de\s+ambos)\s+(?:va|esta|queda|sale|lo\s+hace|rinde|anda)\s+(?P<w>mejor|peor)\b"
    r"|^(?:y\s+)?cual\s+es\s+(?:el|la)\s+(?P<w2>mejor|peor)\s+de\s+(?:los|las)\s+dos$"
)
RX_WHO_BETTER = re.compile(
    r"^(?:y\s+)?(?:quien|cual)\s+(?:de\s+(?:los|las)\s+dos\s+)?(?:lo\s+)?(?:cumple|va|esta|queda|sale|rinde|anda|hace)\s+(?P<w>mejor|peor)$"
)
RX_CORRECTION = re.compile(
    r"^no\s+(?:(?:queria|quiero|digo|me\s+referia\s+a|me\s+referia|quise\s+decir|era)\s+)?(?:(?:el|la|los|las)\s+)?(?P<x>.+)$"
)
_UP = re.compile(r"\b(?:mayor(?:es)?|mejor(?:es)?|top|maximo|mas\s+(?:alto|grande)s?)\b")
_DOWN = re.compile(r"\b(?:menor(?:es)?|peor(?:es)?|minimo|menos|mas\s+(?:bajo|pequeno|flojo)s?)\b")


# ---------------------------------------------------------------- mention helpers
def _reading(m: PatchMention) -> PatchReading | None:
    rs = list(m.candidates)
    if not rs:
        return None
    return next((r for r in rs if r.id == m.default_reading), rs[0])


def _bind(m: PatchMention) -> PatchBinding | None:
    r = _reading(m)
    return r.binding if r else None


def mention_family(m: PatchMention) -> str | None:
    """The perimeter-atom family a perimeter mention would bind to (`filter:<dim>` / `set:<name>` / `lens:<name>`)."""
    b = _bind(m)
    if b is None:
        return None
    if b.kind == "filter" and b.dim:
        return f"filter:{b.dim}"
    if b.kind == "set" and b.name:
        return f"set:{b.name}"
    if b.kind == "lens" and b.name:
        return f"lens:{b.name}"
    return None


def _base_family(fam: str) -> str:
    """MM-Cluster and Cluster are the same family of value for «¿y X?» (the reading decides which one binds)."""
    return fam.replace("filter:MM-", "filter:")


def _mention_values(m: PatchMention) -> tuple:
    b = _bind(m)
    if b is None:
        return ()
    return (b.name, b.member) if b.kind == "set" else tuple(b.values or ())


def _atom_values(a: Any) -> tuple:
    if isinstance(a, PFilter):
        return tuple(a.values)
    if isinstance(a, PSet):
        return (a.name, a.member)
    return ()


@dataclass
class _Ctx:
    q: PatchInput
    state: ConversationState
    base: Focus  # the focus the patch applies to (current, or stack[-pop])
    pop: int
    t: str  # normalised text WITHOUT the «volviendo…» prefix
    cat: Catalog
    step: Step = field(init=False)
    mentions: list[Any] = field(default_factory=list)
    blocks: BlockLookup | None = (
        None  # perimeter -> its Responsable blocks, read from the close (never invented)
    )
    over: ShownResult | None = None  # the list a list-op reads when the focus is a drill into one of its rows

    def __post_init__(self) -> None:
        self.step = shown_step(self.base.query)

    def of_type(self, *types: str) -> list[Any]:
        return [m for m in self.mentions if m.type in types]

    @property
    def perimeter_mentions(self) -> list[Any]:
        return self.of_type(*_PERIMETER_TYPES)

    def leftover(self, *ms: Any, text: str | None = None) -> list[str]:
        """The words of the sentence once the given mentions' text is taken out."""
        t = f" {self.t if text is None else text} "
        for m in ms:
            x = norm(m.text)
            if x:
                t = re.sub(rf"(?<!\w){re.escape(x)}(?!\w)", " ", t, count=1)
        return t.split()

    def only_function_words(
        self, *ms: Any, extra: frozenset[str] = frozenset(), text: str | None = None
    ) -> bool:
        return all(w in _FUNC or w in extra for w in self.leftover(*ms, text=text))

    @property
    def last_result(self) -> ShownResult | None:
        # rows shown are those of the CURRENT focus's turn; after «volviendo…» they belong to another topic
        if self.over is not None:
            return self.over
        return self.state.last_result if self.pop == 0 else None


# ---------------------------------------------------------------- step helpers
def _primary(step: Step) -> MeasureSpec | None:
    return step.measures[0] if step.measures else None


def _variation(step: Step) -> MeasureSpec | None:
    """The measure that says HOW the figure moved (first with `vs`, abs/pp/bps before pct), else the first measure."""
    withvs = [m for m in step.measures if m.vs is not None]
    best = next((m for m in withvs if m.vs.form in ("abs", "pp", "bps")), None)  # type: ignore[union-attr]
    return best or (withvs[0] if withvs else _primary(step))


def _default_form(key: str, base: str, cat: Catalog) -> str | None:
    return next(
        (f for f in cat.kind_forms(cat.measure_kind(key)) if cat.comparison_target(key, base, f)), None
    )


def _dir_words(t: str) -> str | None:
    if re.search(r"\bde\s+(?:peor|menor|mas\s+bajo|menos)\s+a\s+(?:mejor|mayor|mas\s+alto|mas)\b", t):
        return "asc"
    if re.search(r"\bde\s+(?:mejor|mayor|mas\s+alto|mas)\s+a\s+(?:peor|menor|mas\s+bajo|menos)\b", t):
        return "desc"
    up, down = bool(_UP.search(t)), bool(_DOWN.search(t))
    return "desc" if up and not down else "asc" if down and not up else None


def _count_in(c: _Ctx) -> int | None:
    for n in c.q.numbers:
        if float(n.value).is_integer() and 1 <= n.value <= 50 and not n.unit_hint:
            return int(n.value)
    m = re.search(r"\b(\d{1,2})\b", c.t)
    if m and 1 <= int(m.group(1)) <= 50:
        return int(m.group(1))
    return next((v for w, v in _COUNT_WORDS.items() if re.search(rf"\b{w}\b", c.t)), None)


def _listing(step: Step) -> bool:
    return step.output in ("ranking", "composicion") and bool(step.group_by)


def _axis_of(m: Any, cat: Catalog, mm: bool) -> Axis | None:
    b = _bind(m)
    if b is None or b.kind != "axis":
        return None
    if b.dim:
        name = "MM-Cluster" if (b.dim == "Cluster" and mm) else b.dim
        return Axis(kind="dim", name=name) if cat.dimension(name) else None
    if b.name and (s := cat.named_set(b.name)) is not None and s.groupable:
        return Axis(kind="set", name=b.name)
    if b.name and cat.measure_axis(b.name) is not None:
        return Axis(kind="measure_axis", name=b.name)
    return None


def _mm_context(step: Step) -> bool:
    fams = families_of(step.perimeter)
    return "set:mid_market" in fams or any(
        isinstance(a, PFilter) and a.dim == "Segment" and "MM-PRD" in a.values
        for a in perimeter_atoms(step.perimeter)
    )


def _turn(c: _Ctx) -> int:
    """The relative turn of the rows the user last saw (-1 = the previous turn; further back when meta answers came between)."""
    res = c.over or c.state.last_result
    return max(res.turn_seq - c.state.turn_seq - 1, -8) if res else -1


def _is_client(a: Axis) -> bool:
    return a.kind == "dim" and a.name == CLIENT_DIM


# ================================================================ the recognisers (one per §6.3 row)
def _r_correction(c: _Ctx) -> Recognized | None:
    """«no, quería Sales» / «no, me refería a Mid Market»: replace_measure(old=…) or swap(reading=…); not stacked."""
    m = RX_CORRECTION.match(c.t)
    if not m or c.pop:
        return None
    metrics, perims = c.of_type("metric"), c.perimeter_mentions
    prim = _primary(c.step)
    if len(metrics) == 1 and not perims and prim is not None:
        b = _bind(metrics[0])
        if (
            b is None
            or b.kind != "measure"
            or not b.key
            or b.key == prim.key
            or not c.only_function_words(metrics[0], text=m.group("x"))
        ):
            return None
        new = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
        return Recognized("correction", Patch(ops=(ReplaceMeasure(old=prim.key, new=new),)), correction=True)
    if len(perims) == 1 and not metrics:
        r = _reading(perims[0])
        if r is None or not c.only_function_words(perims[0], text=m.group("x")):
            return None
        return Recognized(
            "correction", Patch(ops=(SwapMention(new=perims[0].id, reading=r.id),)), correction=True
        )
    return None


def _r_swap(c: _Ctx) -> Recognized | None:
    """«¿y X?» with X of the same family as a focus atom -> swap; of another dimension -> narrow."""
    if not c.t.split() or c.t.split()[0] not in ("y", "e", "pero", "ahora") or len(c.perimeter_mentions) != 1:
        return None
    m = c.perimeter_mentions[0]
    if c.of_type("metric", "axis", "vs_cue", "form_cue", "ordinal") or not c.only_function_words(m):
        return None
    fam = mention_family(m)
    if fam is None or c.step.sides is not None:
        return None
    focus_atoms = [a for a in perimeter_atoms(c.step.perimeter) if atom_family(a)]
    same = [a for a in focus_atoms if _base_family(atom_family(a) or "") == _base_family(fam)]
    if same:
        if all(_atom_values(a) == _mention_values(m) for a in same) and not any(
            atom_family(a) != fam for a in same
        ):
            return None  # the same value again: not a swap
        return Recognized("swap", Patch(ops=(SwapMention(new=m.id),)))
    if len({r.id for r in m.candidates}) > 1:
        return None  # a NEW restriction on a word with two readings («el industrial»): the user chooses, never a default
    if isinstance(c.step.perimeter, PAll):
        return Recognized("narrow", Patch(ops=(Narrow(perimeter=PMention(id=m.id)),)))
    plain = lambda f: f.startswith("filter:")  # noqa: E731
    if (
        plain(fam)
        and all(plain(atom_family(a) or "") for a in focus_atoms)
        and len(focus_atoms) == len(perimeter_atoms(c.step.perimeter))
    ):
        return Recognized("narrow", Patch(ops=(Narrow(perimeter=PMention(id=m.id)),)))
    return None  # a block / lens / set against other atoms: not compatible by rule, the translator may ask (aclarar)


def _order_for(step: Step, text: str) -> Order | None:
    """The order a ranking by a new axis gets (§6.3 «¿y por cliente?»): the focus's own if it has one, else the natural
    one of the main measure: a variation worst first (asc), a level biggest first (desc); «menos / peor» asc, «más» desc."""
    if step.order is not None:
        return step.order
    m = _variation(step)
    if m is None:
        return None
    d = _dir_words(text) or ("asc" if m.vs is not None else "desc")
    return Order(by=m, dir=d)  # type: ignore[arg-type]


def _r_regroup(c: _Ctx) -> Recognized | None:
    """«¿y por Sub-CG / cliente?»: set_group_by (+ ranking when the focus was a single figure). Never a row as perimeter."""
    m = RX_REGROUP.match(c.t)
    corrected = False
    if m is None and (m := RX_REGROUP.match(re.sub(r"^no\s+", "", c.t))) is not None:
        corrected = True  # «No, por Sub-CG»: read here only to ask about exclusions (else the translator, as before)
    axes = c.of_type("axis")
    if not m or len(axes) != 1 or c.step.output not in DATA_OUTPUTS or c.step.sides is not None:
        return None
    if not c.only_function_words(
        axes[0], extra=frozenset({"por", "a", "nivel", "de", "segun"} | ({"no"} if corrected else set()))
    ) and not re.fullmatch(r"(?:el\s+|la\s+|cada\s+)?" + re.escape(norm(axes[0].text)) + r"s?", m.group("x")):
        return None
    axis = _axis_of(axes[0], c.cat, _mm_context(c.step))
    if axis is None or c.step.output in ("conteo", "acciones") or _primary(c.step) is None:
        return None
    if c.step.group_by == (axis,):
        return None
    ops: list[Any] = [SetGroupBy(group_by=(axis,))]
    if c.step.output in ("ranking", "composicion", "puente", "drivers", "contribucion"):
        if (asked := _regroup_asked(c, axis, ops, axes[0].text)) is not None:
            return asked
        if corrected:
            return None
        return Recognized(
            "regroup", Patch(ops=tuple(ops))
        )  # the focus keeps its output, order and limit (v2 _regroup)
    order = _order_for(c.step, c.t)
    ops += [SetOutput(output="ranking")]
    if order is not None:
        ops.append(SetOrder(order=order, limit=c.step.limit or DEFAULT_RANK_LIMIT))
    if (asked := _regroup_asked(c, axis, ops, axes[0].text)) is not None:
        return asked
    if corrected:
        return None
    return Recognized("regroup", Patch(ops=tuple(ops)))


def _r_subject_drill(c: _Ctx) -> Recognized | None:
    """«¿qué clientes lo explican?»: the clients of the SUBJECT of the previous answer (its first group), one level down."""
    if not RX_SUBJECT.match(c.t) or c.step.output not in DATA_OUTPUTS or _primary(c.step) is None:
        return None
    axis = Axis(kind="dim", name=CLIENT_DIM)
    res = c.last_result
    ops: list[Any] = []
    if (
        res is not None
        and res.group_dims
        and CLIENT_DIM not in res.group_dims
        and res.rows
        and _listing(c.step)
    ):
        ops.append(FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="first")))
    elif c.step.group_by and _is_client(c.step.group_by[0]):
        return None
    ops.append(SetGroupBy(group_by=(axis,)))
    if c.step.output != "ranking" or ops[0].__class__ is FocusOp:
        ops.append(SetOutput(output="ranking"))
        order = _order_for(c.step.model_copy(update={"order": None}), c.t)
        if order is not None:
            ops.append(SetOrder(order=order, limit=DEFAULT_RANK_LIMIT))
    return Recognized("subject_drill", Patch(ops=tuple(ops)))


def _r_vs(c: _Ctx) -> Recognized | None:
    """«¿y frente al año pasado?» / «¿y vs plan?»: set_vs(base, default form of the measure's type)."""
    if (unit_hit := _r_vs_unit(c)) is not None:
        return unit_hit
    base = "lfy" if RX_LFY.match(c.t) else "plan" if RX_PLAN.match(c.t) else None
    p = _primary(c.step)
    if base is None or p is None or c.step.output not in DATA_OUTPUTS or c.step.output == "acciones":
        return None
    form = _default_form(p.key, base, c.cat)
    if form is None:
        return None
    if (cur := _variation(c.step)) is not None and cur.vs is not None and cur.vs.base == base:
        return None  # already compared against that base
    ops: list[Any] = [SetVs(vs=Vs(base=base, form=form))]  # type: ignore[arg-type]
    plan_key = f"{p.key} Plan"
    # «¿y su plan?» asks for the plan itself; «comparado con el plan» (a single value) shows it too: amount + variation
    wants_level = RX_PLAN_AMOUNT.match(c.t) or ("compar" in c.t and c.step.output == "valor")
    if (
        base == "plan"
        and wants_level
        and c.cat.has_measure(plan_key)
        and not any(m.key == plan_key for m in c.step.measures)
    ):
        ops.append(AddMeasure(measure=MeasureSpec(key=plan_key)))
    return Recognized("vs", Patch(ops=tuple(ops)), _py_note(c.cat, p.key, base))


_PY_NOTE = "El año pasado solo existe en k€ (Restated frente a Prior Year): lo muestro en su unidad, sin convertir."


def _py_note(cat: Catalog, key: str, base: str) -> tuple[str, ...]:
    """Trait 7: a k$ measure compared with last year shows a k€ movement; say so (never converted, never mixed)."""
    if base == "lfy" and cat.effective_unit(key, None) == "k$":
        return (_PY_NOTE,)
    return ()


# «¿y contra plan, en puntos?» / «¿y el revenue contra el año pasado, en k€?»: the base AND the unit / form in one phrase
RX_VS_UNIT = re.compile(
    rf"^{_CONNECT}\s+(?:(?:el|la)\s+)?(?:(?:en|con|contra|frente\s+a|frente\s+al|vs|respecto\s+a|respecto\s+al|comparad\w+\s+con)\s+)?"
    rf"(?:(?:el|al|del|su)\s+)?(?:(?P<plan>{_PLAN})|(?P<lfy>{_LFY}))\s+(?:en|como|medido\s+en|expresado\s+en)\s+"
    r"(?P<f>%|porcentaje|pp|puntos\s+porcentuales|puntos|k\$|k€)$"
)
RX_BASE_UNIT_TAIL = re.compile(r"\b(?:ano\s+(?:pasado|anterior)|plan)\s+en\s+(?:k\$|k€|%|porcentaje|puntos)$")
_LFY_BASIS_KEYS = {"Revenue": "Rev GILC%", "Sales": "Sales GILC%"}


def _r_vs_unit(c: _Ctx) -> Recognized | None:
    metrics = c.of_type("metric")
    if (
        len(metrics) > 1
        or c.perimeter_mentions
        or c.of_type("axis")
        or c.step.output != "valor"
        or c.step.sides is not None
    ):
        return None
    m = RX_VS_UNIT.match(" ".join(c.leftover(*metrics)))
    prim = _primary(c.step)
    if m is None or prim is None:
        return None
    b = _bind(metrics[0]) if metrics else None
    if metrics and (b is None or b.kind != "measure" or not b.key):
        return None
    key = b.key if b is not None and b.key else prim.key
    base, f = ("lfy" if m.group("lfy") else "plan"), m.group("f")
    ops: list[Any] = []
    if key != prim.key:
        ops.append(ReplaceMeasure(new=MeasureSpec(key=key, variant=(b.variant if b else None) or "estandar")))  # type: ignore[arg-type]
    if f in ("k€", "k$"):
        if base == "plan":  # the plan is a k$ figure: «en k$» is the amount form, «en k€» has no plan basis
            if f != "k$" or not c.cat.comparison_target(key, "plan", "abs"):
                return None
            return Recognized("vs", Patch(ops=(*ops, SetVs(vs=Vs(base="plan", form="abs")))))
        gilc = _LFY_BASIS_KEYS.get(key)
        if gilc is None or not c.cat.comparison_target(key, "lfy", "abs"):
            return None  # CCI% and the rest have no k€ basis: the translator / an honest no
        shown = tuple(  # Restated and Prior Year are k€ columns; the movement and its % are their own engine cells
            MeasureSpec(key=k) for k in (f"{key} Restated", f"{key} Prior Year", f"{key} B/(W) LFY", gilc)
        )
        note = _PY_NOTE if f == "k€" else "No hay año pasado en k$: " + _PY_NOTE
        return Recognized("vs", Patch(ops=(SetMeasures(measures=shown),)), (note,))
    form = "pct" if f in ("%", "porcentaje") else "pp"
    if not c.cat.comparison_target(key, base, form):
        alt = _default_form(key, base, c.cat)
        if form != "pct" or alt is None or alt == "abs":
            return None
        form = alt
    return Recognized(
        "vs", Patch(ops=(*ops, SetVs(vs=Vs(base=base, form=form)))), _py_note(c.cat, key, base)  # type: ignore[arg-type]
    )


def _r_form(c: _Ctx) -> Recognized | None:
    """«en %» / «en pp» / «cumplimiento»: set_vs(form=…) on the base the focus already compares against."""
    p = _variation(c.step)
    if p is None or c.step.output not in DATA_OUTPUTS:
        return None
    if RX_ATTAIN.match(c.t):
        form, base = "attainment", (p.vs.base if p.vs else "plan")
        if base != "plan" or not c.cat.comparison_target(p.key, base, form):
            return None
    else:
        m = RX_FORM.match(c.t)
        if not m or p.vs is None:
            return None
        base = p.vs.base
        raw = m.group("f")
        form = (
            "abs"  # «y en k$?» after a list by %: the amount of the deviation (v4j C21#1: the translator wrote a patch that changed nothing)
            if raw.replace(" ", "").startswith(("k$", "dolar", "import", "cantidad", "valor"))
            else "pct" if raw in ("%", "porcentaje") else "bps" if raw.startswith(("bps", "puntos b")) else "pp"
        )
        if not c.cat.comparison_target(p.key, base, form):
            if form != "pct" or not (alt := _default_form(p.key, base, c.cat)) or alt == "abs":
                return None  # «en pp» on an amount, «en bps» on a ratio the catalog has no such form for: the LLM asks
            form = alt  # «en %» on a margin deviation is its own form (pp)
    if p.vs is not None and p.vs.form == form:
        return None
    return Recognized("form", Patch(ops=(SetVs(vs=Vs(base=base, form=form)),)))  # type: ignore[arg-type]


def _sign_measure(c: _Ctx) -> MeasureSpec | None:
    """The measure whose sign says «negativo / positivo» for the rows of the list: the variation shown (a % or an attainment
    gives way to the abs / pp deviation of the same measure, whose sign is the same)."""
    meas = _variation(c.step)
    if meas is None:
        return None
    if meas.vs is not None and meas.vs.form in (
        "pct",
        "attainment",
    ):  # the sign of a ratio of variations is the sign of its abs
        alt = next(
            (x for x in c.step.measures if x.key == meas.key and x.vs and x.vs.form in ("abs", "pp", "bps")),
            None,
        )
        if alt is not None:
            meas = alt
        elif meas.vs.form == "attainment":
            form = _default_form(meas.key, meas.vs.base, c.cat)
            meas = (
                MeasureSpec(key=meas.key, variant=meas.variant, vs=Vs(base=meas.vs.base, form=form))
                if form
                else meas
            )  # type: ignore[arg-type]
    return meas


def _r_sign(c: _Ctx) -> Recognized | None:
    """«solo los negativos / positivos / los que no llegan»: add_condition(cmp ⋛ 0) + set_order(limit=None)."""
    m = RX_SIGN.match(c.t)
    if not m or c.step.output not in ("ranking", "composicion") or not c.step.group_by:
        return None
    meas = _sign_measure(c)
    if meas is None:
        return None
    neg = bool(m.group("neg"))
    cond = Cmp(measure=meas, cmp="<" if neg else ">", threshold=Threshold(value=0))
    order = SetOrder(order=Order(by=meas, dir="asc" if neg else "desc"), limit=None)
    res = c.last_result
    if m.group("keep") and c.step.limit is not None and _list_dim_ok(c) and len(res.rows) >= c.step.limit:  # type: ignore[union-attr]
        # «quédate solo con los negativos» over a list the limit cut («los seis más grandes»): the negatives OF THOSE rows,
        # never the negatives of everything the perimeter has (the user keeps what was shown)
        ops: tuple[Any, ...] = (
            FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all")),
            AddCondition(condition=cond),
            order,
        )
        return Recognized("sign", Patch(ops=ops), ("Me quedo con las filas que te mostré.",))
    return Recognized("sign", Patch(ops=(AddCondition(condition=cond), order)))


_NOUN_AXIS = {
    "cliente": CLIENT_DIM, "cuenta": CLIENT_DIM, "bloque": BLOCK_SET, "sub-cg": "Sub-CG", "subcg": "Sub-CG",
    "cluster": "Cluster",
}  # fmt: skip
_COUNTED_NOUN = re.compile(
    r"\b(?:\w+\s+)?(?:mayores|mejores|peores|menores|primeros|primeras)\s+(?P<n>clientes?|cuentas?|bloques?|sub-?cg|clusters?)\b"
)


def _names_another_axis(c: _Ctx) -> bool:
    """«sus tres mayores clientes» over a ranking of Sub-CG: the counted noun is a DIFFERENT axis than the rows shown, so
    it asks for the clients OF the entity, not for the first three rows of this list."""
    m = _COUNTED_NOUN.search(c.t)
    if not m:
        return False
    axis = _NOUN_AXIS.get(m.group("n").rstrip("s").replace("sub-cg", "sub-cg"))
    return axis is not None and all(a.name != axis for a in c.step.group_by)


def _r_topn(c: _Ctx) -> Recognized | None:
    """«los 3 mayores de esos»: set_order(dir, limit=n); the condition stays. A plain top-N cannot be re-ranked from its
    rows (the patch re-queries, it does not re-sort what was shown), so only the cases it answers exactly are taken."""
    if RX_SUM.match(c.t) or RX_CUT.match(c.t) or RX_COUNT_SIGN.match(c.t):
        return None  # «¿cuánto suman los 3 primeros?» adds those rows; it does not re-rank them
    topn = RX_TOPN.search(c.t) and not c.perimeter_mentions and not c.of_type("metric", "axis")
    if not (RX_OF_THOSE.search(c.t) or topn) or c.step.output != "ranking" or not c.step.group_by:
        return None
    if _names_another_axis(c):
        return None  # the translator reads «sus tres mayores clientes» as the entity's clients, never a cut of this list
    cur_dir = c.step.order.dir if c.step.order else "desc"
    n = _count_in(c)
    d = _dir_words(re.sub(r"\btop\b", " ", c.t) if topn else c.t)
    if d is None and topn and re.search(r"\b(?:top|primeros|primeras)\b", c.t):
        d = (
            cur_dir if cur_dir in ("asc", "desc") else None
        )  # «el top 3» keeps the direction of the ranking in force
    if d is None or n is None:
        return None
    by = c.step.order.by if c.step.order else _variation(c.step)
    if c.step.condition is None:
        eff = c.step.limit or DEFAULT_RANK_LIMIT
        if n > eff or d != cur_dir:
            return None
    if by is None:
        return None
    return Recognized("topn", Patch(ops=(SetOrder(order=Order(by=by, dir=d), limit=n),)))  # type: ignore[arg-type]


def _prior_entities(c: _Ctx) -> list[Any] | None:
    """The single-entity `valor` answers of the conversation, oldest first, when they are ≥ 2 distinct perimeters of the
    same shape asking the same measures (v2 `_order_them`: Puig, Acciona, Sonae)."""
    foci = [*c.state.stack, c.state.focus] if c.pop == 0 and c.state.focus else []
    out: list[Any] = []
    fam: set[str] | None = None
    for f in reversed(foci[-6:]):
        s = shown_step(f.query)
        if s.output != "valor" or s.sides is not None or not is_single_group(s.perimeter):
            break
        fs = set(families_of(s.perimeter))
        if fam is not None and fs != fam:
            break
        fam = fam or fs
        if out and s.measures != out[0].measures:
            break
        if all(s.perimeter != o.perimeter for o in out):
            out.append(s)
    out.reverse()
    return out if len(out) >= 2 else None


def _comparison(steps: list[Step], order: Order | None, winner: str) -> Query:
    first = steps[0]
    return Query(steps=(Step(
        id="s1", output="comparar", measures=first.measures, time=first.time, order=order,
        sides=Sides(perimeters=tuple(s.perimeter for s in steps[-6:]), winner=winner),  # type: ignore[arg-type]
    ),))  # fmt: skip


def _r_order_them(c: _Ctx) -> Recognized | None:
    """«ordénalos de peor a mejor»: re-order the listing; over several single-entity answers, those entities side by side."""
    if not RX_ORDER_THEM.search(c.t):
        return None
    d = _dir_words(c.t)
    if d is None:
        return None
    if _listing(c.step):
        by = c.step.order.by if c.step.order else _variation(c.step)
        return (
            Recognized("order", Patch(ops=(SetOrder(order=Order(by=by, dir=d), limit=c.step.limit),)))
            if by
            else None
        )  # type: ignore[arg-type]
    steps = _prior_entities(c)
    meas = _variation(steps[0]) if steps else None
    if steps is None or meas is None:
        return None
    return Recognized("order", _comparison(steps, Order(by=meas, dir=d), "none"))  # type: ignore[arg-type]


def _r_ordinal(c: _Ctx) -> Recognized | None:
    """«el segundo» / «el último» (+ «¿cuánto backlog tiene?»): that SHOWN row, alone, as a value."""
    res = c.last_result
    if res is None or not res.rows or not res.group_dims or not _listing(c.step):
        return None
    new_measure: MeasureSpec | None = None
    m = RX_ORD_BARE.match(c.t)
    if m is None and (ma := RX_ORD_AMOUNT.match(c.t)) is not None:
        var = _variation(c.step)
        if var is None or var.vs is None or var.vs.form not in ("pct", "attainment", "pp", "bps"):
            return None
        if not c.cat.comparison_target(var.key, var.vs.base, "abs"):
            return None
        new_measure, m = (
            MeasureSpec(key=var.key, variant=var.variant, vs=Vs(base=var.vs.base, form="abs")),
            ma,
        )
    if m is None:
        mm = RX_ORD_METRIC.match(c.t)
        if mm is None:
            return None
        metrics = c.of_type("metric")
        b = _bind(metrics[0]) if len(metrics) == 1 else None
        if b is None or b.kind != "measure" or not b.key:
            return None
        ask = frozenset({"tiene", "tienen", "cuanto", "cuanta", "cuantos", "hay", "que", "es", "son", "tuvo"})
        if not all(w in _FUNC or w in ask or _ORD_WORD.fullmatch(w) for w in c.leftover(metrics[0])):
            return None
        new_measure = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
        m = mm
    if m.group("last"):
        ref = ResultRef(turn=_turn(c), step="last", select="last")
    else:
        n = _ORDINALS[m.group("o")]
        if n > len(res.rows):
            return None
        ref = ResultRef(turn=_turn(c), step="last", select="nth", n=n)
    ops: list[Any] = [FocusOp(ref=ref)]
    if new_measure is not None:
        ops.append(SetMeasures(measures=(new_measure,)))
    ops += [
        SetOutput(output="valor"),
        SetGroupBy(group_by=()),
        SetCondition(condition=None),
    ]
    return Recognized("ordinal", Patch(ops=tuple(ops)))


def _r_named(c: _Ctx) -> Recognized | None:
    """«ese, Sonae»: the shown row with that name (`focus(named)`)."""
    res = c.last_result
    if res is None or not res.rows or not re.match(r"^(?:y\s+)?(?:ese|esa)\b", c.t) or not _listing(c.step):
        return None
    perims = c.perimeter_mentions
    if len(perims) != 1:
        return None
    vals = [v for v in _mention_values(perims[0]) if v]
    labels = {norm(x) for x in res.labels()}
    if not vals or not any(norm(str(v)) in labels for v in vals):
        return None
    ops = [
        FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="named", mention=perims[0].id)),
        SetOutput(output="valor"), SetGroupBy(group_by=()), SetCondition(condition=None),
    ]  # fmt: skip
    return Recognized("named", Patch(ops=tuple(ops)))


# «¿Por qué cambia tanto al quitar las pequeñas cuentas?»: what moved is what was taken out
RX_WHY_EXCL = re.compile(
    r"^(?:y\s+)?por\s+que\s+(?:cambia|cambian|varia|varian|se\s+mueve|se\s+mueven|cae|baja|sube)\s+(?:tanto\s+|mucho\s+)?"
    r"(?:al|si|cuando|despues\s+de)\s+(?:quitar|quito|quitamos|quitas|excluir|excluyo|sacar|quitando|excluyendo)\s+\S.*$"
)


def _r_why_exclusion(c: _Ctx) -> Recognized | None:
    """The part the focus left out, against its own plan: its figure, the deviation and the plan level (cset K38#4)."""
    s, ms = c.step, c.perimeter_mentions
    prim = _primary(s)
    if not RX_WHY_EXCL.match(c.t) or prim is None or len(ms) != 1 or c.of_type("metric", "axis", "vs_cue"):
        return None
    if s.output != "valor" or s.group_by or s.sides is not None or not isinstance(s.perimeter, PNot):
        return None
    b = _bind(ms[0])
    if b is None or b.kind != "set" or not b.name or b.member:
        return None
    if not any(isinstance(a, PSet) and a.name == b.name for a in perimeter_atoms(s.perimeter)):
        return None  # the part the user names is not the one the focus took out
    form = _default_form(prim.key, "plan", c.cat)
    if form is None:
        return None
    level = f"{prim.key} Plan"
    measures = (MeasureSpec(key=prim.key), MeasureSpec(key=prim.key, vs=Vs(base="plan", form=form)))  # type: ignore[arg-type]
    if c.cat.has_measure(level):
        measures += (MeasureSpec(key=level),)
    q = Query(steps=(Step(id="s1", output="valor", measures=measures, perimeter=PMention(id=ms[0].id),
                          time=s.time, materiality=s.materiality),))  # fmt: skip
    return Recognized(
        "why_exclusion",
        q,
        ("Muestro lo que se quita, frente a su plan: de ahí viene el cambio.",),
        consumed=frozenset(m.id for m in c.mentions if m.type in ("output_cue", "filler")),
    )


def _r_exclude(c: _Ctx) -> Recognized | None:
    """«sin pequeñas cuentas» / «quítame el Not Assigned»: exclude(set …) over the same measures."""
    m = RX_EXCLUDE.match(c.t)
    if not m or c.step.output not in DATA_OUTPUTS or c.step.output == "acciones":
        return None
    name = "not_assigned" if re.search(r"not\s+assigned|sin\s+asignar", m.group("what")) else "small_accounts"
    if c.cat.named_set(name) is None:
        return None
    ms = c.perimeter_mentions
    if len(ms) > 1:
        return None
    # the word the user said is consumed by the plan (QV-05 / VC-03): the exclusion IS that mention, whichever reading
    set_reading = next(
        (r for r in (ms[0].candidates if ms else ()) if r.binding.kind == "set" and r.binding.name == name),
        None,
    )
    if ms and set_reading is None:
        return None  # the word reads as something else («cliente Not Assigned» only): the translator / the user decides
    per: Any = PMention(id=ms[0].id, reading=set_reading.id) if ms and set_reading else PSet(name=name)
    ops: list[Any] = [Widen(perimeter=per)]
    s = c.step
    if s.output == "ranking" and any(a.name == CLIENT_DIM for a in s.group_by):
        # on a client ranking the exclusion is the materiality flag (patch.py `_exclude`): declare the slot it changes
        ops.insert(0, SetMateriality(materiality=s.materiality))
    prov = frozenset() if ms else frozenset({f"set:{name}"})  # «sin el 0»: the bucket named by its code, no mention carries it
    return Recognized("exclude", Patch(ops=tuple(ops)), provenance=prov)


def _is_plan_cue(m: Any) -> bool:
    b = _bind(m)
    return b is not None and (b.key or b.name) == "plan"


def _r_why(c: _Ctx) -> Recognized | None:
    """«¿por qué?»: the bridge (several groups) or the drivers (one group) of the variation in force."""
    content = (
        c.of_type("metric", "axis", *_PERIMETER_TYPES)
        or [m for m in c.of_type("vs_cue") if not _is_plan_cue(m)]
    )  # «¿por qué hay tanto Missing Rev?» is a question; «¿por qué va tan por encima del plan?» is the same why
    if (
        not RX_WHY.match(c.t)
        or content
        or len(c.t.split()) > 9
        or c.step.output
        not in ("valor", "ranking", "composicion", "contribucion", "puente", "drivers", "comparar")
    ):
        return None
    prim = _primary(c.step)
    if prim is None:
        return None
    if c.step.output == "comparar":
        return _why_comparison(c, prim)
    if re.search(
        r"\bdifier", c.t
    ):  # «¿por qué difieren?» after the Operations variant: the two variants side by side
        if not any(m.variant == "operations" for m in c.step.measures):
            return None
        vs = Vs(base="plan", form="abs")
        two = (MeasureSpec(key=prim.key, vs=vs), MeasureSpec(key=prim.key, variant="operations", vs=vs))
        return Recognized("why", Patch(ops=(SetMeasures(measures=two), SetOutput(output="valor"))))
    has_vs = any(m.vs is not None for m in c.step.measures)
    off_plan = has_vs and not any(m.vs is not None and m.vs.base == "plan" for m in c.step.measures)
    ops: list[Any] = []
    assumptions: tuple[str, ...] = ()
    ref = RX_REFERENT.search(c.t)
    res = c.last_result
    single = is_single_group(c.step.perimeter, c.cat) and not c.step.group_by
    if ref and res is not None and res.group_dims and res.rows and _listing(c.step):
        w = ref.group(0)
        pick = "best" if "mejor" in w else "worst" if "peor" in w else "first"
        ops.append(FocusOp(ref=ResultRef(turn=_turn(c), step="last", select=pick)))
        ops.append(SetGroupBy(group_by=()))
        single = True
    led = _led_list(c) if not single and not ref else None
    if led is not None:  # «¿por qué?» after «¿cuál va peor?»: the row that led the list is the answer, so it is what is explained
        ops.append(FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="first")))
        ops.append(SetGroupBy(group_by=()))
        single = True
        led_note = (f"Explico «{_label(led.rows[0])}», la primera fila de la lista que te mostré.",)
    else:
        led_note = ()
    if not has_vs or off_plan:
        form = _default_form(prim.key, "plan", c.cat)
        if form is None:
            return None
        ops.insert(0, SetVs(vs=Vs(base="plan", form=form)))  # type: ignore[arg-type]
        assumptions = (
            ("Los drivers solo se descomponen frente al plan (el año pasado va en k€, otra base): explico la desviación frente al plan.",)
            if off_plan
            else ("Asumo la comparación frente al plan.",)
        )
    elif any(_is_plan_cue(m) for m in c.of_type("vs_cue")) and (var := _variation(c.step)) is not None:
        # «¿por qué va tan por encima del plan?»: the plan the user names is the variation in force (it consumes the cue)
        keep = var.vs.form if var.vs is not None and var.vs.base == "plan" else _default_form(prim.key, "plan", c.cat)
        if keep is not None:
            ops.insert(0, SetVs(vs=Vs(base="plan", form=keep)))  # type: ignore[arg-type]
    if not single:  # «¿y por qué?» after a TOTAL or a complete LIST: the bridge of ONE amount against plan, by the axis in force
        if c.cat.comparison_target(prim.key, "plan", "abs"):  # a bridge explains ONE amount against plan, in abs
            ops = [o for o in ops if not isinstance(o, SetVs)]
            one = MeasureSpec(key=prim.key, variant=prim.variant, vs=Vs(base="plan", form="abs"))
            ops.insert(0, SetMeasures(measures=(one,)))
        if not c.step.group_by:  # no axis in force: Sub-CG, the default
            ops.append(SetGroupBy(group_by=(Axis(kind="dim", name="Sub-CG"),)))
            assumptions = (*assumptions, "Explico la desviación por Sub-CG, el eje por defecto.")
    ops.append(SetOutput(output="drivers" if single else "puente"))
    words = frozenset(m.id for m in c.of_type("vs_cue") if _is_baseless_vs(m))  # «¿de dónde viene el gap?»: the deviation asked
    return Recognized("why", Patch(ops=tuple(ops)), (*led_note, *assumptions), consumed=words)


def _why_comparison(c: _Ctx, prim: MeasureSpec) -> Recognized | None:
    """D-1 (design 20): «¿por qué gana A?» over a `comparar` shows the drivers of EACH side, side by side (one `drivers`
    step per side, with the clients that weigh most), over the variation in force: never an invented cause, never a
    pick of one side."""
    s = c.step
    if s.sides is None or len(s.sides.perimeters) > 4:
        return None
    var = _variation(s)
    assumptions: tuple[str, ...] = ()
    off_plan = var is not None and var.vs is not None and var.vs.base != "plan"  # last year is k€: no drivers (cset K33#4)
    if var is None or var.vs is None or off_plan:
        form = _default_form(prim.key, "plan", c.cat)
        if form is None:
            return None
        var = MeasureSpec(key=prim.key, variant=prim.variant, vs=Vs(base="plan", form=form))  # type: ignore[arg-type]
        assumptions = (
            ("Los drivers solo se descomponen frente al plan (el año pasado va en k€, otra base): explico la desviación frente al plan.",)
            if off_plan
            else ("Asumo la comparación frente al plan.",)
        )
    steps = tuple(
        Step(id=f"s{i + 1}", output="drivers", measures=(var,), perimeter=p, time=s.time)
        for i, p in enumerate(s.sides.perimeters)
    )
    q = Query(steps=steps, show=tuple(x.id for x in steps))
    return Recognized(
        "why", q, (*assumptions, "Muestro los drivers de cada lado, con los clientes que más pesan.")
    )


def _r_months(c: _Ctx) -> Recognized | None:
    """«¿en meses?» after a backlog answer: replace_measure(new=Backlog Months). Only the FY backlog has months in the
    catalog (`Backlog Months` = Current FY Backlog / Revenue); the months of another backlog are not that figure."""
    prim = _primary(c.step)
    if (
        not RX_MONTHS.match(c.t)
        or prim is None
        or prim.key != "Current FY Backlog"
        or c.step.output not in DATA_OUTPUTS
    ):
        return None
    if not c.cat.has_measure("Backlog Months"):
        return None
    return Recognized(
        "months", Patch(ops=(ReplaceMeasure(old=prim.key, new=MeasureSpec(key="Backlog Months")),))
    )


RX_ROLLUP_WORD = re.compile(r"\b(?:en|para|sobre|de)\s+(?:el\s+)?total\b|\btodo\s+(?:spp|el\s+cierre)\b")
# «con ese mismo perímetro» / «de ese perímetro» / «en el mismo filtro»: the focus's own perimeter, named by the user
RX_SAME_PERIMETER = re.compile(
    r"\b(?:(?:con|en|de|para|sobre)\s+)?(?:ese|este|dicho|el)\s+(?:mismo\s+)?(?:perimetro|filtro|alcance|conjunto)\b"
)


def _r_metric(c: _Ctx) -> Recognized | None:
    """«¿y el B2B?» / «¿y el margen?» / «¿y en Sales?»: replace_measure(old=main measure); `vs` kept if its type admits it."""
    words = c.t.split()
    metrics = c.of_type("metric")
    prim = _primary(c.step)
    if not words or words[0] not in ("y", "e", "pero", "ahora") or len(metrics) != 1 or prim is None:
        return None
    if RX_ROLLUP_WORD.search(c.t):
        return None  # «¿y para el total con X?» climbs to the whole close as well: a swap that keeps the perimeter would ignore the «total»
    same = RX_SAME_PERIMETER.search(c.t) is not None  # «¿y Sales con ese mismo perímetro?»: the perimeter stays, the measure changes
    if (
        c.perimeter_mentions
        or c.of_type("axis", "vs_cue")
        or not c.only_function_words(metrics[0], extra=_ASK_WORDS, text=RX_SAME_PERIMETER.sub(" ", c.t) if same else None)
        or (same and c.of_type("ordinal"))
    ):
        return None
    b = _bind(metrics[0])
    if (
        b is None
        or b.kind != "measure"
        or not b.key
        or c.step.output not in DATA_OUTPUTS
        or c.step.sides is not None
    ):
        return None
    if b.key == prim.key and (b.variant or "estandar") == prim.variant:
        return None
    new = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
    ops: list[Any] = [ReplaceMeasure(new=new)]
    if same and _listing(c.step):  # the perimeter as ONE figure, not the rows of the list it was shown as
        ops += [SetGroupBy(group_by=()), SetOutput(output="valor")]
    if c.step.output in ("puente", "drivers", "contribucion") and not c.cat.comparison_target(b.key, "plan", "abs"):
        # qset2 C06: «¿y missing rev?» after the drivers / a bridge of Revenue: a KPI with no amount-against-plan to explain is
        # asked as its own figure, in the SAME perimeter (the bridge it cannot build is not the answer)
        ops += [SetGroupBy(group_by=()), SetOutput(output="valor")]
    return Recognized("measure", Patch(ops=tuple(ops)))


def _r_compare_with(c: _Ctx) -> Recognized | None:
    """«compáralo con MedTech» / «¿mejor o peor que Amadeus?»: a `comparar` of the focus's perimeter and the named one
    (the `compare_with` patch op, whose slots VC-10 declares; a verdict «mejor o peor» also needs a winner and an
    order, which the op does not carry, so that one stays a Query)."""
    m = RX_COMPARE_WITH.match(c.t)
    verdict = None if m else RX_BETTER_THAN.match(c.t)
    perims = c.perimeter_mentions
    s = c.step
    if (
        not (m or verdict)
        or len(perims) != 1
        or s.output not in ("valor", "comparar")
        or s.group_by
        or not s.measures
    ):
        return None
    x = m.group("x") if m else (verdict.group("x") or verdict.group("x2"))  # type: ignore[union-attr]
    if re.search(_LFY, x) or re.search(_PLAN, x) or isinstance(s.perimeter, PAll) and s.sides is None:
        return None
    if s.output == "comparar" and s.sides is not None:
        sides = (*s.sides.perimeters, PMention(id=perims[0].id))
    else:
        sides = (s.perimeter, PMention(id=perims[0].id))
    if len(sides) > 6:
        return None
    winner, order, ms = "none", s.order, s.measures
    if verdict is not None and verdict.group("cmp"):
        verdict = None  # «¿y comparado con X?»: the two side by side, no verdict asked
    if verdict is None:
        return Recognized("compare", Patch(ops=(CompareWith(perimeter=PMention(id=perims[0].id)),)))
    if (
        verdict is not None
    ):  # «mejor o peor»: the verdict is the winner by the relative variation (a % does not favour size)
        by = _relative_variation(c, s)
        if by is None or by.vs is None:
            return None  # no variation on the page to say who is better by
        winner, order = "max", Order(by=by, dir="desc")
        ms = _lead_measures(by, s.measures)  # the winner follows the FIRST measure: lead with the one it is decided by
    q = Query(steps=(Step(id="s1", output="comparar", measures=ms, time=s.time, order=order,
                          sides=Sides(perimeters=sides, winner=winner)),))  # type: ignore[arg-type] # fmt: skip
    return Recognized("compare", q)


def _relative_variation(c: _Ctx, step: Step) -> MeasureSpec | None:
    """The variation vs a base in a RELATIVE form (a % does not favour size): the one on the page, else the % (or pp) of the
    absolute deviation the page shows. None when the page has no comparison to decide by."""
    rel = next((x for x in step.measures if x.vs is not None and x.vs.form in ("pct", "pp", "attainment")), None)
    if rel is not None:
        return rel
    v = _variation(step)
    if v is None or v.vs is None:
        return None
    for form in ("pct", "pp"):
        if c.cat.comparison_target(v.key, v.vs.base, form):
            return MeasureSpec(key=v.key, variant=v.variant, vs=Vs(base=v.vs.base, form=form))  # type: ignore[arg-type]
    return v


def _lead_measures(by: MeasureSpec, measures: Sequence[MeasureSpec]) -> tuple[MeasureSpec, ...]:
    """`by` first (a `comparar` names its winner by the first measure), the rest as they were."""
    return (by, *[m for m in measures if m != by])[:6]


def _r_which_of_two(c: _Ctx) -> Recognized | None:
    """«¿cuál de los dos va peor?»: winner = min / max of the `comparar` in force, or of the last two single answers."""
    m = RX_WHICH_TWO.match(c.t)
    who = None if m else RX_WHO_BETTER.match(c.t)  # «¿quién cumple mejor?»: attainment of the plan (a relative form)
    if not m and not who:
        return None
    worst = ((m or who).groupdict().get("w") or (m or who).groupdict().get("w2")) == "peor"  # type: ignore[union-attr]
    s = c.step
    if s.output == "comparar" and s.sides is not None and s.measures:
        by = _relative_variation(c, s) if who else _variation(s)
        if by is None or (who and by.vs is None):
            return None
        ops: list[Any] = []
        if s.measures[0] != by:  # the winner follows the FIRST measure
            ops.append(SetMeasures(measures=_lead_measures(by, s.measures)))
        ops.append(SetOrder(order=Order(by=by, dir="asc" if worst else "desc"), limit=None))
        return Recognized("which_of_two", Patch(ops=tuple(ops)))
    steps = _prior_entities(c)
    if steps is None or len(steps) != 2 or _variation(steps[0]) is None:
        return None
    by = _relative_variation(c, steps[0]) if who else _variation(steps[0])
    if by is None:
        return None
    q = _comparison(steps, Order(by=by, dir="asc" if worst else "desc"), "min" if worst else "max")
    first = q.steps[0]
    q = Query(steps=(first.model_copy(update={"measures": _lead_measures(by, first.measures)}),))
    return Recognized("which_of_two", q)  # type: ignore[arg-type]


# ================================================================ WP-B (design 20): roll-up, list operations, pronouns
_ADDITIVE_UNITS = ("k$", "k€")


def _additive(m: MeasureSpec | None, cat: Catalog) -> bool:
    """A measure whose rows add up to a meaningful total: an amount (level or absolute variation), never a ratio."""
    if m is None or not cat.has_measure(m.key):
        return False
    unit = cat.effective_unit(m.key, (m.vs.base, m.vs.form) if m.vs else None)
    return unit in _ADDITIVE_UNITS and cat.is_additive(m.key) and (m.vs is None or m.vs.form == "abs")


def _list_dim_ok(c: _Ctx) -> bool:
    """The rows shown are one catalog dimension (what `resolve_ref(all)` can turn back into a perimeter)."""
    res = c.last_result
    return res is not None and bool(res.rows) and listable_axis(res.group_dims, c.cat) and _listing(c.step)


def _complete_list(c: _Ctx) -> bool:
    """The shown rows are every one that meets the focus (a limit that cut the list makes a count / sum ambiguous)."""
    res = c.last_result
    if res is None or not res.rows:
        return False
    lim = c.step.limit
    return lim is None or len(res.rows) < lim


def _rows_perimeter(c: _Ctx) -> Any:
    """The perimeter that gives back exactly the rows shown. The union of the rows is the default; a list of more blocks
    than a union holds (seven blocks = 127 requests, QV-25) is the whole set of blocks when every block of the close is
    among the rows («los siete bloques» has limit 7 and 7 rows) inside the whole close. `PSet` with no member keeps an
    atom the verifier can see (a bare `all` would read as a widened perimeter, VC-10)."""
    perimeter = resolve_ref(ResultRef(turn=_turn(c), step="last", select="all"), c.state, c.cat)
    res = c.last_result
    if perimeter_terms(perimeter) <= MAX_TERMS or c.step.condition is not None or res is None or not res.group_dims:
        return perimeter
    nset = c.cat.named_set(res.group_dims[0])
    if nset is not None and nset.members and set(nset.members) <= set(_keys(res.rows)):
        if isinstance(c.step.perimeter, PAll):
            return PSet(name=res.group_dims[0])
        if _complete_list(c):
            return c.step.perimeter
    return perimeter


def _rows_provenance(perimeter: Any) -> frozenset[str]:
    return frozenset({f"set:{perimeter.name}"}) if isinstance(perimeter, PSet) and perimeter.member is None else frozenset()


def _r_rollup(c: _Ctx) -> Recognized | None:
    """«¿y en total?» / «¿y en todo SPP?» / «¿y todo el cierre?»: the figure one level (or all levels) up.

    An explicit whole («SPP», «todo el cierre», «con todos los clusters») drops the perimeter and the grouping; a bare
    «en total» over a grouped answer drops only the grouping (the total of those rows), and over a single figure climbs
    to the whole close."""
    m = RX_ROLLUP.match(c.t)
    s = c.step
    if not m or s.output not in ("valor", "ranking", "composicion") or s.sides is not None or not s.measures:
        return None
    if c.of_type("metric", "axis", "vs_cue", "form_cue", "ordinal"):
        return None
    explicit = bool(m.group("tail")) or not re.match(r"^(?:y\s+)?(?:en|el)\s+total$", c.t)
    grouped = bool(s.group_by)
    whole = isinstance(s.perimeter, PAll)
    if not explicit and grouped and s.condition is None:
        ops: list[Any] = [
            SetGroupBy(group_by=()),
            SetOrder(order=None, limit=None),
            SetOutput(output="valor"),
        ]
        return Recognized("rollup", Patch(ops=tuple(ops)), ("Asumo el total de las filas mostradas.",))
    if whole and not grouped:
        return None  # nothing above the whole close
    all_ms = [x for x in c.perimeter_mentions if (b := _bind(x)) is not None and b.kind == "all"]
    if len(all_ms) != len(c.perimeter_mentions) or len(all_ms) > 1:
        return None  # «¿y en todo SPP y Pharma?»: another perimeter is named; not a roll-up
    # the «SPP» / «todo el cierre» mention binds to `all`: the plan consumes it (QV-05 / VC-04), it is not dropped
    whole_p: Any = PMention(id=all_ms[0].id) if all_ms else PAll()
    ops = [
        SetPerimeter(perimeter=whole_p),
        SetGroupBy(group_by=()),
        SetCondition(condition=None),
        SetOrder(order=None, limit=None),
        SetOutput(output="valor"),
    ]
    return Recognized("rollup", Patch(ops=tuple(ops)), ("Asumo el total del cierre (sin filtros).",))


# «¿Y todo su bloque?» / «su bloque» / «¿y el bloque de ese cliente?»: the block (Responsable) of the entity in focus
RX_OWN_BLOCK = re.compile(
    r"^(?:y\s+)?(?:en\s+)?(?:total\s+(?:de\s+)?)?(?:(?:todo|toda)\s+)?(?:su|el)\s+bloque"
    r"(?:\s+(?:de\s+)?(?:ese|esa|este|esta|el|la)\s+(?:cliente|sub\s*-?\s*cg|cuenta))?$"
)
_ENTITY_DIMS = (CLIENT_DIM, "Sub-CG")


def _r_own_block(c: _Ctx) -> Recognized | None:
    """The block the focus entity (a client or a Sub-CG) belongs to, from the data of the close.

    A block is a set of Sub-Ind, so «su bloque» is a LOOKUP, never a guess from a name: exactly one block -> the figure
    of that whole block; several -> ONE question with the blocks as options; none, or no lookup available -> None (the
    translator and the verifier decide, nothing is invented)."""
    if not RX_OWN_BLOCK.match(c.t) or c.blocks is None:
        return None
    s = c.step
    if s.output not in ("valor", "ranking", "composicion") or s.sides is not None or not s.measures:
        return None
    atoms = [a for a in perimeter_atoms(s.perimeter) if not isinstance(a, PAll)]
    if not atoms or not all(isinstance(a, PFilter) and a.dim in _ENTITY_DIMS and a.values for a in atoms):
        return None  # the perimeter is not (only) a client / a Sub-CG: «su bloque» has no entity to read
    found = c.blocks(s.perimeter)
    if (
        not found or len(found) > 3
    ):  # none: nothing to say; more than the options a question holds: the translator
        return None
    entity = " y ".join(str(v) for a in atoms for v in a.values)  # type: ignore[union-attr]

    def with_block(code: str) -> Patch:
        return Patch(
            ops=(
                SetPerimeter(perimeter=PSet(name=BLOCK_SET, member=code)),
                SetGroupBy(group_by=()),
                SetCondition(condition=None),
                SetOrder(order=None, limit=None),
                SetOutput(output="valor"),
            )
        )

    keys = frozenset(f"set:{BLOCK_SET}:{b}" for b in found)
    if len(found) == 1:
        return Recognized(
            "own_block",
            with_block(found[0]),
            (f"El bloque de {entity} es {found[0]}: muestro el total de todo el bloque.",),
            provenance=keys,
        )
    options = tuple(
        (b, f"El bloque {b}", apply_patch(c.base.query, with_block(b), state=c.state, catalog=c.cat))
        for b in found
    )
    return Recognized(
        "own_block",
        with_block(found[0]),
        note_es=f"{entity} tiene actividad en {len(found)} bloques: ¿de cuál quieres el total?",
        provenance=keys,
        clarify=options,
    )


def _sum_measure(c: _Ctx, asked: str | None) -> MeasureSpec | None:
    return sum_measure(c.step, c.cat, asked)


def sum_measure(s: Step, cat: Catalog, asked: str | None = None) -> MeasureSpec | None:
    """The measure to add up: the variation when the user says «desviación», else the one the listing is ordered by.
    (Also what the «Total de los N» under a list adds up, ISSUE-059, and what the excluded-bucket note shows, ISSUE-060.)"""
    if asked and re.search(r"desviacion|variacion|diferencia|delta", asked):
        v = _variation(s)
        return v if v is not None and v.vs is not None else None
    by = s.order.by if s.order is not None and isinstance(s.order.by, MeasureSpec) else None
    pick = by or _primary(s)
    if pick is not None and not _additive(pick, cat):
        # a list ordered by a % (or a ratio) still shows an amount that adds up: the abs deviation of the same rows
        v = _variation(s)
        pick = next((m for m in (v, *s.measures) if m is not None and _additive(m, cat)), pick)
    return pick


def _r_sum(c: _Ctx) -> Recognized | None:
    """«suma?» / «¿cuánto suman de desviación?» / «el total de esos»: one `valor` over exactly the rows shown."""
    m = RX_SUM.match(c.t)
    if not m or not _list_dim_ok(c):
        return None
    if c.of_type("metric", "axis", "vs_cue") and not re.search(r"desviacion|variacion", m.group("m") or ""):
        return None
    meas = _sum_measure(c, m.group("m"))
    if not _additive(meas, c.cat):
        return None  # a margin or a percentage does not add up: the translator asks / answers
    res = c.last_result
    assert res is not None
    keep = res.rows
    if m.group("n"):  # «los 5» (all of them), «los 3 primeros / últimos» (that cut of the rows shown)
        n = _small_int(m.group("n"))
        if n is None or n > len(res.rows):
            return None  # more rows than were shown: not guessed
        keep = res.rows[-n:] if (m.group("end") or "").startswith("ultim") else res.rows[:n]
    note = (f"Sumo las {len(keep)} filas mostradas.",)
    prov = _shown_keys(res, keep)
    if c.over is not None:
        # the focus is a figure or a count ABOUT the list (K26: «¿cuántos son?» then «¿cuánto suman?»): a patch of that focus
        # would inherit its population, so the sum is its own query over exactly the rows shown
        try:
            perimeter = scoped_rows(res, _keys(keep), c.cat)
        except PatchError:
            return None
        st = c.step
        q = Query(steps=(Step(id="s1", output="valor", measures=(meas,), perimeter=perimeter,
                              materiality=st.materiality, time=st.time),))  # type: ignore[arg-type]  # fmt: skip
        return Recognized("sum", q, note, provenance=prov, shown_sum=(res.group_dims[0], _keys(keep)))
    ops: list[Any] = [FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all"))]
    if len(keep) < len(res.rows):
        ops.append(Narrow(perimeter=rows_atom(res, _keys(keep), c.cat)))
    ops += [
        SetMeasures(measures=(meas,)),  # type: ignore[arg-type]
        SetGroupBy(group_by=()),
        SetCondition(condition=None),
        SetOutput(output="valor"),
    ]
    return Recognized("sum", Patch(ops=tuple(ops)), note, provenance=prov, shown_sum=(res.group_dims[0], _keys(keep)))


def _shown_keys(res: ShownResult, keep: Sequence[tuple[str | None, ...]]) -> frozenset[str]:
    """QV-06 / VC-04: the atoms of a cut of the rows shown come from those rows (the user's own list), not from a mention."""
    dim = res.group_dims[0]
    if dim == BLOCK_SET:
        return frozenset(f"set:{dim}:{k}" for k in _keys(keep))
    return frozenset(f"filter:{dim}={k}" for k in _keys(keep))


def _small_int(word: str) -> int | None:
    if word.isdigit():
        return int(word) if 1 <= int(word) <= 50 else None
    return _COUNT_WORDS.get(word)


def _keys(rows: Sequence[tuple[str | None, ...]]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(r[0] for r in rows if r and r[0] is not None))


def _r_count_sign(c: _Ctx) -> Recognized | None:
    """«¿cuántos están en positivo / negativo?»: how many of the rows SHOWN sit on that side of zero. A `conteo` Query whose
    perimeter is exactly the shown rows (a cut list is counted as shown, never widened to the whole perimeter)."""
    m = RX_COUNT_SIGN.match(c.t)
    s, res = c.step, c.last_result
    if not m or not _list_dim_ok(c) or res is None or len(s.group_by) != 1:
        return None
    meas = _sign_measure(c)
    if meas is None:
        return None
    neg = bool(m.group("neg"))
    cond = zero_unit(Cmp(measure=meas, cmp="<" if neg else ">", threshold=Threshold(value=0)), c.cat)
    try:
        perimeter = _rows_perimeter(c)
    except PatchError:
        return None
    q = Query(steps=(Step(id="s1", output="conteo", measures=(meas,), perimeter=perimeter, population=s.group_by[0],
                          condition=cond, materiality=s.materiality, time=s.time),))  # fmt: skip
    return Recognized("count", q, (f"Cuento sobre las {len(res.rows)} filas mostradas.",), provenance=_rows_provenance(perimeter))


def _abs_form(c: _Ctx, var: MeasureSpec | None) -> MeasureSpec | None:
    """The absolute deviation of the variation the list shows (a % list adds up in its abs deviation)."""
    if var is None or var.vs is None:
        return None
    if var.vs.form == "abs":
        return var
    if not c.cat.comparison_target(var.key, var.vs.base, "abs"):
        return None
    return MeasureSpec(key=var.key, variant=var.variant, vs=Vs(base=var.vs.base, form="abs"))


def _r_sum_sign(c: _Ctx) -> Recognized | None:
    """«¿y cuánto suman los negativos?»: the sum of the rows shown that sit on one side of zero. Two steps: the shown rows
    on that side (a ranking inside the list), then ONE `valor` over exactly those rows (`PRef` to the first step). The
    sign is read from the deviation the list shows; a list with no amount deviation to add is not answered."""
    m = RX_SUM_SIGN.match(c.t)
    s, res = c.step, c.last_result
    if not m or res is None or not _list_dim_ok(c) or len(s.group_by) != 1:
        return None
    meas = _abs_form(c, _variation(s))
    if meas is None or not _additive(meas, c.cat):
        return None
    neg = bool(m.group("neg"))
    try:
        perimeter = _rows_perimeter(c)
    except PatchError:
        return None
    cond = zero_unit(Cmp(measure=meas, cmp="<" if neg else ">", threshold=Threshold(value=0)), c.cat)
    first = Step(id="s1", output="ranking", measures=(meas,), perimeter=perimeter, group_by=s.group_by,
                 condition=cond, order=Order(by=meas, dir="asc" if neg else "desc"), limit=None,
                 materiality=s.materiality, time=s.time)  # fmt: skip
    second = Step(id="s2", output="valor", measures=(meas,), time=s.time, materiality=s.materiality,
                  perimeter=PRef(ref=ResultRef(turn=0, step="s1", select="all")))  # fmt: skip
    side = "negativa" if neg else "positiva"
    return Recognized(
        "sum_sign",
        Query(steps=(first, second), show=("s2",)),
        (f"Sumo solo las filas mostradas con desviación {side}.",),
        provenance=_shown_keys(res, res.rows) | _rows_provenance(perimeter),
    )


_DRILL_OPS = ("_r_count_list", "_r_count_sign", "_r_sum", "_r_sum_sign", "_r_cut", "_r_pick_row", "_r_together")  # ISSUE-063: «quita el último» after a figure about the list
_MAX_DRILL_HOPS = 3
_DRILL_OUTPUTS = (
    "valor",
    "conteo",
)  # a figure or a count about the list: the list is still what the user means


def _drilled_list(c: _Ctx) -> tuple[Focus, ShownResult] | None:
    """The list the user is still talking about when the focus is a drill into one of its rows (K28: «el último, ¿cuánto es
    en k$?» and then «¿cuántos están en positivo?», which asks about the SEVEN blocks, not about the one just opened)."""
    if c.pop != 0 or c.step.output not in _DRILL_OUTPUTS:
        return None
    for f in reversed(c.state.stack[-_MAX_DRILL_HOPS:]):
        st = shown_step(f.query)
        if _listing(st):
            res = next((r for r in c.state.results if r.turn_seq == f.turn_seq and r.step == st.id), None)
            return (f, res) if res is not None and res.rows else None
        if st.output not in _DRILL_OUTPUTS:
            return None
    return None


RX_DRILL_N = re.compile(
    r"^(?:y\s+)?(?:sus|los|las)\s+(?P<n>\d{1,2}|[a-z]+?)\s+(?P<k>mayores|principales|mejores|peores|mas\s+grandes)\s+clientes$"
)


_CLARIFY_WHOSE = (
    "¿De cuál de los grupos que te mostré quieres los mayores clientes? La lista cambió de orden entre mis respuestas, "
    "así que no hay un «primero» claro. Dime el grupo."
)


def _r_drill_n(c: _Ctx) -> Recognized | None:
    """«¿y sus tres mayores clientes?»: the N largest clients (by Revenue) of the ONE perimeter in focus, or of the row the
    list led with. The possessive binds the perimeter to that subject; the seed's condition («plan ≥ 50 k$») and its
    measures do not leak into the client list."""
    m = RX_DRILL_N.match(c.t)
    s, res = c.step, c.last_result
    if not m or c.of_type("metric", "axis", "vs_cue") or c.perimeter_mentions:
        return None
    n = _small_int(m.group("n"))
    if n is None or n < 2 or s.output not in DATA_OUTPUTS or s.sides is not None:
        return None
    axis = Axis(kind="dim", name=CLIENT_DIM)
    ops: list[Any] = []
    note: tuple[str, ...] = ()
    if _listing(s):
        if (
            res is None
            or not res.rows
            or any(a.name == CLIENT_DIM for a in s.group_by)
            or len(res.group_dims) != 1
        ):
            return None
        leads = {  # the same groups listed earlier led with another row: «sus» no longer has one subject
            r.rows[0] for r in c.state.results if r is not res and r.group_dims == res.group_dims and r.rows
        }
        if leads - {res.rows[0]}:
            return _asked("referent", "perimeter", _CLARIFY_WHOSE)
        ops.append(FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="first")))
        note = (f"Tomo «{_label(res.rows[0])}», la primera fila que te mostré.",)
    elif not is_single_group(s.perimeter):
        return None
    d = "asc" if m.group("k") == "peores" else "desc"
    rev = MeasureSpec(key="Revenue")
    ops += [
        SetMeasures(measures=(rev,)),
        SetCondition(condition=None),
        SetGroupBy(group_by=(axis,)),
        SetOutput(output="ranking"),
        SetOrder(order=Order(by=rev, dir=d), limit=n),
    ]
    return Recognized(
        "drill_n",
        Patch(ops=tuple(ops)),
        note,
        provenance=_shown_keys(res, res.rows[:1])
        if res and ops and isinstance(ops[0], FocusOp)
        else frozenset(),
    )


def _label(row: tuple[str | None, ...]) -> str:
    return " / ".join(k for k in row if k)


RX_WEIGHT = re.compile(
    r"^(?:y\s+)?cuanto\s+(?:pesa|representa|supone)\s+(?:(?:el|la)\s+)?(?:primer|segund|tercer|ultim)[oa]\s+(?:sobre|respecto\s+(?:a|al)|del?)\s+(?:el\s+)?total(?:\s+del?\s+\w[\w\s-]*)?$"
)


def _r_weight(c: _Ctx) -> Recognized | None:
    """«¿y cuánto pesa el primero sobre el total del cluster?»: the split of the amount over the rows shown, as shares of the
    total of the perimeter they were computed in (`composicion`, whose shares the engine computes), with the row named."""
    m = RX_WEIGHT.match(c.t)
    res = c.last_result
    if not m or res is None or not res.rows or not listable_axis(res.group_dims, c.cat):
        return None
    if c.of_type("metric", "vs_cue") or c.perimeter_mentions:
        return None
    meas = None
    if res.output == "drivers":  # the groups the «¿por qué?» ranked weigh in the DEVIATION it explained, not in the level
        meas = _abs_form(c, _variation(c.step))
        meas = meas if _additive(meas, c.cat) else None
    meas = meas or next(
        (
            x
            for x in (*res.measures, *c.step.measures)
            if _additive(x, c.cat) or _additive(_abs_form(c, x), c.cat)
        ),
        None,
    )
    if meas is None:
        return None
    meas = meas if _additive(meas, c.cat) else _abs_form(c, meas)
    if meas is None:
        return None
    axis = Axis(kind="set" if res.group_dims[0] == BLOCK_SET else "dim", name=res.group_dims[0])
    which = "el último" if "ultim" in c.t else "el primero" if "primer" in c.t else "el segundo"
    first = _label(
        res.rows[0]
        if "primer" in c.t
        else res.rows[-1]
        if "ultim" in c.t
        else res.rows[min(1, len(res.rows) - 1)]
    )
    # a weight inside the DEVIATION a «¿por qué?» explained is the group's share of that deviation (`contribucion`, signs
    # may be mixed: the group's Δ over the total Δ); a split of a level is a `composicion`
    out = "contribucion" if res.output == "drivers" and meas.vs is not None else "composicion"
    q = Query(steps=(Step(id="s1", output=out, measures=(meas,), perimeter=res.perimeter, group_by=(axis,),
                          time=c.step.time, materiality=c.step.materiality),))  # fmt: skip
    words = frozenset(m.id for m in c.of_type("ordinal", "axis", "filler"))  # «el primero», «del cluster»: read by this phrase
    return Recognized("weight", q, (f"Muestro el reparto del total; {which} es «{first}».",), consumed=words)


def _r_cut(c: _Ctx) -> Recognized | None:
    """«quita el último» / «sin el segundo» / «los 2 últimos»: the rows shown, minus one or down to the last N, in the order
    they were shown (a patch focused on those rows; nothing is re-ranked)."""
    m = RX_CUT.match(c.t)
    res = c.last_result
    if not m or res is None or not _list_dim_ok(c) or len(c.step.group_by) != 1:
        return None
    rows, n_rows = res.rows, len(res.rows)
    if m.group("n"):
        n = _small_int(m.group("n"))
        if n is None or n >= n_rows:
            return None  # «los 9 últimos» of 5 rows: not what was shown
        keep = rows[-n:]
    else:
        drop = n_rows - 1 if m.group("last") else _ORDINALS[m.group("o")] - 1
        if drop >= n_rows or n_rows < 2:
            return None
        keep = (*rows[:drop], *rows[drop + 1 :])
    if c.over is not None:
        # the focus is a figure or a count ABOUT the list (ISSUE-063): a patch of that figure would cut the figure, not the
        # list (and the sum's own perimeter has the whole list). The cut goes back to the list's focus (`pop`, as «volviendo a
        # lo de antes») and keeps exactly the rows left, limited to their number: the default limit would cut them again
        back = next((len(c.state.stack) - i for i, f in enumerate(c.state.stack) if f.turn_seq == c.base.turn_seq), 0)
        if back == 0:
            return None
        ops_back = (Narrow(perimeter=rows_atom(res, _keys(keep), c.cat)), SetOrder(order=c.step.order, limit=len(keep)))
        return Recognized(
            "cut",
            Patch(pop=back, ops=ops_back),
            (f"Me quedo con {len(keep)} de las {n_rows} filas que te mostré.",),
            provenance=_shown_keys(res, keep),
        )
    ops = (
        FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all")),
        Narrow(perimeter=rows_atom(res, _keys(keep), c.cat)),
    )
    return Recognized(
        "cut",
        Patch(ops=ops),
        (f"Me quedo con {len(keep)} de las {n_rows} filas que te mostré.",),
        provenance=_shown_keys(res, keep),
    )


def _r_extreme(c: _Ctx) -> Recognized | None:
    """«el que más / menos tiene»: the ONE of the rows shown at the top / bottom of the measure the list is ordered by."""
    m = RX_EXTREME.match(c.t)
    s = c.step
    if not m or not _list_dim_ok(c) or c.of_type("metric", "axis", "vs_cue") or c.perimeter_mentions:
        return None
    by = s.order.by if s.order is not None and isinstance(s.order.by, MeasureSpec) else None
    if by is None:  # no explicit order: the list is ranked by its variation (as `_r_topn` reads it)
        var = _variation(s)
        by = var if var is not None and (var.vs is not None or len(s.measures) == 1) else None
    if by is None:
        return None  # several plain measures and none the list is ordered by: which «tiene»? (the translator asks)
    d = "asc" if m.group("w") == "menos" else "desc"
    ops = (
        FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all")),
        SetOrder(order=Order(by=by, dir=d), limit=1),
    )
    return Recognized("extreme", Patch(ops=ops), ("Tomo la medida por la que estaba ordenada la lista.",))


def _r_count_list(c: _Ctx) -> Recognized | None:
    """«¿cuántos son?»: the count of the rows the focus lists, when the list is complete (a Query: `conteo` has a
    population a patch cannot set)."""
    if not RX_COUNT_LIST.match(c.t) or not _list_dim_ok(c) or not _complete_list(c):
        return None
    s = c.step
    axis = s.group_by[0]
    if len(s.group_by) != 1:
        return None
    q = Query(steps=(Step(id="s1", output="conteo", measures=s.measures[:1], perimeter=s.perimeter,
                          population=axis, condition=s.condition, materiality=s.materiality, time=s.time),))  # fmt: skip
    return Recognized("count", q)


def _cond_measures(cond: Any) -> list[MeasureSpec]:
    """The measures a condition tests, in reading order (`Cmp` leaves under and / or / not)."""
    if isinstance(cond, Cmp):
        return [cond.measure]
    kids = getattr(cond, "args", None) or ((cond.arg,) if hasattr(cond, "arg") else ())
    return [m for k in kids for m in _cond_measures(k)]


def _r_which_count(c: _Ctx) -> Recognized | None:
    """«¿cuáles?» after a count of a population under a condition: the members that meet it, as a ranking over the same
    perimeter and condition, ordered by the measure the condition tests (qset2 C20#1; the translator's patch of it
    could not be applied, QV-27, and the user got «no puedo confirmar»). A Query, not a patch: `conteo` has a population
    a patch cannot turn into rows."""
    s, res = c.step, c.last_result
    if not RX_WHICH_COUNT.match(c.t) or s.output != "conteo" or not isinstance(s.population, Axis):
        return None
    if s.condition is None or res is None or not res.rows:
        return None
    # the planner states the count's measure only inside the condition (`measures: []`): rank by the one it tests
    tested = s.measures or _cond_measures(s.condition)
    if not tested:
        return None
    by = tested[0]
    q = Query(steps=(Step(id="s1", output="ranking", measures=(by,), perimeter=s.perimeter, group_by=(s.population,),
                          condition=s.condition, order=Order(by=by, dir="desc"), limit=min(len(res.rows), 50),
                          materiality=s.materiality, time=s.time),))  # fmt: skip
    return Recognized("which_count", q)


def _r_which_of(c: _Ctx) -> Recognized | None:
    """«¿cuál de esos tiene mejor margen?»: those rows, ranked by the new measure (best first)."""
    m = RX_WHICH_OF.match(c.t)
    metrics = c.of_type("metric")
    if not m or len(metrics) != 1 or not _list_dim_ok(c):
        return None
    b = _bind(metrics[0])
    if b is None or b.kind != "measure" or not b.key:
        return None
    new = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
    d = "asc" if m.group("w") in ("peor", "menor", "menos") else "desc"
    ops: list[Any] = [
        FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all")),
        SetMeasures(measures=(new,)),
        SetOrder(order=Order(by=new, dir=d), limit=None),  # type: ignore[arg-type]
    ]
    return Recognized("which_of", Patch(ops=tuple(ops)))


def _r_order_by_metric(c: _Ctx) -> Recognized | None:
    """«ordénalos por revenue»: the SAME rows re-ranked by another measure (a re-query would list other clients)."""
    if not RX_ORDER_THEM.search(c.t) or not _list_dim_ok(c):
        return None
    metrics = c.of_type("metric")
    if len(metrics) != 1 or _dir_words(c.t) is not None:
        return None
    b = _bind(metrics[0])
    if b is None or b.kind != "measure" or not b.key:
        return None
    new = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
    d = "desc"
    ops: list[Any] = [
        FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all")),
        SetMeasures(measures=(new, *[x for x in c.step.measures if x != new][:2])),
        SetOrder(order=Order(by=new, dir=d), limit=None),  # type: ignore[arg-type]
    ]
    return Recognized("order_by_metric", Patch(ops=tuple(ops)))


_THAT_NOUNS = frozenset(
    {"cliente", "clientes", "bloque", "cluster", "sub-cg", "subcg", "sub cg", "grupo", "responsable"}
)


def _r_that_one(c: _Ctx) -> Recognized | None:
    """«¿y ese cliente en Sales?»: the ONE row shown (several rows shown = not unique = not guessed), as a value."""
    m = RX_THAT.match(c.t)
    res = c.last_result
    if not m or res is None or len(res.rows) != 1 or not res.group_dims or not _listing(c.step):
        return None
    rest = m.group("rest").strip()
    metrics = c.of_type("metric")
    new: MeasureSpec | None = None
    if rest:
        noun_axes = [
            a for a in c.of_type("axis") if norm(a.text) in _THAT_NOUNS
        ]  # «ese CLIENTE»: the noun, not an axis
        if (
            len(metrics) != 1
            or c.perimeter_mentions
            or c.of_type("vs_cue")
            or len(c.of_type("axis")) != len(noun_axes)
        ):
            return None
        b = _bind(metrics[0])
        if b is None or b.kind != "measure" or not b.key:
            return None
        if not c.only_function_words(
            metrics[0], text=rest, extra=_ASK_WORDS | {"ese", "esa", "este", "esta", "cliente"}
        ):
            return None
        new = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
    ops: list[Any] = [FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="nth", n=1))]
    if new is not None:
        ops.append(ReplaceMeasure(new=new))
    ops += [SetOutput(output="valor"), SetGroupBy(group_by=()), SetCondition(condition=None)]
    return Recognized(
        "that_one",
        Patch(ops=tuple(ops)),
        consumed=frozenset(a.id for a in c.of_type("axis") if norm(a.text) in _THAT_NOUNS),
    )


# «¿y ese cliente en total, su sales y backlog?»: long by nature, anchored on the reference + «en total»
RX_THAT_TOTAL = re.compile(r"^(?:y\s+)?(?:ese|este|dicho)\s+cliente\s+en\s+total\b")


def _client_atoms(p: Any) -> list[PFilter]:
    """The positive client filters of a perimeter (an exclusion's atom is not the client in focus)."""
    base, _ex = _split_exclusions(p)
    atoms = base.args if isinstance(base, PIntersect) else (base,)
    return [a for a in atoms if isinstance(a, PFilter) and a.dim == CLIENT_DIM]


def _r_that_client(c: _Ctx) -> Recognized | None:
    """«¿y ese cliente en total, su sales y backlog?» after ONE client's figure (ISSUE-085): «ese cliente» is the client in
    focus, never the rows of an earlier list. «en total» drops the rest of the perimeter (the block), not the client; the
    metrics named are the figures asked, the focus's measures stay when none is."""
    m = RX_THAT.match(c.t)
    s = c.step
    clients = _client_atoms(s.perimeter) if s.output == "valor" and s.sides is None else []
    if not m or c.pop or len(clients) != 1 or len(clients[0].values) != 1 or c.perimeter_mentions:
        return None
    noun_axes = [a for a in c.of_type("axis") if norm(a.text) in _THAT_NOUNS]
    metrics = c.of_type("metric")
    if (
        not re.match(r"^(?:y\s+)?\S+\s+cliente\b", c.t)
        or c.of_type("vs_cue", "form_cue", "ordinal")
        or len(c.of_type("axis")) != len(noun_axes)
    ):  # fmt: skip
        return None
    bound = [_bind(x) for x in metrics]
    if any(b is None or b.kind != "measure" or not b.key for b in bound):
        return None
    if not c.only_function_words(*metrics, text=m.group("rest").strip(), extra=_ASK_WORDS | _THAT_TOTAL):
        return None
    ops: list[Any] = []
    if re.search(r"\b(?:en\s+total|completo|entero|todo)\b", m.group("rest")):
        ops.append(SetPerimeter(perimeter=clients[0]))  # the client, whole close: the block filter goes
    if bound:
        ops.append(SetMeasures(measures=tuple(MeasureSpec(key=b.key, variant=b.variant or "estandar") for b in bound)))  # type: ignore[union-attr,arg-type]
    if not ops:
        return None
    prov = frozenset(f"filter:{CLIENT_DIM}={v}" for v in clients[0].values)  # the client of the focus, no mention names it
    return Recognized("that_client", Patch(ops=tuple(ops)), consumed=frozenset(a.id for a in noun_axes), provenance=prov)


_THAT_TOTAL = frozenset("ese esa este esta cliente en total completo entero todo y".split())


_ASK_WORDS = frozenset(
    "su sus cuanto cuanta cuantos cuantas tiene tienen es son hay lleva llevan tuvo".split()
)


# «En tabla, con plan y desviación.»: the same list with the plan figure and the gap against it (the format words only present)
RX_WITH_PLAN = re.compile(
    rf"^(?:y\s+)?(?:(?:en|a)\s+(?:una\s+)?tabla\s+)?con\s+(?:el\s+)?{_PLAN}(?:\s+y\s+(?:la\s+)?(?:desviacion|variacion|diferencia|gap))?$"
)


def _r_with_plan(c: _Ctx) -> Recognized | None:
    """The plan level and its deviation next to the figures of a value or a list (cset K44#1). A bare «con plan» is `_r_vs`'s."""
    if not RX_WITH_PLAN.match(c.t) or not (re.search(r"\btabla\b", c.t) or re.search(r"\by\s+\w+$", c.t)):
        return None
    p = _primary(c.step)
    if p is None or c.step.output not in ("valor", "ranking") or c.step.sides is not None:
        return None
    if c.of_type("metric", "axis", "form_cue", "ordinal", *_PERIMETER_TYPES) or any(
        not _is_baseless_vs(m) and not _is_plan_cue(m) for m in c.of_type("vs_cue")
    ):
        return None
    form = _default_form(p.key, "plan", c.cat)
    level = f"{p.key} Plan"
    if form is None or not c.cat.has_measure(level):
        return None
    ops: list[Any] = []
    cur = _variation(c.step)
    if cur is None or cur.vs is None or cur.vs.base != "plan":
        ops.append(SetVs(vs=Vs(base="plan", form=form)))  # type: ignore[arg-type]
    if not any(m.key == level for m in c.step.measures):
        ops.append(AddMeasure(measure=MeasureSpec(key=level)))
    return Recognized("with_plan", Patch(ops=tuple(ops))) if ops else None


def _is_baseless_vs(m: Any) -> bool:
    return norm(m.text) in BASELESS_VS_WORDS


BASELESS_VS_WORDS = ("desviacion", "desviaciones", "variacion", "diferencia", "gap")


def _r_format(c: _Ctx) -> Recognized | None:
    """«en tabla» / «ahora en tarta» / «pásalo a línea» / «y en barras?» / «resúmelo en una frase»: the same answer,
    presented. The plan does not change (a no-op patch: the same output, the same figures); the shape is the conversation's
    presentation preference (ADR-0043), read by `answer/presentation.py` from the same words, and the answer says it in one
    clause («Te lo pongo en tarta.») or says why that shape would not be honest and what it shows instead."""
    from app.agents.consulta.v4.answer.presentation import format_only

    t = c.t
    if c.step.output not in DATA_OUTPUTS or c.of_type("metric", "axis", "vs_cue") or c.perimeter_mentions:
        return None
    shape = format_only(t)
    phrase = re.match(r"^(?:y\s+)?(?:resumelo|resumela|resume|resumeme)\b", t)
    if not (shape or phrase):
        return None
    if re.search(r"\b(?:con|y)\s+(?:el\s+)?(?:plan|desviacion)", t):
        return None  # «en tabla, con plan y desviación» also changes the measures: the translator reads it
    notes = () if shape else ("Resumo la misma respuesta, con las mismas cifras.",)
    return Recognized("format", Patch(ops=(SetOutput(output=c.step.output),)), notes)


# ================================================================ merge trait 5: ask on a missing or ambiguous referent
# «¿y el otro (grande)?» / «¿y sin el otro?» / «¿y comparado con el otro?»: «the other» needs exactly two in context
RX_OTHER = re.compile(
    r"^(?:(?:y|e|pero|ahora)\s+)*(?:(?:sin|con|comparad[oa]\s+con|frente\s+a|contra|vs)\s+)?(?:el|la|lo)\s+otr[oa]"
    r"(?:\s+(?:grande|cliente|bloque|cartera|segmento|cluster|pais))?$"
)
# «¿y el mejor?» / «¿y la peor?»: the best of WHAT, by WHAT, when the last answer is one figure
RX_BEST_BARE = re.compile(r"^(?:(?:y|e|pero|ahora)\s+)*(?:el|la)\s+(?P<w>mejor|peor)$")
# «¿y sin ellos?» after one figure: «them» is a list the conversation does not hold
RX_THEM = re.compile(r"^(?:y\s+)?(?:sin|con|solo|quitando|quita)\s+(?:ellos|ellas|esos|esas|los\s+anteriores|las\s+anteriores)$")
_CLARIFY_OTHER = (
    "¿A qué te refieres con «el otro»? En esta conversación no hay un segundo elemento con el que compararlo. Dime cuál "
    "(un cliente, un bloque, un Sub-CG, un cluster) y la métrica, y te lo saco."
)
_CLARIFY_THEM = (
    "¿A quiénes te refieres con «ellos»? La respuesta anterior es una sola cifra, no una lista. Dime qué clientes o "
    "grupos quieres quitar o comparar, y de qué métrica."
)


def clarify_plan(slot: str, mention: str | None = None) -> Query:
    """The `aclarar` plan of a clarification the code asks (the options are built by the code, never by the LLM)."""
    return Query(steps=(Step(id="s1", output="aclarar", clarify=ClarifySpec(slot=slot, mention=mention)),))  # type: ignore[arg-type]


def _asked(row: str, slot: str, note: str, options: tuple[tuple[str, str, Query], ...] = (), mention: str | None = None) -> Recognized:
    return Recognized(row, clarify_plan(slot, mention), note_es=note, clarify=options, ask=True)


def _referent_free(c: _Ctx) -> bool:
    """The question names no entity, metric or axis of its own: its only content is the missing referent."""
    return not c.pop and not c.perimeter_mentions and not c.of_type("metric", "axis", "vs_cue", "form_cue")


def _r_referent(c: _Ctx) -> Recognized | None:
    """«¿y el otro grande?», «¿y el mejor?», «¿y sin ellos?» with nothing in the conversation they can point at: ASK.

    v2 `convops.referent_clarification`. «The other» needs exactly two sides in the context; «the best» needs a list (a
    single figure has no best); «them» needs a list. Never a guess presented as an answer (a confident «no hay filas»)."""
    s = c.step
    if not _referent_free(c) or s.output not in DATA_OUTPUTS or s.output == "acciones":
        return None
    if RX_OTHER.match(c.t):
        if s.output == "comparar" and s.sides is not None and len(s.sides.perimeters) == 2:
            return None  # two sides: «the other» of the pair is the translator's to read
        return _asked("referent", "perimeter", _CLARIFY_OTHER)
    single = s.output == "valor" and s.sides is None and not s.group_by
    if (b := RX_BEST_BARE.match(c.t)) and single and (prim := _primary(s)) is not None:
        word = b.group("w")
        base = MeasureSpec(key=prim.key, variant=prim.variant, vs=prim.vs)
        opts = tuple(
            (oid, f"El cliente con {more} {prim.key}", Query(steps=(Step(
                id="s1", output="ranking", measures=(base,), group_by=(Axis(kind="dim", name=CLIENT_DIM),),
                order=Order(by=base, dir=d), limit=1, time=s.time, materiality=s.materiality),)))  # type: ignore[arg-type]
            for oid, more, d in (("mas", "más", "desc"), ("menos", "menos", "asc"))
        )  # fmt: skip
        note = (f"¿{'El mejor' if word == 'mejor' else 'La peor'} de qué? La respuesta anterior es una sola cifra, no una lista. "
                f"¿Quieres el cliente con más o con menos {prim.key}?")  # fmt: skip
        return _asked("referent", "metric", note, opts)
    if (b := RX_BEST_BARE.match(c.t)) and (asked := _worst_of_limited(c, b.group("w"))) is not None:
        return asked
    one_row = single or (s.output == "ranking" and s.limit == 1 and s.sides is None)  # «el cliente con más…»: one row
    if RX_THEM.match(c.t) and one_row:
        return _asked("referent", "perimeter", _CLARIFY_THEM)
    return None


_SHOWN_ID, _ALL_ID = "mostrados", "todos"


def _worst_of_limited(c: _Ctx, word: str) -> Recognized | None:
    """«¿Y el peor?» after a top-N the user was shown (decisión del controller 2026-11-04, qset2 C21#2): the superlative opposite
    to the list's order, over a LIMITED list, means either the last of the rows shown or the extreme of the whole
    population. ASK, both readings as options (each the engine's answer). Full list shown / the list's own superlative:
    not this (the follow-up reads as before)."""
    s, res = c.step, c.last_result
    if (
        res is None or res.output != "ranking" or s.output != "ranking" or s.sides is not None or s.condition is not None
        or len(s.group_by) != 1 or len(res.group_dims) != 1 or res.order_dir not in ("asc", "desc")
        or res.population is None or not 0 < len(res.rows) < res.population
    ):
        return None
    want = "asc" if word == "peor" else "desc"
    by = s.order.by if s.order else _variation(s)
    if want == res.order_dir or by is None:
        return None
    from app.agents.consulta.v4.outputs.base import POPULATION_WORDS

    axis, n = s.group_by[0], len(res.rows)
    whole = POPULATION_WORDS.get(axis.name, axis_text(axis, c.cat)) if axis.kind == "dim" else axis_text(axis, c.cat) + "s"
    ref: Any = PRef(ref=ResultRef(turn=0, step="s1", select="all"))
    shown_step_ = s.model_copy(update={"id": "s1", "order": Order(by=by, dir=res.order_dir), "limit": n})
    inside = ref if isinstance(s.perimeter, PAll) else PIntersect(args=(s.perimeter, ref))
    in_shown = s.model_copy(update={"id": "s2", "perimeter": inside, "order": Order(by=by, dir=want), "limit": 1})
    in_all = s.model_copy(update={"id": "s1", "order": Order(by=by, dir=want), "limit": 1})
    opts = (
        (_SHOWN_ID, f"El {word} de los {n} mostrados", Query(steps=(shown_step_, in_shown), show=("s2",))),
        (_ALL_ID, f"El {word} de todos los {whole}", Query(steps=(in_all,), show=("s1",))),
    )
    return _asked("referent", "metric", f"¿El {word} de los {n} que te he mostrado, o el {word} de todos los {whole}?", opts)


def _reading_perimeter(b: Any) -> Any:
    """The perimeter a reading's binding stands for (the binder's `_atom`, tolerant of a binding with no `with_`)."""
    if b.kind == "filter":
        main: Any = PFilter(dim=b.dim or "", values=tuple(b.values))
        extra = tuple(PFilter(dim=d, values=(v,)) for d, v in (getattr(b, "with_", ()) or ()))
        return PIntersect(args=(main, *extra)) if extra else main
    if b.kind == "set":
        return PSet(name=b.name or "", member=b.member)
    if b.kind == "lens":
        return PLens(lens=b.name)
    return None


def _reading_label(r: Any) -> str:
    label = getattr(r, "label", None)
    if label:
        return str(label)
    b = r.binding
    return f"{b.dim} = {', '.join(str(v) for v in b.values)}" if b.kind == "filter" else str(b.name or r.id)


def _r_ambiguous_word(c: _Ctx) -> Recognized | None:
    """«¿Y ahora el industrial?» over one figure: a NEW restriction on a word with several catalog readings. The user
    chooses (the readings are the options, each the figure under that reading); a default would answer «no hay filas»
    with confidence. A reading of the focus's own family is a swap (`_r_swap`), never this."""
    words, s = c.t.split(), c.step
    if c.pop or not words or words[0] not in ("y", "e", "pero", "ahora") or len(c.perimeter_mentions) != 1:
        return None
    m = c.perimeter_mentions[0]
    if c.of_type("metric", "axis", "vs_cue", "form_cue", "ordinal") or not c.only_function_words(m):
        return None
    if s.output != "valor" or s.sides is not None or s.group_by or not s.measures:
        return None
    if len({r.id for r in m.candidates}) < 2:
        return None
    fam = mention_family(m)
    if fam is not None and any(
        _base_family(atom_family(a) or "") == _base_family(fam) for a in perimeter_atoms(s.perimeter) if atom_family(a)
    ):
        return None  # a swap of the same family: `_r_swap` reads it
    prim = [r for r in m.candidates if not getattr(r, "fallback", False)]
    opts: list[tuple[str, str, Query]] = []
    for r in prim if len(prim) >= 2 else list(m.candidates):
        per = _reading_perimeter(r.binding)
        if per is None:
            continue
        label = _reading_label(r)
        oid = re.sub(r"[^a-z0-9]+", "_", norm(label)).strip("_") or r.id
        opts.append((oid, label, Query(steps=(Step(id="s1", output="valor", measures=s.measures, perimeter=per,
                                                   time=s.time, materiality=s.materiality),))))  # fmt: skip
    if len(opts) < 2:
        return None
    note = f"«{m.text}» puede ser varias cosas distintas en el catálogo. ¿A cuál te refieres?"
    return _asked("referent", "reading", note, tuple(opts), mention=m.id)



# ================================================================ exclusions the user already made: ASK whether they still apply
# (decisión del controller 2026-11-03, ISSUE-057): a follow-up that could keep or drop earlier exclusions never picks one silently.
_KEEP_ID, _DROP_ID = "mantener", "todos"  # case B options (also how an open question of this kind is recognised)
_STACK_ID, _BASE_ID = "acumulado", "completo"  # case A options


def _split_exclusions(p: Any) -> tuple[Any, tuple[Any, ...]]:
    """(the perimeter without its `not(x)` layers, the excluded atoms innermost first): `not(x) within y` chains and
    `intersect` arguments that are an exclusion over the whole close."""
    if isinstance(p, PNot):
        base, ex = _split_exclusions(p.within)
        return base, (*ex, p.arg)
    if isinstance(p, PIntersect):
        parts = [_split_exclusions(a) for a in p.args]
        ex = tuple(e for _b, es in parts for e in es)
        if not ex:
            return p, ()
        rest = [b for b, _es in parts if not isinstance(b, PAll)]
        return (PAll() if not rest else rest[0] if len(rest) == 1 else PIntersect(args=tuple(rest))), ex
    return p, ()


def _keep_exclusions(p: Any, keep: Callable[[Any], bool]) -> Any:
    """`p` with only the exclusions `keep` accepts."""
    if isinstance(p, PNot):
        inner = _keep_exclusions(p.within, keep)
        return PNot(arg=p.arg, within=inner) if keep(p.arg) else inner
    if isinstance(p, PIntersect):
        args = [a for a in (_keep_exclusions(a, keep) for a in p.args) if not isinstance(a, PAll)]
        return PAll() if not args else args[0] if len(args) == 1 else PIntersect(args=tuple(args))
    return p


def _excluded_dims(p: Any, cat: Catalog) -> set[str]:
    if isinstance(p, PFilter):
        return {p.dim}
    if isinstance(p, PSet):
        s = cat.named_set(p.name)
        return {s.dim} if s is not None and s.dim else set()
    if isinstance(p, (PUnion, PIntersect)):
        return set().union(*(_excluded_dims(a, cat) for a in p.args))
    return set()


def _excluded_names(ex: Sequence[Any], cat: Catalog) -> list[str]:
    out: list[str] = []
    for a in ex:
        if isinstance(a, PFilter):
            names = ["en blanco" if v is None else str(v) for v in a.values]
        elif isinstance(a, PUnion):
            names = _excluded_names(a.args, cat)
        elif isinstance(a, PSet):
            s = cat.named_set(a.name)
            names = [(f"{s.label} ({a.member})" if a.member else s.label) if s is not None else a.name]
        else:
            names = [perimeter_text(a, cat)]
        out += [n for n in names if n not in out]
    return out


def _join_es(xs: Sequence[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " y " + xs[-1]


def _exclusion_question_open(state: ConversationState) -> bool:
    p = state.pending
    return p is not None and {o[0] for o in p.options} == {_KEEP_ID, _DROP_ID}


def _regroup_asked(c: _Ctx, axis: Axis, ops: Sequence[Any], word: str) -> Recognized | None:
    return _regroup_question(c.state, c.base, c.step, c.cat, axis, ops, word)


def ask_open_regroup(state: ConversationState, patch: Patch, catalog: Catalog | None = None) -> Recognized | None:
    """A regroup the TRANSLATOR planned («¿Y por bloque?», whose word the reader has no axis for) while the keep-or-drop
    question about the user's exclusions is still open: it is another regroup carrying the same doubt, so it is asked
    afresh for the new axis (never read as a pick, never a silent keep)."""
    if state.focus is None or not _exclusion_question_open(state):
        return None
    ops = [o for o in patch.ops if isinstance(o, (SetGroupBy, SetOutput, SetOrder))]
    gb = next((o for o in ops if isinstance(o, SetGroupBy) and len(o.group_by) == 1), None)
    if gb is None or patch.pop:
        return None
    cat = catalog or load_catalog()
    step = shown_step(state.focus.query)
    return _regroup_question(state, state.focus, step, cat, gb.group_by[0], ops, "", relaxed=True)


def _regroup_question(
    state: ConversationState, focus: Focus, step: Step, cat: Catalog, axis: Axis, ops: Sequence[Any], word: str,
    relaxed: bool = False,
) -> Recognized | None:
    """The regroup would carry the user's exclusions onto a list where an excluded member is now a row (or the question
    about them is still open): ASK, keep / drop as the options (each the engine's answer), never a silent keep."""
    base, ex = _split_exclusions(step.perimeter)
    if not ex:
        return None
    related = axis.kind == "dim" and axis.name in set().union(*(_excluded_dims(e, cat) for e in ex))
    if not related and not _exclusion_question_open(state):
        return None
    patch = Patch(ops=tuple(ops))
    keep_q = apply_patch(focus.query, patch, state=state, catalog=cat)
    if axis.kind == "dim":  # only the exclusions of the axis' own dimension are in question
        hit = lambda e: bool(_excluded_dims(e, cat) & {axis.name})  # noqa: E731
        scope = tuple(e for e in ex if hit(e)) or ex
        dropped = _keep_exclusions(step.perimeter, lambda e: not hit(e)) if any(hit(e) for e in ex) else base
    else:
        scope, dropped = ex, base
    ks = shown_step(keep_q)
    drop_q = keep_q.model_copy(update={"steps": tuple(
        st.model_copy(update={"perimeter": dropped}) if st.id == ks.id else st for st in keep_q.steps)})  # fmt: skip
    names = _join_es(_excluded_names(scope, cat))
    label = {"responsable_block": "bloque"}.get(axis.name, word) if axis.kind == "set" else axis_text(axis, cat)
    opts = (
        (_KEEP_ID, f"Sigo sin contar {names}", keep_q),
        (_DROP_ID, f"Todos los valores, sin la exclusión de {names}", drop_q),
    )
    return _asked("regroup", "perimeter", f"Por {label}, ¿sigo sin contar {names}?", opts)


# ================================================================ the SCOPE of an exclusion (decisión del controller 2026-11-04, ISSUE-061)
_INSIDE_ID, _WIDE_ID = "dentro", "todo"  # case 1b options


def _axis_members(a: Any, axis: Axis, cat: Catalog) -> list[str]:
    """The values of `axis` an exclusion atom names («sin Top Client» -> «Top Client» of the Sub-CG axis)."""
    if axis.kind != "dim":
        return []
    if isinstance(a, PFilter):
        return [v for v in a.values if v is not None] if a.dim == axis.name else []
    if isinstance(a, PSet) and a.member is None:
        s = cat.named_set(a.name)
        return list(s.values) if s is not None and s.dim == axis.name else []
    if isinstance(a, PUnion):
        return [v for x in a.args for v in _axis_members(x, axis, cat)]
    return []


def _shown_exclusion(state: ConversationState, s: Step, ns: Step, cat: Catalog, new_q: Query) -> Recognized | None:
    """1a: «¿y sin X?» after a LIMITED list whose rows include X. Remove X from the rows shown, or from the whole perimeter?"""
    res = state.last_result
    if (
        res is None or res.output != "ranking" or s.output != "ranking" or s.sides is not None or s.condition is not None
        or len(s.group_by) != 1 or len(res.group_dims) != 1 or res.order_dir not in ("asc", "desc")
        or res.population is None or not 1 < len(res.rows) < res.population
    ):
        return None
    _b, ex_old = _split_exclusions(s.perimeter)
    _b, ex_new = _split_exclusions(ns.perimeter)
    added = [e for e in ex_new if e not in ex_old]
    axis, n = s.group_by[0], len(res.rows)
    shown_keys = {k for r in res.rows for k in r if k is not None}
    member = [v for e in added for v in _axis_members(e, axis, cat) if v in shown_keys]
    by = s.order.by if s.order else _variation(s)
    if not added or not member or by is None:
        return None
    from app.agents.consulta.v4.outputs.base import POPULATION_WORDS

    names = _join_es(list(dict.fromkeys(member)))
    whole = POPULATION_WORDS.get(axis.name, axis_text(axis, cat))
    base, _ex = _split_exclusions(s.perimeter)
    scope = "del cierre entero" if isinstance(base, PAll) else f"de {perimeter_text(base, cat)} entero"
    ref: Any = PRef(ref=ResultRef(turn=0, step="s1", select="all"))
    first = s.model_copy(update={"id": "s1", "order": Order(by=by, dir=res.order_dir), "limit": n})
    inside: Any = ref if isinstance(s.perimeter, PAll) else PIntersect(args=(s.perimeter, ref))
    for e in added:
        inside = PNot(arg=e, within=inside)
    in_shown = s.model_copy(update={"id": "s2", "perimeter": inside, "limit": n})
    in_all = s.model_copy(update={"id": "s1", "perimeter": ns.perimeter, "output": "valor", "group_by": (), "order": None,
                                  "limit": None})  # fmt: skip
    opts = (
        (_SHOWN_ID, f"Quito {names} de los {n} mostrados", Query(steps=(first, in_shown), show=("s2",))),
        (_ALL_ID, f"Quito {names} {scope}", Query(steps=(in_all,), show=("s1",))),
    )
    return _asked("exclusion_scope", "perimeter", f"¿Quito {names} de los {n} {whole} que te he mostrado, o {scope}?", opts)


def _entity(p: Any, cat: Catalog, wide: bool = False) -> str:
    if isinstance(p, PFilter):
        vals = _join_es([("en blanco" if v is None else v) for v in p.values])
        return f"todo el {dim_name(p.dim).lower()} {vals}" if wide else vals
    if isinstance(p, PSet):
        s = cat.named_set(p.name)
        label = re.sub(r"\s*\(.*\)$", "", (s.label if s is not None else p.name) or p.name)
        label = f"{label} ({p.member})" if p.member else label
        return f"todo {label}" if wide else label
    return perimeter_text(p, cat)


def _rolled_exclusion(state: ConversationState, s: Step, ns: Step, cat: Catalog, new_q: Query) -> Recognized | None:
    """1a': «¿y sin X?» after «¿cuánto suman?» over a LIMITED list (ISSUE-083): the focus is no longer the list but the figure
    over exactly its rows, a filter that IS the shown rows. Same question as 1a: remove X from those rows, or from the
    perimeter the list was drawn from?"""
    base_cur, ex_old = _split_exclusions(s.perimeter)
    if s.output != "valor" or s.group_by or s.sides is not None or ex_old or not isinstance(base_cur, PFilter):
        return None
    keys = {v for v in base_cur.values if v is not None}
    res = next((r for r in reversed(state.results) if r.output == "ranking" and len(r.group_dims) == 1
                and r.group_dims[0] == base_cur.dim and r.population is not None and 1 < len(r.rows) < r.population
                and {k for row in r.rows for k in row if k is not None} == keys), None)  # fmt: skip
    if res is None:
        return None
    _b, ex_new = _split_exclusions(ns.perimeter)
    axis = Axis(kind="dim", name=base_cur.dim)
    member = [v for e in ex_new for v in _axis_members(e, axis, cat) if v in keys]
    if not ex_new or not member:
        return None
    from app.agents.consulta.v4.outputs.base import POPULATION_WORDS

    n, names = len(res.rows), _join_es(list(dict.fromkeys(member)))
    base, _ex = _split_exclusions(res.perimeter)
    scope = "del cierre entero" if isinstance(base, PAll) else f"de {perimeter_text(base, cat)} entero"
    inside: Any = res.perimeter
    for e in ex_new:
        inside = PNot(arg=e, within=inside)
    ks = shown_step(new_q)
    all_q = new_q.model_copy(update={"steps": tuple(
        st.model_copy(update={"perimeter": inside}) if st.id == ks.id else st for st in new_q.steps)})  # fmt: skip
    opts = ((_SHOWN_ID, f"Quito {names} de los {n} mostrados", new_q), (_ALL_ID, f"Quito {names} {scope}", all_q))
    whole = POPULATION_WORDS.get(base_cur.dim, axis_text(axis, cat))
    return _asked("exclusion_scope", "perimeter", f"¿Quito {names} de los {n} {whole} que te he mostrado, o {scope}?", opts)


def _wider_exclusion(s: Step, ns: Step, plan: Any, cat: Catalog, new_q: Query, fresh: bool = False) -> Recognized | None:
    """1b: a narrowed focus (Sub-CG LS) and a NEW restriction that replaces it, names an entity of another axis and
    carries an exclusion («Pharma sin Sanofi»): inside the focus, as before, or over the whole entity?"""
    if not fresh and not any(isinstance(o, SetPerimeter) for o in plan.ops):
        return None  # a NEW query from the translator (`fresh`) replaces the focus's perimeter by its own
    base_old, _ex = _split_exclusions(s.perimeter)
    base_new, ex_new = _split_exclusions(ns.perimeter)
    if not ex_new or isinstance(base_old, PAll) or isinstance(base_new, PAll):
        return None
    dims_old, dims_new = _excluded_dims(base_old, cat), _excluded_dims(base_new, cat)
    if not dims_old or not dims_new or dims_old & dims_new:
        return None  # unrelated, or a plain switch of entity on the same axis
    if any((cat.dims[d].parent in dims_old) for d in dims_new if d in cat.dims):
        return None  # nested under the focus (a Sub-Ind of the Sub-CG): inside it already
    inner: Any = PIntersect(args=(base_old, base_new))
    for e in ex_new:
        inner = PNot(arg=e, within=inner)
    ks = shown_step(new_q)
    keep_q = new_q.model_copy(update={"steps": tuple(
        st.model_copy(update={"perimeter": inner}) if st.id == ks.id else st for st in new_q.steps)})  # fmt: skip
    new_e, old_e, names = _entity(base_new, cat), _entity(base_old, cat), _join_es(_excluded_names(ex_new, cat))
    wide = _entity(base_new, cat, wide=True)
    opts = (
        (_INSIDE_ID, f"{new_e} sin {names} dentro de {old_e}", keep_q),
        (_WIDE_ID, f"{new_e} sin {names} en {wide}", new_q),
    )
    return _asked("exclusion_scope", "perimeter", f"¿{new_e} sin {names} dentro de {old_e} (como antes), o en {wide}?", opts)


def ask_exclusion_scope(state: ConversationState, plan: Any, catalog: Catalog | None = None) -> Recognized | None:
    """A patch (planned by the translator or read by a recogniser) whose exclusion has two scopes asks which one. A NEW query
    of the translator (ISSUE-083: «Pharma sin Sanofi en Sales» is a query, not a patch) is asked about only for 1b."""
    if state.focus is None or not isinstance(plan, (Patch, Query)) or getattr(plan, "pop", 0):
        return None
    cat = catalog or load_catalog()
    s = shown_step(state.focus.query)
    if isinstance(plan, Query):
        ns = shown_step(plan)
        if ns.perimeter == s.perimeter or ns.output in ("meta", "aclarar"):
            return None
        return _wider_exclusion(s, ns, plan, cat, plan, fresh=True)
    try:
        new_q = apply_patch(state.focus.query, plan, state=state, catalog=cat)
    except PatchError:
        return None
    ns = shown_step(new_q)
    if ns.perimeter == s.perimeter:
        return None
    return (_shown_exclusion(state, s, ns, cat, new_q) or _rolled_exclusion(state, s, ns, cat, new_q)
            or _wider_exclusion(s, ns, plan, cat, new_q))  # fmt: skip


# ================================================================ merge trait 6: exclusion by a value threshold
# «¿y quitando los clientes de menos de 100 k$ de revenue?» / «sin los clientes por debajo de 100 k$»
RX_EXCL_BELOW = re.compile(
    r"^(?:y\s+)?(?:(?:quitando|sin|excluyendo|quita(?:me)?|excluye|saca)\s+)(?:todos\s+)?(?:los\s+)?(?:clientes|cuentas)\s+"
    r"(?:de\s+|con\s+)?(?P<dir>menos|menor(?:es)?|por\s+debajo|inferior(?:es)?|mas|mayor(?:es)?|por\s+encima|superior(?:es)?)\s+(?:de\s+|a\s+|que\s+)?"
    r"(?P<tail>\S.*)$"
)
_BELOW_WORDS = ("menos", "menor", "por debajo", "inferior")


def _r_exclude_below(c: _Ctx) -> Recognized | None:
    """The clients under (or over) a VALUE are left out: step 1 lists the clients of the perimeter in force that meet the
    threshold in the measure named, step 2 is the focus's figure over exactly those (the engine computes both; the
    threshold's unit is checked against the measure's by the binder: k€ against a k$ measure is not answered)."""
    m = RX_EXCL_BELOW.match(c.t)
    s = c.step
    if not m or c.pop or s.output not in ("valor", "ranking", "composicion") or s.sides is not None or not s.measures:
        return None
    metrics = c.of_type("metric")
    b = _bind(metrics[0]) if len(metrics) == 1 else None
    if b is None or b.kind != "measure" or not b.key or len(c.q.numbers) != 1:
        return None
    n = c.q.numbers[0]
    if n.unit_hint not in ("k$", "k€", None, "none") or n.value <= 0:
        return None
    measure = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
    keep_big = any(m.group("dir").startswith(w) for w in _BELOW_WORDS)
    cond = Cmp(measure=measure, cmp=">=" if keep_big else "<=", threshold=Threshold(number=n.id))
    axis = Axis(kind="dim", name=CLIENT_DIM)
    ref: Any = PRef(ref=ResultRef(turn=0, step="s1", select="all"))

    def two_steps(per: Any, cnd: Any) -> tuple[Step, Step]:
        f = Step(id="s1", output="ranking", measures=(measure,), perimeter=per, group_by=(axis,),
                 condition=cnd, order=Order(by=measure, dir="desc"), limit=None, materiality=s.materiality,
                 time=s.time)  # fmt: skip
        # those clients, INSIDE the perimeter in force (a bare list of clients would widen the figure to all their activity)
        return f, s.model_copy(update={"id": "s2", "perimeter": ref if isinstance(per, PAll) else PIntersect(args=(per, ref))})

    first, second = two_steps(s.perimeter, cond)
    word, unit = ("menos" if keep_big else "más"), ("k€" if n.unit_hint == "k€" else "k$")
    sym = "≥" if keep_big else "≤"
    note = (f"Quito los clientes con {word} de {n.value:g} {unit} de {measure.key} dentro del perímetro actual: "
            f"clientes con {measure.key} {sym} {n.value:g} {unit}; el resto se calcula con el motor.",)  # fmt: skip
    base, ex = _split_exclusions(s.perimeter)
    eng_unit = c.cat.effective_unit(measure.key, None)
    if ex and eng_unit in ("k$", "k€") and n.unit_hint in (None, "none", eng_unit):
        # earlier exclusions + a threshold: keep them or start from the base perimeter? The user chooses (decisión del controller
        # 2026-11-03). The options carry the threshold's VALUE (its number id belongs to this turn, not to the pick turn).
        vcond = Cmp(measure=measure, cmp=cond.cmp, threshold=Threshold(value=n.value, unit=eng_unit))  # type: ignore[arg-type]
        names = _join_es(_excluded_names(ex, c.cat))
        whole = "todo el cierre" if isinstance(base, PAll) else f"{perimeter_text(base, c.cat)} completo"
        opts = tuple(
            (oid, label, Query(steps=two_steps(per, vcond), show=("s2",)))  # type: ignore[arg-type]
            for oid, label, per in (
                (_STACK_ID, f"Manteniendo fuera a {names}", s.perimeter),
                (_BASE_ID, f"Sobre {whole}", base),
            )
        )
        ask_text = (f"¿Quito los clientes de {word} de {n.value:g} {unit} manteniendo fuera a {names} "
                    f"(como en tu pregunta anterior), o sobre {whole}?")  # fmt: skip
        return _asked("exclude_below", "perimeter", ask_text, opts)
    return Recognized("exclude_below", Query(steps=(first, second), show=("s2",)), note)


# ================================================================ FU-BIND (hold-out): what a follow-up points at
# ONE place decides what is in focus when the user points («el peor», «ese Sub-CG», «los tres juntos», «su CCI%»): the rows
# of the list that was SHOWN (`c.last_result`, or the list a drill still belongs to) and, when that list was only the head of
# a population (a top-N, the answer to «¿cuál va peor?»), the row that led it. Every pointing recogniser reads these two.
def _led_list(c: _Ctx) -> ShownResult | None:
    """The shown list when it is the ANSWER to a «which is…» (a cut of a larger population, or a limit reached): its first row
    is what the user is talking about. A complete list has no head to point at (the translator / the bridge reads it)."""
    res, s = c.last_result, c.step
    if res is None or not res.rows or not res.group_dims or not _listing(s) or s.sides is not None:
        return None
    cut = (res.population is not None and len(res.rows) < res.population) or (s.limit is not None and len(res.rows) >= s.limit)
    return res if cut else None


RX_PICK = re.compile(
    r"^(?:(?:y|e|pero|ahora)\s+)?(?:(?:vuelve|volvamos|regresa|volvemos)\s+(?:al|a\s+(?:el|la))\s+|(?:dame|dime|muestrame)\s+(?:el|la)\s+|(?:el|la)\s+)"
    r"(?P<w>peor|mejor)(?P<rest>(?:\s+.+)?)$"
)
# «el peor cliente de ese Sub-CG»: the next level inside the row the list led with
RX_PICK_INSIDE = re.compile(
    r"^\s*(?P<noun>clientes?|clusters?|bloques?|sub[\s-]*cg)\s+de\s+(?:ese|esa|este|esta)\s+(?:sub[\s-]*cg|cluster|bloque|grupo|segmento)\s*$"
)
_PICK_WORDS = frozenset("dame dime muestrame su sus cifra valor".split())


def _r_pick_row(c: _Ctx) -> Recognized | None:
    """«vuelve al mejor: su CCI%», «el peor, dame su margen» (that row of the list shown, as a value, with the measure asked) and
    «¿y el peor cliente de ese Sub-CG?» / a bare «¿y el peor?» that is the list's own head (the next level INSIDE the row that
    led the list). Never the whole perimeter in the row's place (hold-out FU-BIND)."""
    m = RX_PICK.match(c.t)
    res, s = c.last_result, c.step
    if m is None or res is None or not res.rows or not res.group_dims or not _listing(s) or s.sides is not None:
        return None
    if res.order_dir not in ("asc", "desc"):
        return None
    w, rest = m.group("w"), m.group("rest").strip()
    worst = w == "peor"
    metrics = c.of_type("metric")
    axes = c.of_type("axis")
    inside = RX_PICK_INSIDE.match(" " + rest) if rest else None
    led = _led_list(c)
    head_is_it = led is not None and (worst == (res.order_dir == "asc"))
    if inside is not None or (not rest and head_is_it and not any(a.name == CLIENT_DIM for a in s.group_by)):
        # drill INTO the head row: its worst / best element of the next level (clients by default)
        if (led is None and len(res.rows) != 1) or len(res.group_dims) != 1 or c.perimeter_mentions or metrics:
            return None
        axis = Axis(kind="dim", name=CLIENT_DIM)
        if inside is not None:
            if len(axes) != 2 or (a := _axis_of(axes[0], c.cat, _mm_context(s))) is None:
                return None
            axis = a
        if axis in s.group_by:
            return None
        var = _variation(s) or _primary(s)
        if var is None:
            return None
        d = "asc" if worst else "desc"
        ops = [
            FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="first")),
            SetCondition(condition=None),
            SetGroupBy(group_by=(axis,)),
            SetOutput(output="ranking"),
            SetOrder(order=Order(by=var, dir=d), limit=1),
        ]
        note = (f"Tomo «{_label(res.rows[0])}», la primera fila de la lista que te mostré, y busco dentro {'el peor' if worst else 'el mejor'}.",)
        return Recognized("pick_inside", Patch(ops=tuple(ops)), note, consumed=frozenset(a.id for a in axes))
    if not rest or len(metrics) != 1 or c.perimeter_mentions or axes or any(not _is_plan_cue(v) for v in c.of_type("vs_cue")):
        return None  # a bare «el peor» is `_r_referent`'s; anything this does not read goes to the translator
    b = _bind(metrics[0])
    if b is None or b.kind != "measure" or not b.key:
        return None
    if not c.only_function_words(metrics[0], *c.of_type("vs_cue"), text=rest, extra=_ASK_WORDS | _PICK_WORDS):
        return None
    new = MeasureSpec(key=b.key, variant=b.variant or "estandar")  # type: ignore[arg-type]
    measures: tuple[MeasureSpec, ...] = (new,)
    if c.of_type("vs_cue"):
        form = _default_form(new.key, "plan", c.cat)
        if form is None:
            return None
        measures = (new, MeasureSpec(key=new.key, variant=new.variant, vs=Vs(base="plan", form=form)))  # type: ignore[arg-type]
    ops = [
        FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="worst" if worst else "best")),
        SetMeasures(measures=measures),
        SetOutput(output="valor"),
        SetGroupBy(group_by=()),
        SetCondition(condition=None),
    ]
    return Recognized("pick_row", Patch(ops=tuple(ops)), (f"Tomo {'el peor' if worst else 'el mejor'} de la lista que te mostré.",))


RX_TOGETHER = re.compile(
    r"\b(?:(?:de\s+)?(?:los|las)\s+(?P<n>\d{1,2}|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\s+)?"
    r"(?:juntos|juntas|en\s+conjunto|conjuntamente|a\s+la\s+vez|todos\s+juntos)\b"
)
_TOGETHER_WORDS = frozenset("y el la de los las dos tres cuatro cinco seis siete ocho nueve diez juntos juntas en conjunto conjuntamente a vez todos todas".split())


def _r_together(c: _Ctx) -> Recognized | None:
    """«¿y el CCI% de los tres juntos?» / «los dos juntos»: the rows shown as ONE perimeter (the union), the measure asked of it. A
    ratio is recomputed over the union by the engine; it is never an average of the rows' figures."""
    m = RX_TOGETHER.search(c.t)
    res, s = c.last_result, c.step
    if m is None or res is None or len(res.rows) < 2 or not res.group_dims or not _listing(s) or s.sides is not None:
        return None
    n = m.group("n")
    if n and (int(n) if n.isdigit() else _COUNT_WORDS.get(n)) != len(res.rows):
        return None  # «los tres» of a list of four: which three? (the translator / the user decides)
    metrics = c.of_type("metric")
    if len(metrics) > 1 or c.perimeter_mentions or c.of_type("axis", "vs_cue", "ordinal"):
        return None
    if not c.only_function_words(*metrics, extra=_ASK_WORDS | _TOGETHER_WORDS):
        return None
    ops: list[Any] = [FocusOp(ref=ResultRef(turn=_turn(c), step="last", select="all"))]
    if metrics:
        b = _bind(metrics[0])
        if b is None or b.kind != "measure" or not b.key:
            return None
        ops.append(SetMeasures(measures=(MeasureSpec(key=b.key, variant=b.variant or "estandar"),)))  # type: ignore[arg-type]
    else:
        prim = _primary(s)
        if prim is None:
            return None
        ops.append(SetMeasures(measures=(MeasureSpec(key=prim.key, variant=prim.variant),)))
    ops += [SetOutput(output="valor"), SetGroupBy(group_by=()), SetCondition(condition=None)]
    return Recognized("together", Patch(ops=tuple(ops)), (f"Tomo las {len(res.rows)} filas de la lista como un solo perímetro.",))


_PRIORITY = frozenset({"rollup", "that_one", "exclude"})

_RECOGNISERS: tuple[Callable[[_Ctx], Recognized | None], ...] = (
    _r_correction, _r_swap, _r_regroup, _r_subject_drill, _r_vs, _r_form, _r_sign, _r_topn, _r_order_them, _r_ordinal,
    _r_named, _r_exclude, _r_why, _r_months, _r_metric, _r_compare_with, _r_which_of_two,
    _r_rollup, _r_own_block, _r_sum, _r_count_list, _r_which_count, _r_count_sign, _r_sum_sign, _r_drill_n, _r_weight, _r_cut, _r_extreme, _r_which_of, _r_order_by_metric, _r_that_one, _r_that_client, _r_format,
    _r_pick_row, _r_together, _r_referent, _r_ambiguous_word, _r_exclude_below, _r_with_plan, _r_why_exclusion,
)  # fmt: skip


# ================================================================ entry points
def recognize_followup(
    q: PatchInput,
    state: ConversationState | None,
    catalog: Catalog | None = None,
    blocks: BlockLookup | None = None,
) -> Recognized | None:
    """The deterministic follow-up of the question, or None (-> translator with the focus).

    Preconditions (§4.5 #3): a data focus exists, ≤ 8 tokens (not counting «volviendo a lo de antes»), and no mention of
    a kind a patch is not made of. If two recognisers read the question differently the answer is None, never a pick."""
    if state is None or state.focus is None:
        return None
    pop, rest = B.split_back(q.text)
    pop = B.effective_pop(state, pop)
    t = norm(rest)
    unit_tail = RX_BASE_UNIT_TAIL.search(t) is not None
    if any(  # the unit word of «…, en k€» reads as the k$ / k€ glossary entry: here it is the unit asked, not a definition
        m.type in _NOT_PATCH_TYPES and not (unit_tail and m.type == "glossary" and norm(m.text) in ("k$", "k€"))
        for m in q.mentions
    ):
        return None
    # long by nature, and anchored: «…, en k€» (+2 tokens), the weight phrase, a threshold exclusion
    if (
        len(t.split()) > MAX_TOKENS + (2 if unit_tail else 0)
        and not RX_WEIGHT.match(t)
        and not RX_EXCL_BELOW.match(t)
        and not RX_WHY_EXCL.match(t)
        and not RX_THAT_TOTAL.match(t)
    ):
        return None
    base = state.focus_for(pop)
    if base is None:  # «volviendo a lo de antes» with an empty stack (§6.4)
        return Recognized("back", B.no_previous_topic(), note_es=B.NO_PREVIOUS_TOPIC)
    if pop and not t:
        return Recognized("back", B.bare_back(base))
    c = _Ctx(
        q=q,
        state=state,
        base=base,
        pop=pop,
        t=t,
        cat=catalog or load_catalog(),
        mentions=list(q.mentions),
        blocks=blocks,
    )
    hits = [r for fn in _RECOGNISERS if (r := fn(c)) is not None]
    if not hits and (drill := _drilled_list(c)) is not None:
        lc = replace(c, base=drill[0], over=drill[1])
        hits = [r for fn in _RECOGNISERS if fn.__name__ in _DRILL_OPS and (r := fn(lc)) is not None]
    if len(hits) > 1:  # «¿y en todo SPP?» is also a swap-shaped phrase: the roll-up reads the whole of it
        hits = [r for r in hits if r.row in _PRIORITY] or hits
    if len(hits) != 1:
        return None
    r = hits[0]
    if pop and isinstance(r.plan, Patch):
        r = replace(r, plan=r.plan.model_copy(update={"pop": pop}), correction=False)
    elif pop:
        r = replace(r, correction=False)
    return r


def recognize_patch(
    q: PatchInput, state: ConversationState | None, catalog: Catalog | None = None
) -> Patch | None:
    """§6.3: the `Patch` the short follow-up `q` stands for, or None. (`recognize_followup` also gives the assumptions
    to declare and the two follow-ups that are a new `Query`, not a patch.)"""
    r = recognize_followup(q, state, catalog)
    return r.plan if r is not None and isinstance(r.plan, Patch) else None


# «suma?», «¿y el total?», «cuánto suman», «el promedio»: an operation on a result that has to exist already
RX_ARITH = re.compile(
    r"^(?:y\s+)?(?:(?:cuanto|cuanta)\s+)?(?:(?:el|la)\s+)?(?:sum(?:a|an|alos|alas|ame\w*)|total|promedio|media|maximo|minimo)"
    r"(?:\s+(?:total|de\s+(?:todos|todas|ellos|ellas|esos|esas)|de\s+los\s+\w+|de\s+las\s+\w+))?$"
)
# «¿cuáles?», «¿quiénes?», «¿y cuántos?»: asks to list or count what an earlier answer showed
RX_WHICH = re.compile(
    r"^(?:y\s+)?(?:cuales|quienes|cuantos|cuantas|cual|quien)(?:\s+(?:son|eran|fueron|han\s+sido))?$"
)
# «¿por qué?», «¿y por qué eso?», «¿por qué el peor?»: a why that names no subject of its own (one that does is a question)
RX_WHY_BARE = re.compile(
    r"^(?:y\s+)?por\s*que(?:\s+(?:eso|esto|ello|es\s+asi|pasa\s+eso|ha\s+pasado\s+eso|(?:el|la|los|las)\s+(?:peor|mejor)(?:es)?))?$"
)
_BARE = (RX_LFY, RX_PLAN, RX_EXCLUDE, RX_ORD_BARE, RX_MONTHS, RX_ARITH, RX_WHICH, RX_FORM, RX_ATTAIN, RX_WHY_BARE)

BARE_FOLLOW_UP = (
    "Esa pregunta continúa una respuesta anterior y esta conversación no tiene ninguna. ¿De qué métrica y perímetro quieres "
    "el dato? Por ejemplo: «Revenue de LS frente al año pasado» o «margen de Top Client»."
)


def is_bare_follow_up(text: str) -> bool:
    """«¿Y el año pasado?», «¿y por cliente?», «sin pequeñas cuentas», «el segundo», «¿en meses?» as the FIRST turn: they
    refer to an answer that does not exist (qset S267, S259), so they are asked about (`BARE_FOLLOW_UP`), never answered
    as another period or as a whole-close question. Shape only: it needs no mentions and no state."""
    t = norm(text)
    if not t or len(t.split()) > MAX_TOKENS:
        return False
    _, rest = B.split_back(text)
    t = norm(rest) or t
    return any(rx.match(t) for rx in (*_BARE, RX_REGROUP))
