"""Executor: ExecPlan -> ExecResult (design §5.5-§5.7).

Steps form a DAG (QV-19: references only point backwards) and run in topological waves; the steps of one wave are
independent and go to a small thread pool (SQLite allows concurrent readers). Every aggregate request goes through
`FinancialsRepository.aggregate` and through a per-process LRU keyed `(load_id, request hash)`: the same request in
two steps, two terms or two turns of one load is computed once. Nothing else is cached here (design §5.6).

Assembling a step is the inclusion-exclusion of §5.2 made concrete: for each group key, `Σ sign · sums` over the
requests of the signed normal form, per row-type family; counts (`_n_rows`) combine with the same signs, and a group
is a member only if its combined count is > 0. KPIs and derived measures are evaluated AFTER that, on the combined
sums (K-013). Provenance (§5.7) is the list of requests that made the figures: hash, sign, row type.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §5.2, §5.5-§5.7; ADR-0024
"""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

from app.agents.consulta import catalog as C
from app.agents.consulta.v4.compile.compiler import (
    PRIMARY_ROW_TYPE,
    CompiledStep,
    ExecPlan,
    RequestSpec,
    compile_step,
    request_hash,
    step_refs,
)
from app.agents.consulta.v4.compile.errors import ExecError
from app.agents.consulta.v4.compile.measures import _leaf_columns, evaluator
from app.agents.consulta.v4.compile.perimeter import (
    OUT_OF_PORTFOLIO,
    SUB_IND,
    RefRows,
    block_member_label,
    fold,
)
from app.agents.consulta.v4.execute import postops
from app.agents.consulta.v4.execute.model import (
    Cell,
    ExecResult,
    Label,
    PriorResults,
    RequestLog,
    ResultRow,
    SideResult,
    StepProvenance,
    StepResult,
)
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import ResultRef
from app.engine.kpis import BASE_MEASURES
from app.repo.parquet import RepositoryError
from app.semantic.errors import SemanticError
from app.semantic.request import AggregateRequest

log = logging.getLogger(__name__)


def _snap(v: float | None) -> float | None:
    return v if v is None else (0.0 if abs(v) < 1e-9 else v)


_UNSET = object()  # a column no row has contributed to yet (distinct from None = undefined)

CACHE_SIZE = 512
MAX_WORKERS = 4
BLOCK_AXIS = "responsable_block"
SEPARATE_SOURCE = "Missing Revenues"  # the one measure family that lives in its own sheet, not in the P&L rows (S142)
ROWS_PAGE = 1000  # `repo.rows` page size (the repository's own cap)
ROWS_MAX_PAGES = 200  # 200k rows: a real close is ~13k; past this the count is refused, not truncated


class RequestCache:
    """LRU of aggregate results keyed `(load_id, request hash)`; a new load never sees an old entry (§5.6)."""

    def __init__(self, size: int = CACHE_SIZE):
        self.size = size
        self._d: OrderedDict[tuple[str, str], list[dict[str, Any]]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple[str, str]) -> list[dict[str, Any]] | None:
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                return self._d[key]
        return None

    def put(self, key: tuple[str, str], rows: list[dict[str, Any]]) -> None:
        with self._lock:
            self._d[key] = rows
            self._d.move_to_end(key)
            while len(self._d) > self.size:
                self._d.popitem(last=False)

    def __len__(self) -> int:
        return len(self._d)


