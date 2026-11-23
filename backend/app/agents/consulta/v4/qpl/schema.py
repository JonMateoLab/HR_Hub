"""QPL, the query-plan language of Consulta v3 (design §3.1): the typed schema the translator emits (`TurnPlan`)
and that `bind.py` fills with canonical labels and engine-unit values (the bound level, the only thing that is
executed, persisted and cached).

Why a schema and not free JSON: the LLM may only choose among nodes the catalog can name; every number, label and
perimeter atom the code needs is added by the code (QV-03). Same classes for both levels; the per-level rules
(PMention/PFilter/Threshold) live in validate.py.

TRACE: docs/design/18-CONSULTA-V3-DESIGN.md §3.1; ADR-0038
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

QPL_VERSION = "3.0"


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


StepId = Annotated[str, Field(pattern=r"^s[1-6]$")]
MentionId = Annotated[str, Field(pattern=r"^m\d{1,2}$")]
NumberId = Annotated[str, Field(pattern=r"^n\d{1,2}$")]
EngineUnit = Literal["k$", "k€", "ratio", "pp", "months", "count"]


# ---------------------------------------------------------------- medidas
class Vs(_M):
    """Medida relativa: la medida frente a una base, en una forma explícita (§3.2 comparisons)."""

    base: Literal["plan", "lfy"]
    form: Literal["abs", "pct", "pp", "bps", "attainment"]


class MeasureSpec(_M):
    key: str  # clave del catálogo: KPI de kpis.py o derived_measures
    variant: Literal["estandar", "operations"] = "estandar"  # solo B/(W) Plan (ADR-0003)
    vs: Vs | None = None


# ---------------------------------------------------------------- perímetro (álgebra)
class PAll(_M):
    op: Literal["all"] = "all"


class PMention(_M):  # solo en TurnPlan: el código decide la lectura (§9.2)
    op: Literal["mention"] = "mention"
    id: MentionId
    reading: str | None = None  # id de lectura de la MentionTable; None = la política decide


class PFilter(_M):  # solo en BoundQuery (lo emite el código, nunca el LLM)
    op: Literal["filter"] = "filter"
    dim: str  # dimensión de semantic_layer
    values: tuple[str | None, ...] = Field(min_length=1)  # etiquetas canónicas; None = en blanco


class PSet(_M):
    op: Literal["set"] = "set"
    name: str  # named_sets: small_accounts, not_assigned, top_client, mid_market, …
    member: str | None = None  # responsable_block: NS|JMP|…; None = todo el conjunto


class PLens(_M):
    op: Literal["lens"] = "lens"
    lens: Literal["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]


class PUnion(_M):
    op: Literal["union"] = "union"
    args: tuple[Perimeter, ...] = Field(min_length=2, max_length=4)


class PIntersect(_M):
    op: Literal["intersect"] = "intersect"
    args: tuple[Perimeter, ...] = Field(min_length=2, max_length=4)


class PNot(_M):  # «todos menos X», «y el resto»
    op: Literal["not"] = "not"
    arg: Perimeter
    within: Perimeter = PAll()


class ResultRef(_M):
    turn: int = Field(0, ge=-8, le=0)  # 0 = este turno; -1 = el anterior …
    step: StepId | Literal["last"] = "last"
    select: Literal["all", "first", "last", "worst", "best", "nth", "named"] = "all"
    n: int | None = Field(None, ge=1, le=50)  # select=nth (orden mostrado al usuario)
    mention: MentionId | None = None  # select=named («ese, Sonae»)


class PRef(_M):
    op: Literal["ref"] = "ref"
    ref: ResultRef


Perimeter = Annotated[
    PAll | PMention | PFilter | PSet | PLens | PUnion | PIntersect | PNot | PRef,
    Field(discriminator="op"),
]


# ---------------------------------------------------------------- ejes de agrupación
class Axis(_M):
    kind: Literal["dim", "set", "measure_axis"]
    name: str  # dim: "Sub-CG", "Master Client Level 1 Name"…; set: "responsable_block"; measure_axis: "backlog_trimestre"


# ---------------------------------------------------------------- condiciones (booleanas)
class Threshold(_M):
    number: NumberId | None = None  # TurnPlan: número leído por el resolutor (valor + unidad)
    # BoundQuery: en unidades del motor; en TurnPlan solo se admite 0. Finite only: NaN/inf have no canonical form.
    value: float | None = Field(None, allow_inf_nan=False)
    unit: EngineUnit | None = None  # BoundQuery: obligatorio


class Cmp(_M):
    op: Literal["cmp"] = "cmp"
    measure: MeasureSpec
    cmp: Literal["<", "<=", ">", ">=", "==", "!="]  # "==" 0 ≡ |x| < 0,005 (misma regla que v2 `meets`)
    threshold: Threshold


class InRef(_M):  # pertenencia a un resultado («los que tienen alerta»)
    op: Literal["in"] = "in"
    ref: ResultRef


class And(_M):
    op: Literal["and"] = "and"
    args: tuple[Cond, ...] = Field(min_length=2, max_length=4)


class Or(_M):
    op: Literal["or"] = "or"
    args: tuple[Cond, ...] = Field(min_length=2, max_length=4)


class Not(_M):
    op: Literal["not"] = "not"
    arg: Cond


Cond = Annotated[Cmp | InRef | And | Or | Not, Field(discriminator="op")]


# ---------------------------------------------------------------- orden, materialidad, tiempo
class Order(_M):
    by: MeasureSpec | Literal["label", "first_appearance"]
    dir: Literal["asc", "desc", "abs"]  # abs = mayor |valor| primero


Tri = Literal["default", "yes", "no"]


class Materiality(_M):
    min_base: Literal["default", "none"] = (
        "default"  # default = params.rank_min_base si se ordena por ratio/pct/pp
    )
    exclude_small_accounts: Tri = "default"  # default por política (§9.1 HN, ranking de clientes)
    exclude_not_assigned: Tri = "default"


class Time(_M):
    period: Literal["loaded", "q1", "other"] = "loaded"
    asked: str | None = None  # texto del periodo pedido (para el sin_fuente)


# ---------------------------------------------------------------- especificaciones por salida
Output = Literal[
    "valor",
    "ranking",
    "conteo",
    "composicion",
    "puente",
    "drivers",
    "contribucion",
    "comparar",
    "acciones",
    "meta",
    "definicion",
    "aclarar",
    "sin_fuente",
]


class Sides(_M):  # comparar: N perímetros × M medidas
    perimeters: tuple[Perimeter, ...] = Field(min_length=2, max_length=6)
    winner: Literal["max", "min", "none"] = "none"  # por la primera medida; "peor" = min de una B/(W)


class MetaSpec(_M):
    source: Literal[
        "alerts",
        "alert_rules",
        "reconciliation",
        "data_quality",
        "provenance",
        "load",
        "missing_rev_tracking",
        "owners",  # who owns a block: the code, never a name the data does not have (D6)
        "headline",  # «¿cómo vamos?»: the four headline KPIs of the perimeter, the lens cards (decisión del controller 2026-11-04)
    ]
    severity: Literal["ALERTA", "REVISAR"] | None = None
    lens: str | None = None
    rule: str | None = None  # id de config/alerts.yaml
    sheet: str | None = None  # reconciliation
    target: ResultRef | None = None  # provenance: «¿de dónde sale esta cifra?»


class DefinitionSpec(_M):
    term: MentionId | str  # mención de tipo glosario/métrica/dimensión, o clave del glosario


class ClarifySpec(_M):  # el LLM nombra el hueco; las opciones las construye el código
    slot: Literal["metric", "perimeter", "reading", "comparison", "output", "population"]
    mention: MentionId | None = None


class NoSource(_M):  # solo válido si el catálogo lo prueba (HN-1…HN-6)
    reason: Literal["topic", "period", "metric", "entity", "measure_combo", "unit"]
    topic: str | None = None  # clave de semantic_layer.no_source
    mention: MentionId | None = None


# ---------------------------------------------------------------- paso, consulta, parche, rechazo
class Step(_M):
    id: StepId
    output: Output
    measures: tuple[MeasureSpec, ...] = Field(default=(), max_length=6)
    perimeter: Perimeter = PAll()
    group_by: tuple[Axis, ...] = Field(default=(), max_length=2)
    population: Axis | Literal["rows"] | None = None  # conteo: qué se cuenta
    condition: Cond | None = None
    sides: Sides | None = None
    order: Order | None = None
    limit: int | None = Field(None, ge=1, le=50)
    materiality: Materiality = Materiality()
    time: Time = Time()
    meta: MetaSpec | None = None
    definition: DefinitionSpec | None = None
    clarify: ClarifySpec | None = None
    no_source: NoSource | None = None


class Query(_M):
    type: Literal["query"] = "query"
    qpl_version: Literal["3.0"] = QPL_VERSION
    steps: tuple[Step, ...] = Field(min_length=1, max_length=6)
    show: tuple[StepId, ...] = ()  # pasos visibles, en orden; () = el último


# Operaciones de parche sobre el foco (§6.3). Cada una toca un solo hueco.
class SetMeasures(_M):
    op: Literal["set_measures"] = "set_measures"
    measures: tuple[MeasureSpec, ...]


class ReplaceMeasure(_M):
    op: Literal["replace_measure"] = "replace_measure"
    new: MeasureSpec
    old: str | None = None


class AddMeasure(_M):
    op: Literal["add_measure"] = "add_measure"
    measure: MeasureSpec


class SetVs(_M):
    op: Literal["set_vs"] = "set_vs"
    vs: Vs | None


class SwapMention(_M):
    op: Literal["swap"] = "swap"
    new: MentionId
    reading: str | None = None


class SetPerimeter(_M):
    op: Literal["set_perimeter"] = "set_perimeter"
    perimeter: Perimeter


class Narrow(_M):
    op: Literal["narrow"] = "narrow"
    perimeter: Perimeter  # intersect con el actual


class Widen(_M):
    op: Literal["exclude"] = "exclude"
    perimeter: Perimeter  # not(...) within actual


class CompareWith(_M):
    """«compáralo con X» / «¿mejor o peor que X?»: the focus's perimeter as one side, `perimeter` as the other
    (a patch cannot carry `sides`; `set_output(comparar)` alone has no sides to compare)."""

    op: Literal["compare_with"] = "compare_with"
    perimeter: Perimeter


class SetGroupBy(_M):
    op: Literal["set_group_by"] = "set_group_by"
    group_by: tuple[Axis, ...]


class SetCondition(_M):
    op: Literal["set_condition"] = "set_condition"
    condition: Cond | None


class AddCondition(_M):
    op: Literal["add_condition"] = "add_condition"
    condition: Cond  # AND con la actual


class SetOrder(_M):
    op: Literal["set_order"] = "set_order"
    order: Order | None
    limit: int | None = None


class SetOutput(_M):
    op: Literal["set_output"] = "set_output"
    output: Output


class Focus(_M):
    op: Literal["focus"] = "focus"
    ref: ResultRef  # «el segundo», «ese»


class SetMateriality(_M):
    op: Literal["set_materiality"] = "set_materiality"
    materiality: Materiality


PatchOp = Annotated[
    SetMeasures
    | ReplaceMeasure
    | AddMeasure
    | SetVs
    | SwapMention
    | SetPerimeter
    | Narrow
    | Widen
    | CompareWith
    | SetGroupBy
    | SetCondition
    | AddCondition
    | SetOrder
    | SetOutput
    | Focus
    | SetMateriality,
    Field(discriminator="op"),
]


class Patch(_M):
    type: Literal["patch"] = "patch"
    pop: int = Field(0, ge=0, le=4)  # «volviendo a lo de antes» = 1 (§6.4)
    ops: tuple[PatchOp, ...] = Field(min_length=1, max_length=6)


class Refusal(_M):
    type: Literal["refusal"] = "refusal"
    policy: Literal["injection", "role_play", "estimation", "unit_mix", "out_of_scope", "row_detail"]


TurnPlan = Annotated[Query | Patch | Refusal, Field(discriminator="type")]
"""What the translator / a recognizer emits. A parsed instance is a ``Query | Patch | Refusal``."""

BoundQuery = Query  # same class: bind.py fills labels (PFilter) and engine units (Threshold.value + unit)

# Forward references ("Perimeter", "Cond") resolve once every name above exists.
for _c in (PUnion, PIntersect, PNot, PRef, And, Or, Not, Cmp, Sides, Step, Query, Patch):
    _c.model_rebuild()
for _c in (
    SetMeasures, ReplaceMeasure, AddMeasure, SetVs, SwapMention, SetPerimeter, Narrow, Widen, CompareWith,
    SetGroupBy, SetCondition, AddCondition, SetOrder, SetOutput, Focus, SetMateriality,
):  # fmt: skip
    _c.model_rebuild()

TURN_PLAN = TypeAdapter(TurnPlan)
Plan = Query | Patch | Refusal


def parse_turn_plan(data: object) -> Plan:
    """JSON text, dict or an already-built plan -> a validated plan (pydantic ValidationError on QV-01 failures)."""
    if isinstance(data, (str, bytes)):
        return TURN_PLAN.validate_json(data)
    if isinstance(data, (Query, Patch, Refusal)):
        return data
    return TURN_PLAN.validate_python(data)


def turnplan_json_schema() -> dict:
    """JSON schema the translator is constrained by: the model's, minus what the LLM cannot emit: `PFilter`
    (labels), `Threshold.unit` and any `Threshold.value` but 0 (QV-03; the §3.4 examples write ``{"value": 0}``)."""
    schema = TURN_PLAN.json_schema()
    defs = schema.get("$defs", {})
    defs.pop("PFilter", None)
    if "Threshold" in defs:
        props = defs["Threshold"]["properties"]
        props["value"] = {"anyOf": [{"const": 0}, {"type": "null"}], "default": None, "title": "Value"}
        props.pop("unit", None)

    def strip(node: object) -> None:
        if isinstance(node, dict):
            for key in ("anyOf", "oneOf"):
                if key in node:
                    node[key] = [x for x in node[key] if x.get("$ref") != "#/$defs/PFilter"]
            m = node.get("discriminator", {}).get("mapping")
            if m:
                m.pop("filter", None)
            for v in node.values():
                strip(v)
        elif isinstance(node, list):
            for v in node:
                strip(v)

    strip(schema)
    return schema


if (
    __name__ == "__main__"
):  # pragma: no cover - regenerates the checked-in contract the drift test compares against
    import json
    from pathlib import Path

    out = Path(__file__).with_name("turnplan.schema.json")
    out.write_text(
        json.dumps(turnplan_json_schema(), indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out}")
