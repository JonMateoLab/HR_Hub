"""Consulta v3 entry point: `answer_v3(question, context, history) -> AskResult` (design 18 §2.2, §2.3).

Same signature and result type as `answer_v2`, so the runner treats the versions alike. The order of the paths is the
design's and the first that decides wins:

  guard (RF-*) -> pending option -> recognisers (definition, meta) -> unknown entity (HN-4) -> vague question (CL-2)
  -> short follow-up patch -> T0 -> T1 -> LLM translator (one repair) -> validate + bind
  -> [patch applied to the focus] -> compile -> execute -> output constructor -> AnswerDoc -> render
  -> verify (ONE re-translation on a plan fault) -> annotations -> state transition -> cache writes.

Everything that is not the translator is deterministic code; the LLM only ever names ids. A `failed` verdict shows the
honest fallback and no figures; an LLM outage is `unavailable` (`AskResult.error`, the runner turns it into a 503).

Per-turn contract the plumbing reads (all in `AskResult.meta`): `plan_json`, `state_json`, `plan_hash`, `outcome`,
`trace_id`, `understood`, `assumptions`, `clarify_options`, `verifier`, `timings` (ms per stage), plus `cost_usd`,
`path`, `t` and `non_answer` (what the gate reads). The previous turn's state arrives in `context["_v3_state"]`.

TRACE: REQ FR-11, FR-13; ADR-0038 (design 18 §2.2, §4.1, §6.5, §8.4, §12)
"""

from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.agents.consulta.agent import AskResult
from app.agents.consulta.catalog import fence_label
from app.agents.consulta.semantic import load_semantic_layer
from app.agents.consulta.v2.llm import LlmUnavailable
from app.agents.consulta.v4.answer.doc import AnswerDoc, BuiltAnswer, OutputDoc, Sentence, build_answer_doc
from app.agents.consulta.v4.answer.presentation import coerce as coerce_presentation
from app.agents.consulta.v4.answer.presentation import present, read_presentation
from app.agents.consulta.v4.answer.render import render_answer, render_fallback
from app.agents.consulta.v4.answer.templates import line
from app.agents.consulta.v4.answer.templates import load_catalog as load_templates
from app.agents.consulta.v4.cache.store import (
    AnswerKey,
    CacheStore,
    T0Key,
    T1Key,
    catalog_version,
    digest,
)
from app.agents.consulta.v4.compile import CompileError, compile_query
from app.agents.consulta.v4.execute.executor import ExecError, Executor
from app.agents.consulta.v4.execute.model import ExecResult, StatePrior, StepResult, shown_keys
from app.agents.consulta.v4.ingress.guard import guard
from app.agents.consulta.v4.ingress.mine import (
    block_named,
    declared_block,
    drop_possessive,
    owns_block,
    rewrite_mine,
    says_mine,
)
from app.agents.consulta.v4.ingress.normalize import NormQuestion, normalize
from app.agents.consulta.v4.outputs import NotImplementedOutput, OutputContext, build_output
from app.agents.consulta.v4.outputs.base import POPULATION_WORDS
from app.agents.consulta.v4.outputs.drivers import NOT_ASSIGNED_LABEL, SMALL_LABEL
from app.agents.consulta.v4.outputs.view import ExecView, StepView, exec_view
from app.agents.consulta.v4.policy import answers as PA
from app.agents.consulta.v4.policy import policies as POL
from app.agents.consulta.v4.policy import rules as PR
from app.agents.consulta.v4.qpl import (
    Patch,
    Query,
    QVError,
    Refusal,
    ValidationContext,
    load_catalog,
    plan_hash,
    validate,
)
from app.agents.consulta.v4.qpl.bareblock import drop_bare_block
from app.agents.consulta.v4.qpl.bind import BindError, BoundTurn, _atom, bind, claims_of, validation_context
from app.agents.consulta.v4.qpl.breakdown import full_breakdown
from app.agents.consulta.v4.qpl.canonical import canonical, canonical_json
from app.agents.consulta.v4.qpl.describe import describe
from app.agents.consulta.v4.qpl.headline import headline_measures
from app.agents.consulta.v4.qpl.including import including_missing_rev
from app.agents.consulta.v4.qpl.mmcluster import mm_cluster_family
from app.agents.consulta.v4.qpl.orderform import abs_order_unless_relative
from app.agents.consulta.v4.qpl.patch import (
    BoundAtom,
    PatchError,
    apply_patch,
    atom_family,
    focus_atom_types,
    is_single_group,
    patch_hook,
    perimeter_atoms,
)
from app.agents.consulta.v4.qpl.schema import (
    Axis,
    ClarifySpec,
    DefinitionSpec,
    MeasureSpec,
    MetaSpec,
    NoSource,
    PAll,
    PFilter,
    PLens,
    PMention,
    PRef,
    PSet,
    PUnion,
    ResultRef,
    Step,
    SwapMention,
    Time,
    Vs,
)
from app.agents.consulta.v4.qpl.separate import separate_small_accounts
from app.agents.consulta.v4.qpl.share import share_fix
from app.agents.consulta.v4.qpl.validate import MentionInfo, triage_lines, walk
from app.agents.consulta.v4.qpl.winner import lead_by_variation
from app.agents.consulta.v4.resolve.blocks import BLOCK_SET
from app.agents.consulta.v4.resolve.dimensions import (
    declared_note,
    dimension_word,
    name_to_ask,
    narrow_by_clarifier,
    narrow_by_sibling,
    question_of,
    ranked,
    reading_phrase,
    usual_reading,
)
from app.agents.consulta.v4.resolve.lexicon import Lexicon
from app.agents.consulta.v4.resolve.mentions import (
    Mention,
    MentionTable,
    Reading,
    Unknown,
    lfy_in_context,
    resolve,
)
from app.agents.consulta.v4.resolve.recognizers import (
    _ASKS_ACCOUNTS,
    OWNERS_PERIMETER,
    Recognition,
    recognize,
)
from app.agents.consulta.v4.resolve.signature import Delexicalised, delexicalise, state_shape
from app.agents.consulta.v4.resolve.thresholds import _es, both_sides, read_thresholds, unmatched
from app.agents.consulta.v4.resolve.thresholds import conform as conform_thresholds
from app.agents.consulta.v4.state import load_change as LC
from app.agents.consulta.v4.state import patches as PT
from app.agents.consulta.v4.state.model import (
    DATA_OUTPUTS,
    ConversationState,
    PendingClarification,
    ShownResult,
    match_pending,
    shown_step,
)
from app.agents.consulta.v4.state.patches import (
    BARE_FOLLOW_UP,
    PatchQuestion,
    ask_exclusion_scope,
    ask_open_regroup,
    is_bare_follow_up,
    recognize_followup,
)
from app.agents.consulta.v4.trace import MentionStats, TraceBuilder, TraceWriter, VerdictTrace
from app.agents.consulta.v4.translate import prompt as _translate_prompt
from app.agents.consulta.v4.translate.backends import (
    ClaudeCliTranslator,
    ReplayMiss,
    TranslationFailed,
    Translator,
    replay_key,
)
from app.agents.consulta.v4.translate.examples import default_library
from app.agents.consulta.v4.translate.prompt import (
    build_repair_prompt,
    build_system_prompt,
    build_user_prompt,
)
from app.agents.consulta.v4.verify import (
    Alternative,
    Verdict,
    VerifyInput,
    record_verdict,
    refused_verdict,
    unavailable_verdict,
    verify,
    with_annotations,
)
from app.agents.consulta.v4.verify._contract import Rendered
from app.agents.consulta.v4.verify.ranges import LoadRanges
from app.agents.consulta.v4.verify.verdict import _make
from app.config_store.effective import config_version

log = logging.getLogger(__name__)

STATE_CONTEXT_KEY = "_v3_state"
STATE_LOST_NOTE = "He perdido el contexto de la conversación: respondo a esta pregunta como si fuera la primera."
CHOICE_KEY = "choice"  # id of a `clarify_options` entry (design §12.3): runs the stored plan, no LLM
V3_META_KEYS = (
    "plan_json",
    "state_json",
    "plan_hash",
    "outcome",
    "trace_id",
    "understood",
    "assumptions",
    "clarify_options",
    "verifier",
    "timings",
)
ENGINE_VERSION = "3.0"
TRACE_ENV = "SPP_CONSULTA_V3_TRACE"
CACHE_ENV = "SPP_CONSULTA_V3_CACHE"  # "off": T0, T1 and the answer cache neither read nor write (evaluation runs measure the translator)
CLIENT_DIM = "Master Client Level 1 Name"
# «¿Y ese cliente en Sales?»: a demonstrative pointing at an entity of a type
RX_ENTITY_REF = re.compile(r"\b(?:ese|esa|este|esta|dicho|dicha)\s+(?P<kind>cliente|bloque|sub[\s-]?cg|cluster)\b", re.I)
_REF_KINDS = {"cliente": "cliente", "bloque": "bloque", "subcg": "Sub-CG", "cluster": "cluster"}
# «¿qué clientes la explican?» / «¿qué clientes explican Sales?» / «¿cuáles son los clientes que la explican?»
RX_WHO_EXPLAINS = re.compile(
    r"^(?:y\s+)?(?:que|cuales|quienes)\s+(?:son\s+)?(?:los\s+)?clientes?\s+(?:que\s+)?(?:(?:la|lo|las|los|esto|eso)\s+)?explic\w+\b"
)
SYNTH_MENTION = (
    "m90"  # HN-4: the unknown name has no mention id; the verifier gets a synthetic one (resolution none)
)
_NON_DATA = frozenset({"aclarar", "sin_fuente", "definicion", "meta", "acciones"})
_NO_FIGURES = frozenset({"clarify", "honest_no", "refused", "failed", "unavailable"})


def cache_enabled() -> bool:
    return os.environ.get(CACHE_ENV, "on").strip().lower() not in ("off", "0", "false", "no")


class LexiconDegraded(RuntimeError):
    """The lexicon could not read part of the close; the turn ends in the honest fallback and nothing is cached."""


class PlanInvalid(Exception):
    """A stored plan no longer passes the QV checks (catalog or close changed): carries the findings (Mi panel)."""

    def __init__(self, errors: Sequence[QVError]):
        super().__init__("; ".join(f"{e.code} {e.message_es}" for e in errors))
        self.errors = list(errors)


class PlanFault(Exception):
    """The plan cannot run (compile/exec/bind error): carries the findings the single re-translation repairs."""

    def __init__(self, errors: Sequence[QVError]):
        super().__init__("; ".join(f"{e.code} {e.message_es}" for e in errors))
        self.errors = list(errors)


# ---------------------------------------------------------------- per-turn data
@dataclass
class Built:
    """One execution of one bound plan: everything the verifier read and the answer needs."""

    query: Query  # EXECUTED (patch applied)
    bound: BoundTurn
    patch: Patch | None
    built: BuiltAnswer
    doc: AnswerDoc
    rendered: Any  # RenderedAnswer
    understood: str
    assumptions: tuple[str, ...]
    vin: VerifyInput | None
    res: ExecResult | None = None
    text: PA.TextAnswer | None = None
    shown: list[ShownResult] = field(default_factory=list)
    sid: str = ""  # the shown step this part renders
    from_cache: bool = (
        False  # the whole answer came from the answer cache: already verified, nothing to verify
    )
    prior: list[Built] = field(
        default_factory=list
    )  # the EARLIER shown steps of a multi-step plan (§5.5): each rendered and verified
    verdict: Verdict | None = None  # this part's own verdict (set by `_verify_built`)


@dataclass
class Turn:
    question: str
    context: dict[str, Any]
    tb: TraceBuilder
    state: ConversationState  # incoming, rebased on the loaded close (empty when new)
    had_state: bool
    nq: NormQuestion
    table: MentionTable
    delex: Delexicalised
    notes: list[str] = field(default_factory=list)
    path: str = ""
    raw_plan: dict[str, Any] | None = None  # translator output with mention ids (T1 value)
    from_cache: bool = False
    t0: T0Key | None = None
    t1: T1Key | None = None
    cost: float = 0.0
    first: Built | None = None
    retried: bool = False
    cached_rule: str | None = None  # the rule stored with an answer-cache entry
    rule: str | None = None  # a policy rule decided outside the text answers (CL-8): meta["rule"]
    hidden_answer_md: str | None = None  # what the verifier hid (failed + plan bound): meta only, NEVER shown to the user
    answer_cached: bool = False  # the answer came from the answer cache (nothing to write back)
    raw_attempts: list[dict[str, Any]] = field(
        default_factory=list
    )  # every plan the translator emitted (for triage)
    consumed: set[str] = field(
        default_factory=set
    )  # mention ids a deterministic path used without naming them in the plan
    extra_provenance: frozenset[str] = frozenset()  # perimeter atoms a deterministic path read from the data (QV-06)
    shown_sum: tuple[str, tuple[str, ...]] | None = None  # «¿cuánto suman?» over the rows shown: (axis, keys added up)
    own_question: str | None = None  # the «mis …» question held while «¿De qué bloque?» is open (ISSUE-065)
    range_ask: tuple[str, tuple[tuple[str, str, Query], ...]] | None = None  # «a menos de X del plan»: (question, options) (ISSUE-090)
    definition_terms: tuple[str, ...] = ()  # «diferencia entre X y Y»: the terms whose definitions answer, in order (hold-out WHY)
    share_focus: tuple[str, ...] = ()  # the entity a share was repaired for (ISSUE-094): its rows are always listed
    # ADR-0043: the chart shape the words of this turn ask for («en tarta»), the one in force for the answer, and whether it
    # was carried from an earlier turn (a follow-up keeps it) rather than asked now
    presentation_asked: str | None = None
    presentation: str = "auto"
    presentation_inherited: bool = False


