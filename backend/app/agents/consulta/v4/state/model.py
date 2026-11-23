"""Conversation state of Consulta v3 (design §6.1, §6.2, §6.5).

The state is a value, not a memory: every turn stores the state it ended with (`turn.state_json`) and the next turn
loads exactly that. Nothing is rebuilt from the text of the conversation and nothing is re-planned (v2's `recover`),
so a follow-up depends only on what was PLANNED and what was SHOWN, both persisted here:

  - `focus`       the data question in force, as a bound canonical `Query` (a plan, not a result: it can be re-run on
                  another load, §6.6);
  - `stack`       earlier data foci, most recent last: «volviendo a lo de antes» pops from here (§6.4);
  - `meta_focus`  the last meta / definition / no-source answer; it never displaces the data focus (§6.2);
  - `results`     the rows SHOWN to the user, in display order, so «el segundo» means the second row on screen;
  - `pending`     a clarification waiting for the user's pick.

Transitions are methods that return a new state (`after_data`, `after_meta`, `after_clarify`, `after_patch`,
`after_refusal`); the rules of §6.2 live there and nowhere else. The state carries client LABELS, never fact rows
(retention, ADR-0023). Unknown versions or corrupt JSON load as "no state" (`from_json` returns None): a new
conversation is the honest fallback, never a guess.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §6.1, §6.2, §6.5; ADR-0038
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.agents.consulta.v4.qpl.canonical import canonical
from app.agents.consulta.v4.qpl.schema import (
    MeasureSpec,
    Output,
    Patch,
    Perimeter,
    PFilter,
    PIntersect,
    PLens,
    PNot,
    PSet,
    PUnion,
    Query,
    ReplaceMeasure,
    Step,
    StepId,
    SwapMention,
)
from app.agents.consulta.v4.qpl.validate import ResultInfo

log = logging.getLogger(__name__)

STATE_VERSION = 1
MAX_STACK = 8
MAX_RESULTS = 8
MAX_ROWS = 50

# Outputs that open or replace a data focus (§6.2). Everything else only touches `meta_focus` or `pending`.
DATA_OUTPUTS: frozenset[str] = frozenset(
    {"valor", "ranking", "conteo", "composicion", "puente", "drivers", "contribucion", "comparar", "acciones"}
)
META_OUTPUTS: frozenset[str] = frozenset({"meta", "definicion", "sin_fuente"})


class _S(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def shown_step(query: Query) -> Step:
    """The step the user sees (the last of `show`, else the last step): the one follow-ups and patches act on."""
    sid = query.show[-1] if query.show else query.steps[-1].id
    return next(s for s in query.steps if s.id == sid)


def output_of(query: Query) -> str:
    return shown_step(query).output


def is_data(query: Query) -> bool:
    return output_of(query) in DATA_OUTPUTS


def atoms(p: Perimeter) -> list[Perimeter]:
    """The leaf atoms of a perimeter tree (filters, sets, lenses, refs...), in tree order."""
    if isinstance(p, (PUnion, PIntersect)):
        return [a for x in p.args for a in atoms(x)]
    if isinstance(p, PNot):
        return [*atoms(p.within), *atoms(p.arg)]
    return [p]


class ShownResult(_S):
    """One result the user was shown: enough to resolve «el segundo» / «ese» / «el peor» without re-running anything."""

    turn_seq: int
    step: StepId
    output: Output
    group_dims: tuple[
        str, ...
    ] = ()  # the key of a row, dimension by dimension (a named set or axis name also goes here)
    rows: tuple[tuple[str | None, ...], ...] = Field(
        default=(), max_length=MAX_ROWS
    )  # keys, in DISPLAY order
    perimeter: Perimeter  # bound: the scope the rows were computed in
    measures: tuple[MeasureSpec, ...] = ()
    load_id: str
    # Direction the rows were ordered by their first measure; lets «el peor / el mejor» map to a row. None = unknown.
    order_dir: Literal["asc", "desc", "abs"] | None = None
    # The groups the list was drawn from (after exclusions, before any cut): a list with fewer rows than this was LIMITED
    # («los 5 primeros»), so «el peor» may mean the worst of those shown or of all. None = unknown.
    population: int | None = None

    def labels(self) -> tuple[str, ...]:
        """Every key part of every row (what a named reference can match)."""
        return tuple(k for r in self.rows for k in r if k is not None)


class Focus(_S):
    turn_seq: int
    query: Query  # bound and canonical: the "pregunta vigente"
    kind: Literal["data", "meta"] = "data"
    readings: dict[str, str] = Field(
        default_factory=dict
    )  # reading chosen per stable mention: "transportation" -> "r2"

    @classmethod
    def of(
        cls, turn_seq: int, query: Query, kind: Literal["data", "meta"] = "data", readings: dict | None = None
    ):
        return cls(turn_seq=turn_seq, query=canonical(query), kind=kind, readings=dict(readings or {}))


class PendingClarification(_S):
    slot: str
    # (option id, bound plan). A click or a spoken pick runs that plan as it is, with no LLM (§6.2). Option ids are short
    # human words («revenue», «margen», «crecimiento»): `match_pending` also matches the user's words against them.
    options: tuple[tuple[str, Query], ...]
    # the user's own words, kept while the question asked is NOT about the plan (ISSUE-065: «¿De qué bloque?» holds the
    # «mis clientes» question until the block is picked, then it is re-read with the block named). None otherwise.
    question: str | None = None


class ConversationState(_S):
    version: Literal[1] = STATE_VERSION
    load_id: str
    turn_seq: int = 0  # the number of the LAST finished turn; the turn being answered is turn_seq + 1
    focus: Focus | None = None
    stack: tuple[Focus, ...] = Field(default=(), max_length=MAX_STACK)
    meta_focus: Focus | None = None
    results: tuple[ShownResult, ...] = Field(default=(), max_length=MAX_RESULTS)
    pending: PendingClarification | None = None
    assumptions: tuple[str, ...] = ()
    lens_context: dict[str, str] = Field(default_factory=dict)
    # the block the user picked when «mis …» had several (or none) to resolve against: kept for the whole conversation
    own_block: str | None = None
    # the chart shape the user asked for (ADR-0043): auto | bar | pie | line | table. Presentation only, never in the plan
    presentation: Literal["auto", "bar", "pie", "line", "table"] = "auto"

    # ---------------------------------------------------------------- construction and persistence
    @classmethod
    def new(cls, load_id: str, lens_context: dict[str, str] | None = None) -> ConversationState:
        return cls(load_id=load_id, lens_context=dict(lens_context or {}))

    def to_json(self) -> dict[str, Any]:
        """The `turn.state_json` payload (JSON-ready)."""
        return self.model_dump(mode="json")

    @classmethod
    def from_json(cls, raw: dict | str | bytes | None) -> ConversationState | None:
        """The state a turn stored, or None when there is none, it is corrupt, or its version is not ours.

        A bad payload is a fresh conversation, never an exception on the user's turn (§6.5)."""
        if raw is None or raw == "":
            return None
        try:
            data = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
                log.warning("consulta v3: conversation state dropped (version %r != %r)",
                            data.get("version") if isinstance(data, dict) else type(data).__name__, STATE_VERSION)  # fmt: skip
                return None
            return cls.model_validate(data)
        except (ValueError, ValidationError, TypeError):
            log.warning("consulta v3: conversation state dropped (corrupt)", exc_info=True)
            return None

    # ---------------------------------------------------------------- reading the state
    def focus_for(self, pop: int = 0) -> Focus | None:
        """The data focus a patch applies to: the current one, or `stack[-pop]` for «volviendo a lo de antes» (§6.4)."""
        if pop <= 0:
            return self.focus
        return self.stack[-pop] if pop <= len(self.stack) else None

    @property
    def last_result(self) -> ShownResult | None:
        return self.results[-1] if self.results else None

    def result_infos(self) -> tuple[ResultInfo, ...]:
        """`state.results` as the validator sees them (turn -1 = the previous turn, QV-18)."""
        return tuple(
            ResultInfo(
                turn=r.turn_seq - self.turn_seq - 1,
                step=r.step,
                n_rows=len(r.rows),
                row_labels=r.labels(),
                load_id=r.load_id,
            )
            for r in self.results
            if self.turn_seq - r.turn_seq < 8
        )

    def entities(self) -> tuple[str, ...]:
        """Entity labels the conversation has been about (focus first, then the stack, most recent first)."""
        out: list[str] = []
        for f in (self.focus, *reversed(self.stack)):
            if f is None:
                continue
            for s in f.query.steps:
                for a in atoms(s.perimeter):
                    vals: tuple[str | None, ...] = ()
                    if isinstance(a, PFilter):
                        vals = a.values
                    elif isinstance(a, PSet):
                        vals = (a.member or a.name,)
                    elif isinstance(a, PLens):
                        vals = (a.lens,)
                    out.extend(v for v in vals if v is not None and v not in out)
        return tuple(out)

    # ---------------------------------------------------------------- transitions (§6.2)
    def _next(self, **upd: Any) -> ConversationState:
        base = {
            "turn_seq": self.turn_seq + 1,
            "pending": None,
        }  # a pending pick is answered or abandoned by any turn
        return self.model_copy(update={**base, **upd})

    def _results_with(self, shown: Sequence[ShownResult]) -> tuple[ShownResult, ...]:
        keep = [
            r for r in self.results if r.load_id == self.load_id
        ]  # rows of another load are never reused (§6.6)
        return tuple([*keep, *shown][-MAX_RESULTS:])

    def after_data(
        self,
        query: Query,
        *,
        shown: Sequence[ShownResult] = (),
        assumptions: Sequence[str] = (),
        readings: dict[str, str] | None = None,
    ) -> ConversationState:
        """A data `Query`: the old focus goes to the stack and the new one takes over."""
        stack = (*self.stack, self.focus)[-MAX_STACK:] if self.focus else self.stack
        return self._next(
            focus=Focus.of(self.turn_seq + 1, query, "data", readings),
            stack=stack,
            results=self._results_with(shown),
            assumptions=tuple(assumptions),
        )

    def after_meta(self, query: Query, *, shown: Sequence[ShownResult] = ()) -> ConversationState:
        """meta / definicion / sin_fuente: only `meta_focus` moves; the data focus stays in force."""
        return self._next(
            meta_focus=Focus.of(self.turn_seq + 1, query, "meta"), results=self._results_with(shown)
        )

    def after_headline(self, query: Query, focus_query: Query, *, shown: Sequence[ShownResult] = ()) -> ConversationState:
        """The four-KPI headline (qset2 C06): it is a meta answer (`meta_focus`, what «¿y por qué?» reads) AND it opens the
        data focus of the perimeter it showed (its Revenue against plan), so «¿qué clientes la explican?» / «¿y missing rev?»
        bind to that perimeter, never to a data-less state that falls to the generic menu."""
        stack = (*self.stack, self.focus)[-MAX_STACK:] if self.focus else self.stack
        return self._next(
            focus=Focus.of(self.turn_seq + 1, focus_query, "data"), stack=stack,
            meta_focus=Focus.of(self.turn_seq + 1, query, "meta"), results=self._results_with(shown),
        )

    def after_clarify(self, pending: PendingClarification) -> ConversationState:
        """`aclarar`: nothing moves except `pending`."""
        return self.model_copy(update={"turn_seq": self.turn_seq + 1, "pending": pending})

    def after_refusal(self) -> ConversationState:
        """A refusal or a failed turn: the conversation continues where it was."""
        return self._next()

    def after_patch(
        self,
        patch: Patch,
        query: Query,
        *,
        shown: Sequence[ShownResult] = (),
        assumptions: Sequence[str] | None = None,
        readings: dict[str, str] | None = None,
        correction: bool | None = None,
    ) -> ConversationState:
        """A `Patch` whose result is `query` (already applied to `focus_for(patch.pop)`).

        - plain patch: the focus it patched goes to the stack, the result is the new focus (a new topic step);
        - `pop = k` (§6.4): `stack[-k]` is TAKEN from the stack, the current focus is pushed, so going back twice
          alternates between the last two topics;
        - correction («no, quería Sales», «me refería a Mid Market»): the corrected focus REPLACES the one it corrects,
          nothing is pushed (a correction is not a new topic, §6.3).
        """
        corr = is_correction(patch) if correction is None else correction
        base = self.focus_for(patch.pop)
        if base is None:
            raise ValueError("a patch needs a focus (QV-26)")
        stack = list(self.stack)
        if patch.pop > 0:
            del stack[-patch.pop]
            if self.focus is not None:
                stack.append(self.focus)
        elif not corr and self.focus is not None:
            stack.append(self.focus)
        merged = dict(base.readings)
        merged.update(readings or {})
        return self._next(
            focus=Focus.of(self.turn_seq + 1, query, "data", merged),
            stack=tuple(stack[-MAX_STACK:]),
            results=self._results_with(shown),
            assumptions=tuple(base_assumptions(self, patch) if assumptions is None else assumptions),
        )

    def with_lens_context(self, lens_context: dict[str, str]) -> ConversationState:
        return self.model_copy(update={"lens_context": dict(lens_context)})

    def with_load(self, load_id: str) -> ConversationState:
        return self.model_copy(update={"load_id": load_id})


