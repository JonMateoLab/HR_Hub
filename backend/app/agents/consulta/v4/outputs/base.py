"""Shared machinery of the output constructors (design §5.4): formatting, fact creation, labels, component bodies.

A constructor turns a `StepResult` into an `OutputDoc`: sentences made of template ids + fact ids, the facts with
their provenance, and the bodies of the components the visual policy may choose. It never computes a figure that is
not an exact identity of engine figures (shares, remainders, deltas between two cells) and never writes prose: the
words are in `templates.es.yaml`.

Display rules (design §7.2): es-ES with 2 decimals and the unit always (k$, k€, %, pp, pb, x, meses), explicit sign on
variations, `n/s: <reason>` for a ratio that is not significant, and a ratio is never printed as «0,45» when the
measure is a percentage. `Fact.value` is display-scaled (ratio x100), like `analysis.contracts.Fact`.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.4, §5.7, §7.2
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.agents.consulta.v4.answer.doc import Fact, OutputDoc, Provenance
from app.agents.consulta.v4.compile.compiler import BRIDGE_BASES, CLIENT_DIM
from app.agents.consulta.v4.compile.measures import ResolvedMeasure
from app.agents.consulta.v4.execute.model import Cell, ExecResult, ResultRow, StepProvenance, StepResult
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.diagnostico.engine import fmt_num


class IdentityError(ValueError):
    """A constructor's exact identity does not hold (bridge, composition, contribution): a bug, never shown (VC-06)."""


class NotImplementedOutput(NotImplementedError):
    """An output type whose constructor is not built yet (puente/drivers/contribucion are P3, meta/... are P4)."""


# ---------------------------------------------------------------- formatting
def format_cell(m: ResolvedMeasure, cell: Cell) -> tuple[float | None, str, str]:
    """(display-scaled value, unit shown, display text)."""
    if cell.value is None:
        return None, m.display_unit, f"n/s: {cell.reason or 'sin valor'}"
    v = cell.value
    unit = m.display_unit
    if m.form == "bps":
        shown = round(v * 10000, 2)
    elif m.unit in ("ratio", "pp") and unit in ("%", "pp"):
        shown = round(v * 100, 2)
    else:
        shown = round(v, 2)
    if cell.ns:
        return shown, unit, f"n/s: {cell.reason or 'no significativo'}"
    return shown, unit, _text(shown, unit, m.signed)


def _text(shown: float, unit: str, signed: bool) -> str:
    if unit == "count":
        return fmt_num(shown, 0)
    if unit == "x":  # a multiple (B2B): the plain number, 2 decimals (0,45), never «%» nor «x» (ISSUE-181)
        return fmt_num(shown, 2, signed)
    return f"{fmt_num(shown, 2, signed)} {unit}"


def format_value(value: float, unit: str, *, signed: bool = False) -> tuple[float, str]:
    """Engine value of a DERIVED figure (share, remainder, delta) in an engine unit -> (display value, display text)."""
    if unit == "ratio":
        shown, u = round(value * 100, 2), "%"
    elif unit == "pp":
        shown, u = round(value * 100, 2), "pp"
    elif unit == "count":
        shown, u = float(value), "count"
    elif unit == "months":
        shown, u = round(value, 2), "meses"
    else:
        shown, u = round(value, 2), unit
    return shown, _text(shown, u, signed)


# ---------------------------------------------------------------- facts
def prov(sp: StepProvenance | None, load_id: str, n_rows: int | None = None) -> Provenance:
    if sp is None:
        return Provenance(load_id=load_id, n_rows=n_rows or 0)
    return Provenance(
        load_id=sp.load_id,
        request_hashes=sp.request_hashes,
        term_signs=sp.term_signs,
        row_types=sp.row_types,
        n_rows=sp.n_rows if n_rows is None else n_rows,
    )