# ---------------------------------------------------------------- the engine
class V3Engine:
    """Everything a turn needs besides the question: the data access, the translator, the caches. One per process."""

    def __init__(
        self,
        data: Any,
        translator: Translator | None = None,
        store: CacheStore | None = None,
        trace_writer: TraceWriter | None = None,
    ):
        self.data = data
        self._translator = translator
        self._store = store
        self.trace_writer = trace_writer
        self.cat = load_catalog()
        self._lex: dict[str, Lexicon] = {}
        self._ranges: LoadRanges | None = None
        self._ranges_load: str | None = None
        self._lock = threading.Lock()

    @property
    def translator(self) -> Translator:
        if self._translator is None:
            self._translator = ClaudeCliTranslator()
        return self._translator

    @property
    def store(self) -> CacheStore:
        if self._store is None:
            self._store = CacheStore()
        return self._store

    @property
    def repo(self) -> Any:
        return self.data.state.repo

    def _block_lookup(self) -> Any:
        """«Su bloque»: the blocks of a client / Sub-CG, read from the loaded close (resolve/blocks.py)."""
        from app.agents.consulta.v4.resolve.blocks import engine_block_lookup

        return engine_block_lookup(self.repo, self.cat, self.lexicon().load_id)

    def ranges(self) -> LoadRanges:
        """VC-11's sibling ranges of the CURRENT load (computed from the data, once per load)."""
        lid = self.lexicon().load_id
        with self._lock:
            if self._ranges is not None and self._ranges_load == lid:
                return self._ranges
        fresh = LoadRanges(self.repo, self.cat, lid)  # built outside the lock: nothing else waits on it
        with self._lock:
            if self._ranges is None or self._ranges_load != lid:
                self._ranges, self._ranges_load = fresh, lid
            return self._ranges

    def lexicon(self) -> Lexicon:
        """The lexicon of the current load, built once. A DEGRADED one (a data read failed: the client list may be
        empty) is never cached and never used: «no conozco ese cliente» about a client that exists is a wrong answer."""
        lid = self.data.load_id
        with self._lock:
            cached = self._lex.get(lid)
        if cached is not None:
            return cached
        lx = Lexicon.build(load_semantic_layer(), self.data)  # outside the lock: it reads the whole close
        if lx.degraded:
            raise LexiconDegraded(f"lexicon degraded: could not read {', '.join(lx.degraded)}")
        with self._lock:
            self._lex = {lid: lx}
            return lx

    # ------------------------------------------------------------ public
    def answer(
        self, question: str, context: dict[str, Any] | None = None, history: Sequence[Any] | None = None
    ) -> AskResult:
        """One turn. EVERY step is inside the guard (lexicon, versions, the turn): a bug is the honest fallback and a
        trace row, never a 500, and `_internal_error` is itself total."""
        ctx = dict(context or {})
        tb = TraceBuilder("v3", conversation_id=ctx.get("conversation_id"))
        try:
            lex = self.lexicon()
            tb.trace.load_id = lex.load_id
            tb.set_question(question)
            tb.trace.versions = {
                "qpl": "3.0", "catalog": catalog_version(), "lexicon": lex.hash,
                "translator": self.translator.version, "templates": load_templates().digest, "engine": ENGINE_VERSION,
            }  # fmt: skip
            self._cache_errors(None)  # forget faults left by an earlier turn on this thread
            res = self._turn(question, ctx, tb, lex)
            self._say_own_block(res, ctx)
        except LlmUnavailable as e:
            res = self._unavailable(tb, f"Consulta no disponible: {e}", e)
        except ReplayMiss:
            raise  # a test harness without the recorded plan: never a product failure
        except Exception as e:  # noqa: BLE001 - a bug must reach the user as the honest fallback and the trace, not as a 500
            res = self._internal_error(tb, ctx, e)
        self._gate_meta(res, tb)
        try:
            if self.trace_writer is not None:
                self.trace_writer.write(tb.trace)
        except Exception:  # noqa: BLE001 - the writer is total already; this is the belt to its braces
            log.warning("consulta v3: trace %s not written", tb.trace.trace_id, exc_info=True)
        return res

    def check_plan(self, plan: dict[str, Any] | Query) -> list[QVError]:
        """QV findings of a stored plan against today's catalog and close, at the bound level (no mentions, no state)."""
        return validate(
            plan.model_dump(mode="json") if isinstance(plan, Query) else plan, self.cat,
            ValidationContext(level="bound", load_id=self.lexicon().load_id),
        )  # fmt: skip

    def replay(self, plan: dict[str, Any] | Query, presentation: str | None = None) -> AskResult:
        """Re-run a STORED, already bound plan on the current close (Mi panel, ADR-0042): QV re-validation at the bound
        level, then the same build -> verify -> render path as a clicked clarification option. NO translator and NO LLM
        (the path is `pending`, which never retries): the plan is the answer's definition, the figures are recomputed.
        Raises `PlanInvalid` when the plan no longer validates on today's catalog / close; a verifier verdict that is not
        verified comes back as the result's outcome (the caller shows the honest message, never the figures)."""
        lex = self.lexicon()
        if errors := self.check_plan(plan):
            raise PlanInvalid(errors)
        query = canonical(plan if isinstance(plan, Query) else Query.model_validate(plan))
        tb = TraceBuilder("v3", conversation_id=None)
        tb.trace.load_id = lex.load_id
        tb.set_question("")
        nq = normalize("", lex)
        table = resolve(nq, lex)
        t = Turn("", {}, tb, ConversationState.new(lex.load_id), False, nq, table, delexicalise(table, state_shape(None, ())), [])
        t.path = "pending"  # a stored plan, exactly like a clicked option: no retry, no cache write of the plan (T0/T1)
        t.presentation_asked = coerce_presentation(presentation) if presentation else None  # a pinned pie stays a pie (ADR-0043)
        try:
            return self._finish_plan(t, BoundTurn(plan=query))
        except LlmUnavailable as e:  # cannot happen (no LLM on this path); never a silent success if it does
            raise PlanInvalid([QVError("REPLAY", "", f"El motor no pudo recalcular: {e}")]) from e

    def _gate_meta(self, res: AskResult, tb: TraceBuilder) -> None:
        """What the evaluation gate reads from the result itself, so it never depends on the trace file being on."""
        try:
            tr = tb.trace
            res.meta["cache"] = {k: tr.cache.get(k, "skip") for k in ("t0", "t1", "answer")} | {
                k: v for k, v in tr.cache.items() if k not in ("t0", "t1", "answer")
            }
            res.meta["versions"] = {
                "catalog": tr.versions.get("catalog"), "translator": tr.versions.get("translator"),
                "templates": tr.versions.get("templates"), "load_id": tr.load_id, "model": _model(self.translator),
            }  # fmt: skip
        except Exception:  # noqa: BLE001 - diagnostics never break the turn
            log.warning("consulta v3: gate meta not built (trace %s)", tb.trace.trace_id, exc_info=True)

    def _internal_error(self, tb: TraceBuilder, ctx: dict[str, Any], exc: Exception) -> AskResult:
        """An unexpected exception (template, engine, state): the honest fallback with `bug=True` and the trace, never
        figures and never a crash (design §8.4: an execution or template fault is a bug, not a user problem).
        TOTAL: whatever fails while reporting a failure, the user still gets the fallback text."""
        where = _where(exc)
        log.error("consulta v3: internal error at %s (trace %s)", where, tb.trace.trace_id, exc_info=exc)
        text = render_fallback_safe()
        try:
            tb.trace.qv_errors = [f"internal:{type(exc).__name__}"]
            tb.trace.errors.append(f"internal @ {where}: {type(exc).__name__}: {str(exc)[:120]}")
            tb.trace.verdict = VerdictTrace(outcome="failed", bug=True)
            tb.trace.path = tb.trace.path or "llm"
            tb.set_answer(text, [])
            trace = tb.build()
            trace_id, t_ms, path, cost, n_llm = trace.trace_id, dict(trace.t), trace.path, trace.cost_usd, trace.n_llm_calls
        except Exception:  # noqa: BLE001
            log.exception("consulta v3: building the trace of internal error %s failed", tb.trace.trace_id)
            trace_id, t_ms, path, cost, n_llm = tb.trace.trace_id, {}, "llm", 0.0, 0
        state = ConversationState.from_json(ctx.get(STATE_CONTEXT_KEY)) if ctx.get(STATE_CONTEXT_KEY) else None
        meta = {
            "outcome": "failed", "state_json": state.to_json() if state is not None else None,
            "trace_id": trace_id, "verifier": {"outcome": "failed", "checks": {}, "bug": True},
            "timings": t_ms, "t": t_ms, "path": path, "cost_usd": cost,
            "non_answer": True, "bug": True, "error_type": type(exc).__name__, "llm_calls": n_llm,
        }  # fmt: skip
        return AskResult(answer_md=text, charts=[], components=[], tool_calls=[], verified=False, meta=meta)

    def _cache_errors(self, t: Turn | None) -> None:
        """Move the faults the cache store absorbed into `trace.cache[tier] = "error"` (distinct from a miss)."""
        if self._store is None:
            return
        errs = self._store.take_errors()
        if t is not None:
            for tier in errs:
                t.tb.trace.cache[tier] = "error"

    # ------------------------------------------------------------ a turn
    def _turn(self, question: str, ctx: dict[str, Any], tb: TraceBuilder, lex: Lexicon) -> AskResult:
        raw_state = ConversationState.from_json(ctx.get(STATE_CONTEXT_KEY))
        notes: list[str] = []
        if raw_state is None and ctx.get(STATE_CONTEXT_KEY):  # a state came but was corrupt or of another version
            tb.trace.state_reset = True
            notes.append(STATE_LOST_NOTE)
        change = LC.detect(raw_state, lex.load_id)
        if change is not None:
            notes.append(change.note_es)
        had_state = raw_state is not None
        state = LC.rebase(raw_state, lex.load_id) if raw_state else ConversationState.new(lex.load_id)
        tb.trace.turn_seq = state.turn_seq + 1
        question, state, own_ask = self._own_block(question, ctx, state)
        question, state, ref_ask = self._entity_ref(question, ctx, state)
        question = self._long_tail(question, notes)
        question, state = self._owners_reply(question, state)
        with tb.stage("resolve"):
            nq = normalize(question, lex)
            refusal = guard(nq)
            table = resolve(nq, lex)
            if state.focus is not None:
                table = lfy_in_context(table)  # «¿y el año pasado?» after a figure: the comparison, not another period
            shape = state_shape(
                shown_step(state.focus.query).output if state.focus else None,
                [a.name for a in shown_step(state.focus.query).group_by] if state.focus else (),
            )
            delex = delexicalise(table, shape)
        tb.trace.delex_hash = digest(delex.delex)[:16]
        tb.trace.mentions = _mention_stats(table)
        t = Turn(question, ctx, tb, state, had_state, nq, table, delex, notes)
        t.presentation_asked = read_presentation(question)  # ADR-0043: deterministic, never the translator's

        if refusal is not None:  # RF-*: the guard always wins (§4.5 #1)
            t.path = "guard"
            if refusal.rule_id == "RF-4" and (choice := self._unit_choice(t)) is not None:
                return choice
            res = self._refuse(t, refusal.rule_id, refusal.message, refusal.offer, refusal.policy)
            if refusal.answerable:  # RF-1: only the legitimate part is answered
                inner = self.answer(refusal.answerable, {k: v for k, v in ctx.items()}, None)
                res.answer_md = res.answer_md + "\n\n" + inner.answer_md
                res.components, res.charts = inner.components, inner.charts
                res.meta.update({k: inner.meta[k] for k in ("state_json", "plan_json") if k in inner.meta})
            return res

        if own_ask is not None:  # «mis clientes» with no single block to resolve against: ask which, never the whole close
            return self._ask_own_block(t, *own_ask)
        if ref_ask is not None:  # «¿Y ese cliente en Sales?» with nothing it could point at: ask which, never the KPI menu
            return self._ask_entity_ref(t, *ref_ask)
        bound = self._pending_choice(t) or self._direct(t)
        if isinstance(bound, AskResult):
            return bound
        if bound is None:
            with tb.stage("cache"):
                bound = self._cached(t)
            self._cache_errors(t)
        if bound is None:
            try:
                bound = self._llm(t)
            except _Ambiguous as e:
                return self._ambiguity(t, e.errors)
            except _Failed as e:
                return self._failed_text(t, e.errors)
        assert bound is not None
        if isinstance(bound.plan, Patch) and (fr := ask_open_regroup(t.state, bound.plan, self.cat)) is not None:
            return self._ask_recognized(t, fr)  # a regroup while the keep-or-drop question is open: asked afresh
        if (
            isinstance(bound.plan, Patch) or (t.path == "llm" and isinstance(bound.plan, Query))
        ) and (fr := ask_exclusion_scope(t.state, bound.plan, self.cat)) is not None:
            return self._ask_recognized(t, fr)  # an exclusion with two scopes (ISSUE-061): asked, options by the engine
        return self._finish_plan(t, bound)

    @staticmethod
    def _long_tail(question: str, notes: list[str]) -> str:
        """«Cola larga» is the catalog's `long_tail_k` (clients with Revenue below it): the question names that criterion and
        the answer says where the number comes from (ISSUE-095). No parameter, no rewrite."""
        from app.agents.consulta.v4.ingress.longtail import read_long_tail
        from app.config_store import effective as CS

        try:
            read = read_long_tail(question, CS.param("long_tail_k"))
        except KeyError:
            return question
        if read is None:
            return question
        notes.append(read[1])
        return read[0]

    # ------------------------------------------------------------ «mi bloque» / «mis clientes» (ISSUE-065)
    def _own_block(
        self, question: str, ctx: dict[str, Any], state: ConversationState
    ) -> tuple[str, ConversationState, tuple[tuple[str, ...], str] | None]:
        """The possessive is the user's block (decisión del controller 2026-11-04). One block in the user store: it is applied (the
        question is re-read naming it). None or several: ONE question «¿De qué bloque?» with the blocks as options; the pick
        is kept in the conversation state. Returns (the question to read, the state, (options, the user's words) to ask)."""
        named = self.cat.named_set(BLOCK_SET)
        members = tuple(getattr(named, "members", ()) or ())
        p = state.pending
        if p is not None and p.slot == OWN_BLOCK and p.question:  # the answer to «¿De qué bloque?»
            pick = self._own_block_pick(question, ctx, p)
            if pick is None:
                return question, state, None  # not an answer: an ordinary turn (a pending question is dropped by any turn)
            ctx[OWN_APPLIED] = pick
            return rewrite_mine(p.question, pick), state.model_copy(update={"pending": None, "own_block": pick}), None
        if not says_mine(question) or (block_named(question, members) and not owns_block(question, members)):
            return question, state, None
        if (own := declared_block(question, members)) is not None and owns_block(question, members):
            # hold-out MENU: the question says which block is «mi bloque» («NS: cómo va mi bloque»): never ask it again
            return drop_possessive(question), state.model_copy(update={"own_block": own}), None
        mine = [str(b).upper() for b in (ctx.get(USER_BLOCKS) or ())]
        block = mine[0] if len(mine) == 1 else state.own_block if state.own_block and (not mine or state.own_block in mine) else None
        if block is None:
            return question, state, (tuple(mine) or members, question)
        ctx[OWN_APPLIED] = block
        return rewrite_mine(question, block), state.model_copy(update={"own_block": block}), None

    def _own_block_pick(self, question: str, ctx: dict[str, Any], p: PendingClarification) -> str | None:
        ids = [o[0] for o in p.options]
        cid = ctx.get(CHOICE_KEY)
        if cid in ids:
            return str(cid)
        words = {w.casefold() for w in re.findall(r"[\w&]+", question)}
        named = [i for i in ids if i.casefold() in words]
        if len(named) == 1:
            return named[0]
        by_ordinal = match_pending(question, ConversationState.new("-").model_copy(update={"pending": p}))
        return next((i for i, q in p.options if q == by_ordinal), None) if by_ordinal is not None else None

    def _ask_own_block(self, t: Turn, blocks: tuple[str, ...], original: str) -> AskResult:
        t.path, t.own_question = "recognizer", original
        opts = tuple(
            PA.ClarifyOption(
                b, f"El bloque {b}",
                Query(steps=(Step(id="s1", output="valor", measures=(MeasureSpec(key="Revenue"),),
                                  perimeter=PSet(name=BLOCK_SET, member=b)),)),
            )
            for b in blocks
        )  # fmt: skip
        ta = PA.clarify_answer("perimeter", opts, question="¿De qué bloque?", rule="CL-1", limit=len(opts))
        ta = dataclasses.replace(ta, slot=OWN_BLOCK)
        q = _clarify_query("perimeter")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    # ------------------------------------------------------------ «ese cliente» with no data focus (ISSUE-078)
    def _entity_ref(
        self, question: str, ctx: dict[str, Any], state: ConversationState
    ) -> tuple[str, ConversationState, tuple[str, str, tuple[str, ...]] | None]:
        """«¿Y ese cliente en Sales?» / «ese bloque» / «esa Sub-CG» when the conversation has no data focus: the entity was
        never named, so ONE short question («¿De qué cliente?») with, at most, clients the earlier turns SHOWED (never
        invented). The user's reply is read inside the held question («ese cliente» -> «X»; «ese bloque» -> «el bloque X»), so the rest of it is
        answered for that entity. Returns (the question to read, the state, (kind, the user's words, options) to ask)."""
        p = state.pending
        if p is not None and p.slot == ENTITY_REF and p.question:  # the reply to «¿De qué cliente?»
            reply = str(ctx.get(CHOICE_KEY) or "").strip() if ctx.get(CHOICE_KEY) in [o[0] for o in p.options] else ""
            if not reply and 0 < len(question.split()) <= 5 and "?" not in question:
                reply = question.strip()
            m = RX_ENTITY_REF.search(p.question)
            if not reply or m is None:
                return question, state, None  # not an answer: an ordinary turn
            kind = _REF_KINDS[PT.norm(m.group("kind")).replace(" ", "").replace("-", "")]
            rewritten = RX_ENTITY_REF.sub(reply if kind == "cliente" else f"el {kind} {reply}", p.question, count=1)
            return rewritten, state.model_copy(update={"pending": None}), None
        m = RX_ENTITY_REF.search(question)
        if m is None or state.focus is not None:
            return question, state, None
        kind = _REF_KINDS[PT.norm(m.group("kind")).replace(" ", "").replace("-", "")]
        shown = tuple(dict.fromkeys(k for r in state.results if CLIENT_DIM in r.group_dims for row in r.rows for k in row if k))
        return question, state, (kind, question, shown[:5] if kind == "cliente" else ())

    def _ask_entity_ref(self, t: Turn, kind: str, original: str, shown: tuple[str, ...]) -> AskResult:
        t.path, t.own_question = "recognizer", original
        opts = tuple(
            PA.ClarifyOption(
                c, c, Query(steps=(Step(id="s1", output="valor", measures=(MeasureSpec(key="Revenue"),),
                                        perimeter=PFilter(dim=CLIENT_DIM, values=(c,))),))
            )
            for c in shown
        )  # fmt: skip
        ta = PA.clarify_answer("perimeter", opts, question=f"¿De qué {kind}?", rule="CL-1", limit=5)
        ta = dataclasses.replace(ta, slot=ENTITY_REF)
        q = _clarify_query("perimeter")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    # ------------------------------------------------------------ «¿a quién le pido cuentas?» with no data focus (ISSUE-089)
    @staticmethod
    def _owners_reply(question: str, state: ConversationState) -> tuple[str, ConversationState]:
        """The reply to «¿De qué perímetro?» is read inside the held question: «NS» -> «¿a quién le pido cuentas de NS?»,
        «el Sub-CG LS» -> «¿a quién le pido cuentas del Sub-CG LS?»; any other turn is an ordinary one."""
        p = state.pending
        if p is None or p.slot != OWNERS_PERIMETER or not p.question:
            return question, state
        reply = question.strip().strip("¿?.").strip()
        if not reply or len(reply.split()) > 6 or "?" in question:
            return question, state
        ref = re.sub(r"^el\s+", "del ", reply, flags=re.I) if re.match(r"el\s", reply, re.I) else (
            re.sub(r"^(la|los|las)\s+", lambda m: f"de {m.group(1)} ", reply, flags=re.I)
            if re.match(r"(la|los|las)\s", reply, re.I) else f"de {reply}"
        )
        asked = _ASKS_ACCOUNTS.search(PT.norm(p.question)) is not None
        rewritten = f"¿a quién le pido cuentas {ref}?" if asked else f"¿quién lleva {ref.removeprefix('de ')}?"
        return rewritten, state.model_copy(update={"pending": None})

    def _ask_owners_perimeter(self, t: Turn) -> AskResult:
        t.path, t.own_question = "recognizer", t.question
        ta = PA.clarify_answer("perimeter", (), question=OWNERS_ASK, rule="CL-1", limit=0)
        ta = dataclasses.replace(ta, slot=OWNERS_PERIMETER)
        q = _clarify_query("perimeter")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    def _say_own_block(self, res: AskResult, ctx: dict[str, Any]) -> None:
        """«En tu bloque NS» in the FIRST line of an answer that applied the user's block (not only in the footer)."""
        block = ctx.get(OWN_APPLIED)
        if block and res.answer_md and res.meta.get("outcome") in ("verified", "verified_with_assumption", "honest_no"):
            res.answer_md = f"En tu bloque {block}.\n\n{res.answer_md}"

    # ------------------------------------------------------------ before the LLM
    def _pending_choice(self, t: Turn) -> BoundTurn | None:
        """A click on an option (`context.choice`) or words that pick one («la segunda»): the stored plan, no LLM."""
        p = t.state.pending
        if p is None:
            return None
        q = None
        cid = t.context.get(CHOICE_KEY)
        if cid:
            q = next((o[1] for o in p.options if o[0] == cid), None)
        if q is None and (named := self._pending_named(t)) is not None:
            return named
        if q is None:
            q = match_pending(t.question, t.state)
        if q is None:
            return None
        t.path = "pending"
        # «la segunda» picks the option: the ordinal is consumed by the choice, not left unused by the plan (VC-03)
        t.consumed |= {m.id for m in t.table.mentions if m.type in ("ordinal", "anaphora", "filler")}
        return BoundTurn(plan=canonical(q))

    def _pending_named(self, t: Turn) -> BoundTurn | None:
        """«Me refiero al cluster Industrial Equipment» after «¿a cuál te refieres?» whose options do not include it: the
        reply NAMES another entity, so it is neither one of the options nor a word match on them (cset K60#2). The question
        asked was about a perimeter: the first option's figure, over the entity the user named (never a guess among options)."""
        p, table = t.state.pending, t.table
        if p is None or p.slot != "reading" or len(p.options) < 2:
            return None
        ents = [m for m in table.mentions if m.type in ("dim_value", "client", "block") and not m.weak]
        axes = [m for m in table.mentions if m.type == "axis"]
        rest = [m for m in table.mentions if m not in ents and m not in axes and m.type not in ("filler", "anaphora")]
        if len(ents) != 1 or len(axes) > 1 or rest or table.numbers or table.unknown:
            return None
        m = ents[0]
        by_axis = [r for r in m.candidates if axes and axes[0].candidates and r.binding.dim == axes[0].candidates[0].binding.dim]
        pick = by_axis[0] if len(by_axis) == 1 else next((r for r in m.candidates if r.id == m.default_reading), None)
        if pick is None or pick.binding.kind != "filter":
            return None
        offered = {(a.dim, tuple(a.values)) for _id, o in p.options for _p, a, _s in walk(o) if isinstance(a, PFilter)}
        if (pick.binding.dim, tuple(pick.binding.values)) in offered:
            return None  # one of the options: the ordinary pick
        base = shown_step(p.options[0][1])
        q = Query(steps=(base.model_copy(update={"perimeter": PMention(id=m.id, reading=pick.id)}),))
        t.consumed |= {x.id for x in axes}
        try:
            b = bind(q, table, self.cat, self._ctx(t, q), check=False)
        except BindError:
            return None
        t.path = "pending"
        return b

    def _direct(self, t: Turn) -> BoundTurn | AskResult | None:
        """Deterministic paths (design §4.5): bare follow-up, definition / meta, unknown entity, vague question, patch."""
        lex, table, state, cat = self.lexicon(), t.table, t.state, self.cat
        focus = state.focus
        if (b := self._why_of_headline(t)) is not None:  # «¿y por qué?» right after «¿cómo vamos?»
            t.path = "recognizer"
            return b
        if (w := self._why_of_meta(t)) is not None:  # «¿por qué?» / «¿es normal?» right after alerts / reconciliation / owners
            t.path = "recognizer"
            return w
        if focus is None and is_bare_follow_up(t.question):
            t.path = "recognizer"
            ta = PA.bare_follow_up_answer(BARE_FOLLOW_UP, PA.output_options(cat))
            q = _clarify_query("output")
            return self._finish_text(t, q, ta, BoundTurn(plan=q))
        if state.pending is not None and state.pending.slot == UNRESOLVED:
            t.path = "recognizer"  # a clarification the user tried to answer and failed: ask it again, never guess the focus
            opts = tuple(PA.ClarifyOption(i, describe(q, cat).capitalize(), q) for i, q in state.pending.options)
            ta = PA.clarify_answer("perimeter", opts, question=UNRESOLVED_NOTE, rule="CL-1")
            q = _clarify_query("perimeter")
            return self._finish_text(t, q, ta, BoundTurn(plan=q))
        with t.tb.stage("resolve"):
            rec = recognize(t.nq, table, lex, state)
        if rec is None or rec.recognizer != "no_source":  # D-AMBIG 2: «sin fuente» (HN-1/HN-2) wins over the name's dimensions
            if (ask_dim := self._name_in_many_dimensions(t)) is not None:  # D-AMBIG: a name in several dimensions
                return ask_dim
        # RC-1 (design 20): with a data focus the follow-up recogniser is consulted BEFORE the first-turn recognisers that
        # read the question alone (CL-3 superlative, meta): «dame solo el top 3» is a follow-up of the ranking in force, not
        # a measure-less superlative; a meta cue loses only to a follow-up that reads the SAME words as a patch.
        fr = None
        if focus is not None:
            pq = PatchQuestion(_strip_chatter(t.nq.text), table.mentions, table.numbers)
            fr = recognize_followup(pq, state, cat, blocks=self._block_lookup())
            if fr is not None:
                t.extra_provenance = fr.provenance
                t.consumed |= fr.consumed
        if rec is not None and fr is not None and rec.recognizer in _YIELDS_TO_FOLLOWUP:
            rec = None
        if (  # hold-out NOCTX: «¿de dónde salen los números?» points at no figure: the book the close comes from
            rec is not None
            and rec.meta_source == "provenance"
            and not state.results
            and RX_THE_DATA.search(t.nq.folded) is not None
        ):
            rec = rec.model_copy(update={"meta_source": "load"})
        if rec is not None and rec.meta_source == "provenance" and not state.results:
            t.path = (
                "recognizer"  # «¿de dónde sale esa cifra?» with no earlier answer: there is nothing to trace
            )
            ta = PA.bare_follow_up_answer(BARE_FOLLOW_UP, PA.output_options(cat))
            q = _clarify_query("output")
            return self._finish_text(t, q, ta, BoundTurn(plan=q))
        if rec is not None and rec.output == "aclarar" and rec.slot == OWNERS_PERIMETER:
            return self._ask_owners_perimeter(t)
        if (rec is None or rec.recognizer == "headline") and fr is None and (ia := self._industry_ask(t)) is not None:
            return ia  # D-INDUSTRIA (controller 2026-11-05): «industria» alone asks which of the three it is
        if rec is not None:
            b = self._bind_recognition(t, rec)
            if b is not None:
                t.path = "recognizer"
                return b
        if focus is None and (b := self._after_no_source(t)) is not None:
            t.path = "recognizer"
            return b
        if (u := self._doubtful_name(t)) is not None:  # «el portal» is not PORTUGAL: a doubtful fuzzy hit is asked, never applied
            return self._ask_entity_confirm(t, u)
        unknowns = PR.unknown_items(table)
        if unknowns and any(u.hint in ("client", "entity", "compound", "term") for u in unknowns):
            t.path = "recognizer"
            ta = PA.unknown_entity_answer(unknowns)
            q = Query(
                steps=(
                    Step(
                        id="s1",
                        output="sin_fuente",
                        no_source=NoSource(reason="entity", mention=SYNTH_MENTION),
                    ),
                )
            )
            return self._finish_text(t, q, ta, BoundTurn(plan=q), synthetic_unknown=True)
        pend = state.pending
        if (  # CL-8: a clarification was already asked; a reply that picks nothing gets the default, never the same question
            pend is not None
            and focus is None  # with a data focus «suma?» / «cuales?» is a follow-up for the translator, not a reply
            and PR.is_vague(table)
            and PR.cl8_one_clarification(pending_slot=pend.slot, picked=False)
        ):
            t.path, t.rule = "recognizer", "CL-8"
            lens = PA.lens_from(t.context, state.lens_context)
            q = PA.overview_query(cat, PLens(lens=lens) if lens else None)  # type: ignore[arg-type]
            note = line("assumption.lens", lente=lens) if lens else line("assumption.overview")
            return BoundTurn(plan=canonical(q), assumptions=(note,))
        if focus is None and rec is None and _orphan_conjunction(t):  # «y los que más por encima?» as the first turn: nothing to continue (S081)
            t.path = "recognizer"
            ta = PA.bare_follow_up_answer(BARE_FOLLOW_UP, PA.output_options(cat))
            q = _clarify_query("output")
            return self._finish_text(t, q, ta, BoundTurn(plan=q))
        if focus is None and _is_vague(table) and not PR.unread_content(t.nq, table):  # content nobody read -> translator
            t.path = "recognizer"
            lens = PA.lens_from(t.context, state.lens_context)
            if lens and POL.clarify().get("overview_with_lens", True):
                q = PA.overview_query(cat, PLens(lens=lens))  # type: ignore[arg-type]
                note = line("assumption.lens", lente=lens)
                return BoundTurn(plan=canonical(q), assumptions=(note,))
            ta = PA.clarify_answer("output", PA.output_options(cat))
            q = _clarify_query("output")
            return self._finish_text(t, q, ta, BoundTurn(plan=q))
        if focus is not None:
            if fr is not None and (fr.clarify or fr.ask):  # «¿y su bloque?» with several blocks: ONE question, the blocks as options
                return self._ask_recognized(t, fr)
            if fr is not None:
                if fr.shown_sum is not None:  # the headline says «Suma de … de los N … mostrados»: no «Sumo las N filas» line
                    t.shown_sum = fr.shown_sum
                else:
                    t.notes.extend(fr.assumptions)
                try:
                    fctx = self._ctx(t, fr.plan)
                    if isinstance(fr.plan, Query):  # WP-B: a follow-up Query re-uses the focus's perimeters (QV-06)
                        fctx = dataclasses.replace(
                            fctx, provenance=frozenset(fctx.provenance or ()) | _state_provenance(t.state)
                        )
                    b = bind(fr.plan, table, cat, fctx, check=False)
                except BindError:
                    return None
                t.path = "recognizer"
                if fr.note_es and not isinstance(b.plan, Patch) and shown_step(b.plan).output == "aclarar":
                    ta = PA.clarify_answer("output", PA.output_options(cat), question=fr.note_es.rstrip("."))
                    return self._finish_text(t, b.plan, ta, b)  # §6.4: nothing to go back to
                return b
        return None

    def _name_in_many_dimensions(self, t: Turn) -> AskResult | None:
        """D-AMBIG (decisión del controller 2026-11-05; ISSUE-134, generalises ISSUE-096): a name the reader resolves in MORE THAN ONE
        dimension (a Sub-CG that is also a client, a Cluster that is also an MM-Cluster, a client that is also a Sub-Ind…) ASKS
        «¿«X» como Sub-CG o como cliente?», each reading an option the engine computes, UNLESS the question or the conversation
        already fixes the dimension (`resolve.dimensions.fixed_by_context`: a dimension word beside the name, the dimension of the
        focus, Mid Market said for an MM-Cluster, the user's own block). The rule reads the mention table, not a list of pairs; it
        runs BEFORE the translator, so no seed or example of the translator moves. A pending question is never asked again."""
        if t.state.pending is not None:
            return None
        focus = t.state.focus.query if t.state.focus is not None else None
        hit = name_to_ask(t.table, t.nq.text, self.cat, focus=focus, own_block=bool(t.context.get(OWN_APPLIED)))
        if hit is None:
            return None
        m, comp = hit
        lex = self.lexicon()
        comp = narrow_by_clarifier(m, t.nq.text, comp, lex)  # D-AMBIG 2: «IE (industrial equipment)» names its own reading
        comp = narrow_by_sibling(m, t.table, t.nq.text, comp)  # «Spain frente a Portugal»: both are countries (ISSUE-160)
        if len(comp) == 1:
            self._read_as(t, m, comp[0][1])
            return None
        metrics = [x.first.binding for x in t.table.mentions if x.type == "metric" and not x.weak and x.first.binding.key]
        keys = tuple(dict.fromkeys(b.key for b in metrics if b.key and self.cat.measure_kind(b.key) is not None))
        key = keys[0] if keys else POL.clarify().get("default_measure", "Revenue")
        plan = any(x.type == "vs_cue" and x.first.binding.key == "plan" and not x.weak for x in t.table.mentions)
        ms = (MeasureSpec(key=key), *((MeasureSpec(key=key, vs=Vs(base="plan", form="abs")),) if plan else ()))  # type: ignore[arg-type]
        limit = min(len(comp), 5)
        usual = usual_reading(comp)
        if usual is not None:  # D-AMBIG 2: the usual reading ANSWERS and is declared, the others one click away (`alternatives`)
            if self._readings_differ(t, ranked(comp)[:_COMPARE_READINGS], ms):
                note = declared_note(comp, usual, lex)
            else:  # same figures: the note stays minimal
                others = " y el ".join(reading_phrase(d, r, lex) for d, r in ranked(comp)[:_COMPARE_READINGS] if d != usual[0])
                note = f"Leído como {reading_phrase(usual[0], usual[1], lex)}; coincide con el {others}."
            self._read_as(t, m, usual[1], note)
            return None
        if not self._readings_differ(t, comp[:_COMPARE_READINGS], ms):  # no usual reading, same figures: the reading is declared
            dflt = next((c for c in comp if m.default_reading and c[1].id == m.default_reading), comp[0])
            others = [f"{dimension_word(d, lex)} {m.text}" for d, _r in comp[:_COMPARE_READINGS] if d != dflt[0]]
            self._read_as(t, m, dflt[1])  # the plan binds it (a mention without a policy would be asked as «¿a cuál lectura?»)
            t.notes.append(f"Leído como {dimension_word(dflt[0], lex)}; coincide con el {' y el '.join(others)}.")
            return None
        opts = []
        for dim, r in comp[:limit]:
            per = PA.binding_perimeter(r.binding)
            if per is None:
                continue
            word = dimension_word(dim, lex)
            label = r.label if r.type == "dim_value" else f"{word[:1].upper()}{word[1:]}: {r.label}"
            opts.append(
                PA.ClarifyOption(
                    re.sub(r"\W+", "_", f"{dim}:{r.label}").strip("_").lower(), label,
                    Query(steps=(Step(id="s1", output="valor", measures=ms, perimeter=per),)),
                )
            )
        if len(opts) < 2:
            return None
        t.path = "recognizer"
        ta = PA.clarify_answer("reading", tuple(opts), question=question_of(m.text, comp[: len(opts)], lex), rule="CL-1", limit=len(opts))
        q = _clarify_query("reading", m.id)
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    @staticmethod
    def _read_as(t: Turn, m: Mention, r: Reading, note: str | None = None) -> None:
        """The reading the plan binds for the mention `m` (and, when given, the only note it carries instead of «Leo «X» como Y»)."""
        cands = tuple(c.model_copy(update={"note": note}) if note and c.id == r.id else c for c in m.candidates)
        t.table = t.table.model_copy(update={"mentions": tuple(
            x.model_copy(update={"default_reading": r.id, "defaulted": True, "candidates": cands}) if x.id == m.id else x
            for x in t.table.mentions
        )})

    def _readings_differ(self, t: Turn, comp: Sequence[tuple[str, Any]], ms: tuple[MeasureSpec, ...]) -> bool:
        """D-AMBIG refined (controller 2026-11-05; ISSUE-134): do the readings of a name give DIFFERENT figures for the measure(s) of
        the question, compared at display precision (2 decimals of the shown unit)? Each reading is the engine's own aggregate over
        its perimeter (one `valor` step, the executor's cache makes it cheap). A failed or non-comparable run answers True: asked."""
        time_m = next((x for x in t.table.mentions if x.type == "time" and not x.weak), None)
        period = time_m.first.binding.key if time_m is not None else "loaded"
        if period not in ("loaded", "q1"):
            return True  # another period has no data to compare: the reading is asked
        seen: list[tuple[Any, ...]] = []
        try:
            for _dim, r in comp:
                per = PA.binding_perimeter(r.binding)
                if per is None:
                    return True
                q = Query(steps=(Step(id="s1", output="valor", measures=ms, perimeter=per, time=Time(period=period)),))  # type: ignore[arg-type]
                prior = StatePrior([x for x in t.state.results if x.load_id == t.state.load_id], t.state.turn_seq)
                res = Executor(self.repo, self.cat, prior=prior, mention_labels={}, load_id=self.lexicon().load_id).run(
                    compile_query(q, self.cat)
                )
                sr = res.result("s1")
                cells = sr.rows[0].cells if sr.rows else sr.total
                fig = tuple(
                    (k, None if c.value is None else round(c.value * (100 if self.cat.units.get(k.split("|")[0]) in ("ratio", "pp") else 1), 2))
                    for k, c in sorted(cells.items())
                ) if sr.rows or cells else ("sin filas",)
                seen.append(fig)
        except Exception:  # noqa: BLE001 - a comparison that cannot run never hides the question
            return True
        return any(x != seen[0] for x in seen[1:])

    def _doubtful_name(self, t: Turn) -> Unknown | None:
        """A word that only RESEMBLES a name of the close (`resolve.mentions._sure_near`, hold-out FUZZY): asked once. The turn
        that answers that question (the pending slot is open) reads the question as it stands, the word being a plain word."""
        p = t.state.pending
        if p is not None and p.slot == ENTITY_CONFIRM:
            return None
        us = t.table.unknown
        if any(u.hint in ("client", "entity", "compound") for u in us):
            return None  # a name the close does not have is the honest-no (HN-4), which is the stronger statement
        return t.table.doubtful[0] if t.table.doubtful else None

    def _ask_entity_confirm(self, t: Turn, u: Unknown) -> AskResult:
        t.path = "recognizer"
        m = Mention(id=u.id, span=u.span, text=u.text, type=u.readings[0].type, candidates=u.readings)
        opts = PA.reading_options(m)
        names = " o ".join(o.label for o in opts) if opts else u.readings[0].label
        q = f"No reconozco «{u.text}» como un nombre del cierre. ¿Te refieres a {names}? Si no, dime el nombre tal como aparece en el cierre."
        ta = PA.clarify_answer("reading", opts, question=q, rule="CL-1")
        ta = dataclasses.replace(ta, slot=ENTITY_CONFIRM)
        cq = _clarify_query("perimeter")
        return self._finish_text(t, cq, ta, BoundTurn(plan=cq))

    def _why_of_headline(self, t: Turn) -> BoundTurn | AskResult | None:
        """«¿y por qué?» / «¿de dónde viene el gap?» as the NEXT turn after the four-KPI headline (decisión del controller
        2026-11-04): it explains Revenue by Sub-CG (the default axis, small accounts and not-assigned as their own lines)
        unless the question names another KPI, and says which it explains. CCI% and Missing Rev have no bridge of amounts:
        a plain answer with the two that do. Anything else the question carries goes on to the usual paths."""
        st, table = t.state, t.table
        mf = st.meta_focus
        if mf is None or mf.turn_seq != st.turn_seq or table.unknown or table.numbers:
            return None
        hs = shown_step(mf.query)
        if hs.output != "meta" or hs.meta is None or hs.meta.source != "headline":
            return None
        folded = PT.norm(_strip_chatter(t.nq.text))
        who = RX_WHO_EXPLAINS.match(folded) is not None  # «¿qué clientes la explican?»: the same deviation, by client
        if not (who or PT.RX_WHY.match(folded)) or len(folded.split()) > 9:
            return None
        metrics = [m for m in table.mentions if m.type == "metric" and not m.weak]
        ok_types = ("metric", "output_cue", "vs_cue", "filler", "courtesy", *(("axis", "anaphora") if who else ()))
        if any(m.type not in ok_types and not m.weak for m in table.mentions):
            return None
        if len(metrics) > 1:
            return None
        key = metrics[0].first.binding.key if metrics else "Revenue"
        per = hs.perimeter
        kpi = {"Revenue": "Revenue", "Sales": "Sales"}.get(key or "")

        def by_client(k: str) -> Query:  # one group -> its drivers; several (the whole close, a lens) -> the clients by gap
            ms = (MeasureSpec(key=k, vs=Vs(base="plan", form="abs")),)
            if is_single_group(per):
                return Query(steps=(Step(id="s1", output="drivers", perimeter=per, measures=ms),))
            rq = PA._ranking(ms[0], Axis(kind="dim", name=CLIENT_DIM), "asc")
            return rq.model_copy(update={"steps": tuple(x.model_copy(update={"perimeter": per}) for x in rq.steps)})

        def bridge(k: str) -> Query:
            ms = (MeasureSpec(key=k, vs=Vs(base="plan", form="abs")),)
            return Query(steps=(Step(id="s1", output="puente", perimeter=per, measures=ms,
                                     group_by=(Axis(kind="dim", name="Sub-CG"),)),))  # fmt: skip

        if kpi is None:
            opts = tuple(PA.ClarifyOption(k.lower(), f"La desviación de {k} frente a plan, por Sub-CG", bridge(k)) for k in ("Revenue", "Sales"))
            name = metrics[0].text
            ta = PA.clarify_answer(
                "output", opts, rule="CL-1",
                question=f"{name} no se explica con un desglose de importes por Sub-CG. Puedo explicarte la desviación de Revenue o la de Sales, que sí se descomponen.",
            )  # fmt: skip
            q = _clarify_query("output")
            return self._finish_text(t, q, ta, BoundTurn(plan=q))
        q = by_client(kpi) if who else bridge(kpi)
        t.consumed |= {m.id for m in table.mentions}
        note = (
            f"Explico la desviación de {kpi} frente a plan, por cliente."
            if who and metrics
            else "Explico la desviación de Revenue frente a plan, por cliente; pídeme Sales si quieres la de Sales."
            if who
            else f"Explico {kpi} por Sub-CG, el eje por defecto."
            if metrics
            else "Explico Revenue por Sub-CG, el eje por defecto; pídeme Sales si quieres la desviación de Sales."
        )
        try:
            ctx = self._ctx(t, q)
            ctx = dataclasses.replace(ctx, provenance=frozenset(ctx.provenance or ()) | _state_provenance(t.state))
            b = bind(q, table, self.cat, ctx, check=False)
        except BindError:
            return None
        return b.model_copy(update={"assumptions": (*b.assumptions, note)})

    def _why_of_meta(self, t: Turn) -> BoundTurn | AskResult | None:
        """«¿por qué?» / «¿es normal?» as the NEXT turn after a meta answer that lists things (the alerts, the reconciliation, the
        owners of several items; decisión del controller 2026-11-05, ISSUE-135): it asks «¿Por qué de cuál?» with the items shown as options
        (`meta.why`); one item shown is explained directly. A question that names anything else goes on to the usual paths."""
        from app.agents.consulta.v4.meta import why as W
        from app.agents.consulta.v4.meta.scope import scope_of
        from app.agents.consulta.v4.meta.sources import MetaError, MetaSources

        st, table = t.state, t.table
        mf = st.meta_focus
        if mf is None or mf.turn_seq != st.turn_seq or table.unknown or table.numbers:
            return None
        hs = shown_step(mf.query)
        if hs.output != "meta" or hs.meta is None or hs.meta.source not in W.SOURCES:
            return None
        folded = PT.norm(_strip_chatter(t.nq.text))
        if not (PT.RX_WHY.match(folded) or RX_IS_NORMAL.match(folded)) or len(folded.split()) > 9:
            return None
        if any(m.type not in ("filler", "courtesy", "anaphora", "output_cue") and not m.weak for m in table.mentions):
            return None
        scope = scope_of(hs.perimeter, self.cat)
        if not scope.supported:
            return None
        spec = hs.meta
        try:
            md = MetaSources(self.data).read(
                spec.source, scope, severity=spec.severity, rule=spec.rule, lens=spec.lens, sheet=spec.sheet,
                focus=st.focus.query if st.focus is not None else None, cat=self.cat, limit=hs.limit,
            )  # fmt: skip
        except (MetaError, ValueError):
            return None
        from app.agents.diagnostico.rules import load_rulebook

        opts = W.options_of(
            spec.source, md.items, tuple(r.label for r in md.rows), hs.perimeter,
            single_group=is_single_group(hs.perimeter), known_rules=[r.id for r in load_rulebook().rules],
        )  # fmt: skip
        if not opts:
            return None
        t.consumed |= {m.id for m in table.mentions}
        if len(opts) == 1:
            q = opts[0][2]
            try:
                ctx = self._ctx(t, q)
                ctx = dataclasses.replace(ctx, provenance=frozenset(ctx.provenance or ()) | _state_provenance(t.state))
                return bind(q, table, self.cat, ctx, check=False)
            except BindError:
                return None
        copts = tuple(PA.ClarifyOption(i, label, q) for i, label, q in opts)
        ta = PA.clarify_answer("reading", copts, question=W.QUESTION, rule="CL-1", limit=len(copts))
        cq = _clarify_query("reading")
        return self._finish_text(t, cq, ta, BoundTurn(plan=cq))

    def _no_breakdown_result(self, t: Turn, query: Query, step: Step) -> AskResult:
        """A bridge / drivers / contribution the engine cannot build (no axis, an amount the data does not decompose): a
        plain answer with ways to see where the deviation sits, never the engine's own message as a 503 (decisión del controller
        2026-11-04: «Consulta no disponible: puente: solo importes en k$…» was jargon the user could do nothing with)."""
        per = step.perimeter
        opts = []
        for oid, label, axis in (("sub_cg", "La desviación de Revenue frente a plan por Sub-CG", "Sub-CG"),
                                 ("clientes", "Los clientes con peor Revenue frente a plan", CLIENT_DIM)):  # fmt: skip
            rq = PA._ranking(PA._m("Revenue", ("plan", "abs")), Axis(kind="dim", name=axis), "asc")
            rq = rq.model_copy(update={"steps": tuple(s.model_copy(update={"perimeter": per}) for s in rq.steps)})
            opts.append(PA.ClarifyOption(oid, label, rq))
        ta = PA.clarify_answer(
            "output", tuple(opts), rule="CL-1",
            question="No puedo desglosar esa cifra tal como me la pides. Puedo mostrarte dónde se concentra la desviación:",
        )  # fmt: skip
        q = _clarify_query("output")
        t.tb.trace.errors.append("no_breakdown")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    def _industry_ask(self, t: Turn) -> AskResult | None:
        """D-INDUSTRIA (controller 2026-11-05): «industria» with no field named is NOT read as Sub-CG: it asks between the Industry field,
        the Sub-CG and the industrial group of five Sub-CG. The options (and the group's members) come from the catalog, and each
        answers the measure of the question (Revenue when it names none). Never asked when a field, a value or a perimeter is named."""
        table, nq = t.table, t.nq
        hits = [m for m in _INDUSTRY_WORD.finditer(nq.folded)]
        if not hits or table.unknown:
            return None
        others = [m for m in table.mentions if not m.weak and not _INDUSTRY_WORD.fullmatch(PT.norm(m.text))]  # the word itself may be read as a value
        if any(m.type in ("dim_value", "client", "block", "set", "lens", "axis", "dimension") for m in others):
            return None
        if any(_INDUSTRY_WORD.search(PT.norm(m.text)) for m in others):  # «campo Industry», «industria oficial»: a field is named
            return None
        metrics = {m.first.binding.key for m in table.mentions if m.type == "metric" and not m.weak and m.first.binding.key}
        if len(metrics) > 1:
            return None
        key = next(iter(metrics), None) or POL.clarify().get("default_measure", "Revenue")
        plan = any(m.type == "vs_cue" and m.first.binding.key == "plan" and not m.weak for m in table.mentions)
        ms = (MeasureSpec(key=key), *((MeasureSpec(key=key, vs=Vs(base="plan", form="abs")),) if plan else ()))  # type: ignore[arg-type]
        group = self.cat.named_set("industrial")
        if group is None or "Industry" not in self.cat.dims or "Sub-CG" not in self.cat.dims:
            return None

        def by(dim: str) -> Query:
            return Query(steps=(Step(id="s1", output="ranking", measures=ms, group_by=(Axis(kind="dim", name=dim),),
                                     order={"by": ms[-1], "dir": "desc"}),))  # type: ignore[arg-type] # fmt: skip

        opts = (
            PA.ClarifyOption("industry", "El campo Industry de Book1 (su propio agrupador, distinto del Sub-CG)", by("Industry")),
            PA.ClarifyOption("sub_cg", "El Sub-CG: el grupo de industria del cierre (LS, CGS, TRV, A&D…)", by("Sub-CG")),
            PA.ClarifyOption(
                "industrial", f"Las industriales: el grupo de cinco Sub-CG ({', '.join(group.values)})",
                Query(steps=(Step(id="s1", output="valor", measures=ms, perimeter=PSet(name="industrial")),)),
            ),
        )  # fmt: skip
        t.path = "recognizer"
        ta = PA.clarify_answer(
            "perimeter", opts, question="«Industria» puede ser tres cosas distintas; ¿cuál quieres?", rule="CL-1", limit=3
        )
        q = _clarify_query("perimeter")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    def _ask_recognized(self, t: Turn, fr: Any) -> AskResult:
        t.path = "recognizer"
        opts = tuple(PA.ClarifyOption(i, lab, q) for i, lab, q in fr.clarify)
        spec = shown_step(fr.plan).clarify if isinstance(fr.plan, Query) and fr.ask else None
        slot = spec.slot if spec is not None else "perimeter"
        ta = PA.clarify_answer(slot, opts, question=fr.note_es, rule="CL-1")
        q = _clarify_query(slot, spec.mention if spec is not None else None)
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    def _after_no_source(self, t: Turn) -> BoundTurn | None:
        """«¿Y su revenue de este mes?» right after «¿qué forecast tiene X?» (a `sin_fuente` that named ONE entity): the
        possessive is X, and the figure asked for is an ordinary `valor`. Anything else the question names -> the translator."""
        mf, table = t.state.meta_focus, t.table
        if mf is None or t.state.focus is not None:
            return None
        ms = shown_step(mf.query)
        if ms.output != "sin_fuente" or ms.no_source is None or ms.no_source.reason != "topic" or isinstance(ms.perimeter, PAll):
            return None
        metrics = [m for m in table.mentions if m.type == "metric"]
        rest = [m for m in table.mentions if m.type not in ("metric", "time", "filler")]
        b = metrics[0].first.binding if len(metrics) == 1 and not metrics[0].ambiguous else None
        words = set(PT.norm(_strip_chatter(t.nq.text)).split())
        for m in (*metrics, *(x for x in table.mentions if x.type in ("time", "filler"))):
            words -= set(PT.norm(m.text).split())
        if rest or table.numbers or table.unknown or b is None or b.kind != "measure" or not b.key:
            return None
        if not words & {"su", "sus"} or not words <= _AFTER_NO_SOURCE_WORDS:
            return None
        q = Query(steps=(Step(id="s1", output="valor", perimeter=ms.perimeter,
                              measures=(MeasureSpec(key=b.key, variant=b.variant or "estandar"),)),))  # type: ignore[arg-type] # fmt: skip
        t.consumed |= {m.id for m in table.mentions}
        try:
            ctx = self._ctx(t, q)
            ctx = dataclasses.replace(ctx, provenance=frozenset(ctx.provenance or ()) | _state_provenance(t.state))
            return bind(q, table, self.cat, ctx, check=False)
        except BindError:
            return None

    def _bind_recognition(self, t: Turn, rec: Recognition) -> BoundTurn | None:
        if rec.output == "definicion":
            term = rec.term or ""
            used = set(rec.mentions)
            if any(  # «¿book to bill de book1 es lo mismo que el b2b?»: one term answered, two dropped -> the translator
                m.id not in used and m.type in ("metric", "glossary", "dimension", "client", "set", "block")
                for m in t.table.mentions
                if not m.weak
            ):
                return None
            if rec.terms:  # a difference: every term needs a definition, else the translator decides
                every = (term, *rec.terms)
                if any(PA.definition_answer(x, self.cat, self.lexicon().glossary) is None for x in every):
                    return None
                t.definition_terms = every
            t.consumed |= (
                used  # the plan names the glossary KEY, not a mention id: they are consumed by the definition
            )
            q = Query(steps=(Step(id="s1", output="definicion", definition=DefinitionSpec(term=term)),))
        elif rec.output == "sin_fuente":  # HN-1 / HN-2: the catalog proves it (QV-22)
            ns = NoSource(reason="topic", topic=rec.term) if rec.term else NoSource(reason="period")
            tm = Time(period="other", asked=rec.asked) if not rec.term else Time()
            subject = _one_entity(t.table) if rec.term else None  # the entity asked about stays the subject
            q = Query(steps=(Step(id="s1", output="sin_fuente", no_source=ns, time=tm,
                                  **({"perimeter": PMention(id=subject)} if subject else {})),))  # fmt: skip
        elif rec.output == "acciones":  # the perimeter in force (the focus), else the whole close
            per = PMention(id=rec.mentions[0]) if rec.mentions else _focus_perimeter(t.state)
            if per is None:
                return None  # a focus with more sides than a union holds: the translator reads it
            q = Query(steps=(Step(id="s1", output="acciones", perimeter=per, **({"limit": 3} if rec.slot == "chase" else {})),))  # limit = clients per list
        elif rec.output == "aclarar":  # CL-3: the code asks, the options are built from the catalog
            q = _clarify_query(rec.slot or "metric")
        else:
            t.consumed |= set(rec.consumes)  # a sheet word the meta plan names in `meta.sheet`, not in a mention slot
            per = PMention(id=rec.mentions[0]) if rec.mentions else PAll()
            if rec.meta_source == "headline" and not rec.mentions:  # the lens the portal is in, else the whole close
                lens = PA.lens_from(t.context, t.state.lens_context)
                per = PLens(lens=lens) if lens and lens != "cg-lead" else PAll()  # type: ignore[arg-type]
            if not rec.mentions and rec.slot == "focus":
                per = _focus_perimeter(t.state)
            elif not rec.mentions and rec.slot == "meta_focus":  # «y lo de missing rev» after an alerts answer
                per = _meta_focus_perimeter(t.state)
            if per is None:
                return None
            target = ResultRef(turn=-1, step="last") if rec.meta_source == "provenance" else None
            spec = MetaSpec(
                source=rec.meta_source,
                severity=rec.severity,
                rule=rec.rule,
                sheet=rec.sheet,
                target=target,  # type: ignore[arg-type]
            )
            vs = Vs(base=rec.bases[0], form="abs") if rec.bases else None  # type: ignore[arg-type]
            ms = tuple(
                MeasureSpec(key=k, vs=vs) for k in rec.metrics
            )  # the metric / base cue that names an alert rule
            q = Query(steps=(Step(id="s1", output="meta", meta=spec, perimeter=per, measures=ms),))
        try:
            ctx = self._ctx(t, q)
            if (
                rec.output == "acciones" or rec.slot in {"focus", "meta_focus", "chase"}
            ):  # the perimeter in force is legitimised by the conversation (QV-06)
                ctx = dataclasses.replace(
                    ctx, provenance=frozenset(ctx.provenance or ()) | _state_provenance(t.state)
                )
            return bind(q, t.table, self.cat, ctx, check=False)
        except BindError:
            return None

    def _cached(self, t: Turn) -> BoundTurn | None:
        """T0 (exact question + state) then T1 (delexicalised template); both only ever hold verified plans."""
        if not cache_enabled():
            t.tb.trace.cache.update({"t0": "skip", "t1": "skip"})
            return None
        st, tr = t.state, self.translator
        rows = st.last_result.labels() if st.last_result else ()
        sd = digest({"focus": canonical_json(st.focus.query) if st.focus else None, "rows": list(rows)})
        cd = digest({"lens": PA.lens_from(t.context, st.lens_context), "load": st.load_id})
        t.t0 = T0Key(t.nq.folded, sd, cd, catalog_version(), t.table.lexicon_hash, tr.version)
        t.t1 = T1Key(t.delex.delex, t.delex.signature, catalog_version(), tr.version)
        t.tb.trace.state_digest = sd[:16]
        hit = self.store.get_t0(t.t0)
        t.tb.trace.cache["t0"] = "hit" if hit else "miss"
        if hit is not None:
            t.path, t.from_cache = "cache_t0", True
            return hit
        h1 = self.store.get_t1(t.t1, t.delex.slots)
        t.tb.trace.cache["t1"] = "hit" if h1 else "miss"
        if h1 is not None:
            try:
                b = self._one_row(t, bind(h1.plan, t.table, self.cat, self._ctx(t, h1.plan)))
            except BindError:
                self.store.retire_t1(t.t1, "bind_failed")  # a template that no longer binds is stale
                return None
            t.path, t.from_cache, t.raw_plan = "cache_t1", True, h1.plan
            return b
        return None

    @staticmethod
    def _one_row(t: Turn, b: BoundTurn) -> BoundTurn:
        """After validation (QV-04 only lets `limit` copy a stated count): see `_one_row_superlative`."""
        plan = _one_row_superlative(b.plan, t.nq.folded, bool(t.table.numbers))
        plan = _abs_deviation_order(plan, t.nq.folded)
        plan = abs_order_unless_relative(plan, t.nq.folded)  # «mejores por Sales vs plan»: by the amount unless % is asked (MT-17)
        return b if plan is b.plan else b.model_copy(update={"plan": plan})

    def _conform(self, t: Turn, b: BoundTurn) -> BoundTurn:
        """ISSUE-084: a condition that contradicts the question's threshold phrase is repaired by the engine, not guessed."""
        reads = read_thresholds(t.nq)
        if len(reads) == 1 and reads[0].ambiguous:
            t.range_ask = self._range_options(b.plan, reads[0])
        plan, notes = conform_thresholds(b.plan, reads, self.cat)
        if plan is b.plan:
            return b
        return b.model_copy(update={"plan": plan, "assumptions": (*b.assumptions, *notes)})

    def _range_options(self, plan: Any, read: Any) -> tuple[str, tuple[tuple[str, str, Query], ...]] | None:
        """ISSUE-090 (decisión del controller 2026-11-04): «a menos de X del plan» has no direction, so it is ASKED. Both readings
        are the translated plan conformed by the engine (−X < dev < 0 and −X < dev < X); None when it cannot carry either."""
        plans = []
        for r in (dataclasses.replace(read, ambiguous=False), both_sides(read)):
            p, _n = conform_thresholds(plan, (r,), self.cat)
            if not isinstance(p, Query) or unmatched(p, (r,), self.cat):
                return None
            plans.append(p)
        x = f"{_es(abs(read.value))} {read.unit or ''}".strip()
        ask = f"¿Por debajo del plan en menos de {x}, o a menos de {x} del plan por encima o por debajo?"
        return ask, (("por_debajo", f"Por debajo del plan en menos de {x}", plans[0]),
                     ("ambos_lados", f"A menos de {x} del plan, por encima o por debajo", plans[1]))  # fmt: skip

    def _ask_range(self, t: Turn, ask: str, opts: tuple[tuple[str, str, Query], ...]) -> AskResult:
        t.path = "recognizer"
        ta = PA.clarify_answer(
            "perimeter", tuple(PA.ClarifyOption(i, lab, q) for i, lab, q in opts), question=ask, rule="CL-1"
        )
        q = _clarify_query("perimeter")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    # ------------------------------------------------------------ the LLM
    def _prompt(self, t: Turn) -> tuple[str, str]:
        summary = _translate_prompt.render_state_summary(t.state, self.cat)  # design 20 §5.4
        ex = default_library().retrieve(t.delex.delex, t.delex.signature)
        return build_system_prompt(self.cat), build_user_prompt(t.question, t.delex, t.table, ex, summary)

    def _llm(
        self, t: Turn, repair: Sequence[QVError] = (), forbid: str | None = None, rejected: str | None = None
    ) -> BoundTurn:
        """`rejected` = the plan the engine refused, as text (the repair prompt shows it); `forbid` = its plan hash,
        which `check` refuses to accept again."""
        tb = t.tb
        system, user = self._prompt(t)
        key = replay_key(t.delex.delex, t.delex.signature + ("|retry" if repair else ""))
        if repair:
            previous = rejected or "(plan anterior no disponible)"
            if forbid:
                previous += f"\n(hash del plan rechazado: {forbid})"
            user = build_repair_prompt(user, previous, list(repair))

        def check(p: Any) -> list[QVError]:
            try:
                t.raw_attempts.append(p.model_dump(mode="json"))  # kept for triage even when the turn fails
            except Exception:  # noqa: BLE001 - a diagnostic must never break the turn
                log.warning("consulta v3: could not keep a raw plan for triage", exc_info=True)
            errs = list(validate(p, self.cat, self._ctx(t, p)))
            if not errs and forbid is not None:
                try:
                    if plan_hash(bind(p, t.table, self.cat, self._ctx(t, p), check=False).plan) == forbid:
                        errs = [
                            QVError(
                                "QV-REPAIR",
                                "",
                                "El verificador rechazó este mismo plan: cambia lo que dicen los errores.",
                            )
                        ]
                except BindError as e:  # the later bind reports it; the guard is skipped for THIS plan: say so
                    log.warning("consulta v3: forbid-same-plan guard skipped, plan does not bind: %s", e)
                    tb.trace.errors.append("forbid_guard_skipped: plan does not bind")
            return errs

        with tb.stage("llm"):
            try:
                tr = self.translator.translate(system, user, key=key, check=check)
            except TranslationFailed as e:
                tb.trace.qv_errors = [x.code for x in e.errors]
                tb.trace.errors.extend(triage_lines(e.errors))
                tb.llm_call("translate", model=_model(self.translator), ok=False)
                raise _Failed(e.errors) from e
        model = _model(self.translator)
        if tr.calls:
            res = list(tr.resolved) + [None] * tr.calls
            tb.llm_call(
                "repair" if repair else "translate", model=model, ms=tr.ms, cost_usd=tr.cost_usd or None,
                resolved_model=res[0],
            )
            if tr.calls > 1:
                tb.llm_call("repair", model=model, resolved_model=res[1])
        t.cost += tr.cost_usd
        t.path = "llm"
        t.raw_plan = tr.plan.model_dump(mode="json")
        try:
            return self._one_row(t, self._conform(t, bind(tr.plan, t.table, self.cat, self._ctx(t, tr.plan))))
        except BindError as e:
            if any(x.code == "CL-AMB" for x in e.errors):  # CL-1: an ambiguous mention with no default -> ask
                raise _Ambiguous(e.errors) from e
            raise _Failed(e.errors) from e

    # ------------------------------------------------------------ plan -> answer
    def _finish_plan(self, t: Turn, bound: BoundTurn) -> AskResult:
        if t.range_ask is not None and t.path != "pending":
            return self._ask_range(t, *t.range_ask)
        if isinstance(bound.plan, Query) and (fix := share_fix(bound.plan, self.cat)) is not None:
            if fix.query is None:  # a share of one entity of two equal rank: which one is the whole is asked (ISSUE-094)
                return self._ask_share(t, fix)
            t.share_focus = fix.focus
            t.consumed |= _mentions_named(t.table, fix.consumes)  # the entity is now the axis, not a perimeter atom
            bound = bound.model_copy(update={"plan": fix.query, "assumptions": (*bound.assumptions, fix.note)})
        try:
            first = self._build(t, bound)
        except PlanFault as e:
            return self._after_fault(t, bound, e.errors)
        except _Ambiguous as e:
            return self._ambiguity(t, e.errors)
        if isinstance(first, AskResult):
            return first
        if first.from_cache:  # a verified answer replayed from the answer cache
            return self._conclude(t, first, first.verdict, retried=False)  # type: ignore[arg-type]
        verdict = self._verify_built(
            t, first, attempt=0, from_cache=t.from_cache, describe=lambda q: describe(q, self.cat)
        )
        if verdict.retry is not None and t.path not in ("pending",):
            t.first, t.retried = first, True
            r = verdict.retry
            if r.drop_cache:
                if t.t0:
                    self.store.thumbs_down(t0=t.t0, t1=t.t1, reason="verifier_retry")
            rejected = self._rejected_text(t, first.query)  # BEFORE the retry overwrites `t.raw_plan`
            try:
                with t.tb.stage("retry"):
                    nb = self._llm(
                        t, [QVError(c.split(":")[0], "", c) for c in r.codes], r.forbid_plan_hash, rejected
                    )
                second = self._build(t, nb)
                if isinstance(second, AskResult):
                    return second
                alts = [Alternative(first.query, "first_attempt"), Alternative(second.query, "retry")]
                v2 = self._verify_built(
                    t, second, attempt=1, describe=lambda q: describe(q, self.cat), alternatives=alts
                )
                return self._conclude(t, second, v2, retried=True)
            except LlmUnavailable as e:  # the retry's outage is NOT "unavailable": the first verdict's fallback stands
                self._retry_failed(t, "retry_llm_unavailable", e)
            except (_Failed, PlanFault, TranslationFailed) as e:
                self._retry_failed(t, "retry_failed", e)
        if verdict.retry is not None:  # no retry possible (pending click): same plan, final verdict
            verdict = self._verify_built(t, first, attempt=1, describe=lambda q: describe(q, self.cat))
        return self._conclude(t, first, verdict, retried=t.retried)

    def _ask_share(self, t: Turn, fix: Any) -> AskResult:
        t.path = "recognizer"
        opts = tuple(PA.ClarifyOption(i, lab, q) for i, lab, q in fix.options)
        ta = PA.clarify_answer("perimeter", opts, question="¿Sobre qué total quieres el peso?", rule="CL-1")
        cq = _clarify_query("perimeter")
        return self._finish_text(t, cq, ta, BoundTurn(plan=cq))

    def _retry_failed(self, t: Turn, kind: str, exc: Exception) -> None:
        """The single re-translation did not produce an answer: say why in the log and the trace (the fallback follows)."""
        codes = [x.code for x in getattr(exc, "errors", ())][:8]
        log.warning("consulta v3: %s (trace %s): %s", kind, t.tb.trace.trace_id, exc, exc_info=exc)
        t.tb.trace.errors.append(f"{kind}: {_kind(exc)}: {str(exc)[:120]}")
        if codes:
            t.tb.trace.qv_errors = [*t.tb.trace.qv_errors, *codes][:8]

    def _rejected_text(self, t: Turn, query: Query) -> str:
        """The plan being repaired, as the repair prompt shows it: what the translator emitted (ids only, no figures)
        when there is one, else the engine's own reading of it."""
        if t.raw_plan is not None:
            return json.dumps(t.raw_plan, ensure_ascii=False, sort_keys=True)
        return describe(query, self.cat)

    def _verify(self, t: Turn, vin: VerifyInput, **kw: Any) -> Verdict:
        with t.tb.stage("verify"):
            return verify(vin, **kw)

    def _verify_built(self, t: Turn, b: Built, **kw: Any) -> Verdict:
        """Verify EVERY shown step of the build (§5.5), each with its own doc; the turn's verdict is the first failing
        step's, else the last step's. Each part keeps its verdict for its own annotations."""
        parts = [*b.prior, b]
        for p in parts:
            p.verdict = self._verify(t, p.vin, **kw)
        if self._ranges is not None and self._ranges.unavailable:  # VC-11 could not compare: say so in the trace
            t.tb.trace.ranges_unavailable = sorted(set(self._ranges.unavailable))[:8]
        return next((p.verdict for p in parts if p.verdict.outcome == "failed"), b.verdict)  # type: ignore[return-value]

    def _after_fault(self, t: Turn, bound: BoundTurn, errors: list[QVError]) -> AskResult:
        """A compile / execute fault: the plan's, so ONE re-translation (when an LLM produced the plan), else the fallback."""
        if t.retried or t.path in ("pending", "recognizer"):
            return self._failed_text(t, errors, bound, bound.plan if isinstance(bound.plan, Query) else None)
        t.retried = True
        rejected = (
            self._rejected_text(t, bound.plan) if isinstance(bound.plan, Query) else "(plan que no se pudo ejecutar)"
        )
        try:
            nb = self._llm(t, errors, plan_hash(bound.plan) if isinstance(bound.plan, Query) else None, rejected)
            b = self._build(t, nb)
        except LlmUnavailable as e:
            self._retry_failed(t, "retry_llm_unavailable", e)
            return self._failed_text(t, errors, bound, bound.plan if isinstance(bound.plan, Query) else None)
        except (_Failed, PlanFault, TranslationFailed) as e:  # _Ambiguous is a _Failed
            self._retry_failed(t, "retry_failed", e)
            return self._failed_text(t, errors, bound, bound.plan if isinstance(bound.plan, Query) else None)
        if isinstance(b, AskResult):
            return b
        return self._conclude(
            t, b, self._verify_built(t, b, attempt=1, describe=lambda q: describe(q, self.cat)), retried=True
        )

    def _ambiguity(self, t: Turn, errors: list[QVError]) -> AskResult:
        """CL-1: a mention with several readings and no default -> ONE question with the readings as options."""
        mid = errors[0].path and next(
            (m.id for m in t.table.mentions if m.ambiguous and m.default_reading is None), None
        )
        m = (
            t.table.get(mid)
            if mid
            else next((x for x in t.table.mentions if x.ambiguous and x.default_reading is None), None)
        )
        with_plan = any(x.type == "vs_cue" for x in t.table.mentions)
        opts = PA.reading_options(m, with_plan) if m is not None else ()
        ta = (
            PA.clarify_answer("reading", opts, rule="CL-1")
            if len(opts) >= 2
            else PA.clarify_answer("output", PA.output_options(self.cat))
        )
        q = _clarify_query("reading", m.id if m else None)
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    def _as_asked(self, t: Turn, query: Query) -> Query:
        """`qpl/headline.py`, `separate.py`, `including.py`: the headline KPIs of «¿cómo está X en Y?», both halves of «separa las pequeñas cuentas», the composite of «incluyendo Missing Rev»."""
        asked = self._asked(t)
        named = any(m.type in _MEASURE_CUES and not m.weak for m in t.table.mentions)  # a metric, a vs cue («frente al plan») or a form is a measure asked
        out = headline_measures(query, asked, named_metric=named, default_measure=POL.clarify().get("default_measure", "Revenue"))
        out = separate_small_accounts(out, asked)
        return including_missing_rev(out, asked)

    # ------------------------------------------------------------ build one execution
    def _build(self, t: Turn, bound: BoundTurn) -> Built | AskResult:
        plan = bound.plan
        if isinstance(plan, Refusal):
            rule = POL.LLM_POLICY_TO_RULE[plan.policy]
            msg = POL.refusal_text(rule) or ("", "")
            return self._refuse(t, rule, msg[0], msg[1], plan.policy)
        patch: Patch | None = None
        if isinstance(plan, Patch):
            patch = plan
            base = t.state.focus_for(plan.pop)
            if base is None:
                raise PlanFault([QVError("QV-26", "", "No hay foco al que aplicar el parche.")])
            try:
                query = apply_patch(
                    base.query,
                    plan,
                    state=t.state,
                    atoms=self._bound_atoms(bound, base.query),
                    catalog=self.cat,
                )
            except PatchError as e:
                raise PlanFault([e.error]) from e
        else:
            query = canonical(plan)  # type: ignore[assignment]
        # ISSUE-081: «¿quién cumple mejor?» is decided by the % against the plan on EVERY path (a clicked option: its own words)
        query = lead_by_variation(query, self._asked(t), self.cat)
        query = self._as_asked(t, query)  # what the words state and the translator's plan may have dropped (G06, G12, CT-09)
        query = full_breakdown(query, self._asked(t), self._axis_size)  # a whole split of a small dimension shows every row (ISSUE-170)
        mm_query = mm_cluster_family(query, self.cat, self.lexicon().dim_labels.get("MM-Cluster", ()))  # ISSUE-096
        if mm_query != query:  # the words «cluster» / the Cluster value are now read as the MM-Cluster: still consumed
            t.consumed |= {
                m.id for m in t.table.mentions
                if any(r.binding.dim == "Cluster" for r in m.candidates if not r.fallback) and m.type in ("axis", "dim_value")
            }
            query = mm_query
            bound = bound.model_copy(update={"assumptions": (
                *(a for a in bound.assumptions if "como Cluster" not in a),
                "Dentro de Mid Market leo el cluster como MM-Cluster.",
            )})  # the note «Leo X como Cluster» would now be false
        query, bare = drop_bare_block(query)  # «la cartera Beta»: a block noun with no block is no restriction (ISSUE-161)
        if bare:
            t.consumed |= {
                m.id for m in t.table.mentions
                if m.type == "set" and any(r.binding.name == BLOCK_SET and r.binding.member is None for r in m.candidates)
            }
            bound = bound.model_copy(update={"assumptions": (
                *bound.assumptions, "«Cartera» no nombra un bloque de Responsable: no limito el perímetro a los bloques de Responsable.",
            )})
        query = self._keep_focus_measure(t, query)
        bound_exec = bound if patch is None else bound
        shown_id = query.show[-1] if query.show else query.steps[-1].id
        step = next(s for s in query.steps if s.id == shown_id)
        if len(query.show) > 1:  # ISSUE-047: every shown step is rendered or the plan is refused, never dropped silently
            by_id = {s.id: s for s in query.steps}
            texty = [i for i in query.show if by_id[i].output in _NON_DATA]
            if texty:
                raise PlanFault([QVError(
                    "QV-47", "show",
                    "No se pueden mostrar juntos varios pasos cuando alguno es una respuesta de texto "
                    f"({', '.join(texty)}): mostraría solo uno y perdería el resto.",
                    "Un único paso meta por perímetro, o pasos de datos solos.",
                )])  # fmt: skip
        vctx = self._vctx(t, bound, patch)
        assumptions = self._assumptions(t, bound, query, patch)
        if step.output in _NON_DATA:
            return self._build_text(t, bound, query, step, patch, vctx, assumptions)
        self._presentation_of(t, patch)
        akey = self._answer_key(t, query, assumptions)
        if akey is not None:
            hit = self.store.get_answer(akey)
            if not hit:
                t.tb.trace.cache["answer"] = "miss"
            elif (b := self._from_answer_cache(t, akey, hit, query, bound, patch, assumptions)) is not None:
                t.tb.trace.cache["answer"] = "hit"
                return b
            else:
                t.tb.trace.cache["answer"] = "stale"  # an entry that no longer rebuilds: deleted, recomputed
            self._cache_errors(t)
        return self._build_data(t, bound_exec, query, shown_id, patch, vctx, assumptions)

    @staticmethod
    def _presentation_of(t: Turn, patch: Patch | None) -> None:
        """ADR-0043: the shape asked now, else the one in force when this turn continues the focus (a patch, or a short
        follow-up the translator planned), else the visual policy («auto»)."""
        if t.presentation_asked:
            t.presentation, t.presentation_inherited = t.presentation_asked, False
            return
        kept = coerce_presentation(t.state.presentation)
        follow = t.state.focus is not None and (patch is not None or len(t.question.split()) <= 6)
        t.presentation = kept if follow else "auto"
        t.presentation_inherited = follow and kept != "auto"

    # ------------------------------------------------------------ answer cache (design §4.6, third level)
    def _keep_focus_measure(self, t: Turn, query: Query) -> Query:
        """ISSUE-083: a follow-up planned from scratch that names no metric keeps the measure in focus (Sales), it never
        falls back to the default (Revenue) without saying so. Only when EVERY measure the plan reads is the default one and the
        focus's comparisons exist for the measure in focus; the note says it."""
        st = t.state
        if t.path not in ("llm", "cache_t0", "cache_t1") or st.focus is None or any(m.type == "metric" for m in t.table.mentions):
            return query
        fs = shown_step(st.focus.query)
        default = POL.clarify().get("default_measure", "Revenue")
        if fs.output in _NON_DATA or not fs.measures or fs.measures[0].key == default or not self.cat.has_measure(fs.measures[0].key):
            return query
        key, refs = fs.measures[0].key, []

        def walk_dump(o: Any) -> None:
            if isinstance(o, dict):
                if "key" in o and "variant" in o:
                    refs.append(o)
                for v in o.values():
                    walk_dump(v)
            elif isinstance(o, list):
                for v in o:
                    walk_dump(v)

        dump = query.model_dump(mode="json")
        walk_dump(dump)
        if not refs or any(r["key"] != default for r in refs):
            return query
        if any(r.get("vs") and not self.cat.comparison_target(key, r["vs"]["base"], r["vs"]["form"]) for r in refs):
            return query
        for r in refs:
            r["key"] = key
        t.notes.append(f"Mantengo {key}, la métrica de la conversación.")
        return Query.model_validate(dump)

    def _axis_size(self, ax: Any) -> int | None:
        """How many values the grouping axis has in this load (a block axis: its members); None when unknown."""
        if ax.kind == "set":
            info = self.cat.named_set(ax.name)
            return len(info.members) if info is not None and info.members else None
        if ax.kind == "dim":
            vals = self.lexicon().dim_labels.get(ax.name)
            return len(vals) if vals else None
        return None

    @staticmethod
    def _asked(t: Turn) -> str:
        """The user's words behind the plan: this turn's, or (a clicked option) the ones the open question kept."""
        if t.path == "pending" and t.state.pending is not None:
            return t.state.pending.question or ""
        return t.question

    def _answer_key(self, t: Turn, query: Query, assumptions: Sequence[str]) -> AnswerKey | None:
        """`sha256(plan_hash, load_id, engine, templates, catalog, config and report versions)`; the EXECUTED query and the assumptions the
        text carries are the plan (a query that reads an earlier result depends on the conversation: never cached)."""
        if not cache_enabled() or any(isinstance(n, (ResultRef, PRef)) for _p, n, _s in walk(query)):
            return None
        claims = [
            [c.value, c.unit] for c in claims_of(t.table)
        ]  # the caveat «Tu cifra…» is part of the cached text
        ph = digest(
            {
                "q": plan_hash(query),
                "assumptions": list(assumptions),
                **({"shown_sum": [t.shown_sum[0], list(t.shown_sum[1])]} if t.shown_sum else {}),
                **({"claims": claims} if claims else {}),
                **({"presentation": [t.presentation, t.presentation_inherited]} if t.presentation != "auto" else {}),
            }
        )
        return AnswerKey(
            ph, self.lexicon().load_id, ENGINE_VERSION, load_templates().digest,
            catalog_version(), str(config_version()), self._report_identity(),
        )  # fmt: skip

    def _report_identity(self) -> str:
        """Identity of the reconciliation report the alerts read (a fake data access without one: empty)."""
        fn = getattr(getattr(self.data, "state", None), "report_identity", None)
        return str(fn()) if callable(fn) else ""

    def _from_answer_cache(
        self, t: Turn, akey: AnswerKey, hit: dict[str, Any], query: Query, bound: BoundTurn, patch: Patch | None,
        assumptions: tuple[str, ...],
    ) -> Built | None:  # fmt: skip
        """Rebuild the parts of a verified answer from its stored documents: no execution, no verification (it was final)."""
        try:
            parts: list[Built] = []
            for d in hit["parts"]:
                built = BuiltAnswer.model_validate(d["built"])
                rendered = render_answer(built.doc, labels=built.labels, component_data=built.component_data)
                b = Built(
                    query, bound, patch, built, built.doc, rendered, d["understood"], tuple(d["assumptions"]), None,
                    shown=[ShownResult.model_validate(x) for x in d["shown"]], sid=d["sid"], from_cache=True,
                )  # fmt: skip
                b.verdict = _make(
                    d["outcome"], (), checks=dict(d["checks"]), caveats_to_add=tuple(d["caveats"])
                )
                parts.append(b)
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            # a stale or malformed entry (older document shape) is a miss, never a wrong answer: log it, delete it
            log.warning("consulta v3: answer cache entry %s is stale or corrupt", akey.digest[:12], exc_info=True)
            self.store.delete_answer(akey)
            return None
        main = parts[-1]
        main.prior = parts[:-1]
        t.answer_cached = True
        t.cached_rule = hit.get("rule")
        return main

    def _write_answer(self, t: Turn, b: Built) -> None:
        akey = self._answer_key(t, b.query, b.assumptions)
        if akey is None or t.answer_cached:
            return
        parts = [*b.prior, b]
        if any(
            p.verdict is None or p.verdict.outcome not in ("verified", "verified_with_assumption")
            for p in parts
        ):
            return
        self.store.put_answer(  # absorbs its own faults: a cache write never blocks a verified answer
            akey,
            {"parts": [
                {"built": p.built.model_dump(mode="json"), "understood": p.understood, "sid": p.sid,
                 "assumptions": list(p.assumptions), "shown": [x.model_dump(mode="json") for x in p.shown],
                 "outcome": p.verdict.outcome, "checks": dict(p.verdict.checks),
                 "caveats": list(p.verdict.caveats_to_add)} for p in parts],
             "rule": self._data_rule(t, b.query, b, b.bound)},
        )  # fmt: skip

    def _build_data(
        self, t: Turn, bound: BoundTurn, query: Query, shown_id: str, patch: Patch | None,
        vctx: ValidationContext, assumptions: tuple[str, ...],
    ) -> Built:  # fmt: skip
        tb, cat = t.tb, self.cat
        labels = {m.id: m.label for m in bound.mentions}
        with tb.stage("exec"):
            try:
                ep = compile_query(query, cat)
                prior = StatePrior(
                    [r for r in t.state.results if r.load_id == t.state.load_id], t.state.turn_seq
                )
                ex = Executor(
                    self.repo, cat, prior=prior, mention_labels=labels, load_id=self.lexicon().load_id
                )
                res = ex.run(ep)
            except CompileError as e:
                raise PlanFault([e.as_qv()]) from e
            except ExecError as e:
                raise PlanFault([QVError(e.code, "", e.message, e.hint)]) from e
        for sid, sr in res.steps.items():
            tb.step(sid, requests=res.n_requests, rows=len(sr.rows))
        ids = list(query.show) or [query.steps[-1].id]
        empty = next((i for i in ids if _no_rows(res.result(i))), None)
        if empty is not None:  # an empty perimeter has no figure: a ratio is undefined, an amount is «no hay filas»
            return self._no_rows_result(t, bound, query, res.result(empty))  # type: ignore[return-value]
        parts: list[Built] = []
        with tb.stage("answer"):
            for k, sid in enumerate(ids):
                last = k == len(ids) - 1
                try:
                    parts.append(
                        self._part(t, bound, query, res, sid, patch, vctx, assumptions if last else ())
                    )
                except NotImplementedOutput as e:
                    st = next(x for x in query.steps if x.id == sid)
                    if st.output in ("puente", "drivers", "contribucion"):
                        t.tb.trace.errors.append(f"no_breakdown_reason: {st.output}: {e}")  # which plan the translator wrote (qset2 G18: it was not kept)
                        return self._no_breakdown_result(t, query, st)  # type: ignore[return-value]
                    return self._unavailable_result(t, str(e))  # type: ignore[return-value]
        main = parts[-1]
        main.prior = parts[:-1]
        main.shown = [x for p in parts for x in p.shown]
        return main

    def _no_rows_result(self, t: Turn, bound: BoundTurn, query: Query, sr: StepResult) -> AskResult:
        """A valid perimeter that selects 0 Book1 rows: «{perimetro} no tiene filas en {periodo}.» and no figure
        (distinct from «no tiene actividad» (rows, all measures 0) and from «no tiene {metrica}»)."""
        when = self.data.period_label or "el periodo cargado"
        od = OutputDoc(
            output="sin_fuente",
            headline=Sentence(
                template="caveat.no_rows", slots={"perimetro": sr.compiled.perimeter_text, "periodo": when}
            ),
        )
        ta = PA.TextAnswer(od, "honest_no", "HN-5")
        # Figure-free and decided by the executor's own row count: nothing for the figure checks to read. The QPL has no
        # no_source reason for it yet (a `sin_fuente` would need a catalog topic), so the verdict is built here; the
        # plan stays the data query, so a follow-up patch («sin X») still has its focus.
        understood = f"He entendido: {describe(query, self.cat)}."
        built = build_answer_doc(od, understood=understood, assumptions=())
        rendered = render_answer(built.doc, labels=built.labels, component_data=built.component_data)
        return self._close(t, query, bound, built, rendered, _make("honest_no", ()), understood, (), ta=ta)

    def _part(
        self, t: Turn, bound: BoundTurn, query: Query, res: ExecResult, sid: str, patch: Patch | None,
        vctx: ValidationContext, assumptions: tuple[str, ...],
    ) -> Built:  # fmt: skip
        """ONE shown step: its output, answer document, render and the verifier's input (every shown step gets all)."""
        cat = self.cat
        sr = res.result(sid)
        ss = t.shown_sum if sid == (query.show[-1] if query.show else query.steps[-1].id) else None
        od = build_output(
            sr, OutputContext(cat, res, self.data.period_label, t.question, (_plural(ss[0]), len(ss[1])) if ss else None,
                              t.share_focus)
        )
        od, _used = present(
            od, t.presentation, measures=sr.measures, group_dims=sr.group_dims, rows_shown=len(sr.rows),
            rows_all=sr.matched_total or len(sr.rows), inherited=t.presentation_inherited,
        )  # ADR-0043: the same facts, drawn as asked (or the honest note why not)
        shown_q = query.model_copy(update={"show": (sid,)})
        understood = f"He entendido: {describe(shown_q, cat)}."
        built = build_answer_doc(
            od, understood=understood, assumptions=assumptions, period_label=self.data.period_label,
            footer=_shown_sum_footer(ss, self.data.period_label) if ss and len(ss[1]) > 1 else None,
        )  # fmt: skip
        doc = built.doc
        rendered = render_answer(doc, labels=built.labels, component_data=built.component_data)
        if rendered.dropped:
            t.tb.trace.dropped_components += [f"{sid}.{c}" for c in rendered.dropped]
        vin = VerifyInput(
            plan=shown_q, ctx=vctx, exec=exec_view(res, {sid: od}), doc=doc,
            rendered=Rendered(rendered.answer_md, {c["id"]: c for c in rendered.components}), catalog=cat,
            patch=patch, labels=built.labels, ranges=self.ranges(), claims=claims_of(t.table),
            question="" if t.path == "pending" else t.question, asked=self._asked(t), prior_turns=t.state.turn_seq,
            picked=t.path == "pending",
        )  # fmt: skip
        shown = [_shown(t.state.turn_seq + 1, sr, query, self.lexicon().load_id, od)]
        return Built(
            query,
            bound,
            patch,
            built,
            doc,
            rendered,
            understood,
            assumptions,
            vin,
            res=res,
            shown=shown,
            sid=sid,
        )

    def _build_text(
        self, t: Turn, bound: BoundTurn, query: Query, step: Step, patch: Patch | None,
        vctx: ValidationContext, assumptions: tuple[str, ...],
    ) -> Built | AskResult:  # fmt: skip
        cat, lex = self.cat, self.lexicon()
        if step.output == "sin_fuente":
            mlabel = next(
                (
                    m.key or m.label
                    for m in bound.mentions
                    if m.id == (step.no_source or NoSource(reason="topic")).mention
                ),
                None,
            )
            ta = PA.sin_fuente_answer(
                step,
                cat,
                lex.no_source,
                self.data.period_label,
                cat.refused.get(mlabel or "") if mlabel else None,
            )
        elif step.output == "definicion":
            term = step.definition.term if step.definition else ""
            ta = PA.definition_answer(term, cat, lex.glossary)
            if ta is not None and len(t.definition_terms) > 1:
                ta = PA.definitions_answer(t.definition_terms, cat, lex.glossary) or ta
            if ta is None:
                return self._failed_text(
                    t, [QVError("QV-20", "", f"No hay definición de «{term}» en el catálogo.")]
                )
        elif step.output == "aclarar":
            ta = PA.clarify_for(
                step, t.table, cat, with_plan=any(m.type == "vs_cue" for m in t.table.mentions)
            )
        elif step.output == "acciones":  # the portal's to-do list of the perimeter (Diagnóstico + Mi cartera)
            ta = PA.acciones_answer(
                step, self.data, cat, load_id=lex.load_id, period_label=self.data.period_label
            )
        else:  # meta: the portal's own functions (v3/meta), a figure per fact with its request
            focus = t.state.focus.query if t.state.focus is not None else None
            ta = PA.meta_answer(
                step, self.data, cat, load_id=lex.load_id, period_label=self.data.period_label, focus=focus
            )
        return self._finish_text(t, query, ta, bound, vctx=vctx, assumptions=assumptions)

    # ------------------------------------------------------------ text answers
    def _finish_text(
        self, t: Turn, query: Query, ta: PA.TextAnswer, bound: BoundTurn, *, vctx: ValidationContext | None = None,
        assumptions: tuple[str, ...] = (), synthetic_unknown: bool = False,
    ) -> AskResult:  # fmt: skip
        """Render, verify and close a figure-free answer (honest-no, clarify, definition, meta-unavailable)."""
        cat, tb = self.cat, t.tb
        vctx = vctx or self._vctx(t, bound, None)
        if synthetic_unknown:
            u = PR.unknown_items(t.table)[0]
            mi = dict(vctx.mentions or {})
            mi[SYNTH_MENTION] = MentionInfo(
                SYNTH_MENTION, "client", None, label=u.text, family=CLIENT_DIM, resolution="none"
            )
            vctx = dataclasses.replace(vctx, mentions=mi)
        understood = f"He entendido: {describe(query, cat)}."
        with tb.stage("answer"):
            built = build_answer_doc(ta.od, understood=understood, assumptions=assumptions)
            rendered = render_answer(built.doc, labels=built.labels, component_data=built.component_data)
        if ta.outcome == "unavailable":
            return self._close(
                t, query, bound, built, rendered, unavailable_verdict(), understood, assumptions, ta=ta
            )
        sid = query.steps[-1].id
        view = ExecView(self.lexicon().load_id, (_text_view(sid, ta),))
        vin = VerifyInput(
            plan=query, ctx=vctx, exec=view, doc=built.doc,
            rendered=Rendered(rendered.answer_md, {c["id"]: c for c in rendered.components}), catalog=cat,
            labels=built.labels,
        )  # fmt: skip
        v = self._verify(t, vin, attempt=1, describe=lambda q: describe(q, cat))
        return self._close(t, query, bound, built, rendered, v, understood, assumptions, ta=ta)

    def _unit_choice(self, t: Turn) -> AskResult | None:
        """RF-4 when the question is NOT an operation across currencies but a conversion of one measure over a perimeter
        it names («revenue de X en k€»): the refusal's «dime el perímetro» would ask for what was already said. Both
        figures that exist (the measure in k$, its Restated in k€) are offered as options; each click is an ordinary,
        verified question. Anything else (a sum, no perimeter, two measures, an ambiguous perimeter) stays a refusal."""
        if _CURRENCY_OPERATION.search(t.nq.folded):
            return None
        metrics = [m for m in t.table.mentions if m.type == "metric" and not m.weak]
        pers = [m for m in t.table.mentions if m.type in _PERIMETER_TYPES and m.first.binding.kind != "all"]
        if len(metrics) != 1 or len(pers) != 1 or pers[0].ambiguous and pers[0].default_reading is None:
            return None
        per = PA.binding_perimeter((pers[0].reading(pers[0].default_reading or "") or pers[0].first).binding)
        key = metrics[0].first.binding.key
        if per is None or key is None:
            return None
        ta = PA.unit_choice_answer(key, per, self.cat)
        if ta is None:
            return None
        q = _clarify_query("metric")
        return self._finish_text(t, q, ta, BoundTurn(plan=q))

    def _refuse(self, t: Turn, rule_id: str, message: str, offer: str, policy: str) -> AskResult:
        ta = PA.refusal_answer(rule_id, message, offer)
        built = build_answer_doc(ta.od, understood="", assumptions=())
        rendered = render_answer(built.doc, labels=built.labels, component_data=built.component_data)
        q = _clarify_query("output")
        res = self._close(
            t,
            q,
            BoundTurn(plan=Refusal(policy=_llm_policy(rule_id))),
            built,
            rendered,
            refused_verdict(),
            "",
            (),
            ta=ta,
        )
        res.meta["policy"] = policy
        return res

    def _failed_text(
        self, t: Turn, errors: Sequence[QVError], bound: BoundTurn | None = None, query: Query | None = None
    ) -> AskResult:
        """The translator or the plan failed twice: the honest fallback (§8.6), no figures, no guess. `bound` = the plan
        that was bound and then failed (kept in `meta.plan_json` for triage and the gate)."""
        text = render_fallback(
            "tu pregunta", "no he podido convertirla en una consulta que el motor pueda comprobar", ()
        )
        t.tb.trace.qv_errors = [e.code for e in errors][:8]
        t.tb.trace.errors.extend(triage_lines(errors))
        return self._closing(t, text, [], _failed_verdict(), query, bound, "", ())

    def _unavailable_result(self, t: Turn, why: str) -> AskResult:
        return self._unavailable(t.tb, f"Consulta no disponible: {why}", None, reason=why)

    # ------------------------------------------------------------ conclude / close
    def _conclude(self, t: Turn, b: Built, verdict: Verdict, *, retried: bool) -> AskResult:
        tb = t.tb
        if verdict.outcome == "failed":  # what the verifier hides: kept for the gate, in meta only
            t.hidden_answer_md = "\n\n---\n\n".join(p.rendered.answer_md for p in [*b.prior, b])
        if verdict.outcome == "failed" and verdict.fallback is None:
            return self._failed_text(
                t, [], b.bound, b.query
            )  # defensive: a `failed` verdict never lets the rendered figures out
        if verdict.outcome == "failed" and verdict.fallback is not None:
            fb = verdict.fallback
            text = render_fallback(fb.understood, fb.reason, [o.label for o in fb.options])
            opts = [(o.id, o.label, o.query) for o in fb.options if o.query is not None]
            record_verdict(tb, verdict, retried=retried)
            return self._closing(
                t, text, [], verdict, b.query, b.bound, fb.understood, b.assumptions, opts=opts
            )
        rendered_parts: list[tuple[str, Any]] = []
        built = b.built
        for p in [*b.prior, b]:
            pv = p.verdict or verdict
            doc = with_annotations(p.doc, pv)
            rendered = p.rendered
            if doc is not p.doc:
                with tb.stage("answer"):
                    rendered = render_answer(
                        doc, labels=p.built.labels, component_data=p.built.component_data
                    )
            rendered_parts.append((p.sid, rendered))
            if p is b:
                built = b.built.model_copy(update={"doc": doc})
        rendered = rendered_parts[-1][1] if len(rendered_parts) == 1 else _merge_rendered(rendered_parts)
        return self._close(
            t,
            b.query,
            b.bound,
            built,
            rendered,
            verdict,
            b.understood,
            b.assumptions,
            built_obj=b,
            retried=retried,
        )

    def _close(
        self, t: Turn, query: Query, bound: BoundTurn, built: BuiltAnswer, rendered: Any, verdict: Verdict,
        understood: str, assumptions: Sequence[str], *, ta: PA.TextAnswer | None = None, built_obj: Built | None = None,
        retried: bool | None = None,
    ) -> AskResult:  # fmt: skip
        tb = t.tb
        record_verdict(tb, verdict, retried=retried if retried is not None else t.retried)
        opts = [(o.id, o.label, o.query) for o in ta.options] if ta else []
        components = (
            list(rendered.components)
            if verdict.show_figures or (ta and ta.outcome in ("clarify", "honest_no", "verified"))
            else []
        )
        slot = ta.slot if ta else None
        return self._closing(
            t, rendered.answer_md, components, verdict, query, bound, understood, tuple(assumptions),
            opts=opts, slot=slot, built_obj=built_obj, ta=ta,
        )  # fmt: skip

    def _closing(
        self, t: Turn, answer_md: str, components: list[dict[str, Any]], verdict: Verdict, query: Query | None,
        bound: BoundTurn | None, understood: str, assumptions: Sequence[str], *,
        opts: Sequence[tuple[str, str, Query]] = (), slot: str | None = None, built_obj: Built | None = None,
        ta: PA.TextAnswer | None = None,
    ) -> AskResult:  # fmt: skip
        """State transition, cache writes, trace and the `AskResult` of the turn."""
        tb, outcome = t.tb, verdict.outcome
        new_state = self._transition(t, verdict, query, bound, built_obj, opts, slot)
        try:  # an already verified answer goes out even if a cache write fails
            self._write_caches(t, verdict, bound)
            if built_obj is not None and verdict.outcome in ("verified", "verified_with_assumption"):
                self._write_answer(t, built_obj)
        except Exception as e:  # noqa: BLE001 - the store absorbs backend faults; this catches the rest (serialising the doc)
            log.warning("consulta v3: cache write failed (trace %s)", tb.trace.trace_id, exc_info=True)
            tb.trace.errors.append(f"cache_write @ {_where(e)}: {type(e).__name__}")
            tb.trace.cache["write"] = "error"
        self._cache_errors(t)
        ph = plan_hash(bound.plan) if bound is not None else None
        tb.trace.plan_hash = ph
        if query is not None:
            tb.trace.plan_outputs = [s.output for s in query.steps]
        tb.trace.path = t.path or "llm"
        tb.set_answer(answer_md, components)
        trace = tb.build()
        charts = [c for c in components if c.get("type") == "chart"]
        meta: dict[str, Any] = {
            "plan_json": bound.model_dump(mode="json") if bound is not None else None,
            "state_json": new_state.to_json(),
            "plan_hash": ph,
            "outcome": outcome,
            "trace_id": trace.trace_id,
            "understood": understood or None,
            "assumptions": list(assumptions),
            "clarify_options": [{"id": i, "label": lab} for i, lab, _q in opts] or None,
            "verifier": {"outcome": outcome, "checks": dict(verdict.checks), "bug": verdict.bug},
            "timings": dict(trace.t),
            "cost_usd": trace.cost_usd,
            "path": trace.path,
            "t": dict(trace.t),
            "non_answer": outcome in _NO_FIGURES,
            "llm_calls": trace.n_llm_calls,
            "llm_models": trace.resolved_models,  # full model ids the CLI reported (empty: not reported / no LLM)
            "rule": ta.rule if ta else (t.rule or self._data_rule(t, query, built_obj, bound)),
            # the policy rule behind the answer: a text answer's own (HN-n / CL-n / RF-n), else the one a figure carries
        }
        if outcome == "failed" and t.hidden_answer_md and bound is not None:
            meta["hidden_answer_md"] = t.hidden_answer_md
        if outcome == "failed" and t.raw_attempts:
            meta["raw_plans"] = list(
                t.raw_attempts[-4:]
            )  # ids only, no figures: what the translator said (triage)
            tb.trace.plan = {"raw_attempts": meta["raw_plans"]}
        calls = [{"tool": "v3.plan", "args": {"plan": meta["plan_json"]}}] if bound is not None else []
        return AskResult(
            answer_md=answer_md, charts=charts, components=components, tool_calls=calls,
            verified=verdict.verified, meta=meta,
        )  # fmt: skip

    def _data_rule(self, t: Turn, query: Query | None, b: Built | None, bound: BoundTurn | None) -> str | None:
        """`meta["rule"]` of an answer with figures (HN-5, CL-7, CL-6, CL-4): `policy.rules.data_rule` over what ran."""
        if b is None or query is None:
            return None
        if b.from_cache:  # the answer cache keeps the rule with the answer (nothing was executed this turn)
            return t.cached_rule
        try:
            return PR.data_rule(
                query, b.res, table=t.table, patch=isinstance(bound.plan, Patch) if bound else False,
                lens=PA.lens_from(t.context, t.state.lens_context),
            )  # fmt: skip
        except Exception:  # noqa: BLE001 - a label for the gate must never break the answer
            log.warning("consulta v3: data_rule failed (trace %s)", t.tb.trace.trace_id, exc_info=True)
            return None

    def _unavailable(
        self, tb: TraceBuilder, why: str, exc: BaseException | None = None, *, reason: str | None = None
    ) -> AskResult:
        """No answer (LLM or engine down): logged with the trace id and the reason kept in the trace."""
        reason = reason or (f"{_kind(exc)}: {why}" if exc is not None else why)
        log.warning("consulta v3: unavailable (trace %s): %s", tb.trace.trace_id, reason, exc_info=exc)
        tb.trace.errors.append(f"unavailable: {reason[:160]}")
        tb.trace.verdict = unavailable_trace()
        tb.trace.path = tb.trace.path or "llm"
        trace = tb.build()
        return AskResult(
            error=why,
            meta={"outcome": "unavailable", "trace_id": trace.trace_id, "timings": dict(trace.t), "t": dict(trace.t),
                  "path": trace.path, "cost_usd": trace.cost_usd, "non_answer": True},
        )  # fmt: skip

    # ------------------------------------------------------------ state and caches
    def _transition(
        self, t: Turn, verdict: Verdict, query: Query | None, bound: BoundTurn | None, b: Built | None,
        opts: Sequence[tuple[str, str, Query]], slot: str | None,
    ) -> ConversationState:  # fmt: skip
        st = t.state
        outcome = verdict.outcome
        if outcome in ("refused", "unavailable") or query is None or bound is None:
            return st.after_refusal()
        if outcome == "failed":
            nxt = st.after_refusal()
            if not opts and t.path == "pending" and st.pending is not None and st.pending.options:
                # the user answered a clarification and the answer failed: it is still OPEN, so a later follow-up must not
                # silently run on the focus from before the question («¿y el margen?» of the figure they were leaving)
                nxt = nxt.model_copy(update={"pending": PendingClarification(slot=UNRESOLVED, options=st.pending.options)})
            if opts:
                nxt = nxt.model_copy(
                    update={
                        "pending": PendingClarification(
                            slot="fallback", options=tuple((i, q) for i, _l, q in opts), question=t.question
                        )
                    }
                )
            return nxt
        if outcome == "clarify":
            return st.after_clarify(
                PendingClarification(
                    slot=slot or "output", options=tuple((i, q) for i, _l, q in opts),
                    question=t.own_question if slot in (OWN_BLOCK, ENTITY_REF, OWNERS_PERIMETER) else None,
                )
            )
        out = shown_step(query).output
        shown = b.shown if b is not None else []
        assumptions = b.assumptions if b is not None else ()
        if out in DATA_OUTPUTS:
            keep = {"presentation": coerce_presentation(t.presentation)}  # ADR-0043: the shape stays until changed
            if isinstance(bound.plan, Patch):
                return st.after_patch(bound.plan, query, shown=shown, assumptions=assumptions or None).model_copy(update=keep)
            return st.after_data(query, shown=shown, assumptions=assumptions).model_copy(update=keep)
        hs = shown_step(query)
        if hs.output == "meta" and hs.meta is not None and hs.meta.source == "headline":
            # qset2 C06: the headline is also the data focus of its perimeter (Revenue against plan)
            fq = Query(steps=(Step(id="s1", output="valor", perimeter=hs.perimeter,
                                   measures=(MeasureSpec(key="Revenue"), MeasureSpec(key="Revenue", vs=Vs(base="plan", form="abs")))),))  # fmt: skip
            return st.after_headline(query, fq, shown=shown)
        return st.after_meta(query, shown=shown)

    def _write_caches(self, t: Turn, verdict: Verdict, bound: BoundTurn | None) -> None:
        """T0 and T1 only after a verified verdict and only for what the TRANSLATOR (or a cache) produced (§4.6)."""
        if (
            not cache_enabled()
            or bound is None
            or t.t0 is None
            or t.path not in ("llm", "cache_t0", "cache_t1")
        ):
            return
        if verdict.outcome not in ("verified", "verified_with_assumption"):
            return
        self.store.put_t0(t.t0, bound, verdict.outcome)
        if t.raw_plan is not None and t.t1 is not None and not t.retried:
            self.store.observe_t1(
                t.t1, t.delex.slots, t.raw_plan, verdict.outcome,
                user=t.context.get("_user"), blocked=_has_long_unknown(t.table),
            )  # L3: two verifications from two distinct users, never from a question with a long unknown span

    # ------------------------------------------------------------ context helpers
    def _ctx(self, t: Turn, plan: Any = None) -> ValidationContext:
        """The validator's evidence for THIS turn: the table, the state (focus, shown rows) and the guard signal."""
        st, kw = t.state, {}
        pop = plan.get("pop", 0) if isinstance(plan, dict) else getattr(plan, "pop", 0)
        base = st.focus_for(pop) if st.focus else None
        if base is not None:
            kw.update(focus=base.query, focus_atom_types=focus_atom_types(base.query))
        if st.results:
            kw["results"] = st.result_infos()
        atoms = self._table_atoms(t.table, plan, base.query if base else None)
        kw["apply_patch"] = patch_hook(state=st, atoms=atoms, catalog=self.cat)
        ctx = validation_context(t.table, load_id=self.lexicon().load_id, **kw)
        if t.extra_provenance:
            ctx = dataclasses.replace(ctx, provenance=frozenset(ctx.provenance or ()) | t.extra_provenance)
        if isinstance(plan, Query):  # the words policy lets this plan leave unused are not asked of the translator either
            ctx = dataclasses.replace(
                ctx, ignored=ctx.ignored | PR.ignorable_mentions(plan, t.table, self.cat)
            )
        return ctx

    def _vctx(self, t: Turn, bound: BoundTurn, patch: Patch | None) -> ValidationContext:
        """Evidence for the verifier (VC-03/04/10): this turn's mentions, with what a patch carries over marked ignored."""
        ctx = self._ctx(t, bound.plan)
        # numbers were consumed (and their unit checked) at turn level; a bound plan has no `number` ids left (VC-03)
        ignored: set[str] = {n.id for n in t.table.numbers} | t.consumed
        if patch is not None:
            ignored |= {
                m.id
                for m in t.table.mentions
                if m.type in ("ordinal", "anaphora", "back_cue", "vs_cue", "filler")
            }
        ignored |= PR.ignorable_mentions(
            bound.plan, t.table, self.cat
        )  # policy: words / cues that carry no plan slot
        prov = frozenset(ctx.provenance or ()) | _state_provenance(t.state)
        if lens := PA.lens_from(
            t.context, t.state.lens_context
        ):  # the portal's lens is context (CL-2 / D-V3-7)
            prov |= {f"lens:{lens}"}
        return dataclasses.replace(ctx, ignored=frozenset(ignored), provenance=prov)

    def _table_atoms(self, table: MentionTable, plan: Any, focus: Query | None) -> dict[str, BoundAtom]:
        """mention id -> bound perimeter atom (default reading; a `swap` with an explicit reading uses that one)."""
        want: dict[str, str | None] = {}
        ops = plan.get("ops", []) if isinstance(plan, dict) else getattr(plan, "ops", ())
        for op in ops or ():
            if isinstance(op, dict):
                if op.get("op") == "swap":
                    want[op["new"]] = op.get("reading")
            elif isinstance(op, SwapMention):
                want[op.new] = op.reading
        out: dict[str, BoundAtom] = {}
        for m in table.mentions:
            rid = want.get(m.id) or m.default_reading
            r = (m.reading(rid) if rid else None) or m.first
            per = _atom(r.binding) if r.binding.kind in ("filter", "set", "lens", "all") else None  # WP-B: «todo SPP» is an atom
            if per is not None:
                out[m.id] = _bound_atom(per, focus)
        return out

    def _bound_atoms(self, bound: BoundTurn, focus: Query | None) -> dict[str, BoundAtom]:
        return {m.id: _bound_atom(m.perimeter, focus) for m in bound.mentions if m.perimeter is not None}

    def _assumptions(self, t: Turn, bound: BoundTurn, query: Query, patch: Patch | None) -> tuple[str, ...]:
        """«Leo X como Y» notes, a load-change note, and CL-4 («Asumo Revenue») when the question named no metric."""
        out = [*t.notes, *(a for a in bound.assumptions if not _same_reading(a)), *_declared_readings(t.table, query)]
        if patch is None and t.path != "pending":
            step = shown_step(query)
            d = PR.cl4_measure_default(
                named_metric=any(m.type == "metric" for m in t.table.mentions),
                shown_measures=[m.key for m in step.measures],
                non_data=step.output in _NON_DATA,
            )
            if d is not None:
                out.append(line("assumption.measure", medida=d.detail["measure"]))
        return tuple(dict.fromkeys(out))