def base_assumptions(state: ConversationState, patch: Patch) -> tuple[str, ...]:
    """Assumptions in force are repeated while the focus keeps using them (§6.1); `pop` brings none of the current ones."""
    return state.assumptions if patch.pop == 0 else ()


def is_correction(patch: Patch) -> bool:
    """«no, quería Sales» / «me refería a Mid Market»: every op names what it corrects (`replace_measure.old`) or the
    reading it re-reads (`swap.reading`). A bare «¿y el B2B?» (old=None) or «¿y JMP?» (reading=None) is not a correction."""
    return patch.pop == 0 and all(
        (isinstance(o, ReplaceMeasure) and o.old is not None)
        or (isinstance(o, SwapMention) and o.reading is not None)
        for o in patch.ops
    )


# words that point at what the conversation is about NOW: a bare option word next to one is a follow-up, not a click
_REFERENCE_WORDS = frozenset({"su", "sus", "ese", "esa", "esos", "esas", "suyo", "suya", "mismo", "misma"})


def match_pending(text: str, state: ConversationState) -> Query | None:
    """The plan of the option a user's words pick («la segunda», «por margen», «opción 2»), or None.

    Matches an ordinal («primera»…«quinta», «opción N», «la 2») or a whole word of an option id. Ambiguity returns None
    (the LLM path asks again): the recognisers never guess (§4.5)."""
    p = state.pending
    if p is None or not p.options:
        return None
    if p.slot == "fallback":
        return None  # «no he podido convertirla»: its options are a click away (`context.choice`), never a word match
    t = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    t = re.sub(r"[¿?¡!.,;:]", " ", t)
    ords = {"primer": 1, "segund": 2, "tercer": 3, "cuart": 4, "quint": 5}
    hits: set[int] = set()
    for stem, n in ords.items():
        if re.search(rf"\b{stem}[oa]s?\b", t):
            hits.add(n)
    for m in re.finditer(r"\b(?:opcion|la|el)\s+(\d)\b", t):
        hits.add(int(m.group(1)))
    if len(hits) == 1 and 1 <= (n := next(iter(hits))) <= len(p.options):
        return p.options[n - 1][1]
    words = set(t.split())
    if state.focus is not None and words & _REFERENCE_WORDS:
        return (
            None  # «vale, su margen»: «su» points at the focus, not at an option of an older question (C25#2)
        )
    named = [
        q for oid, q in p.options if any(w in words for w in re.split(r"[\s_-]+", oid.lower()) if len(w) > 2)
    ]
    return named[0] if len(named) == 1 and not hits else None