class FactBook:
    """Creates facts lazily and memoizes them, so the doc holds exactly what the sentences cite (ids F1, F2, …)."""

    def __init__(self, load_id: str):
        self.load_id = load_id
        self.facts: list[Fact] = []
        self._memo: dict[tuple, Fact] = {}

    def _add(self, key: tuple, **kw: Any) -> Fact:
        if key in self._memo:
            return self._memo[key]
        f = Fact(id=f"F{len(self.facts) + 1}", **kw)
        self.facts.append(f)
        self._memo[key] = f
        return f

    def cell(
        self, res: StepResult, m: ResolvedMeasure, cell: Cell, *, who: str | None, row: ResultRow | None = None,
        sp: StepProvenance | None = None, side: int | None = None,
    ) -> Fact:  # fmt: skip
        value, unit, display = format_cell(m, cell)
        where = who or res.compiled.perimeter_text or "total"
        key = ("cell", res.step_id, m.id, who, None if row is None else row.key, side)
        path = (
            f"{m.label} | por {'/'.join(res.group_dims)} | {who}"
            if row is not None
            else f"{m.label} | {where}"
        )
        n = None if row is None else row.n_rows
        return self._add(
            key,
            label=f"{m.label} · {who}" if who else f"{m.label} · {where}",
            path=path,
            metric=m.label,
            value=value,
            unit=unit,
            display=display,
            provenance=prov(sp or res.provenance, self.load_id, n),
            formula=m.formula,
            flags=("n/s",) if cell.ns or cell.value is None else (),
        )

    def derived(
        self, key: str, label: str, metric: str, value: float | None, unit: str, source: StepResult | None,
        *, signed: bool = False, formula: str, n_rows: int | None = None, display: str | None = None,
        sp: StepProvenance | None = None, unit_label: str | None = None,
    ) -> Fact:  # fmt: skip
        """A figure computed from engine figures (share, remainder, delta, count). `unit` is an ENGINE unit."""
        if value is None:
            shown, text, u = None, display or "n/s", unit
        else:
            shown, text = format_value(value, unit, signed=signed)
            u = unit_label or {"ratio": "%"}.get(unit, unit)
            if unit_label == "x" and unit == "ratio":  # a multiple (B2B threshold): its value IS the figure, shown in x
                shown = round(value, 2)
                text = fmt_num(shown, 2)
        sp = sp or (source.provenance if source else None)
        if unit == "ratio" and unit_label is None:
            metric = "cuota"  # a share is not the measure it is a share OF: the verifier matches `metric` to catalog units (VC-02)
        return self._add(
            ("derived", source.step_id if source else "", key),
            label=label,
            path=f"derivado | {key}",
            metric=metric,
            value=shown,
            unit=u,
            display=display or text,
            provenance=prov(sp, self.load_id, n_rows),
            formula=formula,
            flags=("n/s",) if value is None else (),
        )

    def count(self, key: str, label: str, n: int, source: StepResult, formula: str = "recuento") -> Fact:
        return self.derived(key, label, label, float(n), "count", source, formula=formula)


class Labels:
    """Label ids for the data labels a sentence points at (client names are untrusted data: fenced, never inlined)."""

    def __init__(self) -> None:
        self.map: dict[str, str] = {}
        self._by_text: dict[str, str] = {}

    def add(self, text: str) -> str:
        if text not in self._by_text:
            lid = f"L{len(self._by_text) + 1}"
            self._by_text[text] = lid
            self.map[lid] = text
        return self._by_text[text]


@dataclass
class OutputContext:
    catalog: Catalog
    exec: ExecResult | None = None
    period_label: str | None = None
    question: str = ""  # the user's words: only for a premise a «why» can check (drivers.premise_claim)
    shown_sum: tuple[str, int] | None = None  # a sum over the rows shown: (the axis in the plural, how many rows)
    focus: tuple[str, ...] = ()  # the entity a share is about (ISSUE-094): a composition lists its rows beyond the top 15