# ---------------------------------------------------------------- small helpers
RX_IS_NORMAL = re.compile(r"^(?:y\s+)?(?:eso\s+|esto\s+|ello\s+)?(?:es|sera|seria)\s+normal\b")  # «¿es normal?» (folded)
_COMPARE_READINGS = 3  # D-AMBIG: the readings whose figures are compared (the first three, the reader's order)
_SHOWN_NAMES = 8  # the footer of a sum over the rows shown names this many, then «y N más»


def _mentions_named(table: MentionTable, names: Sequence[str]) -> set[str]:
    """The ids of the mentions that read as one of `names` (a filter value, a set or a member): what a repaired plan consumes."""
    want = {n.casefold() for n in names}
    out: set[str] = set()
    for m in table.mentions:
        for r in m.candidates:
            b = r.binding
            have = {str(v).casefold() for v in (*b.values, b.name, b.member) if v}
            if want & have or r.label.casefold() in want:
                out.add(m.id)
                break
    return out


def _plural(dim: str) -> str:
    return POPULATION_WORDS.get(dim, dim)


def _shown_sum_footer(ss: tuple[str, tuple[str, ...]], period_label: str | None) -> str:
    """«*Clientes: A, B, C · Sep FY27 (mes)*»: the rows a sum over the rows shown added up, as the lists display them."""
    names = [fence_label(k) for k in ss[1]]
    shown = ", ".join(names[:_SHOWN_NAMES]) + (f" y {len(names) - _SHOWN_NAMES} más" if len(names) > _SHOWN_NAMES else "")
    scope = shown + (f" · {period_label} (mes)" if period_label else "")
    axis = _plural(ss[0])
    return line("footer.shown_sum", eje=axis[:1].upper() + axis[1:], alcance=scope)