# ---------------------------------------------------------------- references between steps / turns
class _Refs:
    """Resolves `ResultRef`s against this turn's finished steps, then against the previous turns' shown results."""

    def __init__(
        self,
        done: Mapping[str, StepResult],
        order: list[str],
        prior: PriorResults | None,
        load_id: str,
        mention_labels: Mapping[str, str],
    ):
        self.done, self.order, self.prior = done, order, prior
        self.load_id, self.mention_labels = load_id, mention_labels

    def _pick(self, keys: list[tuple[Label, ...]], labels: list[str], ref: ResultRef, shown: list) -> list:
        sel = ref.select
        if sel == "all":
            return keys
        if not shown:
            raise ExecError("CP-02", "La referencia apunta a un resultado sin filas.")
        if sel == "first":
            return [shown[0]]
        if sel == "last":
            return [shown[-1]]
        if sel == "nth":
            n = ref.n or 1
            if n > len(shown):
                raise ExecError("CP-02", f"No hay una fila {n}: el resultado mostró {len(shown)}.")
            return [shown[n - 1]]
        if sel == "named":
            want = self.mention_labels.get(ref.mention or "")
            hit = [r for r in shown if want is not None and want.casefold() in [str(x).casefold() for x in r]]
            if not hit:
                raise ExecError("CP-02", "No encuentro ese elemento entre las filas mostradas.")
            return hit[:1]
        raise ExecError("CP-02", f"select={sel!r} necesita el valor de la medida.")  # worst/best: see rows()

    def rows(self, ref: ResultRef, current: str) -> RefRows:
        if ref.turn == 0:
            sid = ref.step
            if sid == "last":
                idx = self.order.index(current)
                if idx == 0:
                    raise ExecError("CP-02", "No hay un paso anterior al que referirse.")
                sid = self.order[idx - 1]
            res = self.done.get(sid)
            if res is None:
                raise ExecError("CP-02", f"El paso {sid} no se ha ejecutado todavía.")
            dims = tuple(a.name for a in res.compiled.axes)
            # `all`: a condition defines a SET (every row that met it, even past the list cap); a plain ranking defines
            # a LIST (what the user saw: «de esos»). first/last/nth/worst/best always read the shown rows.
            whole = res.matched if res.compiled.step.condition is not None else res.rows
            pool = list(whole if ref.select == "all" else res.rows)
            if ref.select in ("worst", "best"):
                m = res.compiled.shown[0] if res.compiled.shown else None
                usable = [r for r in pool if m and r.cells[m].usable]
                if not usable:
                    raise ExecError("CP-02", "No hay filas con valor para elegir la peor o la mejor.")
                pick = min if ref.select == "worst" else max
                pool = [pick(usable, key=lambda r: r.cells[m].value)]
            elif ref.select != "all":
                keys = self._pick([r.key for r in pool], [r.label for r in pool], ref, [r.key for r in pool])
                pool = [next(r for r in pool if r.key == k) for k in keys]
            return _to_refrows(dims, [r.key for r in pool], res.compiled)
        if self.prior is None:
            raise ExecError("CP-02", "No hay resultados de turnos anteriores.")
        shown = self.prior.get(ref.turn, ref.step)
        if shown is None:
            raise ExecError("CP-02", "El resultado al que te refieres ya no está disponible.")
        if shown.load_id != self.load_id:
            raise ExecError("CP-02", "La carga ha cambiado: el resultado anterior ya no es válido (§6.6).")
        rows = [tuple(k) for k in shown.rows]
        if ref.select in ("worst", "best"):
            raise ExecError(
                "CP-02", "worst/best necesitan los valores; el estado solo guarda las claves mostradas."
            )
        keys = self._pick(rows, [" · ".join(str(x) for x in r) for r in rows], ref, rows)
        return RefRows(tuple(shown.group_dims), tuple(keys))


def _to_refrows(dims: tuple[str, ...], keys: list[tuple[Label, ...]], cs: CompiledStep) -> RefRows:
    """Group keys -> dimension filters. A block key becomes its Sub-Ind set; a measure-axis key has no filter."""
    if any(a.kind == "member" for a in cs.axes):
        raise ExecError("CP-02", "Un eje de medida no se puede usar como perímetro.")
    if len(dims) == 1 and cs.axes[0].kind == "block":
        by = {}
        info = None
        # block code -> Sub-Ind values, from the catalog set the axis was built from
        from app.agents.consulta.v4.qpl.catalog import load_catalog  # noqa: PLC0415

        info = load_catalog().named_set(cs.axes[0].name)
        assert info is not None
        by = dict(info.sub_inds)
        subs = [s for k in keys for s in by.get(str(k[0]), ())]
        return RefRows((SUB_IND,), tuple((s,) for s in subs))
    if any(a.kind == "block" for a in cs.axes):
        raise ExecError("CP-02", "Un bloque combinado con otro eje no se puede usar como perímetro.")
    return RefRows(dims, tuple(keys))