def shown_perimeter_text(res: StepResult, cat: Catalog) -> str:
    """The footer label of a list filtered by a condition: it names the rows SHOWN, not the base list they were cut from
    («quédate solo con los negativos» over six clients leaves four: the footer says the four). Only the label changes;
    `compiled.perimeter_text` (trace, provenance, meta) keeps the full perimeter the engine computed over."""
    from app.agents.consulta.v4.compile.perimeter import perimeter_text
    from app.agents.consulta.v4.qpl.schema import PFilter, PIntersect

    cs = res.compiled
    dims = [a.name for a in cs.step.group_by]
    if cs.step.condition is None or len(dims) != 1 or not res.rows or any(len(r.key) != 1 for r in res.rows):
        return cs.perimeter_text
    keys = [r.key[0] for r in res.rows]

    def narrow(p):
        if isinstance(p, PFilter) and p.dim == dims[0] and all(k in p.values for k in keys):
            return p.model_copy(update={"values": tuple(keys)})
        if isinstance(p, PIntersect):
            return p.model_copy(update={"args": tuple(narrow(a) for a in p.args)})
        return p

    return perimeter_text(narrow(cs.step.perimeter), cat)


# ---------------------------------------------------------------- words
POPULATION_WORDS = {CLIENT_DIM: "clientes", "Sub-CG": "Sub-CG", "Cluster": "clusters", "MM-Cluster": "MM-clusters",
                    "Sub-Ind": "Sub-Ind", "Service Group": "Service Groups", "responsable_block": "bloques"}  # fmt: skip


def population_word(res: StepResult) -> str:
    names = [a.name for a in res.compiled.axes]
    if len(names) == 1:
        return POPULATION_WORDS.get(names[0], names[0])
    return "grupos"


def axis_words(res: StepResult) -> str:
    names = [a.name if a.kind == "dim" else a.label for a in res.compiled.axes]
    return " y ".join("cliente" if n == CLIENT_DIM else n for n in names)


def understood_text(res: StepResult, period_label: str | None = None) -> str:
    """Provisional «He entendido: …» from the executed step (the bound-plan version lives in qpl/describe.py)."""
    cs = res.compiled
    ms = ", ".join(m.label for m in cs.measures if m.id in cs.shown) or ", ".join(
        m.label for m in cs.measures
    )
    by = f" por {axis_words(res)}" if cs.axes else ""
    scope = f" de {cs.perimeter_text}" if cs.perimeter_text else ""
    when = f" · {period_label}" if period_label else ""
    return f"He entendido: {ms}{by}{scope}{when}"


def range_of(c: Any) -> tuple[Any, Any] | None:
    """(the lower bound, the upper bound) of an AND of two comparisons of the SAME measure, one `>`/`>=` and one `<`/`<=`."""
    from app.agents.consulta.v4.qpl.schema import And, Cmp

    if not isinstance(c, And) or len(c.args) != 2 or not all(isinstance(a, Cmp) for a in c.args):
        return None
    a, b = c.args
    if a.measure != b.measure:
        return None
    lo = [x for x in (a, b) if x.cmp in (">", ">=")]
    hi = [x for x in (a, b) if x.cmp in ("<", "<=")]
    return (lo[0], hi[0]) if len(lo) == 1 and len(hi) == 1 else None