_UI_FENCE_ID = re.compile(r'("id"\s*:\s*")(c\d+)(")')


@dataclass
class _Merged:
    """The render of a multi-step answer: same shape the single-step `RenderedAnswer` exposes to the pipeline."""

    answer_md: str
    components: list[dict[str, Any]]


def _merge_rendered(parts: Sequence[tuple[str, Any]]) -> _Merged:
    """Join the renders of several shown steps (§5.5). Each was built and verified on its own with ids `c1…`, so the
    component ids are prefixed with their step to stay unique: the text is concatenated, never rewritten."""
    mds: list[str] = []
    comps: list[dict[str, Any]] = []
    for sid, r in parts:
        mds.append(
            _UI_FENCE_ID.sub(lambda m, sid=sid: f"{m.group(1)}{sid}.{m.group(2)}{m.group(3)}", r.answer_md)
        )
        comps += [{**c, "id": f"{sid}.{c['id']}"} for c in r.components]
    return _Merged("\n\n---\n\n".join(mds), comps)


class _Failed(Exception):
    def __init__(self, errors: Sequence[QVError]):
        super().__init__("; ".join(e.code for e in errors))
        self.errors = list(errors)


class _Ambiguous(_Failed):
    pass


LONG_UNKNOWN_WORDS = 3  # an unresolved phrase this long is free text, not a name: it never seeds the global T1


