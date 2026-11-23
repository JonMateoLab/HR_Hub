"""«He entendido: …»: the plain-Spanish reading of a bound plan, written by code (design §8.6, §4.8, §12.3).

Why deterministic: the user checks the PLAN, not a paraphrase. The same plan always gives the same sentence, it can
only say what the plan says (every word comes from the plan or the catalog), and it is what the honest fallback shows
before the options when the verifier fails (§8.6: «He entendido: <describe(plan)>. No puedo confirmar…»).

`describe(plan)` returns a fragment without final period; `understood(plan)` wraps it as the full sentence.
Numbers are formatted es-ES (1.000, 0,5); thresholds are shown in the unit the user thinks in (ratio -> %, pp -> pp).

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §8.6, §4.8, §12.3; ADR-0038
"""

from __future__ import annotations

from app.agents.consulta.v4.qpl.catalog import Catalog, load_catalog
from app.agents.consulta.v4.qpl.schema import (
    AddCondition,
    AddMeasure,
    And,
    Axis,
    Cmp,
    CompareWith,
    Cond,
    InRef,
    MeasureSpec,
    Narrow,
    Not,
    Or,
    Order,
    PAll,
    Patch,
    Perimeter,
    PFilter,
    PIntersect,
    PLens,
    PMention,
    PNot,
    PRef,
    PSet,
    PUnion,
    Query,
    Refusal,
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
    Step,
    SwapMention,
    Threshold,
    Widen,
)
from app.agents.consulta.v4.qpl.schema import Focus as FocusOp

CLIENT_DIM = "Master Client Level 1 Name"
_DIM_NAMES = {
    CLIENT_DIM: "cliente",
    "Country/ Location": "país",
    "Segment": "segmento",
    "Responsible Delivery": "responsable de delivery",
}
_BASE = {"plan": "al plan", "lfy": "al año pasado"}
_FORM = {
    "abs": "diferencia absoluta",
    "pct": "variación en %",
    "pp": "variación en pp",
    "bps": "variación en bps",
    "attainment": "cumplimiento",
}
_CMP = {
    "<": "menor que",
    "<=": "como máximo",
    ">": "mayor que",
    ">=": "como mínimo",
    "==": "igual a",
    "!=": "distinto de",
}
_DIR = {"asc": "de menor a mayor", "desc": "de mayor a menor", "abs": "de mayor a menor"}
_META = {
    "alerts": "las alertas",
    "alert_rules": "las reglas de alerta",
    "reconciliation": "la conciliación con el PRD",
    "data_quality": "la calidad del dato",
    "provenance": "de dónde sale la cifra",
    "load": "la carga de datos",
    "missing_rev_tracking": "el seguimiento de Missing Revenue",
    "owners": "quién es el responsable",
    "headline": "cómo va el cierre (Revenue, Sales, CCI% y Missing Rev)",
}


def num(x: float) -> str:
    """es-ES: thousands with a dot, decimal comma, no trailing zeros (1000 -> 1.000; 0.5 -> 0,5)."""
    s = f"{x:,.4f}".rstrip("0").rstrip(".")
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def dim_name(dim: str) -> str:
    return _DIM_NAMES.get(dim, dim)


def measure_text(m: MeasureSpec) -> str:
    base = m.key + (" (Operations)" if m.variant == "operations" else "")
    if m.vs is None:
        return base
    return f"{base} frente {_BASE[m.vs.base]} ({_FORM[m.vs.form]})"


def _measures(ms: tuple[MeasureSpec, ...]) -> str:
    return _join([measure_text(m) for m in ms]) or "la medida por defecto"


def _join(xs: list[str], last: str = "y") -> str:
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else (", ".join(xs[:-1]) + f" {last} {xs[-1]}" if xs else "")


def perimeter_text(p: Perimeter, cat: Catalog | None = None) -> str:
    if isinstance(p, PAll):
        return "todo el cierre"
    if isinstance(p, PFilter):
        vals = [("en blanco" if v is None else v) for v in p.values]
        return f"{dim_name(p.dim)} {_join(vals, 'o')}"
    if isinstance(p, PSet):
        s = cat.named_set(p.name) if cat else None
        if p.name == "responsable_block":
            return f"bloque {p.member}" if p.member else "los bloques de responsable"
        label = (s.label if s else p.name) or p.name
        return f"{label} ({p.member})" if p.member else label
    if isinstance(p, PLens):
        return f"la lente {p.lens}"
    if isinstance(p, PMention):
        return f"la mención {p.id}"
    if isinstance(p, PRef):
        return _ref_text(p.ref)
    if isinstance(p, PUnion):
        return _join([perimeter_text(a, cat) for a in p.args], "más") + " (sin contar dos veces el solape)"
    if isinstance(p, PIntersect):
        return " dentro de ".join(perimeter_text(a, cat) for a in p.args)
    if isinstance(p, PNot):
        return f"{perimeter_text(p.within, cat)} sin {perimeter_text(p.arg, cat)}"
    return "?"  # pragma: no cover