def condition_text(res: StepResult, facts: FactBook) -> str:
    """The condition in the user's words with its thresholds as facts (so every figure in the text is a fact)."""
    from app.agents.consulta.v4.qpl.schema import And, Cmp, InRef, Not, Or

    cs = res.compiled

    def threshold(c) -> tuple[Any, str]:
        m = next(x for x in cs.measures if x.spec == c.measure)
        t = c.threshold.value if c.threshold.value is not None else 0.0
        unit = c.threshold.unit or m.unit
        f = facts.derived(
            f"umbral|{m.id}|{c.cmp}|{t}", f"Umbral de {m.label}", "umbral", t, unit if unit != "months" else "months",
            res, formula="umbral de la pregunta", display=_threshold_display(m, t, unit),
            unit_label="x" if unit == "ratio" and m.kind == "multiple" and m.form in (None, "abs") else None,
        )  # fmt: skip
        return m, f.display

    def go(c) -> str:
        if isinstance(c, Cmp):
            m, shown = threshold(c)
            sign = {"<": "<", "<=": "≤", ">": ">", ">=": "≥", "==": "=", "!=": "≠"}[c.cmp]
            return f"{m.label} {sign} {shown}"
        if (rng := range_of(c)) is not None:  # «por debajo del plan en menos de X»: said as the range it is (ISSUE-088)
            (m, lo), (_m, hi) = threshold(rng[0]), threshold(rng[1])
            return f"{m.label} entre {lo} y {hi}"
        if isinstance(c, And):
            return " y ".join(go(a) for a in c.args)
        if isinstance(c, Or):
            return " o ".join(go(a) for a in c.args)
        if isinstance(c, Not):
            return f"no ({go(c.arg)})"
        if isinstance(c, InRef):
            return "están en el resultado anterior"
        return "?"

    return (
        go(res.compiled.step.condition) if res.compiled.step.condition is not None else "el criterio pedido"
    )


def _threshold_display(m: ResolvedMeasure, t: float, unit: str) -> str:
    if unit == "months":
        return f"{fmt_num(t, 2)} meses"
    if unit in ("ratio", "pp"):
        if m.kind == "multiple" and m.form in (None, "abs"):
            return fmt_num(t, 2)
        return f"{fmt_num(t * 100, 2)} {'pp' if unit == 'pp' else '%'}"
    return f"{fmt_num(t, 2)} {unit}"


# ---------------------------------------------------------------- the plan / last-year VALUE next to actual and deviation
# Decision of the controller 2026-11-05: an answer against the plan or last year always shows that VALUE. ONE place for it: `valor`, rankings,
# `comparar` and tables all build it here (a derived fact over the engine's `{key} Plan` / `{key} Prior Year` column).
def reference_column(m: ResolvedMeasure) -> str | None:
    """The column that holds the plan / last-year value of a deviation measure, or None: only a base measure (Revenue, Sales,
    Contract CI), in `abs` or `pct` form, and not the Operations variant (its deviation is its own Book1 column, not actual minus
    plan: the value would not reconcile); a margin in pp has no value to show."""
    v = m.spec.vs
    if v is None or m.spec.key not in BRIDGE_BASES or m.spec.variant == "operations" or v.base not in ("plan", "lfy"):
        return None
    if v.form not in ("abs", "pct"):
        return None
    return f"{m.spec.key} Plan" if v.base == "plan" else f"{m.spec.key} Prior Year"


def reference_fact(
    fb: FactBook, res: StepResult, key: str, base: str, sums: dict[str, float | None] | None, *,
    who: str | None = None, n_rows: int | None = None, sp: StepProvenance | None = None,
) -> Fact | None:  # fmt: skip
    """«{key} Plan» (k$) or «{key} Prior Year» (k€, the Restated basis) as a derived fact, from `sums` (the combined base columns of
    the row / side / perimeter). None when the engine did not sum that column."""
    col = f"{key} Plan" if base == "plan" else f"{key} Prior Year"
    value = (sums or {}).get(col)
    if value is None:
        return None
    unit = "k$" if base == "plan" else "k€"
    label = f"{key} · plan" if base == "plan" else f"{key} · año pasado"
    suffix = f"|{who}" if who else ""
    return fb.derived(f"ref|{base}{suffix}", f"{label} · {who}" if who else label, col, value, unit, res, signed=False, formula=col,
                      n_rows=n_rows, sp=sp)  # fmt: skip


def actual_fact(
    fb: FactBook, res: StepResult, key: str, sums: dict[str, float | None] | None, *,
    who: str | None = None, n_rows: int | None = None, sp: StepProvenance | None = None,
) -> Fact | None:  # fmt: skip
    """The actual of a deviation measure that is shown alone (ranked by its deviation): the engine's `{key}` column, k$."""
    value = (sums or {}).get(key)
    if value is None:
        return None
    return fb.derived(f"act|{key}|{who}", f"{key} · {who}" if who else key, key, value, "k$", res, signed=False, formula=key,
                      n_rows=n_rows, sp=sp)  # fmt: skip