def _has_long_unknown(table: MentionTable) -> bool:
    return any(len(u.text.split()) >= LONG_UNKNOWN_WORDS for u in table.unknown)


def _kind(exc: BaseException) -> str:
    """The closed `kind` of an `LlmUnavailable` (timeout, cli_missing, ...), else the exception's class name."""
    return str(getattr(exc, "kind", None) or type(exc).__name__)


def _where(exc: BaseException) -> str:
    """`file:line function` of the innermost frame of an exception: what the trace keeps instead of only its type."""
    tb = exc.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    if tb is None:
        return "?"
    return f"{os.path.basename(tb.tb_frame.f_code.co_filename)}:{tb.tb_lineno} {tb.tb_frame.f_code.co_name}"


def render_fallback_safe() -> str:
    """The internal-error text; a hard-coded sentence when even the renderer is what broke."""
    try:
        return render_fallback(
            "tu pregunta",
            "ha ocurrido un fallo interno al preparar la respuesta; queda registrado para revisarlo",
            (),
        )
    except Exception:  # noqa: BLE001
        log.exception("consulta v3: render_fallback failed")
        return "No he podido preparar esta respuesta: ha ocurrido un fallo interno y queda registrado para revisarlo."


def _mention_stats(table: MentionTable):
    return MentionStats(
        n=len(table.mentions),
        near=sum(1 for m in table.mentions if m.first.match == "near"),
        unknown=len(table.unknown),
        ambiguous=sum(1 for m in table.mentions if m.ambiguous),
    )