# ---------------------------------------------------------------- executor
class Executor:
    def __init__(
        self,
        repo: Any,
        catalog: Catalog,
        *,
        cache: RequestCache | None = None,
        prior: PriorResults | None = None,
        params: postops.Params | None = None,
        mention_labels: Mapping[str, str] | None = None,
        max_workers: int = MAX_WORKERS,
        load_id: str | None = None,
    ):
        self.repo, self.cat = repo, catalog
        self.cache = cache if cache is not None else RequestCache()
        self.prior = prior
        self.params = params or postops.load_params()
        self.mention_labels = dict(mention_labels or {})
        self.max_workers = max_workers
        lid = load_id or repo.current_load_id()
        if not lid:
            raise ExecError("EX-01", "No hay ninguna carga disponible.")
        self.load_id = lid
        self._evaluate = evaluator(catalog)
        self._log: list[RequestLog] = []
        self._log_lock = threading.Lock()

    def _eval(self, m, sums):
        """Value of a measure on the sums of a group; undefined (None) inputs give an undefined value, never 0."""
        if any(sums.get(c, 0.0) is None for c in _leaf_columns(m.target, self.cat)):
            return None, True
        return self._evaluate(m, sums)

    # ------------------------------------------------------------ public
    def run(self, plan: ExecPlan) -> ExecResult:
        t0 = time.perf_counter()
        order = [s.step_id for s in plan.steps]
        done: dict[str, StepResult] = {}
        pending = {s.step_id: s for s in plan.steps}
        refs = _Refs(done, order, self.prior, self.load_id, self.mention_labels)
        while pending:
            wave = [s for s in pending.values() if all(d in done for d in s.depends_on)]
            if not wave:
                raise ExecError("QV-19", "Referencias cíclicas entre pasos.")
            wave.sort(key=lambda s: order.index(s.step_id))
            if len(wave) > 1 and self.max_workers > 1:
                with ThreadPoolExecutor(max_workers=min(self.max_workers, len(wave))) as pool:
                    results = list(pool.map(lambda s: self._run_step(s, refs, order), wave))
            else:
                results = [self._run_step(s, refs, order) for s in wave]
            for s, r in zip(wave, results, strict=True):
                done[s.step_id] = r
                del pending[s.step_id]
        steps = {sid: done[sid] for sid in order}
        return ExecResult(
            self.load_id, steps, plan.shown, tuple(self._log), (time.perf_counter() - t0) * 1000.0
        )

    # ------------------------------------------------------------ one step
    def _run_step(self, cs: CompiledStep, refs: _Refs, order: list[str]) -> StepResult:
        if cs.deferred:
            previous = order[: order.index(cs.step_id)]
            cs = compile_step(cs.step, self.cat, lambda ref: refs.rows(ref, cs.step_id), previous=previous)
        fetched = [self._fetch(spec) for spec in cs.requests]
        member = None
        if step_refs(cs.step)[1]:
            member = self._membership(cs, refs)
        if cs.sides:
            return self._run_sides(cs, fetched)
        res = self._run_groups(cs, fetched, member)
        if cs.step.output == "conteo" and cs.step.population == "rows":
            return self._rows_population(cs, res)
        return res

    def _fetch(self, spec: RequestSpec) -> list[dict[str, Any]]:
        key = (self.load_id, spec.hash)
        rows = self.cache.get(key)
        cached = rows is not None
        if rows is None:
            try:
                rows = self.repo.aggregate(replace(spec.request, load_id=self.load_id))
            except (
                RepositoryError
            ) as e:  # unknown / missing load; a KeyError/IndexError here is OUR bug and propagates
                log.warning("repository cannot read load %s (%s)", self.load_id, spec.family, exc_info=True)
                raise ExecError("EX-02", f"El repositorio no puede leer la carga: {e}") from e
            except SemanticError as e:  # a guardrail of ADR-0024 -> a QplError for the repair path
                raise ExecError("QV-10", f"La capa semántica rechaza la petición: {e}") from e
            self.cache.put(key, rows)
        with self._log_lock:
            self._log.append(RequestLog(spec.hash, spec.family, cached, len(rows)))
        return rows

    # ------------------------------------------------------------ population: rows
    def _rows_population(self, cs: CompiledStep, res: StepResult) -> StepResult:
        """`conteo` of ROWS: the Book1 rows of the primary row type in the perimeter (`universe_total`) and, of those, the
        rows that carry an amount in the measure asked (`matched_total`: not blank and not 0). Both are counts of rows of
        the repository (never a count of groups), combined with the same signs as every other figure, so a row that falls
        in two terms of a union is counted once (inclusion-exclusion over row counts)."""
        sums_cols = self._amount_columns(cs)
        with_amount = 0
        for spec in cs.requests:
            if spec.family != cs.primary_family:
                continue
            with_amount += spec.sign * self._count_amount_rows(spec, sums_cols)
        total = res.n_rows_total
        with_amount = max(0, with_amount)
        if with_amount > total:  # an identity of the counts: a bug here must never reach the answer
            raise ExecError("EX-02", f"Hay más filas con importe ({with_amount}) que filas ({total}).")
        return replace(
            res,
            rows=(),
            matched=(),
            universe=(),
            rows_total=0,
            matched_total=with_amount,
            universe_total=total,
        )

    def _amount_columns(self, cs: CompiledStep) -> tuple[str, ...]:
        """Book1 columns of the first measure asked, in the row type being counted: «has an amount» reads them."""
        m = next(x for x in cs.measures if x.id in cs.shown)
        cols = [c for rt, cs_ in m.families if rt == cs.primary_family for c in cs_]
        if not cols:
            raise ExecError("EX-02", f"{m.label} no tiene columnas en el tipo de fila {cs.primary_family}.")
        return tuple(cols)

    def _count_amount_rows(self, spec: RequestSpec, cols: tuple[str, ...]) -> int:
        key = (self.load_id, spec.hash + "|amount:" + ",".join(cols))
        hit = self.cache.get(key)
        cached = hit is not None
        if hit is None:
            n, page = 0, 0
            while True:
                try:
                    out = self.repo.rows(
                        replace(spec.request, load_id=self.load_id, measures=cols, group_by=()),
                        page,
                        ROWS_PAGE,
                    )
                except RepositoryError as e:
                    log.warning("repository cannot page rows of load %s", self.load_id, exc_info=True)
                    raise ExecError("EX-02", f"El repositorio no puede leer la carga: {e}") from e
                except SemanticError as e:
                    raise ExecError("QV-10", f"La capa semántica rechaza la petición: {e}") from e
                n += sum(1 for r in out["rows"] if any(r.get(c) not in (None, 0, 0.0) for c in cols))
                if not out["capped"]:
                    break
                page += 1
                if page >= ROWS_MAX_PAGES:
                    raise ExecError("EX-02", "Demasiadas filas para contarlas una a una.")
            hit = [{"n": n}]
            self.cache.put(key, hit)
        with self._log_lock:
            self._log.append(RequestLog(spec.hash, "amount_rows", cached, 1))
        return int(hit[0]["n"])

    def _membership(self, cs: CompiledStep, refs: _Refs) -> Callable[[ResultRow], bool]:
        sets: list[set[tuple[Label, ...]]] = []
        dims = tuple(a.name for a in cs.axes)
        for ref in step_refs(cs.step)[1]:
            rr = refs.rows(ref, cs.step_id)
            if rr.dims != dims:
                raise ExecError(
                    "CP-02", "El resultado referido no tiene las mismas dimensiones que este paso."
                )
            sets.append({tuple(fold(x) for x in k) for k in rr.keys})
        allowed = set().union(*sets) if sets else set()
        return lambda row: tuple(fold(x) for x in row.key) in allowed

    # ------------------------------------------------------------ assembling
    def _blocks(self, name: str) -> dict[str, str]:
        info = self.cat.named_set(name)
        assert info is not None
        return {s.casefold(): m for m, subs in info.sub_inds for s in subs}

    def _accumulate(self, cs: CompiledStep, indexes: list[int], fetched: list[list[dict[str, Any]]]):
        """Signed sums per group key and row-type family."""
        axes = [a for a in cs.axes if a.kind != "member"]
        block_map = {a.name: self._blocks(a.name) for a in axes if a.kind == "block"}
        groups: dict[tuple, dict[str, Any]] = {}
        for i in indexes:
            spec = cs.requests[i]
            for r in fetched[i]:
                comps: list[Label] = []
                for a in axes:
                    if a.kind == "dim":
                        comps.append(r.get(a.name))
                    else:  # block: fold the Sub-Ind of the row to its Responsable code
                        sub = r.get(SUB_IND)
                        comps.append(block_map[a.name].get(sub.casefold() if sub else "", OUT_OF_PORTFOLIO))
                nk = tuple(fold(c) for c in comps)
                g = groups.get(nk)
                first = r.get("_first_row")
                first = 10**9 if first is None else int(first)
                if g is None:
                    g = groups[nk] = {"labels": comps, "first": first, "sums": {}, "n": {}}
                elif first < g["first"] and not any(a.kind == "block" for a in axes):
                    g["first"], g["labels"] = first, comps  # display label of the first row of the group
                else:
                    g["first"] = min(g["first"], first)
                fam = g["sums"].setdefault(spec.family, {})
                for col in spec.request.measures:
                    if col not in r:
                        raise ExecError("EX-02", f"La respuesta del repositorio no trae la columna {col!r}.")
                    v, cur = r[col], fam.get(col, _UNSET)
                    if v is None:  # undefined stays undefined: an all-None group is Cell(None), never 0
                        fam[col] = None if cur is _UNSET else cur
                    else:
                        fam[col] = (0.0 if cur is _UNSET or cur is None else cur) + spec.sign * float(v)
                if r.get("_n_rows") is None:
                    raise ExecError(
                        "EX-02", "La respuesta del repositorio no trae el recuento de filas (_n_rows)."
                    )
                g["n"][spec.family] = g["n"].get(spec.family, 0) + spec.sign * int(r["_n_rows"])
        for (
            g
        ) in groups.values():  # a family with no row in this group is an EMPTY sum (0), not an undefined one
            for i in indexes:
                fam = g["sums"].setdefault(cs.requests[i].family, {})
                for col in cs.requests[i].request.measures:
                    fam.setdefault(col, 0.0)
        return groups

    def _cells(self, cs: CompiledStep, sums: dict[str, float | None]) -> dict[str, Cell]:
        out: dict[str, Cell] = {}
        for m in cs.measures:
            v, ns = self._eval(m, sums)
            out[m.id] = postops.make_cell(m, v, ns, sums, self.params)
        return out

    def _provenance(self, cs: CompiledStep, indexes: list[int], n_rows: int) -> StepProvenance:
        specs = [cs.requests[i] for i in indexes]
        return StepProvenance(
            self.load_id,
            tuple(s.hash for s in specs),
            tuple(s.sign for s in specs),
            tuple(sorted({s.family for s in specs})),
            n_rows,
        )

    def _run_sides(self, cs: CompiledStep, fetched: list[list[dict[str, Any]]]) -> StepResult:
        sides: list[SideResult] = []
        for si, side in enumerate(cs.sides):
            idx = [i for i, s in enumerate(cs.requests) if s.side == si]
            groups = self._accumulate(cs, idx, fetched)
            g = groups.get(())
            sums: dict[str, float | None] = {}
            n = 0
            if g:
                for fam in g["sums"].values():
                    sums.update(fam)
                n = max(0, g["n"].get(cs.primary_family, 0))
            sides.append(
                SideResult(si, side.text, self._cells(cs, sums), sums, n, self._provenance(cs, idx, n))
            )
        total_n = sum(s.n_rows for s in sides)
        return StepResult(
            cs.step_id, cs.step.output, cs, (), sides=tuple(sides),
            provenance=self._provenance(cs, list(range(len(cs.requests))), total_n), n_rows_total=total_n,
        )  # fmt: skip

    def _run_groups(
        self,
        cs: CompiledStep,
        fetched: list[list[dict[str, Any]]],
        member: Callable[[ResultRow], bool] | None,
    ) -> StepResult:
        idx = list(range(len(cs.requests)))
        groups = self._accumulate(cs, idx, fetched)
        has_member = any(a.kind == "member" for a in cs.axes)
        total_sums: dict[str, float | None] = {}
        rows: list[ResultRow] = []
        for g in groups.values():
            sums: dict[str, float | None] = {}
            for fam in g["sums"].values():
                sums.update(fam)
            for fam in g[
                "sums"
            ].values():  # families have disjoint columns: the total is the plain union of sums
                for c, v in fam.items():
                    if v is None:  # a None-aware total: undefined only while no group defines the column
                        total_sums.setdefault(c, None)
                    else:
                        total_sums[c] = (total_sums.get(c) or 0.0) + v
            n_primary = g["n"].get(cs.primary_family, 0)
            if n_primary <= 0 and all(n <= 0 for n in g["n"].values()):
                continue  # the combined count says no row belongs to this group (e.g. A - A)
            sums = {c: _snap(v) for c, v in sums.items()}
            extra = any(
                a.kind == "block" and lab == OUT_OF_PORTFOLIO
                for a, lab in zip([a for a in cs.axes if a.kind != "member"], g["labels"], strict=True)
            )
            n_all = max(sum(max(n, 0) for n in g["n"].values()), 0)
            row = ResultRow(
                key=tuple(g["labels"]),
                labels=tuple(self._display(a, lab) for a, lab in zip([a for a in cs.axes if a.kind != "member"], g["labels"], strict=True)),
                cells={},
                sums=sums,
                n_rows=n_all,
                first_row=g["first"],
                in_primary=n_primary > 0,
                extra=extra,
            )  # fmt: skip
            rows.append(row)
        if not cs.axes:  # a single total row (valor): no groups, one result
            sums = {c: _snap(v) for c, v in total_sums.items()}
            total_n = max(sum(max(g["n"].get(cs.primary_family, 0), 0) for g in groups.values()), 0)
            total = self._cells(cs, sums)
            prov = self._provenance(cs, idx, total_n)
            row = ResultRow((), (), total, sums, total_n, 0, True)
            return StepResult(
                cs.step_id, cs.step.output, cs, (), rows=(row,), matched=(row,), universe=(row,), rows_total=1,
                matched_total=1, universe_total=1, total=total, total_sums=sums, provenance=prov, n_rows_total=total_n,
                other_activity=self._other_activity(cs, total, total_n),
            )  # fmt: skip
        total_sums = {c: _snap(v) for c, v in total_sums.items()}
        total_n = max(sum(max(g["n"].get(cs.primary_family, 0), 0) for g in groups.values()), 0)
        if has_member:
            rows = self._expand_members(cs, rows)
            member_total = self._member_total(cs, total_sums)
        else:
            for r in rows:
                r.cells = self._cells(cs, r.sums)
            member_total = None
        total = member_total if member_total is not None else self._cells(cs, total_sums)
        pr = postops.apply(cs, rows, self.cat, self.params, member)
        prov = self._provenance(cs, idx, total_n)
        return StepResult(
            step_id=cs.step_id,
            output=cs.step.output,
            compiled=cs,
            group_dims=tuple(a.name for a in cs.axes),
            rows=tuple(pr.shown),
            matched=tuple(pr.matched),
            universe=tuple(pr.universe),
            rows_total=len([r for r in rows if r.in_primary]),
            matched_total=len(pr.matched),
            universe_total=len(pr.universe),
            total=total,
            total_sums=total_sums,
            exclusions=tuple(pr.exclusions),
            excluded_ns=pr.excluded_ns,
            zero_display=pr.zero_display,
            provenance=prov,
            order_id=pr.order_id,
            order_dir=pr.order_dir,
            limit=pr.limit,
            n_rows_total=total_n,
        )

    def _other_activity(self, cs: CompiledStep, total: dict[str, Cell], n_rows: int) -> bool | None:
        """HN-5 needs to know whether a zero perimeter is really EMPTY: when every shown level measure is 0 and the
        perimeter has rows, one more aggregate over every base measure (same filters, any row type) says if anything
        else is booked (Sales, plan, backlog, ...). None when it does not apply or cannot be told: callers must then
        say the narrow thing (that measure is 0), never «no activity»."""
        if cs.step.output != "valor" or cs.sides:
            return None
        if n_rows <= 0 and not self._separate_source_empty(cs):
            return None
        level = [total[m.id].value for m in cs.measures if m.id in cs.shown and m.spec.vs is None]
        if not level or any(v is None or abs(v) > 1e-9 for v in level):
            return None
        if len({repr(s.request.filters) for s in cs.requests}) != 1:
            return None  # signed terms with different perimeters: no single perimeter to probe
        base = cs.requests[0].request
        probe = AggregateRequest(
            measures=tuple(BASE_MEASURES), filters=base.filters, row_types=None, match="raw"
        )
        try:
            rows = self._fetch(RequestSpec(request_hash(probe), probe, "activity"))
        except Exception:  # noqa: BLE001 - an unanswerable probe only narrows the sentence
            log.warning("consulta v3: activity probe failed (step %s)", cs.step_id, exc_info=True)
            return None
        return any(
            abs(float(v)) > 1e-9 for r in rows for k, v in r.items() if k in BASE_MEASURES and v is not None
        )

    @staticmethod
    def _separate_source_empty(cs: CompiledStep) -> bool:
        """The measure shown comes from ONE separate row type (the Missing Revenues sheet), not from the P&L rows, and the
        perimeter has no entry in it (qset2 S142): whether the perimeter exists in Book1 is then worth probing, because
        the answer is a real 0 «no hay partidas», not «no tiene filas»."""
        return cs.primary_family != PRIMARY_ROW_TYPE and {s.family for s in cs.requests} == {SEPARATE_SOURCE}

    @staticmethod
    def _display(axis, label: Label) -> str:
        if axis.kind == "block":
            return C.fence_label(block_member_label(label))
        return C.fence_label(label)  # "0" -> «Pequeñas cuentas (sin cliente)», None -> (vacío)

    # ------------------------------------------------------------ measure axis
    def _expand_members(self, cs: CompiledStep, rows: list[ResultRow]) -> list[ResultRow]:
        """One row per member of the measure axis: its value is the member's measure on the group's sums."""
        mi = next(i for i, a in enumerate(cs.axes) if a.kind == "member")
        axis = cs.axes[mi]
        mid = cs.shown[0] if cs.shown else cs.measures[0].id
        m0 = next(m for m in cs.measures if m.id == mid)
        out: list[ResultRow] = []
        base_rows = rows or [ResultRow((), (), {}, {}, 0, 0)]
        for r in base_rows:
            for label, target in axis.targets:
                v, ns = self._eval(replace(m0, target=target), r.sums)
                cell = postops.make_cell(replace(m0, target=target, gilc_py=None), v, ns, r.sums, self.params)
                key = list(r.key)
                lab = list(r.labels)
                key.insert(mi, label)
                lab.insert(mi, label)
                out.append(
                    ResultRow(
                        tuple(key), tuple(lab), {mid: cell}, dict(r.sums), r.n_rows, r.first_row, r.in_primary
                    )
                )
        return out

    def _member_total(self, cs: CompiledStep, total_sums: dict[str, float | None]) -> dict[str, Cell]:
        """Total of a measure axis = the sum of its members, each evaluated on the perimeter's sums.

        The axis defines the whole («backlog por horizonte» = FY actual + FY siguiente + posterior = Total Backlog),
        so the measure's own total can be a different figure; the members are additive amounts of one unit (catalog),
        and the identity Σ rows = total must hold on the figures the user sees. Other measures keep their own total.
        """
        axis = next(a for a in cs.axes if a.kind == "member")
        mid = cs.shown[0] if cs.shown else cs.measures[0].id
        m0 = next(m for m in cs.measures if m.id == mid)
        out = self._cells(cs, total_sums)
        parts = [self._eval(replace(m0, target=t), total_sums) for _, t in axis.targets]
        if any(v is None for v, _ in parts):
            return out
        total = sum(v for v, _ in parts if v is not None)
        out[mid] = postops.make_cell(
            replace(m0, gilc_py=None), 0.0 if abs(total) < 1e-9 else total, False, total_sums, self.params
        )
        return out


def execute(plan: ExecPlan, repo: Any, **kw: Any) -> ExecResult:
    """One-shot helper: `Executor(repo, plan.catalog, **kw).run(plan)`."""
    return Executor(repo, plan.catalog, **kw).run(plan)