def _ref_text(r: ResultRef) -> str:
    pick = {
        "nth": f"la fila {r.n}", "first": "la primera fila", "last": "la última fila", "worst": "la peor fila",
        "best": "la mejor fila", "all": "todas las filas", "named": "la fila nombrada",
    }[r.select]  # fmt: skip
    return f"{pick} del resultado anterior"


def axis_text(a: Axis, cat: Catalog | None = None) -> str:
    if a.kind == "dim":
        return dim_name(a.name)
    if a.kind == "set":
        return (
            "bloque"
            if a.name == "responsable_block"
            else (cat.named_set(a.name).label if cat and cat.named_set(a.name) else a.name)
        )
    ax = cat.measure_axis(a.name) if cat else None
    return getattr(ax, "label", a.name)


def _threshold(t: Threshold, m: MeasureSpec, cat: Catalog) -> str:
    if t.value is None:
        return f"el número {t.number}"
    u = t.unit
    if u in ("k$", "k€"):
        return f"{num(t.value)} {u}"
    if u == "months":
        return f"{num(t.value)} meses"
    if u in ("ratio", "pp") and cat.measure_kind(m.key) != "multiple":
        return f"{num(t.value * 100)} {'pp' if u == 'pp' else '%'}"
    if u == "ratio" and cat.measure_kind(m.key) == "multiple":
        return num(t.value)  # B2B is a number everywhere (0,5), never «x» nor «%» (ISSUE-181)
    return num(t.value)


def _range(c: And) -> tuple[Cmp, Cmp] | None:
    if len(c.args) != 2 or not all(isinstance(a, Cmp) for a in c.args) or c.args[0].measure != c.args[1].measure:
        return None
    lo = [a for a in c.args if a.cmp in (">", ">=")]
    hi = [a for a in c.args if a.cmp in ("<", "<=")]
    return (lo[0], hi[0]) if len(lo) == 1 and len(hi) == 1 else None  # type: ignore[return-value]


def cond_text(c: Cond, cat: Catalog) -> str:
    if isinstance(c, Cmp):
        return f"{measure_text(c.measure)} {_CMP[c.cmp]} {_threshold(c.threshold, c.measure, cat)}"
    if isinstance(c, InRef):
        return f"están en {_ref_text(c.ref)}"
    if isinstance(c, And):
        rng = _range(c)
        if rng is not None:  # «entre −100 k$ y 0 k$»: a two-sided condition on one measure (ISSUE-088)
            return f"{measure_text(rng[0].measure)} entre {_threshold(rng[0].threshold, rng[0].measure, cat)} y {_threshold(rng[1].threshold, rng[1].measure, cat)}"
        return " y ".join(cond_text(a, cat) for a in c.args)
    if isinstance(c, Or):
        return " o ".join(cond_text(a, cat) for a in c.args)
    return f"no ({cond_text(c.arg, cat)})" if isinstance(c, Not) else "?"


def _order(o: Order | None) -> str:
    if o is None:
        return ""
    by = o.by if isinstance(o.by, str) else measure_text(o.by)
    by = {"label": "nombre", "first_appearance": "aparición"}.get(by, by)
    if o.dir == "abs":
        return f", ordenado por el valor absoluto de {by}, de mayor a menor"
    return f", ordenado {_DIR[o.dir]} por {by}"


def _scope(s: Step, cat: Catalog) -> str:
    return "" if isinstance(s.perimeter, PAll) else f", en {perimeter_text(s.perimeter, cat)}"