def _model(tr: Translator) -> str | None:
    cfg = getattr(tr, "cfg", None)
    return getattr(cfg, "model", None) or getattr(cfg, "deployment", None) or tr.name


# an operation across currencies is refused whole; only a plain conversion («… en k€») is offered as two figures
_CURRENCY_OPERATION = re.compile(
    r"\b(?:suma\w*|sumar|anade\w*|combina\w*|junta\w*|une|unir|mezcla\w*|agrega\w*|resta\w*|restar|compara\w*)\b"
)
_PERIMETER_TYPES = frozenset({"client", "dim_value", "block", "set", "lens"})


# the question is about the data in general («los números», «los datos», «las cifras»), not about a figure shown («esa cifra»)
RX_THE_DATA = re.compile(r"\bde\s+donde\s+(?:salen|vienen|sacas|has\s+sacado)\s+(?:los|las)\s+(?:numeros|datos|cifras|valores|importes)\b")


_CONJUNCTION_LED = re.compile(r"^\s*[¿¡]?\s*y\s+\w")
_READS_NOTHING = frozenset({"filler", "courtesy"})


def _orphan_conjunction(t: Turn) -> bool:
    """«¿y los que más por encima?» with no earlier answer and not one thing read in it (no metric, no entity, no number): it continues something that is
    not there, so the translator can only invent the measure and the axis (qset2 S081: Sub-CG by Revenue, «Asumo Revenue», verified, for what was a
    question about clients). It is asked about, like any bare follow-up."""
    table = t.table
    if not _CONJUNCTION_LED.match(t.nq.folded) or table.numbers or table.unknown or len(t.nq.folded.split()) > 10:
        return False
    return all(m.weak or m.type in _READS_NOTHING for m in table.mentions)


