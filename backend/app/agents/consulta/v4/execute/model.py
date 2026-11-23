"""Result types of the executor: what a step produced and where every figure came from (design §5.5, §5.7).

`ExecResult` is the executor's only product and the constructors' only input. Figures are always `Cell`s: the engine
value (ratio/pp as fractions, k$/k€ as is), an n/s flag with its reason, never a rounded or formatted number.
Rows keep their `sums` (the combined base columns) so a constructor can recompute an exact identity (a bridge, a
contribution) from the same numbers the cells came from.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.3-§5.7
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.agents.consulta.v4.compile.compiler import CompiledStep

Label = str | None


@dataclass(frozen=True)
class Cell:
    value: float | None
    ns: bool = False  # not significant (kept, flagged: design §5.3 step 2)
    reason: str | None = None  # why: "plan 0: sin %", "base PY 0,50 k€ < 50,00 k€"

    @property
    def usable(self) -> bool:
        return self.value is not None and not self.ns


@dataclass
class ResultRow:
    key: tuple[Label, ...]  # raw labels, one per axis (block: code, measure axis: member label)
    labels: tuple[str, ...]  # display labels (fenced; "0" -> «Pequeñas cuentas (sin cliente)»)
    cells: dict[str, Cell]
    sums: dict[str, float | None]  # combined base columns (signed inclusion-exclusion already applied)
    n_rows: int
    first_row: int = 0
    in_primary: bool = True
    extra: bool = False  # «Fuera de portfolio»: named in a note, not ranked

    @property
    def label(self) -> str:
        return " · ".join(self.labels) if self.labels else ""


@dataclass(frozen=True)
class Exclusion:
    """Groups a post-op left out, with the exact figure of what was left out (evaluated on their combined sums)."""

    kind: str  # small_accounts | not_assigned | population | base | ns | extra_member
    reason: str
    count: int
    labels: tuple[str, ...] = ()
    cells: Mapping[str, Cell] = field(default_factory=dict)
    floor: float | None = None  # kind=base: the materiality floor applied (in `floor_unit`)
    floor_unit: str = "k$"  # currency of that floor: k$ = rank_min_base, k€ = rank_min_base_eur


@dataclass(frozen=True)
class StepProvenance:
    """§5.7: the requests that make a figure (hash, sign of the term, row type) and the Book1 rows behind it."""

    load_id: str
    request_hashes: tuple[str, ...]
    term_signs: tuple[int, ...]
    row_types: tuple[str, ...]
    n_rows: int


@dataclass
class SideResult:
    index: int
    text: str  # perimeter text of this side
    cells: dict[str, Cell]
    sums: dict[str, float | None]
    n_rows: int
    provenance: StepProvenance


@dataclass
class StepResult:
    step_id: str
    output: str
    compiled: CompiledStep
    group_dims: tuple[str, ...]  # one name per axis of the row key
    rows: tuple[ResultRow, ...] = ()  # SHOWN rows (after condition, order, limit)
    matched: tuple[ResultRow, ...] = ()  # every row that meets the condition, ordered (before the limit)
    universe: tuple[ResultRow, ...] = ()  # rows after exclusions, before the condition
    rows_total: int = 0  # groups in the perimeter before exclusions
    matched_total: int = 0
    universe_total: int = 0
    total: dict[str, Cell] = field(default_factory=dict)  # of the whole perimeter (excluded groups included)
    total_sums: dict[str, float | None] = field(default_factory=dict)
    exclusions: tuple[Exclusion, ...] = ()
    excluded_ns: int = 0  # rows that failed a condition only because their ratio is n/s
    zero_display: int = 0  # rows a sign test left out because their amount shows as 0,00 (ISSUE-064)
    sides: tuple[SideResult, ...] = ()
    provenance: StepProvenance | None = None
    order_id: str | None = None  # measure id the rows are ordered by (None: label / appearance)
    order_dir: str | None = None
    limit: int | None = None
    n_rows_total: int = 0
    # valor with every shown level measure at 0 only: does the perimeter carry ANY base measure in the period?
    # True / False from a probe over all P&L base measures; None = not probed or the probe failed (never assume).
    other_activity: bool | None = None

    @property
    def measures(self):
        return self.compiled.measures

    def measure(self, mid: str):
        return next(m for m in self.compiled.measures if m.id == mid)


@dataclass(frozen=True)
class RequestLog:
    hash: str
    family: str
    cached: bool
    groups: int


@dataclass(frozen=True)
class ExecResult:
    """What the pipeline gets back: every step's result (query order), which are shown, and the request log."""

    load_id: str
    steps: Mapping[str, StepResult]
    shown: tuple[str, ...]
    requests: tuple[RequestLog, ...] = ()
    ms: float = 0.0

    def result(self, step_id: str) -> StepResult:
        return self.steps[step_id]

    @property
    def n_requests(self) -> int:
        return len(self.requests)

    @property
    def n_cached(self) -> int:
        return sum(1 for r in self.requests if r.cached)


class ShownLike(Protocol):
    """A result the user was shown in an earlier turn (`state.results[...]`): keys of the SHOWN rows, in order."""

    step: str
    group_dims: tuple[str, ...]
    rows: Sequence[tuple[Label, ...]]
    load_id: str


class PriorResults(Protocol):
    def get(self, turn: int, step: str) -> ShownLike | None:
        """`turn` is the offset (-1 = previous turn); `step` an id or "last"."""
        ...


@dataclass
class StaticPrior:
    """Dict-backed `PriorResults` for tests and for a pipeline that already holds the state's results."""

    by_turn: dict[int, dict[str, ShownLike]] = field(default_factory=dict)

    def get(self, turn: int, step: str) -> ShownLike | None:
        steps = self.by_turn.get(turn)
        if not steps:
            return None
        if step == "last":
            return list(steps.values())[-1]
        return steps.get(step)


@dataclass(frozen=True)
class Shown:
    """Minimal concrete `ShownLike`."""

    step: str
    group_dims: tuple[str, ...]
    rows: tuple[tuple[Label, ...], ...]
    load_id: str


@dataclass(frozen=True)
class StatePrior:
    """`PriorResults` over `ConversationState.results` (state/model.py `ShownResult`: duck-typed, no import).

    `turn` is the offset the plan uses (-1 = the previous turn). A `ShownResult` carries the `turn_seq` it was shown
    in; the state's `turn_seq` is the number of turns already done, so the turn being answered is `turn_seq + 1`.
    """

    results: Sequence[ShownLike]  # each also has `.turn_seq`
    turn_seq: int

    def get(self, turn: int, step: str) -> ShownLike | None:
        target = self.turn_seq + 1 + turn
        same = [r for r in self.results if getattr(r, "turn_seq", None) == target]
        if step == "last":
            return same[-1] if same else None
        return next((r for r in same if r.step == step), None)


def shown_keys(res: StepResult) -> tuple[tuple[Label, ...], ...]:
    """The keys of the rows the user was SHOWN, in display order: what `ShownResult.rows` stores (raw labels)."""
    return tuple(tuple(r.key) for r in res.rows)