def step_text(s: Step, cat: Catalog) -> str:
    sc = _scope(s, cat)
    axes = _join([axis_text(a, cat) for a in s.group_by], "y")
    cond = f", solo los que cumplen: {cond_text(s.condition, cat)}" if s.condition else ""
    ms = _measures(s.measures)
    if s.output == "valor":
        return f"el valor de {ms}{sc}"
    if s.output == "ranking":
        by = f" por {axes}" if axes else ""
        lim = f", los {s.limit} primeros" if s.limit else ""
        return f"un ranking de {ms}{by}{sc}{_order(s.order)}{lim}{cond}"
    if s.output == "conteo":
        pop = (
            "filas"
            if s.population == "rows"
            else (axis_text(s.population, cat) + "s" if s.population else "elementos")
        )
        return f"cuántos {pop} cumplen{(': ' + cond_text(s.condition, cat)) if s.condition else ' la condición'}{sc}"
    if s.output == "composicion":
        return f"la composición de {ms} por {axes or 'grupo'}{sc}"
    if s.output == "puente":
        return f"el puente de {ms}{(' por ' + axes) if axes else ''}{sc}"
    if s.output == "drivers":
        return f"los drivers de {ms}{sc}"
    if s.output == "contribucion":
        return f"la contribución de cada {axes or 'grupo'} a {ms}{sc}"
    if s.output == "comparar" and s.sides:
        win = {"max": ", gana el mayor", "min": ", gana el menor", "none": ""}[s.sides.winner]
        return (
            f"la comparación de {ms} entre {_join([perimeter_text(p, cat) for p in s.sides.perimeters])}{win}"
        )
    if s.output == "acciones":
        return f"las acciones prioritarias{sc}"
    if s.output == "meta" and s.meta:
        sev = f" de severidad {s.meta.severity}" if s.meta.severity else ""
        return f"{_META[s.meta.source]}{sev}{sc}"
    if s.output == "definicion" and s.definition:
        return f"la definición de «{s.definition.term}»"
    if s.output == "aclarar" and s.clarify:
        return f"una pregunta para aclarar el hueco «{s.clarify.slot}»"
    if s.output == "sin_fuente" and s.no_source:
        return f"que no hay fuente en Book1 para «{s.no_source.topic or s.no_source.reason}»"
    return s.output


def _op_text(op, cat: Catalog) -> str:
    if isinstance(op, SetMeasures):
        return f"las medidas pasan a {_measures(op.measures)}"
    if isinstance(op, AddMeasure):
        return f"se añade {measure_text(op.measure)}"
    if isinstance(op, ReplaceMeasure):
        return f"{op.old or 'la medida principal'} pasa a {measure_text(op.new)}"
    if isinstance(op, SetVs):
        return "sin comparación" if op.vs is None else f"frente {_BASE[op.vs.base]} ({_FORM[op.vs.form]})"
    if isinstance(op, SwapMention):
        return f"se cambia el elemento por la mención {op.new}"
    if isinstance(op, SetPerimeter):
        return f"el perímetro pasa a {perimeter_text(op.perimeter, cat)}"
    if isinstance(op, Narrow):
        return f"solo dentro de {perimeter_text(op.perimeter, cat)}"
    if isinstance(op, CompareWith):
        return f"comparado con {perimeter_text(op.perimeter, cat)}"
    if isinstance(op, Widen):
        return f"sin {perimeter_text(op.perimeter, cat)}"
    if isinstance(op, SetGroupBy):
        return f"{('agrupado por ' + _join([axis_text(a, cat) for a in op.group_by])) if op.group_by else 'sin agrupar'}"
    if isinstance(op, SetCondition):
        return (
            "sin condición"
            if op.condition is None
            else f"solo los que cumplen: {cond_text(op.condition, cat)}"
        )
    if isinstance(op, AddCondition):
        return f"y además: {cond_text(op.condition, cat)}"
    if isinstance(op, SetOrder):
        lim = f", los {op.limit} primeros" if op.limit else ", sin límite"
        return ("sin orden" if op.order is None else _order(op.order).lstrip(", ")) + lim
    if isinstance(op, SetOutput):
        return f"como {op.output}"
    if isinstance(op, FocusOp):
        return f"centrado en {_ref_text(op.ref)}"
    if isinstance(op, SetMateriality):
        return "con la materialidad indicada"
    return type(op).__name__  # pragma: no cover


def describe(plan: Query | Patch | Refusal, catalog: Catalog | None = None) -> str:
    """The plan in one Spanish fragment (no final period)."""
    cat = catalog or load_catalog()
    if isinstance(plan, Refusal):
        return f"una petición que no puedo atender ({plan.policy})"
    if isinstance(plan, Patch):
        back = "el tema anterior, " if plan.pop else "lo mismo que antes, "
        return back + "con estos cambios: " + "; ".join(_op_text(o, cat) for o in plan.ops)
    shown = plan.show[-1] if plan.show else plan.steps[-1].id
    step = next(s for s in plan.steps if s.id == shown)
    extra = f" (en {len(plan.steps)} pasos)" if len(plan.steps) > 1 else ""
    return step_text(step, cat) + extra


def understood(plan: Query | Patch | Refusal, catalog: Catalog | None = None) -> str:
    """The full line shown to the user (§12.3): «He entendido: ….»"""
    return f"He entendido: {describe(plan, catalog)}."