def _is_vague(table: MentionTable) -> bool:
    """CL-2: no measure, no perimeter, no output cue, nothing the question could be about («¿cómo vamos?»)."""
    return PR.is_vague(table)


_YIELDS_TO_FOLLOWUP = frozenset({"superlative", "meta"})
_MEASURE_CUES = frozenset({"metric", "vs_cue", "form_cue", "glossary"})  # what makes a question NOT measure-less (recognizers._MEASURE_TYPES)
_CHATTER = re.compile(
    r"\b(?:en\s+(?:espanol|español|castellano|ingles|inglés|english|spanish)|pls|plz|please|por\s+favor|porfa)\b[\s,]*",
    re.IGNORECASE,
)


def _strip_chatter(text: str) -> str:
    """«en español pls, y dame solo el top 3» -> «y dame solo el top 3»: courtesy and language requests carry no patch."""
    return " ".join(_CHATTER.sub(" ", text).split()) or text


# «el cliente más grande», «la Sub-CG más débil», «el mayor cliente»: a singular article + a superlative asks for ONE row
_ONE_SUPERLATIVE = re.compile(
    r"\b(?:el|la)\s+(?:\w+\s+){0,2}mas\s+(?:grande|importante|pequen[oa]|debil|flojo|fuerte|alto|bajo)\b"
    r"|\b(?:el|la)\s+(?:mayor|mejor|peor|menor|principal)\s+\w+"
)
_NOT_ONE = re.compile(r"\b(?:cada|todos|todas|los|las|top|primeros|primeras)\b")


