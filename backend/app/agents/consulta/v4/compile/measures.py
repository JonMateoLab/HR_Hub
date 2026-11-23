"""Measures, derived measures and the comparisons map onto base measures (design §5.1 step 1, §3.2).

A `MeasureSpec` (key, variant, vs) resolves to ONE executable target: the KPI of kpis.py, a `derived_measures`
expression, or the `comparisons[key][base][form]` entry (itself a column, KPI, derived key or a `sub(...)` expression).
From the target we read the base Book1 columns it needs (`leaves`), grouped by row type (K-060) so the compiler can
ask the repository for each row-type family separately, and we can evaluate it on the SUMS of a group (K-013),
`den == 0 -> 0 + n/s flag` (Excel guard), never on a sum of ratios.

Why a `ResolvedMeasure` and not just the key: the executor, post-ops and output constructors all need the same
facts about a measure (unit, kind, form, leaves, formula) and none of them may re-derive them differently.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.2, §5.1; K-013, K-030, K-050, K-060, ADR-0003
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from app.agents.consulta.v4.compile.errors import CompileError
from app.agents.consulta.v4.qpl.catalog import Catalog
from app.agents.consulta.v4.qpl.schema import MeasureSpec
from app.analysis.materiality import base_columns
from app.engine.kpis import KPI_BY_KEY, ZERO_EPS, compute_kpis
from app.semantic import expr as X

# Significance gates are declared by the measure, applied by post-ops (design §5.3 step 2).
# `Rev GILC% (Missing Rev incl)` is a GILC too: same PY-base gate, same |GILC| cut (DOMAIN-CHECK item 2b).
# PENDIENTE de validar con el controller: the hard n/s above |GILC| 100 % (see `gilc_max_abs`) vs only the PY-base floor.
GILC_PY = {
    "Rev GILC%": "Revenue Prior Year",
    "Sales GILC%": "Sales Prior Year",
    "Rev GILC% (Missing Rev incl)": "Revenue Prior Year",
}
SIGNED_FORMS = ("abs", "pct", "pp", "bps")  # a variation is signed; `attainment` is a level


@dataclass(frozen=True)
class ResolvedMeasure:
    id: str  # stable cell key: "Revenue" or "Revenue@plan:abs"
    spec: MeasureSpec
    target: str  # executable: base column | KPI | derived key | expression
    label: str  # what the user reads: "Revenue", "Revenue vs plan (abs)"
    unit: str  # engine unit: k$ | k€ | ratio | pp | months | count
    kind: str | None  # amount | pct_ratio | multiple (of the measure, not of its comparison)
    form: str | None  # abs | pct | pp | bps | attainment when `vs` is set
    leaves: tuple[str, ...]  # base Book1 columns
    families: tuple[tuple[str, tuple[str, ...]], ...]  # (row type, columns of that row type)
    signed: bool  # shown with an explicit sign (variations)
    gilc_py: str | None = None  # PY column that gates a GILC% (n/s when small)
    bases: tuple[str, ...] = ()  # denominator columns that gate ordering/filtering by this ratio

    @property
    def is_ratio(self) -> bool:
        """Ordering/filtering by it is subject to the materiality floor (design §5.3 step 4)."""
        return bool(self.bases)

    @property
    def display_unit(self) -> str:
        if self.form == "bps":
            return "pb"
        if self.unit == "ratio":
            # B2B is book to bill, a NUMBER (0,45; decision of the controller, 2026-11-16): its level AND its
            # absolute delta vs plan are "x" (shown as the plain number, no suffix); a delta of two numbers is not a «%».
            # Only a relative change (`pct`) of a multiple is a percentage.
            return "x" if self.kind == "multiple" and self.form in (None, "abs") else "%"
        return {"months": "meses", "pp": "pp"}.get(self.unit, self.unit)

    @property
    def formula(self) -> str:
        return self.target


# ---------------------------------------------------------------- targets
def _leaf_columns(name: str, cat: Catalog) -> list[str]:
    """Base columns behind a name that may be a column, KPI, derived key or an expression."""
    d = cat.sections.derived(name)
    if d:
        out: list[str] = []
        for n in X.leaves(X.parse(d.expr)):
            out += [c for c in _leaf_columns(n, cat) if c not in out]
        return out
    if name in KPI_BY_KEY:
        return list(KPI_BY_KEY[name].inputs)
    if name in cat.units:
        return [name]
    if "(" in name:  # sub(B2B, B2B Plan)
        out = []
        try:
            node = X.parse(name)
        except X.ExprError as e:
            raise CompileError("QV-02", f"Expresión ilegible: {name!r}") from e
        for n in X.leaves(node):
            out += [c for c in _leaf_columns(n, cat) if c not in out]
        return out
    raise CompileError("QV-02", f"La medida {name!r} no existe en el catálogo.")


def _ratio_bases(target: str, cat: Catalog) -> tuple[str, ...]:
    """Denominator columns of a ratio target (what `rank_min_base` is compared with)."""
    d = cat.sections.derived(target)
    if d:
        node = X.parse(d.expr)
        if isinstance(node, X.Call) and node.fn == "div":
            den = node.args[1]
            cols = [c for n in X.leaves(den) for c in _leaf_columns(n, cat)]
            return tuple(dict.fromkeys(cols))
        return ()
    return tuple(base_columns(target)) if target in KPI_BY_KEY else ()


def resolve_measure(spec: MeasureSpec, cat: Catalog) -> ResolvedMeasure:
    key = spec.key
    if not cat.has_measure(key):
        raise CompileError("QV-02", f"La medida {key!r} no existe en el catálogo.", path="measures")
    form: str | None = None
    if spec.vs is not None:
        form = spec.vs.form
        target = cat.comparison_target(key, spec.vs.base, spec.vs.form)
        if target is None:
            raise CompileError(
                "QV-08",
                cat.comparison_no_source(key)
                or f"{key} no tiene comparación {spec.vs.base}/{spec.vs.form} en Book1.",
                "sin_fuente(measure_combo)",
                "measures",
            )
        unit = cat.effective_unit(key, (spec.vs.base, spec.vs.form)) or "ratio"
        mid = f"{key}@{spec.vs.base}:{spec.vs.form}"
        label = f"{key} vs {'plan' if spec.vs.base == 'plan' else 'año pasado'} ({form})"
    else:
        target, unit, mid, label = key, cat.units[key], key, key
    if spec.variant == "operations":
        ops = f"{target} Operations"
        if not cat.operations_variant(target):
            raise CompileError(
                "QV-02",
                f"{target} no tiene variante Operations (solo B/(W) Plan, ADR-0003).",
                path="measures",
            )
        target, mid, label = ops, f"{mid}#ops", f"{label} (Operations)"
        unit = cat.units.get(ops, unit)
    leaves = tuple(_leaf_columns(target, cat))
    fam: dict[str, list[str]] = {}
    for c in leaves:
        rts = sorted(cat.row_types.get(c, frozenset()))
        if len(rts) != 1:
            raise CompileError(
                "QV-02", f"La columna {c!r} no tiene un tipo de fila único (K-060).", path="measures"
            )
        fam.setdefault(rts[0], []).append(c)
    kind = cat.measure_kind(key)
    signed = (spec.vs is not None and form in SIGNED_FORMS) or "B/(W)" in target
    gilc_py = GILC_PY.get(target)
    bases = _ratio_bases(target, cat) if (unit in ("ratio", "pp", "months") and gilc_py is None) else ()
    return ResolvedMeasure(
        id=mid,
        spec=spec,
        target=target,
        label=label,
        unit=unit,
        kind=kind,
        form=form,
        leaves=leaves,
        families=tuple((rt, tuple(cols)) for rt, cols in sorted(fam.items())),
        signed=signed,
        gilc_py=gilc_py,
        bases=bases,
    )


# ---------------------------------------------------------------- evaluation on the SUMS of a group
def _snap(v: float) -> float:
    return 0.0 if abs(v) < ZERO_EPS else v


def evaluate_target(target: str, sums: Mapping[str, float], cat: Catalog) -> tuple[float | None, bool]:
    """(value, n/s). `None` = Excel #DIV/0! of a KPI; n/s also flags `div` with den = 0 (value 0)."""
    flags: list[bool] = []

    def value_of(name: str) -> float:
        v, ns = _eval_name(name)
        flags.append(ns)
        return 0.0 if v is None else v

    def _eval_name(name: str) -> tuple[float | None, bool]:
        d = cat.sections.derived(name)
        if d:
            inner: list[bool] = []

            def vo(n: str) -> float:
                v, ns = _eval_name(n)
                inner.append(ns or v is None)
                return 0.0 if v is None else v

            val, ns = X.evaluate(X.parse(d.expr), vo)
            return _snap(val), ns or any(inner)
        if name in GILC_PY and not float(sums.get(GILC_PY[name], 0.0) or 0.0):
            # growth over a PY base of 0 is UNDEFINED, not the clean 0,0 % the engine returns for Excel parity
            # (`kpis.py` keeps 0.0 because the PRD reconciliation compares it with the Excel cell; v3 does not show it)
            return None, True
        if name in KPI_BY_KEY:
            v = compute_kpis(sums, [name])[name]
            return (None, True) if v is None else (_snap(float(v)), False)
        if name in cat.units:
            return _snap(float(sums.get(name, 0.0) or 0.0)), False
        if "(" in name:
            val, ns = X.evaluate(X.parse(name), lambda n: _eval_name(n)[0] or 0.0)
            return _snap(val), ns
        raise CompileError("QV-02", f"La medida {name!r} no existe en el catálogo.")

    if "(" in target and not cat.sections.derived(target) and target not in KPI_BY_KEY:
        node = X.parse(target)
        val, ns = X.evaluate(node, value_of)
        return _snap(val), ns or any(flags)
    return _eval_name(target)


def evaluator(cat: Catalog) -> Callable[[ResolvedMeasure, Mapping[str, float]], tuple[float | None, bool]]:
    def run(m: ResolvedMeasure, sums: Mapping[str, float]) -> tuple[float | None, bool]:
        return evaluate_target(m.target, sums, cat)

    return run