@dataclass(frozen=True)
class Ref:
    """One comparison the rows carry: key, base ("plan" | "lfy"), the level measure (or None), and its abs / pct deviations."""

    key: str
    base: str
    level: ResolvedMeasure | None
    abs: ResolvedMeasure | None
    pct: ResolvedMeasure | None

    @property
    def devs(self) -> list[ResolvedMeasure]:
        return [m for m in (self.abs, self.pct) if m is not None]


def references_of(ms: list[ResolvedMeasure]) -> list[Ref]:
    """The plan / last-year comparisons among the shown measures, in order of appearance (one per key and base)."""
    out: list[Ref] = []
    seen: set[tuple[str, str]] = set()
    for m in ms:
        if reference_column(m) is None:
            continue
        k = (m.spec.key, m.spec.vs.base)  # type: ignore[union-attr]
        if k in seen:
            continue
        seen.add(k)
        same = [x for x in ms if x.spec.key == m.spec.key and x.spec.variant == m.spec.variant]
        base = k[1]

        def pick(form: str, same=same, base=base):
            return next((x for x in same if x.spec.vs is not None and x.spec.vs.base == base and x.spec.vs.form == form), None)

        level = next((x for x in same if x.spec.vs is None), None)
        out.append(Ref(k[0], k[1], level, pick("abs"), pick("pct")))
    return out


def row_fact(
    fb: FactBook, res: StepResult, m: ResolvedMeasure, row: ResultRow, who: str | None = None
) -> Fact:
    return fb.cell(res, m, row.cells[m.id], who=who or row.label, row=row)


def finding(kind: str, facts: list[Fact], hint: str, **data: Any):
    from app.analysis.contracts import Finding

    return Finding(id=f"f-{kind}", kind=kind, facts=[f.id for f in facts], text_hint=hint, data=data)  # type: ignore[arg-type]


Builder = Callable[[StepResult, OutputContext], OutputDoc]


def table_body(
    res: StepResult,
    fb: FactBook,
    measures: list[ResolvedMeasure],
    rows: list[ResultRow],
    *,
    total: bool = True,
) -> dict[str, Any]:
    """`ComponentData` of a table: every measure as a column, every cell a fact id (VC-01: the table cannot show a
    number the text does not own)."""
    cols = [{"key": m.id, "label": m.label, "unit": m.display_unit} for m in measures]
    out_rows = []
    for r in rows:
        out_rows.append(
            {
                "label": r.label,
                "path": f"{'/'.join(res.group_dims)} = {r.label}",
                "values": {m.id: row_fact(fb, res, m, r).id for m in measures},
            }
        )
    body: dict[str, Any] = {"columns": cols, "rows": out_rows, "rows_total": res.matched_total or len(rows)}
    if total and res.total:
        body["total"] = {m.id: fb.cell(res, m, res.total[m.id], who=None).id for m in measures}
    return body


def kpi_body(
    res: StepResult, fb: FactBook, ms: list[ResolvedMeasure], cells: dict[str, Cell], who: str | None = None
) -> dict[str, Any]:
    """`ComponentData` of a KPI card: the level measure and its plan / LFY companions."""
    main = next((m for m in ms if m.spec.vs is None), ms[0])
    body: dict[str, Any] = {"label": main.label, "value": fb.cell(res, main, cells[main.id], who=who).id}
    for base, key in (("plan", "vs_plan"), ("lfy", "vs_lfy")):
        pair: dict[str, str | None] = {"abs": None, "pct": None}
        for m in ms:
            if m.spec.key == main.spec.key and m.spec.vs is not None and m.spec.vs.base == base:
                if m.spec.vs.form in ("abs", "pct"):
                    pair[m.spec.vs.form] = fb.cell(res, m, cells[m.id], who=who).id
        if any(pair.values()):
            body[key] = pair
    return body