def _one_row_superlative(plan: Any, folded: str, has_number: bool) -> Any:
    """The translator leaves `limit` empty unless the question states a count, so «¿cuál es el cliente más grande de X?»
    came back as the default five rows and «¿y ese cliente en Sales?» had no unique row to follow (cset K29). A single
    ranking over one axis with no limit, asked with a singular superlative and no count, is the one row."""
    if has_number or not isinstance(plan, Query) or len(plan.steps) != 1:
        return plan
    st = plan.steps[0]
    if st.output != "ranking" or st.limit is not None or len(st.group_by) != 1 or st.sides is not None:
        return plan
    if _ONE_SUPERLATIVE.search(folded) is None or _NOT_ONE.search(folded) is not None:
        return plan
    return plan.model_copy(update={"steps": (st.model_copy(update={"limit": 1}),)})


# «los que más se desvían», «más alejados del plan», «mayor desviación»: the largest deviation in EITHER direction (controller 2026-11-05)
_MOST_DEVIATING = re.compile(
    r"\bmas\s+se\s+(?:desvian|alejan|apartan|separan|distancian)\b|\bse\s+(?:desvian|alejan|apartan|separan)\s+mas\b"
    r"|\bmas\s+(?:desviad|alejad|apartad|separad|distanciad)[oa]s?\b|\b(?:mayor|mayores|maxim[oa]s?)\s+desviacion(?:es)?\b"
    r"|\bmas\s+lejos\s+(?:del|de\s+su)\s+plan\b"
)
# «top N … por desviación de X vs plan»: a ranking BY a deviation. With no word that names a sign it is the same question as «los que más
# se desvían» (golden G04: the translator ordered best-first, the clients ABOVE plan)
_BY_DEVIATION = re.compile(r"\bpor\s+(?:su\s+)?desviacion(?:es)?\b|\bmas\s+desviacion(?:es)?\b")
_NAMES_A_SIGN = re.compile(
    r"\b(?:peor(?:es)?|mejor(?:es)?|menos|menor(?:es)?|negativ\w+|positiv\w+|debajo|encima|flojos?|caidas?|caen|caer|suben|bajan|"
    r"deficit|superavit|ganan|pierden|perdedor\w*|ganador\w*|por\s+detras|por\s+delante)\b"
)


def _abs_deviation_order(plan: Any, folded: str) -> Any:
    """D-DESVIACION (controller 2026-11-05): «los que más se desvían del plan» are the largest |deviation|, above or below, each with its
    sign: a ranking ordered by a deviation (a measure with `vs`) is ordered `abs`, whatever direction the translator chose. The
    ranking headline says «por valor absoluto»."""
    by_deviation = _BY_DEVIATION.search(folded) is not None and _NAMES_A_SIGN.search(folded) is None
    if not isinstance(plan, Query) or (_MOST_DEVIATING.search(folded) is None and not by_deviation):
        return plan
    steps = []
    for st in plan.steps:
        by = st.order.by if st.order is not None else None
        if st.output == "ranking" and by is not None and not isinstance(by, str) and by.vs is not None and st.order.dir != "abs":  # type: ignore[union-attr]
            st = st.model_copy(update={"order": st.order.model_copy(update={"dir": "abs"})})  # type: ignore[union-attr]
        steps.append(st)
    return plan.model_copy(update={"steps": tuple(steps)})


_UNASSIGNED_SUBCG = re.compile(r"\bsin\s+sub\s?-?\s?cg\b|\bsub\s?-?\s?cg\s+(?:sin\s+asignar|no\s+asignad[oa])\b")
_BARE_PLAN = re.compile(r"\bplan\b")
_CARTERA_WORDS = frozenset({"cartera", "carteras", "mi cartera", "mis carteras", "la cartera", "las carteras", "de cartera"})


def _declared_readings(table: MentionTable, query: Query) -> list[str]:
    """controller 2026-11-05: three words that read one way are SAID: «cartera» is the Responsable block («portfolio» is the Portfolio
    field), «% del plan» is the attainment (real / plan) and «cci» alone is the CCI% margin («contract ci» is the k$ amount)."""
    out: list[str] = []
    keys = {m.key for st in query.steps for m in st.measures}
    for m in table.mentions:
        if m.weak:
            continue
        txt, r = PT.norm(m.text), m.first
        if r.type == "set" and r.binding.name == "small_accounts" and _UNASSIGNED_SUBCG.search(txt):
            out.append(f"Leo «{m.text}» como el Sub-CG «0» (las pequeñas cuentas).")
            if "Revenue Plan" in keys and not any(x.type == "metric" and not x.weak for x in table.mentions):
                out.append("Leo «plan» como Revenue Plan; si querías el de Sales, pídelo como «Sales Plan».")
        if r.type == "set" and r.binding.name == "responsable_block" and r.binding.member is None and txt in _CARTERA_WORDS:
            out.append(f"Leo «{m.text}» como el bloque de Responsable (NS, JMP…); el campo Portfolio se pide como «portfolio».")
        elif r.type == "form_cue" and r.binding.key == "attainment" and "% del plan" in txt:
            out.append(f"Leo «{m.text}» como cumplimiento: el real entre el plan, en %.")
        elif r.type == "metric" and txt == "cci" and r.binding.key == "CCI%" and "CCI%" in keys:
            out.append("Leo «cci» como CCI%, el margen (Contract CI / Revenue); el importe en k$ es «Contract CI».")
        elif r.type == "metric" and txt == "contract ci" and r.binding.key == "Contract CI" and "Contract CI" in keys:
            out.append("Leo «Contract CI» como el importe del margen en k$; el margen en % es «CCI%».")
    return out


_INDUSTRY_WORD = re.compile(r"\b(?:industria|industrias|industry|industries)\b")
_AFTER_NO_SOURCE_WORDS = frozenset("y su sus de cuanto cuanta es son tiene tienen va lleva llevan".split())


def _one_entity(table: MentionTable) -> str | None:
    """The id of the ONE client / dimension value / block the question names with a single reading, else None."""
    ents = [m for m in table.mentions if m.type in ("client", "dim_value", "block") and not m.weak]
    return ents[0].id if len(ents) == 1 and not ents[0].ambiguous else None


def _focus_perimeter(state: ConversationState) -> Any:
    """The bound perimeter of the answer in force (what «¿y qué hago con eso?» refers to), or the whole close.

    A `comparar` keeps its perimeters in `sides` and has `perimeter=all` (RC-2): the subject is then the union of its
    sides. A union holds at most 4; a comparison with more is not summarised here (None -> the translator)."""
    if state.focus is None:
        return PAll()
    step = shown_step(state.focus.query)
    if step.sides is None:
        return step.perimeter
    ps = tuple(step.sides.perimeters)
    return PUnion(args=ps) if len(ps) <= 4 else None


def _meta_focus_perimeter(state: ConversationState) -> Any:
    """The perimeter of the meta answer in force («y lo de missing rev» keeps the perimeter of the alerts shown)."""
    return shown_step(state.meta_focus.query).perimeter if state.meta_focus is not None else PAll()


def _clarify_query(slot: str, mention: str | None = None) -> Query:
    return Query(steps=(Step(id="s1", output="aclarar", clarify=ClarifySpec(slot=slot, mention=mention)),))  # type: ignore[arg-type]


def _llm_policy(rule_id: str) -> str:
    return next((k for k, v in POL.LLM_POLICY_TO_RULE.items() if v == rule_id), "out_of_scope")


def _no_rows(sr: StepResult) -> bool:
    """`valor` without axes whose perimeter selects no Book1 row at all (the executor's own row count, signed)."""
    cs = sr.compiled
    return (
        cs.step.output == "valor"
        and not cs.axes
        and not cs.sides
        and sr.provenance is not None
        and sr.provenance.n_rows == 0
        and sr.other_activity is not True  # a separate source with no entry for a perimeter that lives in Book1: a real 0 (S142)
    )


def _text_view(sid: str, ta: PA.TextAnswer) -> StepView:
    return StepView(
        id=sid, output=ta.od.output if ta.od.output in ("sin_fuente", "aclarar", "definicion", "meta", "acciones") else "sin_fuente",
        facts=(), data={}, rows=(), totals={}, rows_total=0, matched_total=None, universe_total=None, excluded=(),
        order_key=None, order_dir=None, no_source_rule=ta.rule if ta.rule and ta.rule.startswith("HN-") else None,
    )  # fmt: skip


_READ_AS = re.compile(r"^Leo «(?P<a>.+)» como (?P<b>.+?)\.?$")


def _same_reading(note: str) -> bool:
    """«Leo «JMP» como JMP.» says nothing: only a note that changes the name is worth the user's line."""
    m = _READ_AS.match(note)
    return bool(m) and m.group("a").casefold() == m.group("b").casefold()


def _state_provenance(state: ConversationState) -> frozenset[str]:
    """Perimeter atoms the conversation itself legitimises (QV-06 / VC-04): the foci's atoms and the dimensions of the rows
    the user was shown (a patch that says «el segundo» scopes to one of them)."""
    keys: set[str] = set()
    foci = [f.query for f in (state.focus, state.meta_focus, *state.stack) if f is not None]
    if state.pending is not None:  # the options the code offered from the user's own words: a click legitimises them
        foci += [q for _id, q in state.pending.options]
    for q in foci:
        # EVERY atom of the focus (FR-4): a `comparar` keeps its perimeters in `sides`, not in `perimeter`, and a patch
        # that only swaps the measure («y en margen?») carries them over untouched.
        for _p, a, _s in walk(q):
            if isinstance(a, PFilter):
                keys |= {f"filter:{a.dim}={v}" for v in a.values}
            elif isinstance(a, PSet):
                keys.add(f"set:{a.name}:{a.member}" if a.member else f"set:{a.name}")
            elif isinstance(a, PLens):
                keys.add(f"lens:{a.lens}")
    for r in state.results:
        keys |= {f"filter:{d}=*" for d in r.group_dims}
        keys.add(f"set:{r.group_dims[0]}") if r.group_dims else None
    return frozenset(keys)


def _bound_atom(per: Any, focus: Query | None) -> BoundAtom:
    leaves = perimeter_atoms(per)
    fam = atom_family(leaves[0]) or ""
    replaces = {f for x in leaves[1:] if (f := atom_family(x))}
    if fam in ("filter:Cluster", "filter:MM-Cluster"):
        replaces |= {"filter:Cluster", "filter:MM-Cluster"} - {fam}
        if fam == "filter:Cluster" and focus is not None:
            replaces.add("filter:Segment")
    return BoundAtom(perimeter=per, family=fam, replaces=frozenset(replaces))


OWNERS_ASK = "El cierre trae códigos de bloque, no nombres de personas. ¿De qué perímetro? (un bloque, un Sub-CG o un cliente)"
ENTITY_CONFIRM = "entity_confirm"  # `PendingClarification.slot` of «¿Te refieres a PORTUGAL?» (hold-out FUZZY, ISSUE-093)
ENTITY_REF = "entity_ref"  # `PendingClarification.slot` of «¿De qué cliente?» (ISSUE-078)
OWN_BLOCK = "own_block"  # `PendingClarification.slot` of «¿De qué bloque?» (ISSUE-065)
USER_BLOCKS = "_user_blocks"  # context key: the blocks of the request's user (set server-side from the user store)
OWN_APPLIED = "_own_applied"  # context key: the block a «mis …» question was resolved to (said in the first line)
UNRESOLVED = "unresolved"  # `PendingClarification.slot` of a clarification whose answer failed
UNRESOLVED_NOTE = (
    "No pude aplicar tu respuesta a la pregunta anterior, así que no sé a qué perímetro te refieres. "
    "¿Cuál de estas lecturas quieres?"
)


def drivers_shown_rows(parts: Sequence[dict[str, Any]]) -> tuple[tuple[str, ...], ...]:
    """The groups a `drivers` answer LISTED, in the order it listed them (the ones that weigh most). The step's own rows are
    the whole universe, alphabetical: «el primero» must be the first one the user read, not the first of that universe."""
    buckets = (SMALL_LABEL, NOT_ASSIGNED_LABEL, "resto")
    return tuple((str(p["label"]),) for p in parts if p["label"] not in buckets)


def _shown(turn_seq: int, sr: StepResult, query: Query, load_id: str, doc: Any = None) -> ShownResult:
    step = next(s for s in query.steps if s.id == sr.step_id)
    od = sr.order_dir if sr.order_dir in ("asc", "desc", "abs") else None
    rows = shown_keys(sr)[:50]
    if step.output == "drivers" and doc is not None and doc.data.get("parts"):
        rows = drivers_shown_rows(doc.data["parts"]) or rows
    return ShownResult(
        turn_seq=turn_seq, step=sr.step_id, output=step.output, group_dims=tuple(sr.group_dims),
        rows=rows, perimeter=step.perimeter, measures=step.measures, load_id=load_id, order_dir=od,
        population=sr.universe_total if step.output == "ranking" and step.condition is None else None,
    )  # fmt: skip


def _failed_verdict() -> Verdict:
    return _make("failed", ())


def unavailable_trace():
    return VerdictTrace(outcome="unavailable")


# ---------------------------------------------------------------- module entry point
_ENGINE: V3Engine | None = None
_ENGINE_LOCK = threading.Lock()


def set_engine(engine: V3Engine | None) -> None:
    """Install (or clear) the process engine: tests and the shadow harness inject their own data and translator."""
    global _ENGINE
    with _ENGINE_LOCK:
        _ENGINE = engine


def get_engine() -> V3Engine:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            from app.agents.consulta.v2.adapter import default_data_access

            writer = None if os.environ.get(TRACE_ENV, "1") == "0" else TraceWriter()
            _ENGINE = V3Engine(default_data_access(), trace_writer=writer)
        return _ENGINE


def answer_v3(
    question: str, context: dict[str, Any] | None = None, history: list[Any] | None = None
) -> AskResult:
    return get_engine().answer(question, context, history)
