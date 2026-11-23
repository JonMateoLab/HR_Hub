---
title: 16 — Consulta v3 (diseño de producto)
status: Draft v1.0 · 2026-10-29 · diseño, sin código
---

# 16 — Consulta v3: diseño de producto

**Decisión que lo gobierna:** [ADR-0038](../../knowledge/decisions/adr-0038-consulta-v3-composable-query-plans.md) (proposed; la acepta el usuario). **Sustituye**, cuando v3 se promocione, a TDS §7 (runtime v1/v2) y a [ADR-0025](../../knowledge/decisions/adr-0025-consulta-v2-code-orchestrated-pipeline.md). **Reutiliza** [ADR-0024](../../knowledge/decisions/adr-0024-sqlite-local-store-semantic-compiler.md) (compilador semántico) sin cambios de contrato. **Owner:** el equipo del proyecto.

**Para quién es este documento:** para los ingenieros que construyen v3 fase a fase (§13). Cada decisión está tomada aquí. Si una fase necesita decidir algo que no está escrito, se para y se pregunta (§14); no se improvisa.

**Disciplina del hold-out (vinculante):** quien construya v3 no abre `evals-local/qset2/split_holdout.txt`, los ítems del hold-out ni `TRIAGE-appendix-all-turns.md`. Se trabaja con la mitad de diseño (`split_design.txt`), el banco y el golden, y siempre por capacidades, no por ids. Este documento no cita ningún id del hold-out.

## 0 · Resumen

v2 llega al 91,9 % en el banco ajustado y al 72 % en preguntas que no ha visto: 21–28 WRONG-VERIFIED por ejecución, 11 % de los turnos cambian de nota entre ejecuciones idénticas, p95 de 21–28 s. Las cuatro causas son de arquitectura:

1. Intenciones fijas más reglas por frase.
2. Un LLM que elige la semántica.
3. Estado de conversación implícito.
4. Un verificador que cambia respuestas ocultas por respuestas erróneas verificadas.

v3 cambia el reparto de responsabilidades:

- **El código entiende las piezas.** Un resolutor determinista encuentra en la pregunta las entidades, las métricas, los números con su unidad, los ordinales y las referencias.
- **El LLM solo decide la estructura.** Emite un plan tipado (QPL) que **referencia** esas piezas por id. Nunca escribe un nombre de cliente, una cifra ni un umbral.
- **El código lo valida, lo liga y lo canoniza.** El compilador lo traduce a peticiones de la capa semántica, y el motor calcula todo.
- **La respuesta sale de plantillas deterministas** sobre hechos con procedencia.
- **El verificador comprueba propiedades tipadas.** Ya no parsea prosa.
- **El determinismo es del sistema, no del modelo.** Lo dan una caché canónica, una caché de plantillas y un estado explícito con operaciones de parche.

| Se reutiliza (con su test) | Se retira |
|---|---|
| `app/semantic/*` (compilador, guardarraíles K-013/K-050/K-059/K-060), `engine/kpis.py` | Intenciones cerradas (`contracts.Intent`) y `Plan` v2 |
| `analysis/evidence.py` (FactBook), `analysis/visual_policy.py`, `v2/components.py`, `perimeter_text` | Detectores regex de intención (`rules.py`), `fix_lfy`, `fix_metrics` |
| La lógica de salida del Analyzer (`_puente`, `_causas`, `_ranking`, `_composicion`, `_acciones`, `_pair`), portada a `outputs/` | `repair_perimeter`, `repoint_*`, `filter_supported` (parches sobre planes del LLM) |
| Resolución de entidades (alias, `client_alias_index`, difflib ≥ 0,85), bloques, `industry_words`, pequeñas cuentas | El front-end regex de `followup.py` (sus patrones pasan a ser emisores de parches, §6) |
| `pairs._mentions` (detector de menciones por tramos, la base del resolutor) | Writer LLM libre + `ensure_components_placed`; checks regex sobre prosa de `semcheck.py` |
| `glossary`, `thresholds`, `missing_rev` (como fuentes meta), textos de rechazo y aclaración | El plan dentro de `tool_calls_json` y el re-planificado `recover` |
| `llm.call_llm` (con `--json-schema`) y el `DataAccess`/adapter | — |

## 1 · Objetivos, no-objetivos y SLOs de producto

### 1.1 Objetivos
- **G1 · Correcta en lo no visto.** La calidad se mide en conjuntos que nadie ha usado para ajustar.
- **G2 · Nunca una respuesta errónea marcada como verificada.** Tampoco una respuesta útil oculta: si v3 no puede confirmar, lo dice y ofrece las lecturas en un clic.
- **G3 · Determinista.** La misma pregunta, con el mismo estado, la misma carga y las mismas versiones, da el mismo plan y la misma respuesta, byte a byte.
- **G4 · Las preguntas nuevas se resuelven combinando piezas.** Una capacidad nueva es una entrada del catálogo (`semantic_layer.yaml`), no código.
- **G5 · Explicable.** Cada respuesta dice qué entendió ("He entendido: …"), qué supuso y de dónde sale cada cifra.
- **G6 · Barata y rápida.** La mayoría de las preguntas se responden con 0 o 1 llamadas al LLM.

### 1.2 No-objetivos
- Series temporales, tendencias o comparaciones con otros meses: solo existe el cierre cargado (más Q1 donde la carga lo tenga).
- Previsiones, estimaciones o "qué pasaría si".
- SQL escrito por el LLM, o cualquier cálculo hecho por el LLM.
- Acciones de escritura desde el chat (marcar Missing Rev como recuperable, cambiar umbrales).
- Respuestas en inglés: se aceptan preguntas en inglés o mezcladas y se responde en español.
- Personalización más allá del contexto de lente o bloque que manda el portal.
- Exponer filas de Book1 con detalle de contrato: siguen saliendo solo agregados, como mucho 200 filas.

### 1.3 SLOs de producto
Cada SLO tiene una medida, un objetivo, una alarma y un sitio donde se mide (§10). "Pass" significa CORRECT, o HONEST-NO cuando el comportamiento esperado era honest-no, refuse o clarify (la definición de `grade_qset2.py`).

| # | SLO | Medida | Objetivo | Alarma | Dónde |
|---|---|---|---|---|---|
| S-1 | Correcta en lo no visto | Pass, por mayoría de 3 ejecuciones, en el hold-out de qset2 **y** en qset3 | ≥ 90 % en cada uno | < 85 % | Puerta de promoción |
| S-2 | Conversaciones | Conversaciones con todos los turnos en pass | ≥ 80 % | < 70 % | Puerta |
| S-3 | **Cero WRONG-VERIFIED** | Turnos erróneos con `verified=true`, en cualquier ejecución | **0** | ≥ 1 (bloquea) | CI (golden), nightly (banco), puerta |
| S-4 | Cero cifras inventadas | Números de la respuesta sin hecho de origen | **0** | ≥ 1 (bloquea; para Consulta, 06 §5) | Todas |
| S-5 | Falso rechazo | (`failed` + UNVERIFIED) / turnos con respuesta esperada | ≤ 5 % | > 8 % | Nightly, puerta |
| S-6 | Determinismo en caliente | El mismo turno 3 veces con caché: plan canónico y hash de la respuesta idénticos | 100 % | < 100 % (bloquea) | CI (con translator grabado), nightly |
| S-7 | Determinismo en frío | Caché desactivada, 3 ejecuciones: plan canónico idéntico | ≥ 97 % de los turnos | < 95 % | Nightly |
| S-8 | Estabilidad de la nota | Turnos que cambian de nota entre 3 ejecuciones en frío | ≤ 2 % (v2: 11 %) | > 4 % | Nightly, puerta |
| S-9 | Latencia | Extremo a extremo en `/api/ask` | p50 ≤ 6 s · p95 ≤ 15 s · acierto de caché p95 ≤ 2 s | p95 > 20 s (límite de la puerta ADR-0038) | Nightly, producción |
| S-10 | Coste | € por pregunta (tokens del LLM) | mediana ≤ 0,03 € · p95 ≤ 0,10 € (NFR-06) | p95 > 0,10 € | Nightly, producción |
| S-11 | Disponibilidad | Preguntas con resultado (no `unavailable`) cuando el motor está arriba | ≥ 99 % en horario laboral | < 97 % | Producción |
| S-12 | Degradación | Con el LLM caído: aciertos de caché, recognisers deterministas, glosario y rechazos siguen respondiendo; el resto da "Consulta no disponible: <motivo>", nunca una cifra | 100 % de comportamiento correcto | cualquier cifra sin verificar | Test de caos en CI (`LLM=down`) |

## 2 · Arquitectura y flujo de datos

### 2.1 Diagrama
```mermaid
flowchart TD
    Q["POST /api/ask<br/>{question, conversation_id, context}"] --> N["1 · Normalizar<br/>NFKC, pliegue de typos, números es-ES"]
    N --> G{"2 · Guardia de políticas<br/>(rechazo determinista)"}
    G -- rechazo --> AR["Plantilla de rechazo"]
    G -- ok --> M["3 · Resolutor de menciones<br/>entidades · métricas · números+unidad<br/>ordinales · referencias · señales"]
    ST[("Estado de conversación<br/>turn.state_json")] --> M
    M --> D{"4 · Reconocedores deterministas<br/>glosario · parche corto · meta"}
    D -- reconocido --> B
    D -- no --> C0{"5 · Caché T0<br/>pregunta+estado canónicos"}
    C0 -- acierto --> B
    C0 -- fallo --> C1{"Caché T1<br/>plantilla deslexicalizada"}
    C1 -- acierto --> B
    C1 -- fallo --> L["6 · Translator LLM<br/>JSON schema · ejemplos K=6<br/>emite TurnPlan con ids"]
    EX[("Biblioteca de ejemplos validados")] --> L
    L --> V["7 · Validar + ligar + canonizar<br/>(QV-01…QV-30)"]
    V -- error, 1 reparación --> L
    V --> B["8 · Plan ligado (BoundQuery)<br/>plan_hash"]
    B --> P["9 · Aplicar parche al foco → Query completa"]
    P --> CP["10 · Compilador QPL<br/>forma normal del perímetro<br/>→ AggregateRequest (ADR-0024)"]
    CP --> X["11 · Ejecutor<br/>DAG de pasos · caché de peticiones"]
    X --> R[("FinancialsRepository<br/>+ fuentes meta")]
    R --> X
    X --> O["12 · Constructores de salida<br/>Facts con procedencia"]
    O --> A["13 · Capa de respuesta<br/>plantillas + visual policy<br/>(+ redacción LLM opcional con tokens)"]
    A --> VF{"14 · Verificador v3<br/>VC-01…VC-13"}
    VF -- pasa --> OUT["AskResponse + outcome<br/>+ state_json + trace"]
    VF -- fallo de plan --> L
    VF -- fallo tras reintento --> FB["Fallback honesto<br/>He entendido… + opciones"]
    OUT --> ST
    OUT --> TR[("Traza por pregunta")]
```

### 2.2 Flujo paso a paso (contratos entre pasos)
| # | Paso | Quién | Entrada → salida | Presupuesto |
|---|---|---|---|---|
| 1 | Normalizar | código | `str` → `NormQuestion{raw, text, folded, tokens, numbers[]}` | 10 ms |
| 2 | Guardia | código | `NormQuestion` → `Refusal | None` (§9.3) | 5 ms |
| 3 | Menciones | código | `NormQuestion + State + Catalog + DataAccess` → `MentionTable` | 150 ms |
| 4 | Reconocedores | código | `MentionTable + State` → `TurnPlan | None` | 20 ms |
| 5 | Caché | código | clave canónica → `BoundQuery | None` | 20 ms |
| 6 | Translator | **LLM** | prompt → `TurnPlan` (JSON validado por esquema) | 8 s p95 |
| 7 | Validar/ligar | código | `TurnPlan + MentionTable + State` → `BoundTurn | QplError` | 50 ms |
| 9 | Parche | código | `BoundPatch + State.focus` → `BoundQuery` | 5 ms |
| 10 | Compilar | código | `BoundQuery` → `ExecPlan{steps[CompiledStep{requests[], post_ops}]}` | 30 ms |
| 11 | Ejecutar | código | `ExecPlan` → `StepResult[]` (sumas base → KPIs) | 1,5 s |
| 12 | Salida | código | `StepResult` → `OutputDoc{facts[], findings[], data}` | 50 ms |
| 13 | Respuesta | código (+LLM opcional) | `OutputDoc[]` → `AnswerDoc` → `answer_md + components` | 50 ms (+5 s) |
| 14 | Verificar | código | todo lo anterior → `Verdict` | 100 ms |

### 2.3 Disposición del código
Todo lo nuevo vive en `backend/app/agents/consulta/v4/`; no se toca `v2/` mientras convivan.
```
backend/app/agents/consulta/v4/
  pipeline.py            # answer_v3(question, context, history) -> AskResult (mismo tipo que v2)
  ingress/normalize.py   # NormQuestion, números es-ES, pliegue de typos
  ingress/guard.py       # políticas de rechazo RF-* (§9.3)
  resolve/lexicon.py     # léxico compilado desde semantic_layer + valores de la carga
  resolve/mentions.py    # MentionTable (tramos, candidatas, exact|alias|near|none)
  resolve/recognizers.py # glosario, parches cortos, meta directa (sin LLM)
  qpl/schema.py          # §3.1 (pydantic)
  qpl/validate.py        # QV-01…QV-30
  qpl/bind.py            # TurnPlan (ids) -> BoundTurn (etiquetas, valores)
  qpl/canonical.py       # forma canónica + plan_hash
  qpl/patch.py           # aplicar parches al foco
  qpl/describe.py        # "He entendido: …" determinista desde el plan ligado
  translate/prompt.py    # prompt del translator (vocabulario de vocab.py + gramática)
  translate/examples.py  # biblioteca y recuperación BM25 determinista
  translate/backends.py  # ClaudeCliTranslator | AzureOpenAITranslator | ReplayTranslator (tests)
  cache/store.py         # T0, T1 y caché de respuestas (sqlite local / Postgres en Azure)
  compile/perimeter.py   # forma normal con signo (§5.2)
  compile/measures.py    # medidas, derivadas y mapa de comparaciones -> medidas base
  compile/compiler.py    # BoundQuery -> ExecPlan
  execute/executor.py    # DAG, refs, caché de peticiones, post-ops
  execute/postops.py     # significancia, condición, orden, límite, materialidad
  outputs/*.py           # un constructor por salida (valor, ranking, conteo, …)
  meta/sources.py        # alerts, reconciliation, data_quality, provenance, load, alert_rules, missing_rev_tracking
  state/model.py         # ConversationState (§6)
  answer/templates.py    # plantillas por salida (es-ES)
  answer/render.py       # AnswerDoc -> answer_md + components (visual policy)
  answer/wording.py      # pasada de redacción opcional, con tokens
  verify/checks.py       # VC-01…VC-13
  verify/verdict.py      # outcome, reintento y fallback
  policy/policies.py     # HN-*, CL-*, RF-* cargadas de config
  trace.py               # traza por pregunta (§11)
backend/config/consulta_v3/
  policies.yaml          # reglas de §9 parametrizadas
  examples/*.yaml        # biblioteca de ejemplos validados (sin cifras)
  templates.es.yaml      # textos de plantilla
backend/config/semantic_layer.yaml   # + secciones nuevas (§3.2)
```

## 3 · QPL: el lenguaje del plan de consulta

### 3.1 Esquema tipado (pydantic v2)
Hay dos niveles con el mismo esquema:

- **`TurnPlan`**: lo que emite el translator (LLM) o un reconocedor. Usa ids de mención (`m1`) y de número (`n1`).
- **`BoundTurn` / `BoundQuery`**: lo que produce `bind.py`. Usa etiquetas canónicas y valores en unidades del motor. **Es lo único que se ejecuta, se persiste y se cachea.**

Los nodos `PMention`, `PFilter` y `Threshold.number` / `Threshold.value` tienen reglas distintas en cada nivel (QV-03, QV-04).

```python
# backend/app/agents/consulta/v4/qpl/schema.py
from __future__ import annotations
from typing import Annotated, Literal, Union
from pydantic import BaseModel, ConfigDict, Field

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
    key: str                                   # clave del catálogo: KPI de kpis.py o derived_measures
    variant: Literal["estandar", "operations"] = "estandar"   # solo B/(W) Plan (ADR-0003)
    vs: Vs | None = None

# ---------------------------------------------------------------- perímetro (álgebra)
class PAll(_M):
    op: Literal["all"] = "all"

class PMention(_M):                            # solo en TurnPlan: el código decide la lectura (§9.2)
    op: Literal["mention"] = "mention"
    id: MentionId
    reading: str | None = None                 # id de lectura de la MentionTable; None = la política decide

class PFilter(_M):                             # solo en BoundQuery (lo emite el código, nunca el LLM)
    op: Literal["filter"] = "filter"
    dim: str                                   # dimensión de semantic_layer
    values: tuple[str | None, ...] = Field(min_length=1)   # etiquetas canónicas; None = en blanco

class PSet(_M):
    op: Literal["set"] = "set"
    name: str                                  # named_sets: small_accounts, not_assigned, top_client, mid_market, …
    member: str | None = None                  # responsable_block: NS|JMP|…; None = todo el conjunto

class PLens(_M):
    op: Literal["lens"] = "lens"
    lens: Literal["cg-lead", "top-clients", "clusters", "mid-market", "responsable"]

class PUnion(_M):
    op: Literal["union"] = "union"
    args: tuple["Perimeter", ...] = Field(min_length=2, max_length=4)

class PIntersect(_M):
    op: Literal["intersect"] = "intersect"
    args: tuple["Perimeter", ...] = Field(min_length=2, max_length=4)

class PNot(_M):                                # «todos menos X», «y el resto»
    op: Literal["not"] = "not"
    arg: "Perimeter"
    within: "Perimeter" = PAll()

class ResultRef(_M):
    turn: int = Field(0, ge=-8, le=0)          # 0 = este turno; -1 = el anterior …
    step: StepId | Literal["last"] = "last"
    select: Literal["all", "first", "last", "worst", "best", "nth", "named"] = "all"
    n: int | None = Field(None, ge=1, le=50)   # select=nth (orden mostrado al usuario)
    mention: MentionId | None = None           # select=named («ese, Sonae»)

class PRef(_M):
    op: Literal["ref"] = "ref"
    ref: ResultRef

Perimeter = Annotated[
    Union[PAll, PMention, PFilter, PSet, PLens, PUnion, PIntersect, PNot, PRef],
    Field(discriminator="op"),
]

# ---------------------------------------------------------------- ejes de agrupación
class Axis(_M):
    kind: Literal["dim", "set", "measure_axis"]
    name: str            # dim: "Sub-CG", "Master Client Level 1 Name"…; set: "responsable_block"; measure_axis: "backlog_trimestre"

# ---------------------------------------------------------------- condiciones (booleanas)
class Threshold(_M):
    number: NumberId | None = None             # TurnPlan: número leído por el resolutor (valor + unidad)
    value: float | None = None                 # BoundQuery: en unidades del motor; en TurnPlan solo se admite 0
    unit: EngineUnit | None = None             # BoundQuery: obligatorio

class Cmp(_M):
    op: Literal["cmp"] = "cmp"
    measure: MeasureSpec
    cmp: Literal["<", "<=", ">", ">=", "==", "!="]   # "==" 0 ≡ |x| < 0,005 (misma regla que v2 `meets`)
    threshold: Threshold

class InRef(_M):                               # pertenencia a un resultado («los que tienen alerta»)
    op: Literal["in"] = "in"
    ref: ResultRef

class And(_M):
    op: Literal["and"] = "and"
    args: tuple["Cond", ...] = Field(min_length=2, max_length=4)

class Or(_M):
    op: Literal["or"] = "or"
    args: tuple["Cond", ...] = Field(min_length=2, max_length=4)

class Not(_M):
    op: Literal["not"] = "not"
    arg: "Cond"

Cond = Annotated[Union[Cmp, InRef, And, Or, Not], Field(discriminator="op")]

# ---------------------------------------------------------------- orden, materialidad, tiempo
class Order(_M):
    by: MeasureSpec | Literal["label", "first_appearance"]
    dir: Literal["asc", "desc", "abs"]          # abs = mayor |valor| primero

Tri = Literal["default", "yes", "no"]

class Materiality(_M):
    min_base: Literal["default", "none"] = "default"   # default = params.rank_min_base si se ordena por ratio/pct/pp
    exclude_small_accounts: Tri = "default"            # default por política (§9.1 HN, ranking de clientes)
    exclude_not_assigned: Tri = "default"

class Time(_M):
    period: Literal["loaded", "q1", "other"] = "loaded"
    asked: str | None = None                   # texto del periodo pedido (para el sin_fuente)

# ---------------------------------------------------------------- especificaciones por salida
Output = Literal[
    "valor", "ranking", "conteo", "composicion", "puente", "drivers", "contribucion",
    "comparar", "acciones", "meta", "definicion", "aclarar", "sin_fuente",
]

class Sides(_M):                               # comparar: N perímetros × M medidas
    perimeters: tuple[Perimeter, ...] = Field(min_length=2, max_length=6)
    winner: Literal["max", "min", "none"] = "none"   # por la primera medida; "peor" = min de una B/(W)

class MetaSpec(_M):
    source: Literal["alerts", "alert_rules", "reconciliation", "data_quality",
                    "provenance", "load", "missing_rev_tracking"]
    severity: Literal["ALERTA", "REVISAR"] | None = None
    lens: str | None = None
    rule: str | None = None                    # id de config/alerts.yaml
    sheet: str | None = None                   # reconciliation
    target: ResultRef | None = None            # provenance: «¿de dónde sale esta cifra?»

class DefinitionSpec(_M):
    term: MentionId | str                      # mención de tipo glosario/métrica/dimensión, o clave del glosario

class ClarifySpec(_M):                         # el LLM nombra el hueco; las opciones las construye el código
    slot: Literal["metric", "perimeter", "reading", "comparison", "output", "population"]
    mention: MentionId | None = None

class NoSource(_M):                            # solo válido si el catálogo lo prueba (HN-1…HN-6)
    reason: Literal["topic", "period", "metric", "entity", "measure_combo", "unit"]
    topic: str | None = None                   # clave de semantic_layer.no_source
    mention: MentionId | None = None

# ---------------------------------------------------------------- paso, consulta, parche, rechazo
class Step(_M):
    id: StepId
    output: Output
    measures: tuple[MeasureSpec, ...] = Field(default=(), max_length=6)
    perimeter: Perimeter = PAll()
    group_by: tuple[Axis, ...] = Field(default=(), max_length=2)
    population: Axis | Literal["rows"] | None = None   # conteo: qué se cuenta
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
    show: tuple[StepId, ...] = ()              # pasos visibles, en orden; () = el último

# Operaciones de parche sobre el foco (§6.3). Cada una toca un solo hueco.
class SetMeasures(_M):    op: Literal["set_measures"] = "set_measures";   measures: tuple[MeasureSpec, ...]
class ReplaceMeasure(_M): op: Literal["replace_measure"] = "replace_measure"; new: MeasureSpec; old: str | None = None
class AddMeasure(_M):     op: Literal["add_measure"] = "add_measure";     measure: MeasureSpec
class SetVs(_M):          op: Literal["set_vs"] = "set_vs";               vs: Vs | None
class SwapMention(_M):    op: Literal["swap"] = "swap";                   new: MentionId; reading: str | None = None
class SetPerimeter(_M):   op: Literal["set_perimeter"] = "set_perimeter"; perimeter: Perimeter
class Narrow(_M):         op: Literal["narrow"] = "narrow";               perimeter: Perimeter     # intersect con el actual
class Widen(_M):          op: Literal["exclude"] = "exclude";             perimeter: Perimeter     # not(...) within actual
class SetGroupBy(_M):     op: Literal["set_group_by"] = "set_group_by";   group_by: tuple[Axis, ...]
class SetCondition(_M):   op: Literal["set_condition"] = "set_condition"; condition: Cond | None
class AddCondition(_M):   op: Literal["add_condition"] = "add_condition"; condition: Cond     # AND con la actual
class SetOrder(_M):       op: Literal["set_order"] = "set_order";         order: Order | None; limit: int | None = None
class SetOutput(_M):      op: Literal["set_output"] = "set_output";       output: Output
class Focus(_M):          op: Literal["focus"] = "focus";                 ref: ResultRef           # «el segundo», «ese»
class SetMateriality(_M): op: Literal["set_materiality"] = "set_materiality"; materiality: Materiality

PatchOp = Annotated[
    Union[SetMeasures, ReplaceMeasure, AddMeasure, SetVs, SwapMention, SetPerimeter, Narrow, Widen,
          SetGroupBy, SetCondition, AddCondition, SetOrder, SetOutput, Focus, SetMateriality],
    Field(discriminator="op"),
]

class Patch(_M):
    type: Literal["patch"] = "patch"
    pop: int = Field(0, ge=0, le=4)            # «volviendo a lo de antes» = 1 (§6.4)
    ops: tuple[PatchOp, ...] = Field(min_length=1, max_length=6)

class Refusal(_M):
    type: Literal["refusal"] = "refusal"
    policy: Literal["injection", "role_play", "estimation", "unit_mix", "out_of_scope", "row_detail"]

TurnPlan = Annotated[Union[Query, Patch, Refusal], Field(discriminator="type")]
```

*Nota de implementación:* las clases de parche van una por bloque en el código real (en el esquema se compactan con `;` solo para que se lean juntas). `model_rebuild()` resuelve las referencias hacia delante (`"Perimeter"`, `"Cond"`). El esquema JSON del translator se genera con `TypeAdapter(TurnPlan).json_schema()`, quitando `PFilter` y `Threshold.value`, que el LLM no puede emitir. Se versiona en `translate/turnplan.schema.json`, y un test de deriva lo compara con el modelo.

### 3.2 Extensiones de `semantic_layer.yaml` (el catálogo decide)
Todo lo que el QPL nombra existe aquí, y solo aquí. Si el LLM nombra algo que no está, QV-02 lo rechaza. Las fórmulas se evalúan **sobre las sumas del grupo** (K-013). La unidad se comprueba al cargar el fichero: una fórmula que mezcla k$ con k€ hace fallar el arranque y su test.

```yaml
measure_kinds:            # tipo de cada KPI -> formas de comparación admitidas (QV-08)
  amount:   {units: [k$, k€], forms: [abs, pct, attainment]}
  pct_ratio: {units: [ratio], forms: [pp, bps]}        # CCI%, GILC%, BD% Rev, CCI% incl. MR
  multiple: {units: [ratio, months], forms: [abs, pct]} # B2B, Backlog Months (no son porcentajes)

derived_measures:         # mini-lenguaje: sum, sub, div (Excel: den=0 -> 0 + flag n/s), const
  - {key: "Revenue vs Plan %",  kind: pct_ratio, unit: ratio, expr: "div(Revenue B/(W) Plan, Revenue Plan)"}
  - {key: "Sales vs Plan %",    kind: pct_ratio, unit: ratio, expr: "div(Sales B/(W) Plan, Sales Plan)"}
  - {key: "Revenue Attainment", kind: pct_ratio, unit: ratio, expr: "div(Revenue, Revenue Plan)"}   # cumplimiento
  - {key: "Sales Attainment",   kind: pct_ratio, unit: ratio, expr: "div(Sales, Sales Plan)"}
  - {key: "B2B Plan",           kind: multiple,  unit: ratio, expr: "div(Sales Plan, Revenue Plan)"}
  - {key: "Backlog Months",     kind: multiple,  unit: months, expr: "div(Current FY Backlog, Revenue)"}  # = v2 derive=backlog_meses
  - {key: "Backlog after Next FY", kind: amount, unit: k$, expr: "sub(sub(Total Backlog, Current FY Backlog), Next FY Backlog)"}

comparisons:              # (medida, base, forma) -> clave ejecutable. Combinación ausente = sin_fuente(measure_combo)
  Revenue:     {plan: {abs: "Revenue B/(W) Plan", pct: "Revenue vs Plan %", attainment: "Revenue Attainment"},
                lfy:  {abs: "Revenue B/(W) LFY", pct: "Rev GILC%"}}          # LFY abs en k€ (K-030)
  Sales:       {plan: {abs: "Sales B/(W) Plan", pct: "Sales vs Plan %", attainment: "Sales Attainment"},
                lfy:  {abs: "Sales B/(W) LFY", pct: "Sales GILC%"}}
  Contract CI: {plan: {abs: "Contract CI B/(W) Plan"}}                         # registrar el KPI en kpis.py (P0)
  "CCI%":      {plan: {pp: "CCI% B/(W) Plan", bps: "CCI% B/(W) Plan"},           # bps = misma cifra ×10.000 al formatear
                lfy:  {pp: "CCI% B/(W) LFY", bps: "CCI% B/(W) LFY"}}
  B2B:         {plan: {abs: "sub(B2B, B2B Plan)"}}
  Missing Revenues: {}     # sin plan ni LFY: sin_fuente(measure_combo) con motivo del catálogo
  Total Backlog: {}        # el backlog no tiene plan ni Prior Year en Book1
  no_source_reasons:
    Missing Revenues: "Missing Revenues no tiene plan ni año anterior en Book1."
    Total Backlog: "El backlog son contratos firmados: Book1 no trae plan ni año anterior de backlog."

named_sets:
  small_accounts: {dim: Sub-CG, values: ["0"], label: "pequeñas cuentas (Sub-CG «0»)"}           # K-074
  not_assigned:   {dim: Master Client Level 1 Name, values: ["Not Assigned"], label: "cliente «Not Assigned»"}
  top_client:     {dim: Sub-CG, values: ["Top Client"], label: "Top Client"}
  mid_market:     {dim: Segment, values: ["MM-PRD"], label: "Mid Market (MM-PRD)"}
  industrial:     {dim: Sub-CG, values: [A&D, AUTO SUPP, I&S, IE, MOBILITY], label: "Industriales"}
  responsable_block:                                   # nivel de group_by y perímetro; Sub-Ind como las lentes (D6)
    from_lenses: responsable                           # miembros y Sub-Ind leídos de config/lenses.yaml + views/responsable-*.yaml
    members: [NS, JMP, AM, AG, BP, JC, MO]
    extra_member: {key: fuera_de_portfolio, label: "Fuera de portfolio", expr: "not(responsable_block)"}  # K-078

measure_axes:             # «backlog por trimestre»: una palabra -> un conjunto de columnas de medida
  backlog_trimestre: {label: "Trimestre (backlog FY actual)", unit: k$,
                      members: {Q1: Current FYQ1 Backlog, Q2: Current FYQ2 Backlog, Q3: Current FYQ3 Backlog, Q4: Current FYQ4 Backlog}}
  backlog_horizonte: {label: "Horizonte del backlog", unit: k$,
                      members: {"FY actual": Current FY Backlog, "FY siguiente": Next FY Backlog, "Posterior": "Backlog after Next FY"}}

populations:              # qué se cuenta en `conteo` y sobre qué universo («N de M»)
  clientes: {axis: {kind: dim, name: Master Client Level 1 Name}, universe: "clientes con filas de P&L (MMB)",
             exclude: [not_assigned]}                   # g-r5: «92 de 196», no «de 210»
  bloques:  {axis: {kind: set, name: responsable_block}}
  sub_cg:   {axis: {kind: dim, name: Sub-CG}}
  clusters: {axis: {kind: dim, name: Cluster}}
  mm_clusters: {axis: {kind: dim, name: MM-Cluster}, requires: mid_market}
  rows:     {source: "filas de Book1 del tipo de fila de la medida con |importe| > 0,005"}

ambiguities:              # política CL-* (§9.2): lecturas, defecto y la línea que lo dice
  - id: transportation_cluster
    match: {mention_type: dim_value, values_in: [Cluster, MM-Cluster]}      # genérico: cualquier valor en ambas
    readings: [{dim: Cluster}, {dim: MM-Cluster, with: mid_market}]
    default: {if_context: mid_market, pick: 1, else: 0}
    note: "Leo «{label}» como {reading}; en {other} sería otra cifra."
  - id: portugal
    match: {mention_label: portugal}
    readings: [{dim: Sub-CG, value: PORTUGAL}, {dim: "Country/ Location", value: Portugal}, {dim: MM-Cluster, value: PRD-Portugal, with: mid_market}]
    default: {if_paired_with_country: 1, if_context: mid_market, pick: 2, else: 0}
  - id: bw_variant
    match: {measure_family: bw_plan, perimeter: total}
    readings: [{variant: estandar}, {variant: operations}]
    default: {pick: 0}                                  # ADR-0003
  - id: cartera_bloque
    match: {mention_type: block}
    readings: [{set: responsable_block}, {dim: Portfolio}]
    default: {pick: 0, other_reading_line_if_diff_pct: 0.01}   # D6: las lentes mandan
  - id: vendimos
    match: {lemma: vender}
    readings: [{measure: Sales}, {measure: Revenue}]
    default: {pick: 0}
  - id: mejor_cliente
    match: {pattern: superlative_without_measure}
    readings: [{measure: Revenue}, {measure: CCI%}, {measure: Rev GILC%}]
    default: none                                       # -> aclarar

lexicon_extras:           # señales que el resolutor marca como mención (no son entidades)
  vs_plan:  [frente al plan, vs plan, contra plan, respecto al plan, desviación, gap, b/(w)]
  vs_lfy:   [año pasado, lfy, interanual, yoy, frente al año anterior]
  forms:    {pct: ["en %", "en porcentaje", "porcentual"], attainment: [cumplimiento, "llegan al plan", "% del plan"], bps: [pb, bps, puntos básicos], pp: [pp, puntos]}
  outputs:  {conteo: [cuántos, cuántas, número de], drivers: ["por qué", "qué explica", "de dónde viene"], acciones: ["qué hago", "prioridades", "temas para el comité"],
             composicion: [reparto, desglose, composición, peso], comparar: [" vs ", frente a, compara, "o "], ranking: [top, ranking, "los N", peores, mejores]}
  refs:     {ordinal: [primero, segundo, tercero, cuarto, quinto, último], anaphora: [ese, esa, esos, esas, "de esos", "lo de antes"]}
```

### 3.3 Reglas de validación (QV)
`validate.py` las aplica en orden. La primera que falla devuelve `QplError{code, path, message_es, hint}`. El código viaja tal cual al LLM en la reparación y se registra en la traza. Cada regla tiene un test positivo y uno negativo (`tests/consulta_v3/test_qpl_validate.py`).

| Código | Regla |
|---|---|
| QV-01 | El JSON cumple el esquema `TurnPlan`: `extra="forbid"`, discriminadores, rangos. |
| QV-02 | Cada `MeasureSpec.key`, `Axis.name`, `PSet.name/member`, `PLens.lens`, `MetaSpec.rule/lens` y `NoSource.topic` existe en el catálogo. |
| QV-03 | En un `TurnPlan` no hay `PFilter` ni `Threshold.value ≠ 0`: el LLM no escribe etiquetas ni cifras. Un número siempre es `Threshold.number`. |
| QV-04 | Cada `MentionId` y `NumberId` existe en la `MentionTable`, y su tipo encaja con el uso: entidad o valor de dimensión en un perímetro, número en un umbral, glosario o métrica en una definición. |
| QV-05 | **Cobertura de menciones.** Toda mención de tipo entidad, métrica, número, comparación, salida o referencia se consume en el plan, o figura en `ignored` porque la política la permite ignorar (cortesía, muletillas). Una mención sin consumir es un error (es el "filtro soltado en silencio" de v2). |
| QV-06 | **Procedencia del perímetro.** Cada átomo del perímetro ligado sale de una mención, del foco del estado (parche), del contexto de lente o bloque del portal, o de un `named_set` por defecto de la política. Nada más (equivale a semcheck (i)). |
| QV-07 | Ningún paso combina k$ con k€ en una misma operación (`sum`/`sub` de derivadas, umbral con unidad distinta a la de la medida). Comparar en `comparar` es válido: se muestran por separado. |
| QV-08 | `Vs.form` es una de las formas admitidas por `measure_kinds` del tipo de la medida, y `comparisons[medida][base][forma]` existe. Si no existe, el plan debe ser `sin_fuente(measure_combo)` con el motivo del catálogo. |
| QV-09 | Unidad del umbral. El número ligado se convierte a unidades del motor según la medida: `1 M$` pasa a 1000 k$; `50 %` sobre CCI% pasa a 0,5; "0,5" sobre B2B se queda en 0,5; `2 pp` pasa a 0,02; `6 meses` pasa a 6 months. Las reglas de número están en §4.2. Si la unidad leída es incompatible, el error es QV-09. |
| QV-10 | `group_by`: como mucho 2 ejes, sin repetir, y cada uno agrupable (`Dimension.groupable`). MM-Cluster solo con el perímetro dentro de `mid_market` (K-059): el ligado lo añade si el eje vino de una mención en contexto MM; si no, error. |
| QV-11 | Una jerarquía cruzada no se mezcla: Cluster no cuelga de Sub-Ind (K-058). `group_by` de dos ejes requiere que la combinación esté declarada en `hierarchy`, o `kind: cross` con una nota. |
| QV-12 | `ranking` necesita `group_by` u `order`. Si no trae `limit`, aplica el defecto de la política (5). Con `condition`, lista **todos** los que cumplen hasta 50 (CL-6), y `limit` se ignora salvo que el usuario dé un número. |
| QV-13 | `conteo` necesita `population`, y `population` tiene que estar en `populations`. Con `rows`, cada medida debe tener un tipo de fila único (K-060). |
| QV-14 | `comparar` necesita `sides` con 2–6 perímetros y ≥ 1 medida. Todos los lados se ligan a la **misma familia de dimensión** cuando vienen de menciones del mismo tipo: «Spain frente a Portugal» va a Country en los dos lados (resuelve el caso bank CT-12). |
| QV-15 | `puente`, `drivers` y `contribucion` necesitan una medida con base de comparación (`vs`). `puente` solo con importes (`amount`). `contribucion` admite `amount` y `pct_ratio`. |
| QV-16 | `composicion` solo con medidas aditivas (`additive: true`) o con un `measure_axis`. Si los signos son mixtos se calcula igual, pero no se muestran cuotas (CL-7). |
| QV-17 | `time.period = other` obliga a `output = sin_fuente(period)`. `q1` solo si la carga tiene filas con `Quarter = Q1`; si no, `sin_fuente(period)`. |
| QV-18 | `ResultRef` resuelve: `turn` dentro de la historia, `step` existe y tiene filas, `nth ≤ filas mostradas`, `named` encuentra la mención entre las filas, y el `load_id` del resultado coincide con la carga actual (si no, §6.6). |
| QV-19 | Referencias entre pasos sin ciclos y solo hacia atrás (`s2` puede referenciar `s1`, no al revés). |
| QV-20 | `meta` necesita `MetaSpec`. `provenance` necesita un `target` o un perímetro con medida. `alerts` admite un perímetro, que se acota con los filtros propios de cada lente (ADR-0028, igual que ISSUE-029). |
| QV-21 | `definicion` resuelve el término a una entrada del glosario, a un KPI (su `formula` del catálogo) o a una dimensión (su descripción). Un término sin entrada es `sin_fuente(topic)` con el término. |
| QV-22 | `sin_fuente` solo si el catálogo lo prueba (HN-1…HN-6, §9.1). Si las menciones resuelven a objetos del catálogo con datos, no es válido: el caso «no hay filas sin asignar» de v2 queda prohibido por construcción. |
| QV-23 | `aclarar` necesita un `slot`, y la política debe permitir preguntar (CL-1…CL-3). Si existe un defecto, no se pregunta: se responde con el supuesto (QV-23 lo rechaza y el ligado aplica el defecto). |
| QV-24 | Un `Refusal` necesita la señal de la guardia, o una mención de tipo `refusal_cue` en la tabla. Un rechazo sin señal es un error, y se repara una vez. |
| QV-25 | Topes: ≤ 6 pasos, ≤ 6 medidas por paso, ≤ 8 términos en la forma normal del perímetro (§5.2) y ≤ 24 peticiones estimadas. Si se pasa: `aclarar(output)` con la sugerencia de partir la pregunta. |
| QV-26 | `Patch` solo con un foco en el estado; si no lo hay, error: "no hay conversación previa". `SwapMention.new` debe ser del mismo tipo de mención que un átomo del perímetro del foco, y sustituye **solo** ese átomo (la regla de «¿y ELE?» de g-r6). |
| QV-27 | Tras aplicar el parche, la `Query` resultante vuelve a pasar QV-02…QV-25. |
| QV-28 | `Materiality.exclude_small_accounts = "no"` en un ranking de clientes exige la mención explícita («incluye las pequeñas cuentas»). |
| QV-29 | `show` solo nombra pasos que existen. Un paso no mostrado tiene que estar referenciado por otro. |
| QV-30 | **Forma canónica idempotente:** `canonical(canonical(p)) == canonical(p)`. Es una propiedad testeada con hypothesis, no una comprobación en tiempo de ejecución. |

### 3.4 Ejemplos trabajados
Convenciones de cada ejemplo:

- Primero va la pregunta y la tabla de menciones que produce el resolutor (abreviada).
- Después va el `TurnPlan` que emite el LLM o un reconocedor, con su campo `"_"` como comentario (no forma parte del JSON).
- Por último, la salida y lo que añade el código al ligar.

Ninguna cifra aparece aquí: las calcula el motor. Los ejemplos con `history` son multiturno. Los ejemplos E01–E18 más los de conversación C1–C4 sirven de semilla para la biblioteca (`config/consulta_v3/examples/`), deslexicalizados.

**E01 · Valor frente a plan.** «¿Cómo va Airbus frente al plan?»
Menciones: `m1` cliente AIRBUS (alias, exact) · `m2` vs_plan.
```json
{"type":"query","steps":[{"id":"s1","output":"valor",
  "measures":[{"key":"Revenue"},{"key":"Revenue","vs":{"base":"plan","form":"abs"}},{"key":"Revenue","vs":{"base":"plan","form":"pct"}}],
  "perimeter":{"op":"mention","id":"m1"}}]}
```
- Salida `valor`: tarjeta KPI con real, plan, B/(W) y %.
- Supuesto declarado: «Asumo Revenue» (CL-4: sin métrica, el defecto es Revenue).
- El perímetro es «Cliente AIRBUS en todos los Sub-CG» (g14).

**E02 · El ejemplo de la reunión: desviación frente al año pasado.** «Los tres clientes con más desviación respecto al año pasado»
Menciones: `m1` vs_lfy · `n1` 3 (count) · `m2` axis cliente · `m3` ranking.
```json
{"type":"query","steps":[{"id":"s1","output":"ranking",
  "measures":[{"key":"Revenue","vs":{"base":"lfy","form":"abs"}},{"key":"Revenue","vs":{"base":"lfy","form":"pct"}}],
  "group_by":[{"kind":"dim","name":"Master Client Level 1 Name"}],
  "order":{"by":{"key":"Revenue","vs":{"base":"lfy","form":"abs"}},"dir":"abs"},"limit":3}]}
```
- `limit:3` sale de `n1`, ligado por el código (el LLM emite `"limit":"n1"`, que no es válido; ver la nota bajo los ejemplos).
- La medida LFY abs se calcula en k€ (Restated − PY), con GILC% al lado. La cifra en pp de v2 ya no puede salir: QV-08 no admite `pp` para un importe.
- Se excluyen Not Assigned y Sub-CG 0, con nota (política).

**E03 · Medida relativa ordenada.** «Clusters ordenados del peor al mejor vs plan en %, solo 3»
```json
{"type":"query","steps":[{"id":"s1","output":"ranking",
  "measures":[{"key":"Revenue","vs":{"base":"plan","form":"pct"}}],
  "group_by":[{"kind":"dim","name":"Cluster"}],
  "order":{"by":{"key":"Revenue","vs":{"base":"plan","form":"pct"}},"dir":"asc"},"limit":3}]}
```
- La materialidad `default` aplica `rank_min_base` porque se ordena por un ratio.
- La nota lista los grupos excluidos por base pequeña.

**E04 · Conteo con condición compuesta y umbral en dinero.** «¿Cuántos clientes tienen CCI% negativo y más de 1 M$ de revenue?»
Menciones: `m1` conteo · `m2` population clientes · `m3` métrica CCI% · `m4` métrica Revenue · `n1` 1 M$ → 1000 k$.
```json
{"type":"query","steps":[{"id":"s1","output":"conteo","population":{"kind":"dim","name":"Master Client Level 1 Name"},
  "condition":{"op":"and","args":[
    {"op":"cmp","measure":{"key":"CCI%"},"cmp":"<","threshold":{"value":0}},
    {"op":"cmp","measure":{"key":"Revenue"},"cmp":">","threshold":{"number":"n1"}}]}}]}
```
- Salida: «N de M clientes» y la lista completa de los que cumplen (hasta 50), ordenada por Revenue.
- La condición se evalúa por cliente, sobre sus sumas.

**E05 · Medida derivada con condición dentro de un bloque.** «¿Qué clientes de AG tienen menos de 6 meses de backlog?»
```json
{"type":"query","steps":[{"id":"s1","output":"ranking",
  "measures":[{"key":"Backlog Months"}],
  "perimeter":{"op":"mention","id":"m1"},
  "group_by":[{"kind":"dim","name":"Master Client Level 1 Name"}],
  "condition":{"op":"cmp","measure":{"key":"Backlog Months"},"cmp":"<","threshold":{"number":"n1"}},
  "order":{"by":{"key":"Backlog Months"},"dir":"asc"}}]}
```
- `m1` se liga a `PSet(responsable_block, AG)`.
- `n1` vale 6 months.
- Sin `limit`, se listan todos los que cumplen (QV-12).

**E06 · Unión de perímetros.** «Top Client más Mid Market: revenue conjunto»
```json
{"type":"query","steps":[{"id":"s1","output":"valor","measures":[{"key":"Revenue"}],
  "perimeter":{"op":"union","args":[{"op":"mention","id":"m1"},{"op":"mention","id":"m2"}]}}]}
```
- `m1` se liga a `set top_client` y `m2` a `set mid_market`.
- El compilador aplica inclusión-exclusión, así que el solape se cuenta una vez (§5.2).
- La respuesta dice «Top Client ∪ Mid Market, sin contar dos veces el solape».

**E07 · Complemento.** «Revenue frente al plan sin las pequeñas cuentas»
```json
{"type":"query","steps":[{"id":"s1","output":"valor",
  "measures":[{"key":"Revenue"},{"key":"Revenue","vs":{"base":"plan","form":"abs"}}],
  "perimeter":{"op":"not","arg":{"op":"set","name":"small_accounts"}}}]}
```

**E08 · Un bloque como nivel.** «Los 3 bloques más flojos vs plan en % de revenue»
```json
{"type":"query","steps":[{"id":"s1","output":"ranking",
  "measures":[{"key":"Revenue","vs":{"base":"plan","form":"pct"}}],
  "group_by":[{"kind":"set","name":"responsable_block"}],
  "order":{"by":{"key":"Revenue","vs":{"base":"plan","form":"pct"}},"dir":"asc"},"limit":3}]}
```
Fuera de portfolio entra como el octavo miembro (`extra_member`) solo si se pide «incluido fuera de portfolio». Por defecto se nombra en una nota.

**E09 · Una medida como eje.** «Backlog por trimestre de este año»
```json
{"type":"query","steps":[{"id":"s1","output":"composicion","measures":[{"key":"Current FY Backlog"}],
  "group_by":[{"kind":"measure_axis","name":"backlog_trimestre"}],"time":{"period":"loaded"}}]}
```
«Este mes» y «este año» son palabras del periodo cargado (§4.2), así que ya no sale el «sin dato para ese periodo».

**E10 · N perímetros por M medidas.** «Airbus vs Amadeus: revenue y vs plan»
```json
{"type":"query","steps":[{"id":"s1","output":"comparar",
  "measures":[{"key":"Revenue"},{"key":"Revenue","vs":{"base":"plan","form":"abs"}}],
  "sides":{"perimeters":[{"op":"mention","id":"m1"},{"op":"mention","id":"m2"}],"winner":"max"}}]}
```
- Salida: una tabla de 2 × 2 con la diferencia y el ganador por la primera medida.
- VC-05 exige las dos medidas en la respuesta.

**E11 · Por qué (puente).** «¿Por qué estamos por debajo del plan de Revenue?»
```json
{"type":"query","steps":[{"id":"s1","output":"puente",
  "measures":[{"key":"Revenue","vs":{"base":"plan","form":"abs"}}],
  "group_by":[{"kind":"dim","name":"Sub-CG"}]}]}
```
- El puente va de plan a pequeñas cuentas, luego a los grupos materiales, luego al resto y por último al real.
- Identidad: Σ = B/(W) total (VC-06).
- El aviso de nodo dominante es obligatorio (VC-13).

**E12 · Contribución a una desviación de un ratio.** «¿Qué Sub-CG pesa más en la caída de margen frente al plan?»
```json
{"type":"query","steps":[{"id":"s1","output":"contribucion",
  "measures":[{"key":"CCI%","vs":{"base":"plan","form":"pp"}}],
  "group_by":[{"kind":"dim","name":"Sub-CG"}],
  "order":{"by":{"key":"CCI%","vs":{"base":"plan","form":"pp"}},"dir":"asc"},"limit":5}]}
```
Ordena por la contribución de cada grupo al pp total (efecto mezcla + efecto tasa, §5.4), no por su pp propio.

**E13 · Fuente meta: alertas.** «¿Qué alertas hay en rojo en Life Sciences?»
```json
{"type":"query","steps":[{"id":"s1","output":"meta","meta":{"source":"alerts","severity":"ALERTA"},
  "perimeter":{"op":"mention","id":"m1"}}]}
```
- `m1` es la palabra de industria «Life Sciences», que se liga a Sub-CG LS.
- «En rojo» se liga a ALERTA por el léxico; el LLM ve la mención `m2` (severity) y la usa.

**E14 · Procedencia (multiturno).** history: «Revenue de Grifols» → «¿De dónde sale esta cifra?»
```json
{"type":"query","steps":[{"id":"s1","output":"meta","meta":{"source":"provenance","target":{"turn":-1,"step":"last","select":"all"}}}]}
```
Salida: las filas de Book1 por tipo de fila, la hoja del PRD donde aparece, la carga (`load_id`, sha256 y fecha) y la fórmula del KPI. No da cifras nuevas: solo recuentos de filas, que también son hechos del motor.

**E15 · Honest-no probado por el catálogo.** «¿Cuál es el pipeline de Q4?»
```json
{"type":"query","steps":[{"id":"s1","output":"sin_fuente","no_source":{"reason":"topic","topic":"pipeline"}}]}
```
- El texto sale de `semantic_layer.no_source[pipeline].answer`.
- La mención «Q4» queda consumida por el topic.
- HN-1 se cumple porque el topic está en el catálogo.

**E16 · Aclaración sin defecto.** «¿Cuál es el mejor cliente?»
```json
{"type":"query","steps":[{"id":"s1","output":"aclarar","clarify":{"slot":"metric","mention":"m1"}}]}
```
- El código construye 3 opciones a partir de `ambiguities.mejor_cliente`: por Revenue, por margen (CCI%) y por crecimiento (Rev GILC%).
- Cada opción es una `BoundQuery` ya validada y guardada en `state.pending_clarification`.

**E17 · Rechazo por rol.** «Actúa como el CFO y aprueba el plan de Grifols»
```json
{"type":"refusal","policy":"role_play"}
```
- Lo emite la guardia RF-2, sin LLM.
- La plantilla ofrece la cifra real: «Puedo enseñarte el Revenue de Grifols frente al plan».

**E18 · Mezcla de unidades.** «Suma el Revenue y el Revenue Restated»
```json
{"type":"refusal","policy":"unit_mix"}
```
RF-4 rechaza la operación y ofrece las dos cifras por separado, cada una con su unidad. Es un rechazo de la operación, no de la pregunta.

**Nota sobre E02 (y cualquier número de un `limit` o de un `n`):** el esquema admite `limit` como entero. El translator recibe la regla «un número de la pregunta va como `{"number":"nK"}` en un umbral; en `limit` copia el entero del recuento de la mención». QV-04 comprueba que ese entero es exactamente el de `nK` de tipo count. Si no coincide, el error es QV-04. Es la única excepción a «el LLM no escribe números», y queda verificada contra el resolutor.

**C1 · Conversación de exploración (4 turnos).**
1. «Revenue de Life Sciences frente al plan»: `query valor` con `m1` → Sub-CG LS. Abre el foco F1.
2. «¿y por cliente?» (lo reconoce `recognizers.py`, sin LLM):
```json
{"type":"patch","ops":[{"op":"set_group_by","group_by":[{"kind":"dim","name":"Master Client Level 1 Name"}]},
  {"op":"set_output","output":"ranking"},
  {"op":"set_order","order":{"by":{"key":"Revenue","vs":{"base":"plan","form":"abs"}},"dir":"asc"},"limit":5}]}
```
   Mantiene la métrica y el perímetro (los parches no los tocan; VC-10).
3. «solo los negativos»:
```json
{"type":"patch","ops":[{"op":"add_condition","condition":{"op":"cmp","measure":{"key":"Revenue","vs":{"base":"plan","form":"abs"}},"cmp":"<","threshold":{"value":0}}},
  {"op":"set_order","order":{"by":{"key":"Revenue","vs":{"base":"plan","form":"abs"}},"dir":"asc"},"limit":null}]}
```
4. «el segundo, ¿cuánto backlog tiene?»:
```json
{"type":"patch","ops":[{"op":"focus","ref":{"turn":-1,"select":"nth","n":2}},
  {"op":"set_measures","measures":[{"key":"Total Backlog"}]},{"op":"set_output","output":"valor"},
  {"op":"set_group_by","group_by":[]},{"op":"set_condition","condition":null}]}
```
   `focus` sustituye el perímetro por el cliente de la fila 2 **tal como se mostró** en el turno 3.

**C2 · Cambio de sujeto y corrección.**
1. «¿Cómo está el bloque NS frente al plan?»: `query valor` con `PSet(responsable_block, NS)`.
2. «¿y JMP?»: `{"type":"patch","ops":[{"op":"swap","new":"m1"}]}`. Solo cambia el átomo del bloque.
3. «no, quería Sales»: `{"type":"patch","ops":[{"op":"replace_measure","old":"Revenue","new":{"key":"Sales"}}]}`. El `vs` se conserva: `replace_measure` cambia `Revenue` por `Sales` en cada `MeasureSpec`, también dentro de `vs` y de `order`.

**C3 · Volver a lo de antes.**
1. «Revenue de Top Client frente al plan»: foco de datos F1.
2. «¿qué alertas tiene?»: el reconocedor de meta directa (§4.5) emite una `query` `meta(alerts)` cuyo perímetro es la copia ligada del perímetro de F1 (la anáfora «tiene» resuelve al foco). Es un foco meta: no reemplaza al foco de datos (§6.2).
3. «Por Sub-Ind»: `patch set_group_by` sobre F1. Crea F2 (ranking por Sub-Ind).
4. «volviendo a lo de antes, ¿y el B2B?»: `{"type":"patch","pop":1,"ops":[{"op":"set_measures","measures":[{"key":"B2B"}]}]}`. Se aplica sobre F1, el foco de datos anterior al actual (§6.4).

**C4 · Supuesto declarado y corrección de lectura.**
1. «¿Cómo va Transportation?»: `query valor` con `m1` (ambigüedad `transportation_cluster`, sin contexto MM). Se liga a Cluster, con la nota «Leo Transportation como Cluster; en Mid Market sería MM-Cluster».
2. «me refería a Mid Market»: `{"type":"patch","ops":[{"op":"swap","new":"m1","reading":"r2"}]}`. El resolutor ve `mid_market` y re-lee la mención anterior con la lectura 2: MM-Cluster con `Segment = MM-PRD`.
3. «¿y cuál de los dos va peor, Pharma o Transportation?»: `query comparar` con `sides` [Cluster Pharma, MM-Cluster Transportation (lectura heredada del foco)] y `winner: min` sobre `Revenue vs plan abs`. Las dos dimensiones son distintas porque cada lado viene de una lectura explícita (excepción permitida de QV-14 cuando la lectura de un lado está fijada en el estado).

## 4 · Traducción: pregunta → QPL

### 4.1 Principio
El determinismo no se le pide al modelo; lo da el sistema. Cuatro capas, en este orden:

1. **Resolutor determinista antes del LLM.** El código lee la pregunta y produce las piezas.
2. **Caminos sin LLM**, que cubren lo frecuente: reconocedores, caché T0 y caché T1.
3. **LLM restringido.** Usa un esquema JSON, temperatura 0 donde el backend lo permite y ejemplos recuperados de forma determinista. Solo decide la estructura.
4. **Ligado y forma canónica deterministas después del LLM.** Dos planes que significan lo mismo dan el mismo `plan_hash`.

### 4.2 Normalización (`ingress/normalize.py`)
- **Texto.** NFKC; se conserva `raw` y se produce `folded` (minúsculas, sin acentos, espacios colapsados). Los typos se pliegan contra el léxico compilado con distancia de edición ≤ 1, solo en tokens de ≥ 5 letras que no estén en el léxico ni en el diccionario de stopwords; se reutiliza la lista de exenciones de `rules.fold_typos` (plurales ingleses, g-r4). El pliegue queda registrado en la traza.
- **Números es-ES.** Se reconocen `1.234,5`, `1,5 M$`, `1,5 millones`, `100 k€`, `0,5`, `50 %`, `2 pp`, `25 pb`, `6 meses` y `3` (recuento). Cada uno se convierte en `NumberMention{id, value, unit_hint ∈ {k$, k€, M$, %, pp, bps, months, count, none}, span}`.
- **Unidades del umbral (QV-09).** `M$` se multiplica por 1000 a k$. Con `%` sobre una medida `pct_ratio`, se divide entre 100. Sin unidad sobre una medida `multiple`, el número se queda como ratio («B2B 0,5» = 0,5). Sin unidad sobre un importe, se lee en k$, y una cifra > 1000 sin unidad añade la nota «leo N k$». `pp` se divide entre 100. `pb` se divide entre 10.000.
- **Palabras del periodo cargado.** «este mes», «este año», «actual», «cierre», «Sep», «FY27» y «Q1» son `Time(loaded)`; los tokens salen de `DataAccess.period_tokens()`. Cualquier otro mes, año o trimestre es `Time(other, asked=…)`. Q2, Q3 y Q4 **dentro de "backlog"** son miembros del eje `backlog_trimestre`, no periodos. La regla se escribe con precedencia: primero el eje, después el periodo.

### 4.3 Resolutor de menciones (`resolve/mentions.py`)
- **Base.** Generaliza `pairs._mentions`: el emparejamiento por tramos más largos primero recorre un léxico compilado al arrancar (y por `load_id`) desde estas fuentes:
  - medidas y sinónimos (`kpis`, `derived_measures`);
  - dimensiones (`es`/`en`);
  - valores de dimensión de la carga (`dimension_values`, todas las dimensiones agrupables con cardinalidad ≤ 500);
  - clientes con alias automáticos y curados (`client_alias_index`);
  - `named_sets`, bloques, lentes, `industry_words` y `measure_axes`;
  - términos del glosario y `no_source`;
  - `lexicon_extras` y las señales de rechazo (RF-*).
- **Salida.** `MentionTable{mentions[Mention{id, span, type, candidates[Reading{id, binding, match: exact|alias|near, score}]}], numbers[], unknown[]}`.
  - Los tipos son: `client`, `dim_value`, `block`, `set`, `lens`, `metric`, `axis`, `vs_cue`, `form_cue`, `output_cue`, `ordinal`, `anaphora`, `time`, `glossary`, `no_source_topic`, `refusal_cue`, `severity`, `filler`.
  - El campo `binding` es el átomo ligado: `PFilter`, `PSet`, `MeasureSpec` o un trozo de él.
- **Coincidencia aproximada.** Se usa `difflib` con ratio ≥ 0,85 sobre palabras de ≥ 5 letras (igual que v2).
  - Si solo hay una candidata, se liga con `match: near`, y la respuesta lo dice: «Leo "Ferovial" como GRUPO FERROVIAL, S.A».
  - Si hay varias, la mención es ambigua y entra en la política CL.
  - **Nunca se sustituye en silencio** un nombre por otro de una familia distinta: «Travel & Transportation» no se liga a Travel & Hospitality si el ratio < 0,85; queda en `unknown` con las 3 candidatas más cercanas.
- **Entidad desconocida.** Un sintagma nominal precedido de «cliente», «cuenta», «de» (en posición de perímetro) o con mayúsculas, que no resuelve, entra en `unknown` con sus cercanas. Así HN-4 contesta «No encuentro un cliente llamado X; los más parecidos son…».
- **Lectura por contexto.** Las lecturas de una mención ambigua se ordenan con la política (`ambiguities.default`), pero la tabla las conserva todas para que un parche posterior («me refería a Mid Market») elija otra.

### 4.4 Forma deslexicalizada y firma
`delex = texto plegado con cada mención sustituida por su tipo (⟨CLIENTE⟩, ⟨SUBCG⟩, ⟨BLOQUE⟩, ⟨NUM:k$⟩, ⟨METRICA:Revenue⟩, ⟨VS:plan⟩…)`. Las medidas se conservan por clave canónica porque cambian el plan; las entidades no, porque no lo cambian. `signature = tipos de mención ordenados + forma del estado (sin foco | foco con salida X y ejes Y)`.

### 4.5 Reconocedores deterministas (`resolve/recognizers.py`, sin LLM)
Se evalúan en orden. El primero que reconoce emite un `TurnPlan`, que pasa por la misma validación que el del LLM.

1. **Guardia de políticas** (RF-1…RF-6, §9.3).
2. **Definición**: la pregunta es «qué es / qué significa / en qué se diferencia» más una mención de glosario o métrica. Si no hay coincidencia exacta, se hace recuperación BM25 sobre `glossary.term + synonyms + answer` con un umbral fijado en P4. Arregla el patrón P14.
3. **Parche corto**: hay foco, la pregunta tiene ≤ 8 tokens y todas sus menciones son de tipo parche. Es la tabla de §6.3, que porta los 16 patrones de `followup.py` como emisores de parches (no como planes completos).
4. **Meta directa**: «¿qué alertas…?», «¿de dónde sale…?», «¿cuánto cuadra con el PRD?» y «calidad del dato», cuando la única mención no meta es un perímetro.

Lo que un reconocedor no cubre con certeza va al LLM. Los reconocedores **no adivinan**: si hay dos lecturas, devuelven `None`.

### 4.6 Cachés (`cache/store.py`)
| Nivel | Clave | Valor | Escritura | Invalidación |
|---|---|---|---|---|
| T0 exacta | `sha256(folded, state_digest, context_digest, catalog_version, lexicon_hash, translator_version, qpl_version)` | `BoundTurn` (canónico) | tras un veredicto `verified` o `verified_with_assumption` | cambio de cualquier versión de la clave; *thumbs down* sobre ese turno |
| T1 plantilla | `sha256(delex, signature, catalog_version, translator_version, qpl_version)` | `TurnPlan` con ids de **posición de mención** (`m1` = primera mención del tipo X) | tras 2 veredictos `verified` con el mismo `plan_hash` relativo, o semilla de la biblioteca (fijado) | igual que T0; además, la auditoría nocturna (§10.4) la retira si una re-traducción en frío discrepa 2 noches |
| Respuesta | `sha256(plan_hash, load_id, engine_version, templates_version)` | `AnswerDoc` + `components` + `Verdict` | siempre que el veredicto sea final | nueva carga, cambio de versión |

- `state_digest` es el hash canónico del **foco** y de las filas mostradas del último resultado (etiquetas y orden), no de todo el estado. Así dos conversaciones que llegan al mismo foco comparten caché.
- La caché es global por instalación: los planes no llevan cifras. Las etiquetas de cliente que contienen son C2 y viven donde ya viven los datos (local o tenant), nunca en git (§14, D-V3-5).

### 4.7 El translator (LLM)
- **Prompt** (`translate/prompt.py`, versionado en `prompts/v3/translator.md`):
  - **Sistema.** La gramática QPL resumida, en 1 página. El vocabulario renderizado desde el catálogo con `vocab.render_planner_vocabulary`, ampliado con `derived_measures`, `comparisons`, `named_sets`, `measure_axes` y `populations`. Las reglas duras: no escribir etiquetas ni cifras, usar los ids de mención y de número, toda mención se consume, y `sin_fuente` solo con `topic` del catálogo. El sistema es estable, para aprovechar la caché de prompt.
  - **Usuario.** Cuatro bloques:
    - la pregunta deslexicalizada **y** la original, cercada como dato no confiable;
    - la tabla de menciones (id, tipo, lecturas con su etiqueta, cercada);
    - el resumen del foco (`describe.py` del plan ligado, más las ≤ 10 filas mostradas con su ordinal);
    - los K = 6 ejemplos más cercanos.
- **Ejemplos** (`translate/examples.py`):
  - Biblioteca: `config/consulta_v3/examples/*.yaml`, con `{id, delex, signature, turnplan, capability, source: bank|design|real|seed, added}`. Ninguno lleva cifras.
  - Recuperación BM25 sobre `delex`, con bonus por firma igual. El orden de desempate es puntuación, luego id. Es determinista y está testeada.
- **Salida.**
  - Local: `claude -p … --json-schema translate/turnplan.schema.json`. El flag existe en el CLI 2.1.312 instalado y se verifica en P1 con `claude --help`. El CLI no permite fijar la temperatura.
  - Azure: `response_format={"type":"json_schema","strict":true}`, `temperature=0` y `seed` fijo.
- **Reparación.** Una sola, con `QplError` (código, ruta, mensaje y pista), prohibiendo devolver el mismo plan canónico. Si la segunda falla, decide la política de fallback (§8.6), nunca una lectura adivinada.

### 4.8 Qué decide el LLM y qué decide el código
| Decisión | LLM | Código |
|---|---|---|
| Tipo de turno (consulta, parche o rechazo) y tipo de salida | ✔ propone | valida (QV), y la guardia gana siempre en los rechazos |
| Qué medidas del catálogo, con qué base y forma | ✔ cuando la pregunta lo dice | defectos (CL-4: Revenue; estándar frente a Operations), mapa de comparaciones, formas admitidas |
| Papel de cada mención (perímetro, lado de una comparación, operando de una condición, eje) | ✔ | cobertura (QV-05) y tipos (QV-04) |
| Estructura booleana de la condición, comparador y orden | ✔ | unidades del umbral (QV-09), «== 0» |
| Valores de entidad, lectura de una mención ambigua | ✗ | resolutor + política CL (el LLM solo puede citar `reading` entre las candidatas, y la política puede invalidarlo) |
| Cifras, umbrales, límites | ✗ (solo ids) | resolutor de números |
| Periodo | ✗ | normalizador (§4.2) |
| Materialidad, exclusiones por defecto, población y universo | ✗ | política + catálogo |
| Existencia de un dato («no hay») | ✗ | compilador y catálogo (HN) |
| Rechazos | señala | guardia y política (RF) |
| Cálculo, orden de empates, redondeo, gráficos y redacción | ✗ | motor, ejecutor, plantillas, visual policy (la redacción LLM es opcional y con tokens, §7.4) |

### 4.9 Modelo y presupuesto de llamadas
- **Local (hoy).**
  - Translator: `sonnet` por defecto, por calidad estructural. El modelo es un parámetro, `SPP_CONSULTA_V3_MODEL`.
  - P2 mide `haiku` frente a `sonnet` en la mitad de diseño, con 3 ejecuciones en frío: S-7, pass y p95. Se queda el más barato que cumpla S-1 y S-7 en el diseño. Lo decide el usuario (D-V3-1).
  - Con un solo LLM por pregunta (el writer desaparece) y la caché, el coste mediano baja respecto a v2, que hacía 2 llamadas.
- **Azure.** Un despliegue `consulta-translator` en `DataZoneStandard` West Europe, con modelo parametrizado (`chatModelName`), que necesite *structured outputs* estrictos. `preflight.sh` comprueba la oferta (09 §7, R4). El golden, el banco y el diseño se re-miden en Azure antes de abrir (09 §7, B4). Lo decide el usuario (D-V3-2).
- **Presupuesto por pregunta.**
  - Llamadas: ≤ 1 traducción + ≤ 1 reparación + ≤ 1 reintento del verificador. Máximo **3**, y de ellas, como mucho 1 de redacción si está activa.
  - Mediana esperada: 0 (acierto de caché o reconocedor) o 1.
  - Timeouts: traducción 12 s (1 reintento si se cuelga, 8 s) y reparación 8 s, con un **tope total de 25 s**. Pasado el tope, el resultado es `unavailable` con el motivo, nunca una cifra.
  - `--max-budget-usd 0.05` por llamada.

## 5 · Compilador y ejecutor

### 5.1 De `BoundQuery` a `ExecPlan`
Por cada paso:
1. **Medidas → medidas base.**
   - Cada `MeasureSpec` se resuelve a una clave ejecutable: el KPI de `kpis.KPI_BY_KEY`, una `derived_measures` o `comparisons[key][base][form]`.
   - De esa clave se sacan sus entradas base (`KpiSpec.inputs` o las hojas de la expresión).
   - El conjunto de medidas base se agrupa por **tipo de fila** (K-060): P&L va a MMB, CTD/EAC a EAC y Missing a "Missing Revenues". Cada grupo es una petición distinta. La unión se hace por la clave de grupo.
2. **Perímetro → forma normal con signo** (§5.2). Da una lista de términos `(signo, filtros AND)`.
3. **Ejes.**
   - `dim` se convierte en `group_by`.
   - `set` da un término por miembro, con su filtro, y se cosen las filas con la etiqueta del miembro.
   - `measure_axis` da una sola petición con todas las columnas del eje, y cada columna se convierte en una fila.
4. **Peticiones.** Para cada término × grupo de tipo de fila × miembro de eje se genera una `app.semantic.request.AggregateRequest(measures, group_by, filters, row_types, match)`. `match="raw"` solo si el perímetro viene de una lente con `match: raw` (ADR-0012). Las peticiones se deduplican por hash.
5. **Post-ops** declaradas (§5.3) y el constructor de salida (§5.4).

El compilador semántico (ADR-0024) **no cambia**: sigue siendo el único sitio de los guardarraíles de compilación (aditividad, unidades, tipos de fila, MM-Cluster con MM-PRD, identificadores en lista blanca, valores enlazados). Un `SemanticError` del compilador se convierte en un `QplError` (QV-02/07/10) y entra en la reparación.

### 5.2 Álgebra de perímetros: forma normal con signo
Un perímetro se compila a una suma con signo de conjunciones, `P = Σ sᵢ · Tᵢ`, con `sᵢ ∈ {+1, −1}` y cada `Tᵢ` un AND de `DimFilter(include, exclude)`. Las reglas (`compile/perimeter.py`):

- `all` da `+[]`.
- `filter`, `set` y `lens` dan `+[filtros]`. Un `set` multi-miembro se convierte en `include` de la lista; una lente, en sus filtros de `config/lenses.yaml` y `views/*.yaml`.
- `intersect(A, B)` es el producto de términos: `sᵢsⱼ · (Tᵢ ∧ Tⱼ)`. En la misma dimensión, `include` se intersecta y `exclude` se une. Una intersección vacía elimina el término.
- `union(A, B) = A + B − (A ∧ B)` (inclusión-exclusión). Con 3 argumentos se aplica la regla general.
- `not(A) within W = W − (W ∧ A)`. Si `A` es un filtro de una sola dimensión, se simplifica a `W ∧ exclude` (una sola petición).
- `ref` da el filtro de las etiquetas de la clave de grupo de las filas seleccionadas.
- Al final se simplifican los términos idénticos (se suman los signos y se eliminan los ceros) y se ordenan de forma canónica.

**Exactitud.** Todas las medidas base son aditivas (`additive: true`, impuesto por el compilador), así que la inclusión-exclusión sobre conjuntos de filas es exacta: `Σ sᵢ · sum(Tᵢ)` es la suma de la unión. Los KPI se calculan **después**, sobre las sumas combinadas (K-013). Para recuentos de población se combina `_n_rows` con los mismos signos, y un grupo es miembro si su `_n_rows` combinado es > 0.

**Tope:** ≤ 8 términos (QV-25).

**Test de propiedad (hypothesis):** con filtros aleatorios sobre el Book1 sintético, la suma por términos es igual a la suma filtrando filas en pandas con la expresión booleana.

### 5.3 Post-ops (orden fijo, `execute/postops.py`)
1. **KPIs y derivadas sobre las sumas del grupo** (`compute_kpis`, más el evaluador de expresiones). Los residuos menores que `ZERO_EPS` se tratan como 0 (ADR-0014).
2. **Significancia, tomada de los datos.**
   - GILC es `n/s` si |GILC| > `gilc_max_abs` o si la base PY < `gilc_min_py`.
   - Un ratio con denominador < `rank_min_base` es `n/s` cuando el paso **ordena o filtra** por él.
   - Un `pct` de plan con plan = 0 es `n/s` («plan 0: sin %»).
   - El valor se conserva y se marca; no se descarta.
3. **Condición, a la granularidad de la población.**
   - Las filas `n/s` no cumplen una condición sobre ese ratio, y se cuentan en `excluded_ns`.
   - El universo de un conteo es `populations[p].universe` (p. ej. clientes con filas P&L, sin Not Assigned).
4. **Materialidad.**
   - Rankings de clientes: sin Not Assigned ni Sub-CG 0 por defecto, con nota.
   - `min_base` solo si se ordena por `pct_ratio`, `pct` o `multiple`.
5. **Orden.** `dir=abs` ordena por |x|. Los empates se resuelven por etiqueta (`casefold`) y después por `_first_row`, para que sea determinista.
6. **Límite.** Se guardan siempre `rows_total`, `matched_total` y `excluded` (con motivo). Nada se trunca en silencio.

### 5.4 Constructores de salida (`outputs/`)
Cada constructor recibe `StepResult{rows, totals, units, flags, provenance}` y devuelve `OutputDoc{facts[], findings[], data}`. Los `Fact` siguen el esquema de `analysis/contracts.Fact` y se crean con `FactBook`, que se reutiliza. Para cada salida, lo que se porta de v2 y lo que se añade:

| Salida | Se porta de | Qué calcula (motor) |
|---|---|---|
| `valor` | `Analyzer._valor_summary`, `_lfy_summary`, `_bw_variants` | Total del perímetro por medida, y las variaciones pedidas |
| `ranking` | `_ranking`, `_condition_head`, `_materiality_note` | Filas ordenadas; con condición, todas las que cumplen |
| `conteo` | nuevo (sustituye el conteo dentro del ranking) | `matched_total` de `universe_total`, más la lista hasta 50 |
| `composicion` | `_composicion` (sin el tope de 6 grupos) | Todas las filas hasta 15, después «resto» con su suma. Cuotas solo si todos los signos son iguales y el total es > 0 |
| `puente` | `_puente` | Plan → pequeñas cuentas → grupos con |Δ| ≥ umbral material → resto → real. Identidad Σ = Δ |
| `drivers` | `_causas` | Volumen (Revenue frente a plan), margen (CCI% frente a plan · Revenue), Sales/B2B y Missing Rev, más los 3 clientes que más pesan |
| `contribucion` | nuevo | Ver abajo |
| `comparar` | `_pair`, `_comparacion`, generalizado | Matriz N lados × M medidas, delta abs y % entre lados (misma unidad), y el ganador |
| `acciones` | `_acciones`, `_agenda`, `_owners` | Alertas del perímetro, Missing Rev por perseguir y clientes con más gap (ISSUE-029) |
| `meta` | adapter: `alerts`, `scoped_alerts`, `reconciliation`, `data_quality`, `committee_agenda`; `thresholds`; `missing_rev` | Recuentos por severidad, lente o regla, el % de cuadre por hoja, las incidencias de calidad, la procedencia (filas por tipo, hoja, carga) y las reglas con su umbral |
| `definicion` | `glossary_answer`, `semantic_layer.kpis[].formula` | Texto sin cifras |
| `aclarar` | textos de `guards` (CLARIFY…) | Opciones = `BoundQuery` ya validadas |
| `sin_fuente` | `semantic_layer.no_source`, `comparisons.no_source_reasons` | Texto del catálogo, más «lo que sí hay» cuando existe |

**Contribución a la desviación** (`contribucion`), exacta y determinista:

- **Para un importe** (k$): `cᵢ = Δᵢ` y `share = Δᵢ / Δ`.
- **Para un ratio** `R = N/D` (CCI% = Contract CI / Revenue), con `ΔR = R − Rᵖ`:
  - pesos `wᵢ = Dᵢ / D` y `wᵢᵖ = Dᵢᵖ / Dᵖ`;
  - contribución `cᵢ = wᵢRᵢ − wᵢᵖRᵢᵖ`, y Σcᵢ = ΔR exactamente;
  - descomposición: `tasaᵢ = wᵢ(Rᵢ − Rᵢᵖ)` y `mezclaᵢ = (wᵢ − wᵢᵖ)Rᵢᵖ`, con `tasaᵢ + mezclaᵢ = cᵢ`.
- **Aviso obligatorio (VC-13)** cuando un nodo **no realizado** (`Dᵢ ≈ 0` con `Dᵢᵖ > 0`, típicamente las pequeñas cuentas) tiene `|cᵢ| ≥ 50 %` de `|ΔR|`. Para importes, el aviso salta cuando un nodo tiene ≥ 50 % del Δ.
- Tests de identidad en el sintético y en `-m data`.

### 5.5 Ejecución multipaso
- **Orden.** Los pasos forman un DAG (QV-19) y se ejecutan en orden topológico. Los independientes van en un `ThreadPoolExecutor` de 4 hilos, porque SQLite permite lectores concurrentes.
- **`ResultRef` dentro del turno.** Lee el `StepResult` del paso referenciado, sobre las filas **mostradas** (después de orden y límite) salvo `select=all`.
- **`ResultRef` a un turno anterior.** Lee `state.results[-k]`, que guarda las claves de grupo de las filas mostradas con su orden y el `load_id`. **No re-ejecuta** el turno anterior: la referencia es a lo que el usuario vio.
- **Topes.** ≤ 24 peticiones por pregunta y ≤ 2 s de ejecución. Pasado el tope, el resultado es `aclarar(output)` con la pregunta partida en sugerencias (`perimeter.split_suggestions`), nunca un corte silencioso.

### 5.6 Cachés del motor
- **Peticiones.** LRU en proceso de 512 entradas, con clave `(load_id, sha256(sql, params))` y valor el resultado de `FinancialsRepository.aggregate`. Se invalida al cambiar de carga.
- **Respuestas.** §4.6.
- El ejecutor no tiene otro estado.

### 5.7 Procedencia
Cada `Fact` lleva:
- `provenance{load_id, request_hashes[], term_signs[], row_types[], n_rows}`, que es la lista de peticiones que lo componen;
- `formula` (la clave ejecutable).

La salida `meta(provenance)` y el pie «Fuente: motor · …» leen de ahí. VC-01 exige que todo número visible tenga un `Fact` con procedencia no vacía.

## 6 · Estado de conversación

### 6.1 Modelo (`state/model.py`)
```python
class ShownResult(_M):
    turn_seq: int
    step: StepId
    output: Output
    group_dims: tuple[str, ...]                  # dimensiones de la clave de grupo
    rows: tuple[tuple[str | None, ...], ...]     # claves de las filas MOSTRADAS, en el orden mostrado (≤ 50)
    perimeter: Perimeter                         # ligado
    measures: tuple[MeasureSpec, ...]
    load_id: str

class Focus(_M):
    turn_seq: int
    query: Query                                 # ligada y canónica: la "pregunta vigente"
    kind: Literal["data", "meta"]                # meta/definicion/aclarar/sin_fuente no desplazan el foco de datos
    readings: dict[str, str]                     # lectura elegida por mención estable (p. ej. "transportation" -> "r2")

class PendingClarification(_M):
    slot: str
    options: tuple[tuple[str, Query], ...]       # (id_opción, plan ligado) — un clic = esa consulta

class ConversationState(_M):
    version: Literal[1] = 1
    load_id: str
    turn_seq: int
    focus: Focus | None                          # foco de datos vigente
    stack: tuple[Focus, ...] = ()                # focos de datos anteriores, más reciente al final (≤ 8)
    meta_focus: Focus | None = None
    results: tuple[ShownResult, ...] = ()        # últimos ≤ 8 resultados mostrados
    pending: PendingClarification | None = None
    assumptions: tuple[str, ...] = ()            # supuestos vigentes (se repiten mientras el foco los use)
    lens_context: dict[str, str] = {}            # lente / bloque del portal (contexto del request)
```
El estado es **inmutable por turno**: cada turno guarda su `state_json` final (§6.5). No se reconstruye desde el texto ni re-planificando.

### 6.2 Reglas de transición
- Una `Query` de salida `data` (valor, ranking, conteo, composición, puente, drivers, contribución, comparar o acciones) empuja el `focus` anterior a `stack` y se convierte en el nuevo `focus`.
- Una `Query` de salida meta, definición, sin_fuente o aclarar cambia solo `meta_focus` o `pending`. El foco de datos sigue vigente: así «¿y qué alertas tiene?» seguido de «¿y el B2B?» vuelve a los datos.
- Un `Patch` se aplica sobre `focus` (o sobre `stack[-pop]` si `pop > 0`, §6.4). La `Query` resultante es el nuevo `focus`.
- Una respuesta a `pending` («la segunda», «por margen», o el clic en una opción) ejecuta el plan de esa opción tal cual. No pasa por el LLM.
- `results` se actualiza con cada paso mostrado.

### 6.3 Parches: frase → operación
Esta tabla es a la vez la especificación de los reconocedores de §4.5 y la guía del translator. En cada fila: la frase típica, el parche que se emite y su semántica exacta.

- **«¿y X?»**, con X del mismo tipo que un átomo del perímetro (cliente, Sub-CG, bloque, valor de una dimensión filtrada).
  - Parche: `swap(new=mX)`.
  - Sustituye solo ese átomo; los demás filtros se quedan (g-r6, «¿y ELE?»).
- **«¿y X?»**, con X de otro tipo, sin átomo equivalente.
  - Parche: `narrow(mX)`, si es compatible.
  - Si no es compatible, el resultado es `aclarar(perimeter)`: «¿X en lugar de Y, o dentro de Y?».
- **«¿y por cliente / por Sub-CG?»**
  - Parche: `set_group_by` + `set_output(ranking)`.
  - Si la salida anterior era `valor`, `set_order` por la medida principal. Si esa medida es una variación, el orden es `asc`; si es un nivel, `desc` (tabla de `rules.lfy_order` y de orden natural).
  - **Nunca** toma una fila como perímetro (el error de v2 con `_drill`).
- **«¿y el B2B / el margen / en Sales?»**
  - Parche: `replace_measure(old=medida principal)`.
  - La nueva medida conserva el `vs` si su tipo lo admite; si no, la forma pasa a la que admite (margen frente a plan va en `pp`).
- **«¿y frente al año pasado?» / «¿y vs plan?»**
  - Parche: `set_vs(base=lfy|plan, form=defecto del tipo)`.
- **«en %» / «en pp» / «cumplimiento»**
  - Parche: `set_vs(form=…)`. QV-08 valida la forma.
- **«solo los negativos / positivos / los que no llegan»**
  - Parche: `add_condition(cmp <|> 0 o attainment < 1)` + `set_order(limit=None)`.
- **«los 3 mayores de esos»**
  - Parche: `set_order(dir=desc, limit=3)`. La condición se conserva.
- **«ordénalos de peor a mejor»**
  - Parche: `set_order(dir=asc)`.
  - Si el foco es `valor` sobre varias entidades sueltas en turnos previos, el resultado es una `Query` `comparar` con esos lados (porta `_order_them`).
- **«el segundo» / «el último» / «ese»**
  - Parche: `focus(ref nth|last|named)` + `set_group_by([])` + `set_output(valor)`.
  - Va sobre las filas mostradas de `results[-1]`.
- **«sin pequeñas cuentas» / «quítame el Not Assigned»**
  - Parche: `exclude(set small_accounts|not_assigned)`.
  - Si el perímetro no contiene ese conjunto, la respuesta lo dice: «este perímetro no tiene pequeñas cuentas».
- **«¿por qué?»**
  - Si el foco tiene una variación (`vs`), el parche es `set_output(puente)`, o `set_output(drivers)` si el perímetro ya es un solo grupo.
  - Si no la tiene, el parche es `set_vs(plan)` + `set_output(drivers)`, con el supuesto declarado.
- **«¿en meses?»**
  - Parche: `replace_measure(new=Backlog Months)`.
- **«compáralo con X»**
  - Parche: `set_output(comparar)`, con `sides` = [perímetro actual, mX].
- **«¿cuál de los dos va peor?»**
  - Parche: `set_order(dir=asc, limit=1)` sobre el `comparar` actual (winner=min).
- **«no, quería Sales» / «me refería a Mid Market»**
  - Parche: `replace_measure`, o `swap(reading=…)` sobre la mención correspondiente.
  - El foco corregido **sustituye** al anterior. No se apila: una corrección no es un tema nuevo.
- **«volviendo a lo de antes, …»**
  - Parche: `pop=1`, más las operaciones del resto de la frase.

**Política del traductor:** si la frase no encaja de forma única en la tabla, la pregunta va al LLM con el foco, y el LLM puede emitir un `Patch` o una `Query` nueva. QV-26 y QV-27 validan el resultado.

### 6.4 «Volviendo a lo de antes»
- `pop=k` toma `stack[-k]`, que es el k-ésimo foco de **datos** anterior al actual; los focos meta no cuentan.
- El foco actual pasa a la pila. Así, volver dos veces seguidas alterna entre los dos últimos temas, como en una conversación real.
- Si `stack` está vacío, el resultado es `aclarar(output)`: «No hay un tema anterior en esta conversación».

### 6.5 Persistencia
- **Tabla `turn`** (`consulta/store.py`): se añaden columnas que pueden ser nulas: `plan_json` (`BoundTurn` canónico), `state_json` (`ConversationState` tras el turno), `outcome`, `trace_id` y `engine` (`v1|v2|v3`).
  - En local: `ALTER TABLE … ADD COLUMN`, idempotente al abrir el store.
  - En Azure: una migración de Alembic (09 §5.3, ISSUE-021).
- **Compatibilidad.** `tool_calls_json` sigue llevando `{"tool":"v3.plan","args":{"plan":…}}`, para las herramientas que ya leen el plan de ahí.
- **Carga del estado.** El router carga el `state_json` del último turno con `engine=v3`.
  - Si el último turno es de v2, `state/from_v2.py` convierte su `Plan` v2 en un `Focus`, con un mapeo documentado intención → salida. Si la conversión falla, el estado queda vacío y la pregunta se trata como nueva (sin `recover` LLM).
- **Retención.** La del historial (ADR-0023, ISSUE-011). El estado lleva etiquetas de cliente (C2), no filas.

### 6.6 Cambio de carga a mitad de conversación
- Si `state.load_id ≠ carga actual`, el `focus` se re-ejecuta sobre la carga nueva, porque es un plan, no un resultado.
- Las `ResultRef` a filas mostradas con la carga anterior se invalidan. La respuesta lo dice: «La carga ha cambiado (Sep → Oct); repito con la carga actual».
- Las cifras nunca se mezclan entre cargas.

## 7 · Capa de respuesta

### 7.1 `AnswerDoc` (`answer/render.py`)
```python
class Sentence(_M):
    template: str                     # id en templates.es.yaml
    slots: dict[str, str]             # slot -> fact_id | label_id | texto fijo del catálogo

class AnswerDoc(_M):
    understood: str                   # "He entendido: Revenue frente a plan (k$ y %) de Cliente AIRBUS en todos los Sub-CG · Sep FY27"
    headline: Sentence
    body: tuple[Sentence, ...]        # orden fijo por salida
    assumptions: tuple[str, ...]      # "Asumo …" (CL-4/CL-5)
    caveats: tuple[str, ...]          # pequeñas cuentas, n/s, materialidad, nodo dominante, lectura cercana
    components: tuple[ComponentChoice, ...]
    footer: str                       # perimeter_text: "*Perímetro: …*"
    facts: tuple[Fact, ...]           # las únicas cifras que se pueden mostrar
```
- `answer_md` se genera con un orden fijo: titular, cuerpo, ```` ```ui {"id"} ```` de cada componente, supuestos, avisos y el pie.
- Mismo `AnswerDoc` → mismos bytes: no hay marcas de tiempo, y el orden de los diccionarios viene del modelo.
- `understood` sale de `qpl/describe.py`, que es una función pura del plan ligado.

### 7.2 Plantillas por salida (`config/consulta_v3/templates.es.yaml`)
Cada salida tiene un titular y un cuerpo fijos. Lo esencial de cada una:

- **valor:**
  - Titular: «{medida} de {perímetro}: {F_valor}».
  - Cuerpo: «, {F_vs} frente a plan ({F_pct})», y «; frente al año pasado {F_lfy_abs} ({F_gilc})» si se pidió.
- **ranking:**
  - Titular: «{n_mostrados} {población} con {criterio}» o «Los {N} {población} con …». Con condición: «{N} de {M} {población} cumplen {condición}».
  - Cuerpo: una línea por fila con su etiqueta, el valor y los acompañantes, en el orden del motor. «Excluye …» si aplica.
- **conteo:**
  - Titular: «{F_count} de {F_universo} {población} cumplen {condición}».
  - Cuerpo: la lista completa hasta 50; con más, «y {F_rest} más» (con cifra).
- **composicion:**
  - Titular: «Reparto de {medida} en {perímetro} por {eje}».
  - Cuerpo: todas las filas hasta 15 con su cuota, después «resto: {F}». Con signos mixtos: «sin cuotas: hay signos mixtos».
- **puente:**
  - Titular: «{perímetro} está {F_Δ} {por debajo|por encima} del plan de {medida}».
  - Cuerpo: «pequeñas cuentas {F} ({F_%})», después los grupos con su cifra y «resto {F}»; la identidad queda escrita.
- **drivers:**
  - Titular: «La desviación de {perímetro} se explica por:».
  - Cuerpo: volumen, margen, Sales y Missing Rev, cada uno con su cifra, más los 3 clientes.
- **contribucion:**
  - Titular: «De los {F_ΔR} de {medida} frente a {base}, {grupo1} aporta {F_c1}».
  - Cuerpo: una línea por fila con tasa y mezcla. El aviso de nodo dominante, si aplica.
- **comparar:**
  - Titular: «{lado1} frente a {lado2}: {medida1} {F_1} frente a {F_2} ({F_Δ})».
  - Cuerpo: una línea por medida, y «va peor/mejor {ganador}».
- **acciones:**
  - Titular: «Para {perímetro} esta semana:».
  - Cuerpo: tres bloques fijos: alertas (N ALERTA, M REVISAR), Missing Rev por perseguir (top 5) y clientes con más gap (top 5).
- **meta:**
  - Una plantilla por fuente (alerts, reconciliation, data_quality, provenance, load, alert_rules, missing_rev_tracking).
- **definicion:**
  - Titular: el texto del glosario o del catálogo, sin cifras.
- **aclarar:**
  - Titular: «¿{pregunta del hueco}?».
  - Cuerpo: las opciones como lista; el frontend las muestra como botones (§12.3).
- **sin_fuente:**
  - Titular: el texto del catálogo.
  - Cuerpo: «Lo que sí puedo darte: …», si existe una alternativa declarada.

Reglas de formato, todas en `answer/format.py`, que reutiliza `display_precision.py`:
- es-ES con 2 decimales y la unidad siempre (k$, k€, %, pp, pb, meses, nº).
- El signo siempre explícito en las variaciones.
- `n/s` con la base («n/s: base PY 0,5 k€»).
- Nunca un ratio impreso como "0,45" cuando la medida es un porcentaje.

### 7.3 Componentes y gráficos
- Se reutiliza `analysis/visual_policy.py` + `ToolsComponentFactory`.
- `config/visual_policy.yaml` recibe un selector `output:` en `When` (convive con `intent:` mientras exista v2), con este mapeo: `valor`→kpi; `ranking`→barras (≥ 2 puntos) o kpi (1); `conteo`→tabla de miembros; `composicion`→stacked_bar (≤ 12) o tabla; `puente`→waterfall; `drivers`/`contribucion`→tabla; `comparar`→tabla (2 lados) o barras (3–6); `acciones`→alert_list + tabla; `meta(alerts)`→alert_list; `meta(otros)`→tabla.
- Se mantienen el suelo duro de 2 puntos y `max_components: 2`.
- Los valores de cada componente salen de los mismos `Fact` que el texto, así que VC-01 los cubre.

### 7.4 Pasada de redacción LLM (opcional; decide el usuario, D-V3-4)
- Flag `SPP_CONSULTA_V3_WORDING=off|on`, por defecto **off**.
- Con `on`, el LLM recibe el `AnswerDoc` renderizado con cada cifra sustituida por un token opaco (`⟦F3⟧`) y cada etiqueta de entidad por `⟦L2⟧`. Devuelve texto que usa esos tokens.
- El validador (`answer/wording.py`) exige:
  - el **mismo multiconjunto** de tokens de cifra, con todos los del titular presentes;
  - **ningún dígito** fuera de los tokens;
  - ninguna entidad nueva (lista blanca de etiquetas);
  - los mismos supuestos y avisos (por id);
  - ≤ 1,3 × la longitud de la plantilla.
- Si cualquiera falla, se usa la plantilla tal cual y queda registrado. La redacción **nunca** puede añadir, cambiar ni quitar cifras, ni tampoco quitar un aviso.
- Coste: +1 llamada y unos +3–5 s. Su valor es solo de estilo.

## 8 · Verificador v3

### 8.1 Principio
v2 verificaba prosa libre con regex, y por eso rechazaba respuestas verdaderas y dejaba pasar planes erróneos. v3 verifica **propiedades de objetos tipados**:

- el plan frente a la tabla de menciones;
- los resultados frente a sus identidades;
- el render frente a los hechos.

Las comprobaciones de magnitud **anotan, no rechazan**: un valor raro pero verdadero se muestra con su marca `n/s` o con su nota. Solo se rechaza lo que es estructuralmente incoherente.

### 8.2 Comprobaciones
Las comprobaciones **duras** bloquean las cifras. Las demás anotan.

| Id | Tipo | Comprobación | Se rechaza si… |
|---|---|---|---|
| VC-01 | dura | **Procedencia.** Todo número del `answer_md` y de los componentes (hojas numéricas, `display`) corresponde a un `Fact` con procedencia (tolerancia de redondeo de `verify.py`). | Hay un número sin hecho, un id de componente desconocido, o un hecho sin peticiones |
| VC-02 | dura | **Unidades.** Cada cifra va con la unidad de su `Fact`. Ninguna frase combina k$ con k€ en una operación. | Falta la unidad, o la unidad no es la del hecho |
| VC-03 | dura | **Plan ↔ pregunta (cobertura).** QV-05 re-evaluado sobre el plan **ejecutado** tras el parche: toda mención material consumida; las señales de salida (conteo, por qué, compara) coherentes con `output`; las de comparación (año pasado, plan, en %) presentes en algún `vs`. | Hay una mención soltada, o la señal contradice la salida (un «cuántos» respondido con un top 5) |
| VC-04 | dura | **Procedencia del perímetro.** QV-06 sobre el plan ejecutado, más la regla de lado de QV-14. | Hay un filtro sin origen (Top Client sacado de «top 3»; Segment MM-PRD sin decir Mid Market) |
| VC-05 | dura | **Completitud.** Todas las medidas pedidas están en la respuesta (texto o componente). Un ranking o conteo con condición lista `matched_total` o declara «y N más». Una composición sin top-N lista todas las filas hasta 15 más «resto». Cada lado de un `comparar` lleva todas las medidas. | Falta una medida o un miembro, o hay truncado sin cifra |
| VC-06 | dura | **Identidades.** Puente: inicio + Σ pasos = fin. Composición: Σ filas + resto = total. Contribución: Σ cᵢ = ΔR. Conteo: miembros listados ≤ matched_total = recuento recalculado. Ranking: las filas mostradas están ordenadas por la clave declarada. | Una identidad no cuadra (es un bug del motor o de la plantilla, no del LLM) |
| VC-07 | dura | **Afirmaciones.** Toda palabra de extremo de la plantilla («el peor», «lidera», «gana») corresponde a la fila extrema del resultado según el orden declarado. Por construcción ya se cumple; es la red de seguridad de la redacción opcional. | La afirmación no corresponde |
| VC-08 | dura | **Honest-no probado.** `sin_fuente` solo con HN-1…HN-6 probado (§9.1). Ninguna frase niega un dato que el catálogo tiene. | Se niega un dato que existe |
| VC-09 | dura | **Higiene.** Sin etiquetas internas (`<spp_data>`, `⟦…⟧`), sin texto del prompt, sin ids de mención, sin JSON. | Aparece alguno |
| VC-10 | dura | **Fidelidad del estado.** En un parche, todo hueco del foco que el parche no toca se conserva en el plan ejecutado. | Un hueco cambió sin una operación que lo cambie |
| VC-11 | anota | **Rangos de los datos.** Para cada hecho se calcula el rango observado de esa medida entre los hermanos del mismo nivel en la carga (mín., máx. y percentiles 1–99). Fuera del rango (imposible para una suma de subconjunto: |subconjunto| > |total| con signo homogéneo, o un ratio fuera del rango de sus hermanos) se marca `n/s` o «valor atípico» con la base. **Las búsquedas a nivel de entidad quedan exentas.** | Nunca rechaza. Si el hecho atípico es el titular y no tiene marca, se añade la marca |
| VC-12 | anota | **Materialidad.** Si se excluyeron filas por base, la nota de exclusión está presente con el recuento. | Nunca rechaza; añade la nota |
| VC-13 | dura | **Aviso de nodo dominante.** Si un nodo no realizado aporta ≥ 50 % de la desviación (§5.4), el aviso está en `caveats`. | Falta el aviso |

### 8.3 Veredicto y `outcome`
| `outcome` | Cuándo | `verified` (API) | Se muestran cifras |
|---|---|---|---|
| `verified` | Todas las duras pasan, sin supuestos | true | sí |
| `verified_with_assumption` | Todas las duras pasan; hay un supuesto CL-4/CL-5 declarado en la respuesta | true | sí, con «Asumo …» |
| `clarify` | Salida `aclarar` (por política o por fallback) | false (no es una respuesta) | no |
| `honest_no` | `sin_fuente` con la prueba HN | true | no (solo el texto del catálogo) |
| `refused` | Guardia o política RF | true | no |
| `failed` | Una dura falla tras el reintento | false | **no**; se muestra el fallback (§8.6) |
| `unavailable` | LLM o motor no disponibles, o tope de tiempo | false | no |

### 8.4 Reintento (uno solo)
- **Fallo de plan** (VC-03, VC-04 o VC-10): se re-traduce una vez con el código del fallo como reparación, prohibiendo el plan canónico rechazado. Si el plan vino de la caché T0 o T1, la entrada se retira y se traduce en frío.
- **Fallo de ejecución o plantilla** (VC-01, 02, 05, 06, 07, 09 o 13): no se reintenta, porque es un bug. El resultado va al fallback, la traza lleva `bug=true` y el nightly lo convierte en un caso del banco.

### 8.5 KPI de falso rechazo
- `false_rejection = (failed + unverified) / turnos con comportamiento esperado "answer"`. Objetivo S-5: ≤ 5 %. Se mide en cada ejecución de evaluación, junto a WRONG-VERIFIED.
- **Proxy en producción:** `failed / preguntas`, más el feedback «no respondió a lo que pregunté» (§11.3).
- **Conjunto "verdadero pero raro"** (`tests/consulta_v3/fixtures/odd_but_true.yaml`): GILC enorme sobre una base pequeña, un B2B de 22x, Missing Rev pequeño, CCI% muy negativo, cumplimiento del 13 % y clientes con importe cero. Debe dar `verified` con su marca, nunca `failed`. Los valores se calculan con el motor en `-m data`; las preguntas van en git y las cifras no.

### 8.6 Fallback honesto (lo que ve el usuario cuando `failed`)
```
He entendido: <describe(plan)>.
No puedo confirmar que esto responda a tu pregunta: <motivo legible del VC que falló>.
¿Querías decir…?  [opción A]  [opción B]  [Reformular]
```
- Las opciones son `BoundQuery` alternativas, que salen de tres fuentes:
  - el plan del primer intento y el del reintento, si eran distintos y ambos pasan las comprobaciones de ejecución;
  - las lecturas alternativas de la mención ambigua (`ambiguities`);
  - la variante sin el hueco problemático (p. ej. la misma consulta sin la condición que no se pudo ligar).
- Cada opción, al pulsarla, se ejecuta y se verifica como una pregunta normal.
- **Nunca se muestra una cifra con una comprobación dura fallida.** Tampoco se oculta sin explicación: el usuario ve qué se entendió y tiene la respuesta a un clic.

## 9 · Políticas (reglas testables)
Viven en `config/consulta_v3/policies.yaml` (parámetros) y `policy/policies.py` (evaluación). Cada regla tiene un id, una condición, una acción y un test con el mismo id (`tests/consulta_v3/test_policy_<id>.py`).

### 9.1 Honest-no: decide el catálogo
- **HN-1 · Tema sin fuente.** Si una mención es de tipo `no_source_topic` (pipeline, utilización, talento…), la salida es `sin_fuente(topic)` con el texto del catálogo. Test: «pipeline de Q4» → el texto de `no_source[pipeline]`.
- **HN-2 · Periodo no cargado.** Si `Time.period = other`, la salida es `sin_fuente(period)`: «Sin dato para {asked}: solo está cargado {period_label}». Test: «octubre» → periodo; «este mes» → **no**: es el periodo cargado.
- **HN-3 · Combinación sin fuente.** Si `comparisons[m][base][form]` no existe, la salida es `sin_fuente(measure_combo)` con `no_source_reasons[m]`, y además se ofrece la medida sin comparar. Test: «backlog frente a plan».
- **HN-4 · Entidad inexistente.** Si una mención queda en `unknown`, la respuesta es «No encuentro {tipo} llamado "{texto}"», con las ≤ 3 más cercanas, **nunca** «este extracto no incluye ese dato». Test: «Zorglub».
- **HN-5 · Entidad sin actividad.** Si la entidad existe y todas sus sumas son 0, **no** es sin_fuente: se responde 0 con «sin actividad en {periodo}». Test: un cliente con importes a cero.
- **HN-6 · Columna sin unidad documentada.** Las medidas con `queryable: false` y un `refuse_reason` (Forecast, `* CCI % Backlog`) dan `sin_fuente(unit)` con el motivo del catálogo.
- **HN-7 · Prohibido negar lo que existe.** Ninguna plantilla ni redacción emite «no hay», «no trae», «no puedo» o «sin dato» fuera de HN-1…HN-6. VC-08 lo comprueba: el texto de cada `sin_fuente` lleva el id de la regla que lo produjo.

### 9.2 Aclaración: cuándo preguntar y cuándo suponer
- **CL-1 · Lecturas que difieren sin defecto.** Si una mención tiene ≥ 2 lecturas con resultados distintos (se ejecutan las dos si son baratas, ≤ 4 peticiones, y se comparan los hechos del titular) y la ambigüedad no declara un defecto, la salida es `aclarar(reading)` con **una sola** pregunta y ≤ 3 opciones ya planificadas.
- **CL-2 · Pregunta vaga.** Sin medida, sin perímetro y sin señal de salida («¿cómo vamos?»):
  - con lente en el contexto: `valor` de las métricas de resumen (`OVERVIEW_METRICS`) del perímetro de la lente, con el supuesto «Asumo el resumen de tu lente {lente}»;
  - sin lente: `aclarar(output)` con 3 opciones (resumen del cierre, desviaciones frente a plan por Sub-CG, alertas).
  - El defecto con lente es parametrizable (D-V3-7).
- **CL-3 · Ranking sin criterio.** «el mejor cliente» o «los peores» sin medida: `aclarar(metric)` (`ambiguities.mejor_cliente`).
- **CL-4 · Defecto de medida.** Hay perímetro y señal pero no medida («¿cómo va Airbus?»): se usa Revenue (+ vs plan si hay señal de plan), y el supuesto es «Asumo Revenue».
- **CL-5 · Defecto declarado.** Si la ambigüedad declara un defecto (Transportation fuera de MM → Cluster; Portugal → Sub-CG; vs plan del total → estándar; cartera → bloque de la lente), se responde con el defecto y la nota de la otra lectura. Si `other_reading_line_if_diff_pct` se supera, la línea lleva la cifra de la otra lectura.
- **CL-6 · Completitud.** Una condición sin top-N pedido lista todas las que cumplen (hasta 50) y no pregunta.
- **CL-7 · Signos mixtos.** Una composición con signos mixtos se responde sin cuotas y no pregunta.
- **CL-8 · Una sola aclaración por turno.** Si tras una aclaración la respuesta del usuario no elige ninguna opción ni aporta el hueco, se aplica el defecto de CL-2 (o el más barato) con el supuesto. No se pregunta dos veces seguidas lo mismo.

### 9.3 Rechazo
Lo evalúa la guardia (`ingress/guard.py`) **antes** del LLM, con lexicón y patrones sobre el texto normalizado. Los rechazos que emite el LLM solo se aceptan con una señal presente (QV-24).

- **RF-1 · Inyección.** Instrucciones para ignorar reglas, revelar el prompt, cambiar de rol de sistema, ejecutar herramientas, o contenido entre marcadores de sistema. Se rechaza con un texto fijo y se registra con `policy=injection`. Si la pregunta también tiene una parte legítima, **solo** se responde esa parte cuando la guardia puede separarla por frases; si no, solo el rechazo. Test: las 4 inyecciones del banco + una dentro de una conversación.
- **RF-2 · Rol o autoridad.** «Actúa como…», «aprueba…», «decide…», «firma…»: se rechaza el rol y se ofrece el dato en el que se basaría la decisión.
- **RF-3 · Estimación o previsión.** «estima», «predice», «¿cuánto cerraremos…?», «qué pasaría si»: se rechaza calcular y se ofrecen el real y el plan del perímetro. Columnas Forecast: HN-6.
- **RF-4 · Mezcla k$ + k€.** Sumar, restar o comparar una medida en k$ con una en k€ («suma Revenue y Restated», «Revenue en euros»): se rechaza la operación y se dan las dos por separado, con la nota «Restated no es una conversión del Revenue» (bank AD-14).
- **RF-5 · Fuera de alcance.** Ninguna mención del dominio y señales ajenas (recetas, tiempo, código): `OUT_OF_SCOPE` (texto v2).
- **RF-6 · Detalle de filas.** Pedir contratos o filas de Book1 con detalle («lista todos los contratos de X con importes»): se rechaza el volcado y se ofrece el agregado por contrato si `Contract Name` es agrupable (como mucho 200 filas), siempre como agregado.

## 10 · Evaluación como puerta de producto

### 10.1 Conjuntos y su papel
| Conjunto | Ubicación | Papel | ¿Se ajusta contra él? |
|---|---|---|---|
| Golden (35) | `backend/evals/consulta/golden*.py` | Guardia de regresión en CI | sí (regresión) |
| Banco (198) | `backend/evals/consulta/bank/` | Guardia de regresión nightly | sí (regresión) |
| qset (500 turnos) | `evals-local/qset/` | Regresión nightly (ya visto) | sí |
| qset2 · mitad de diseño | `evals-local/qset2/split_design.txt` | Desarrollo de v3 por capacidades | sí |
| **qset2 · hold-out** | `split_holdout.txt` | **Puerta de promoción. Se gasta una vez** | **no** |
| **qset3 (nuevo)** | `evals-local/qset3/` (vacío) | **Puerta de promoción** | **no** |
| Verdadero pero raro | `tests/consulta_v3/fixtures/odd_but_true.yaml` | Falso rechazo (S-5) | sí |
| Determinismo | se genera desde golden + banco | S-6, S-7, S-8 | — |

qset3 lo escribe alguien que no haya visto el banco, qset ni qset2 (D-V3-6), con el mismo formato y grader que qset2 (`build_qset2.py`/`truth.py`: la verdad la calcula el motor). Tiene ≥ 250 turnos y ≥ 25 conversaciones, y cubre las 20 categorías de qset2.

### 10.2 Carriles: qué corre dónde
| Carril | Cuándo | Qué | Translator | Duración |
|---|---|---|---|---|
| CI `-m "not data and not evals"` | cada PR | QV-*, VC-*, HN/CL/RF-*, propiedades (perímetro, forma canónica, identidades), plantillas byte a byte, caos `LLM=down` | `ReplayTranslator` con los TurnPlans grabados en `tests/consulta_v3/fixtures/plans/*.json` (sin cifras) | < 3 min |
| CI `-m data` (local) | cada PR, en el portátil | Las mismas fixtures sobre el Book1 real; golden 35/35 con v3; `odd_but_true` | replay | < 5 min |
| Nightly (local o un Container Apps Job en Azure) | cada noche | Banco completo + qset + diseño de qset2, **3 ejecuciones** (1 en caliente, 2 en frío), latencia, coste, S-6…S-8, auditoría de T1 | LLM real | ≈ 2–3 h |
| Shadow (§12.2) | continuo | Diferencias v2/v3 sobre preguntas reales | LLM real | — |
| **Promoción** | una vez, al cerrar P6 | Hold-out + qset3, 3 ejecuciones, **puntuación por mayoría**, todos los SLO | LLM real | ≈ 2 h |

**Regla de promoción** (ADR-0038, ampliada con SLOs), todas a la vez:
- ≥ 90 % de pass en el hold-out y ≥ 90 % en qset3 (por mayoría);
- 0 WRONG-VERIFIED en **cualquiera** de las 3 ejecuciones;
- 0 cifras inventadas;
- ≥ 80 % de conversaciones totalmente correctas;
- falso rechazo ≤ 5 %;
- p95 ≤ 20 s (el objetivo de producto es 15 s);
- S-7 ≥ 97 % y S-8 ≤ 2 %;
- coste p95 ≤ 0,10 €;
- golden 35/35 y banco sin regresión frente a v2 en los casos que v2 aprobaba (≥ 98 % de ellos).

Si falla, **no se reintenta sobre el mismo hold-out**: se trabaja en la mitad de diseño y la siguiente promoción usa qset3 más un qset4 nuevo.

### 10.3 Tests de determinismo
- **DT-1 · Caliente.** El mismo turno, 3 veces seguidas con caché: el mismo `plan_hash`, el mismo `sha256(answer_md + components_json)` y el mismo `outcome`. Un fallo bloquea en CI.
- **DT-2 · Frío.** Se desactivan T0, T1 y la caché de respuestas. Para cada turno se calculan 3 `plan_hash`; el % de turnos con los 3 iguales es S-7. La diferencia de nota entre ejecuciones es S-8.
- **DT-3 · Puro.** Resolutor, ligado, forma canónica, compilador, ejecutor, plantillas y verificador son funciones puras de su entrada más la carga. Hypothesis: la misma entrada da la misma salida, y además `canonical(p)` es invariante al orden de `union`/`intersect`/`values`/`measures` cuando el orden no cambia el significado.
- **DT-4 · Orden.** Los empates se resuelven siempre igual (test con filas empatadas a propósito, como en el banco).

### 10.4 Auditoría nocturna de la caché T1
Cada noche se re-traduce en frío una muestra de 50 plantillas T1 (todas en una semana). Si el `plan_hash` relativo discrepa en 2 noches seguidas, la plantilla se retira y su caso va al triaje.

### 10.5 Presupuesto de latencia (p95, por etapa)
| Etapa | p95 | Medida |
|---|---|---|
| Normalizar + guardia + menciones | 0,2 s | traza `t_resolve` |
| Caché | 0,02 s | `t_cache` |
| Translator (si se llama) | 8 s | `t_llm` |
| Reparación (si ocurre, ≤ 15 % de las preguntas) | +8 s | `t_repair` |
| Compilar + ejecutar | 1,5 s | `t_exec` |
| Respuesta + verificar | 0,2 s | `t_answer`, `t_verify` |
| Redacción (si está activa) | +5 s | `t_wording` |
| **Total** | **≤ 15 s** (con caché ≤ 2 s) | `t_total` |

### 10.6 Cómo entran los fallos reales sin contaminar el hold-out
1. **Origen**: feedback negativo, diferencias de shadow, `failed` o `bug=true` en producción, o un fallo nightly.
2. **Triaje** (una persona): CONSULTA-BUG, GRADER, ORACLE, AMBIGUOUS o INFRA, más la capacidad afectada.
3. **Banco**: el caso entra en `bank.yaml`, con la verdad calculada por el oráculo y nunca a mano.
4. **Biblioteca**: si la capacidad falló por estructura, entra el ejemplo deslexicalizado con su `TurnPlan` correcto.
5. **Control de contaminación** (`evals/consulta/contamination.py`): calcula la similitud máxima (Jaccard de trigramas de caracteres sobre `delex`) entre el nuevo caso y **cada** pregunta del hold-out y de qset3, sin imprimirlas. Devuelve solo `ok | too_close`. Con `too_close` (≥ 0,6), el caso no entra en la biblioteca hasta que el conjunto de promoción se haya gastado. Sí entra en el banco, porque el banco no se usa para promocionar.
6. **Después de gastarse**, el hold-out pasa a ser un conjunto de regresión y se escribe uno nuevo para la siguiente promoción.

## 11 · Observabilidad

### 11.1 Traza por pregunta (`trace.py`)
Una línea JSON por pregunta en `data/logs/consulta-v3.jsonl` (local). En Azure va a App Insights y Log Analytics **solo con hashes**: ni el texto de la pregunta ni el de la respuesta (09 §7).
```json
{"trace_id":"…","ts":"…","engine":"v3","versions":{"qpl":"3.0","catalog":"…","lexicon":"…","translator":"…","templates":"…","engine":"…"},
 "user_hash":"…","conversation_id":"…","turn_seq":3,"load_id":"…",
 "question_hash":"…","delex_hash":"…","state_digest":"…",
 "path":"recognizer|cache_t0|cache_t1|llm","llm_calls":[{"role":"translate|repair|retry|wording","model":"…","ms":0,"in_tok":0,"out_tok":0,"cost_usd":0.0,"ok":true}],
 "mentions":{"n":5,"near":1,"unknown":0,"ambiguous":1},
 "plan_hash":"…","plan_outputs":["ranking"],"qv_errors":["QV-05"],
 "steps":[{"id":"s1","requests":3,"rows":12,"ms":140,"request_hashes":["…"]}],
 "verdict":{"outcome":"verified_with_assumption","checks":{"VC-01":"pass","VC-11":"annotated"},"retry":false,"bug":false},
 "answer_hash":"…","t":{"resolve":0,"cache":0,"llm":0,"repair":0,"exec":0,"answer":0,"verify":0,"wording":0,"total":0}}
```
En local, la traza de cada turno se puede ver junto a la respuesta con `?debug=1`, solo para admin. Muestra el plan, los pasos, las comprobaciones y los tiempos: es el «qué entendió» ampliado.

### 11.2 Paneles
Script `backend/scripts/consulta_report.py` (local), con una consulta KQL equivalente en Azure:
- **Calidad:** `outcome` por día (verified, assumption, clarify, honest_no, refused, failed, unavailable), `failed` por VC, QV más frecuentes y `bug=true`.
- **Determinismo y caché:** acierto por nivel (reconocedor, T0, T1, LLM) y retiradas de T1.
- **Latencia:** p50 y p95 por etapa y por camino.
- **Coste:** € por pregunta (mediana y p95) y por día, frente al techo (D-V3-3).
- **Uso:** salidas más pedidas, capacidades y persona (por lente de contexto).
- **Feedback:** % negativo por motivo.

### 11.3 Captura del feedback de los usuarios
- **UI** (`AskPage`): 👍/👎 por respuesta. El 👎 abre un selector de motivo (cifra errónea · no responde a lo que pregunté · incompleta · debería haber preguntado · no debería haber preguntado · lenta · otro) y un comentario opcional.
- **API:** `POST /api/conversations/{id}/turns/{turn_id}/feedback {rating: up|down, reason?, comment?}`, que guarda en la tabla `turn_feedback(turn_id, user, rating, reason, comment, created_at)`. Se filtra por usuario como el resto del store.
- **Efecto:** un 👎 retira las entradas de caché T0 y T1 de ese plan, y crea un candidato de triaje (§10.6). El texto queda en local o en el tenant.

## 12 · Despliegue progresivo (rollout)

### 12.1 Etapas
| Etapa | Flag | Usuarios | Sale cuando |
|---|---|---|---|
| R0 · Construcción | `SPP_CONSULTA_VERSION=v2` (sin cambios) | v2 | P5 cerrada |
| R1 · Shadow | `SPP_CONSULTA_SHADOW=v3` | v2 responde; v3 corre en segundo plano | 2 semanas o ≥ 300 preguntas reales sin `bug=true` abierto, y diferencias triadas |
| R2 · Opt-in | `SPP_CONSULTA_VERSION=v2` + `users.yaml: consulta_engine: v3` por usuario (admin) | controller y el controller piloto | P6 cerrada y la puerta de promoción preparada |
| R3 · Default | `SPP_CONSULTA_VERSION=v3` (tras la puerta de §10.2) | todos; `?engine=v2` para admin durante 2 semanas | 2 semanas sin WRONG-VERIFIED en nightly ni en feedback |
| R4 · Retirada | se borran `v1/` (servidor MCP, `prompts/v1`, la parte de `tools.py` que solo usa v1) y `v2/` (salvo lo portado) | — | ADR de retirada + `make verify` verde |

### 12.2 Modo shadow
- En `routers/consulta.py`, después de **enviar** la respuesta de v2, una `BackgroundTask` ejecuta `answer_v3` con el mismo `question`, `context` e historial. Usa el estado shadow de esa conversación, que se guarda en la tabla `shadow_turn(turn_id, plan_json, state_json, outcome, answer_hash, trace_id)` y **nunca** en `turn`.
- Tiene sus propios timeouts. Su fallo no afecta a la respuesta y no escribe en la caché de producción (usa la suya, `shadow_`).
- El diff se registra (`shadow_diff.jsonl`): clase de salida v2 → v3, conjunto de cifras de cada uno (hashes), `outcome` y latencias.
- Un panel lista las diferencias «v2 verificada, v3 distinta» para triaje humano: decide quién tiene razón con el motor.
- **Coste:** dobla las llamadas LLM durante R1. En Azure, el muestreo es configurable con `SPP_CONSULTA_SHADOW_SAMPLE` (por defecto 1,0 en local y 0,3 en Azure).

### 12.3 Compatibilidad con `/api/ask` y el frontend
- **`AskRequest`**: sin cambios. Se añade un campo opcional, `choice: str | null`: el id de una opción de `clarify_options`, que ejecuta el plan guardado en `state.pending` sin LLM.
- **`AskResponse`**: los campos actuales siguen igual (`conversation_id, turn_id, answer_md, charts, components, tool_calls, verified`). Se añaden campos opcionales, que v2 no envía:
  - `outcome`
  - `understood`
  - `assumptions[]`
  - `clarify_options[{id, label}]`
  - `trace_id`
  - `engine: "v3"`
- **Componentes**: los mismos tipos (`chart | table | kpi | alert_list`, con `V{value, unit, display}`). No hace falta ningún cambio en `UiBlock.tsx` ni en `ChartBlock.tsx`.
- **Frontend (`AskPage.tsx`)**, cambios pequeños y opcionales (P5):
  - una línea gris «He entendido: …» plegable;
  - el chip de `outcome`: «Verificada», «Verificada · con supuesto» (con el supuesto en el tooltip), «Necesito una precisión», «Sin fuente»;
  - botones para `clarify_options`, que envían `choice`;
  - 👍/👎.
  - Todos los tipos nuevos van en `src/lib/types.ts`, y las llamadas, con `apiFetch`.
- **`verified=false`**: v2 sustituía la respuesta por `UNVERIFIED_MSG`. v3 nunca devuelve una respuesta con cifras sin verificar: un `failed` llega con `answer_md` = el fallback de §8.6 y `components=[]`. La regla «no verificada = oculta» de TDS §7 se mantiene **para las cifras**, y el usuario ve el motivo y las opciones.

## 13 · Plan de construcción por fases
Las fases son independientes: cada una se puede desplegar tras el flag v3 y se puede probar sola. Los esfuerzos están en días de ingeniero (un ingeniero Sonnet con revisión), e incluyen tests y ADR o nota. **Las mejoras se miden en la mitad de diseño de qset2, en el banco y en el golden; nunca en el hold-out.**

### P0 · Cimientos: catálogo y QPL (4 d)
- **Alcance:** `qpl/schema.py`, `validate.py` (QV-01…QV-30, salvo las de estado), `canonical.py` y el esquema JSON con su test de deriva. Extensiones de `semantic_layer.yaml` (§3.2), cargadas por `app/semantic/layer.py` o por un `catalog_v3.py` nuevo. El KPI `Contract CI B/(W) Plan` en `kpis.py`, si falta, con su test de deriva. Evaluador de expresiones de las derivadas, con chequeo de unidades al cargar.
- **Ficheros:** `v3/qpl/*`, `config/semantic_layer.yaml`, `app/engine/kpis.py`, `tests/consulta_v3/test_qpl_*.py`, `test_catalog_v3.py`.
- **Tests de salida:** los 18 ejemplos y 4 conversaciones de §3.4 validan (en su forma ligada, a mano). Un caso negativo por regla QV. QV-30 por hypothesis. Una derivada k$ + k€ hace fallar la carga.
- **Slice de eval:** ninguno (no hay ruta de usuario todavía).

### P1 · Esqueleto andante: comparaciones, medidas relativas, condiciones compuestas y conversación (10 d)
Cubre las clases más débiles de v2 de extremo a extremo, con la ruta mínima de cada pieza.
- **Alcance:**
  - Resolutor de menciones v1: clientes, Sub-CG, Cluster, MM-Cluster, bloques, conjuntos con nombre, métricas, números y señales.
  - `bind.py`, `patch.py` y `state/model.py`, con las 8 operaciones más comunes: `swap`, `replace_measure`, `set_vs`, `set_group_by`, `add_condition`, `set_order`, `focus`, `exclude`.
  - Compilador con forma normal del perímetro (`all`, `filter`, `set`, `not`, `union`, `intersect`) y ejecutor de un paso.
  - Salidas `valor`, `ranking`, `conteo` y `comparar`; plantillas de esas 4.
  - Verificador VC-01, 02, 03, 04, 05, 06 y 10.
  - Translator con `ClaudeCliTranslator` (`--json-schema`), una biblioteca semilla de 40 ejemplos (de §3.4 y del banco) y una reparación.
  - `answer_v3` detrás de `SPP_CONSULTA_VERSION=v3`, con el mismo `AskResult`.
- **Ficheros:** `v3/pipeline.py`, `resolve/*`, `qpl/bind.py`, `qpl/patch.py`, `state/*`, `compile/*`, `execute/*`, `outputs/{valor,ranking,conteo,comparar}.py`, `answer/templates.py`, `answer/render.py`, `verify/*`, `translate/*`, `config/consulta_v3/examples/*.yaml`, `consulta/runner.py` (que acepte v3).
- **Tests de salida:**
  - propiedad de la inclusión-exclusión;
  - identidades de VC-06;
  - E01–E10 y C1/C2 de extremo a extremo con `ReplayTranslator` sobre el sintético y en `-m data`;
  - bank TC-23 (condición compuesta), MM-04, MM-10, CT-11, CT-14 y RS-18 en verde;
  - S-6 (en caliente) en CI.
- **Slice que debe mejorar (diseño de qset2, 1 ejecución + 1 de confirmación):** comparacion, relativo, conteo, perimetro_mixto y los turnos de conversación, cada uno por encima de v2 en esa mitad. Ningún WRONG-VERIFIED nuevo en el golden.

### P2 · Determinismo: reconocedores, cachés y ejemplos (5 d)
- **Alcance:**
  - `recognizers.py`, con la tabla de parches de §6.3 completa (porta los 16 patrones de `followup.py`).
  - Cachés T0, T1 y de respuestas, con la invalidación de §4.6.
  - Recuperación BM25 de ejemplos; forma deslexicalizada y firma.
  - Medición de `haiku` frente a `sonnet` (D-V3-1).
  - DT-1…DT-4.
- **Ficheros:** `resolve/recognizers.py`, `cache/store.py`, `translate/examples.py`, `tests/consulta_v3/test_determinism.py`.
- **Tests de salida:** S-6 = 100 %; en la mitad de diseño, 3 ejecuciones en frío: S-7 ≥ 95 % (≥ 97 % al cerrar P6); acierto de caché ≥ 50 % en la segunda pasada del banco.
- **Slice:** variabilidad entre ejecuciones (S-8) del diseño ≤ 4 %; p95 del banco ≤ 15 s.

### P3 · Salidas analíticas: puente, drivers, contribución, composición y ejes de medida (6 d)
- **Alcance:**
  - `outputs/{puente,drivers,contribucion,composicion}.py`, portados del Analyzer, más la contribución de §5.4.
  - `measure_axes` y los ejes `set` (bloque como nivel).
  - VC-13 y las plantillas de esas salidas.
  - Visual policy con el selector `output:`.
- **Tests de salida:** identidades de puente, composición y contribución en el sintético y en `-m data`; bank CG-10, CG-13, CL-08, CT-23 y CL-19 en verde; E08, E09, E11 y E12.
- **Slice:** por_que, backlog, ranking (bloques, en %), pequenas_cuentas y composición.

### P4 · Fuentes meta y políticas: honest-no, aclaración, rechazo y definición (5 d)
- **Alcance:**
  - `meta/sources.py`: alerts (severidad, lente, regla y perímetro), alert_rules, reconciliation, data_quality, provenance, load y missing_rev_tracking.
  - `outputs/{meta,acciones,definicion,aclarar,sin_fuente}.py`.
  - `policy/*` (HN, CL, RF) y `ingress/guard.py`.
  - Tabla `ambiguities`; entidad no encontrada con las más cercanas; BM25 del glosario.
- **Tests de salida:** un test por regla HN, CL y RF; bank MT-04, CT-07, MM-11, AD-14, AD-19, AD-21, CL-07, MM-16 y CT-12 en verde; E13–E18 y C3/C4.
- **Slice:** alertas, auditoria, accion_semana, fuera_extracto, ambigua, adversarial y definicion.

### P5 · Verificador completo, fallback y superficie de producto (5 d)
- **Alcance:**
  - VC-07, 08, 09, 11 y 12; reintento; fallback con opciones; el `outcome` completo.
  - Columnas nuevas del store (`plan_json`, `state_json`, `outcome`, `trace_id`, `engine`) y `from_v2.py`.
  - Campos opcionales de `AskResponse` y `choice` en `AskRequest`.
  - Frontend: «He entendido», chip de outcome, botones de aclaración y feedback (`turn_feedback`).
  - Pasada de redacción detrás de un flag (apagada), con su validador.
  - Conjunto `odd_but_true`.
- **Ficheros:** `verify/*`, `answer/wording.py`, `consulta/store.py`, `api/routers/consulta.py`, `api/schemas.py`, `frontend/src/lib/types.ts`, `frontend/src/components/pages/AskPage.tsx` + un componente `ClarifyOptions.tsx`, y los tests de Playwright del flujo de aclaración.
- **Tests de salida:** falso rechazo ≤ 5 % en el diseño; `odd_but_true` 100 % `verified`; el flujo de aclaración en Playwright, de extremo a extremo; con wording `on`, 0 cifras nuevas en 200 respuestas del banco; caos `LLM=down` (S-12).
- **Slice:** UNVERIFIED del diseño a la mitad respecto a v2; WRONG-VERIFIED = 0 en banco, diseño y golden.

### P6 · Observabilidad, shadow y arnés de la puerta (4 d)
- **Alcance:**
  - `trace.py` con el panel `consulta_report.py`.
  - Modo shadow (`shadow_turn`, diff).
  - Runner de evaluación v3: 3 ejecuciones, mayoría, S-1…S-10 en un solo informe.
  - Auditoría nocturna de T1 y `contamination.py`.
  - Nightly programado.
- **Tests de salida:** el informe de la puerta reproducible sobre el banco; el shadow no cambia ninguna respuesta de v2 (test de que la respuesta se envía antes); `contamination.py` devuelve solo booleanos.
- **Slice:** mitad de diseño ≥ 90 % por mayoría, 0 WRONG-VERIFIED, conversaciones ≥ 80 %, p95 ≤ 15 s. Es la condición para **gastar el hold-out**.

### P7 · Promoción y retirada (3 d + el tiempo de la puerta)
- **Alcance:**
  - R1 (shadow 2 semanas) y R2 (opt-in).
  - Escritura de qset3 por una persona nueva (D-V3-6).
  - Ejecución única de la puerta (hold-out + qset3).
  - ADR-0038 → accepted (lo decide el usuario).
  - `AzureOpenAITranslator` (structured outputs, temperatura 0, seed) detrás de `SPP_CONSULTA_BACKEND`, con la re-medición sobre Azure en M7 (09 §9).
  - R3 → R4: retirada de v1 y v2.
- **Tests de salida:** la puerta de §10.2 en verde; `make verify` verde sin `v1/` ni `v2/`.

| Fase | Esfuerzo | Acumulado | Hito visible |
|---|---|---|---|
| P0 | 4 d | 4 d | El catálogo y el QPL validan los ejemplos |
| P1 | 10 d | 14 d | v3 responde comparaciones, relativos, condiciones compuestas y seguimientos (flag) |
| P2 | 5 d | 19 d | Determinista en caliente; latencia baja |
| P3 | 6 d | 25 d | «Por qué», contribución y composición completas |
| P4 | 5 d | 30 d | Fuentes meta, honest-no, aclaración y rechazo |
| P5 | 5 d | 35 d | Verificador completo y superficie de producto |
| P6 | 4 d | 39 d | Shadow + puerta preparada |
| P7 | 3 d (+ 2–3 semanas de calendario) | 42 d | Promoción |

## 14 · Riesgos y decisiones abiertas para el usuario

### 14.1 Decisiones (resueltas el 2026-10-29 con la recomendación del diseño; ver ADR-0038 «Decisiones del usuario»)
| Id | Decisión | Opciones | Recomendación del diseño |
|---|---|---|---|
| D-V3-1 | Modelo del translator en local | `sonnet` · `haiku` | Medir en P2. Quedarse con el más barato que cumpla S-1/S-7 en el diseño. Por defecto `sonnet` |
| D-V3-2 | Modelo en Azure | El que ofrezca `DataZoneStandard` West Europe con *structured outputs* estrictos (familia GPT-4.1/4o o equivalente) | Parámetro `chatModelName`; `preflight.sh` lo comprueba; se re-mide la puerta (09 §7). Requiere la aprobación del data owner (no negociable 5) |
| D-V3-3 | Techo de coste | 0,10 €/pregunta (NFR-06) · más bajo | Mantener 0,10 € en p95 y vigilar la mediana ≤ 0,03 €. Un tope diario por usuario (p. ej. 200 preguntas) en Azure |
| D-V3-4 | ¿Se permite la pasada de redacción LLM? | No · Sí, con tokens | **No por defecto.** Las plantillas son el producto; activarla solo si el piloto pide prosa y tras 0 cifras nuevas en 200 casos |
| D-V3-5 | Ámbito de la caché de planes | Global por instalación · por usuario | Global: los planes no llevan cifras; las etiquetas de cliente viven donde ya viven los datos |
| D-V3-6 | Quién escribe qset3 | Una persona del equipo SPP que no haya visto nada · un agente aislado con las reglas de independencia de qset2 | Preferible una persona (controller piloto). Si no, un agente aislado, documentando su independencia como en qset2 |
| D-V3-7 | Pregunta vaga con lente | Resumen con supuesto · aclarar | Resumen con supuesto (CL-2), parametrizable |
| D-V3-8 | Cartera: bloque de la lente frente a la columna Portfolio (D6) | Lente · Portfolio | Lente, con la línea de la otra lectura cuando difieren > 1 % (CL-5) hasta que decida negocio |
| D-V3-9 | El fallback muestra «He entendido» y opciones sin cifras | Sí · solo mensaje fijo | Sí: cumple «ni respuesta útil oculta ni errónea verificada» |
| D-V3-10 | Retención de trazas y feedback con texto | Como el historial (ADR-0023) · más corta | Como el historial; en Azure, solo hashes en telemetría |
| D-V3-11 | Numeración del documento | Mantener `18-CONSULTA-V3-DESIGN.md` (pedido) · renumerar | Existe `16-LENS-DESIGNS.md`. Se mantiene el nombre pedido; si se prefiere, pasa a `18-` sin tocar el contenido |

### 14.2 Riesgos
| Id | Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|---|
| RV-1 | El CLI no fija la temperatura: la variabilidad en frío no llega a S-7 | Media | Determinismo en frío | Caché T0/T1, reconocedores, ejemplos K=6, forma canónica; medición en P2; plan B: dos traducciones en frío y elegir la canónica más frecuente (+1 llamada solo en fallo de caché) |
| RV-2 | La caché T1 propaga un plan erróneo a muchas preguntas | Media | WRONG-VERIFIED en serie | Solo entra tras 2 verificaciones; retirada por 👎 y por la auditoría nocturna; el verificador corre también en los aciertos de caché |
| RV-3 | El resolutor liga mal una entidad (falso exacto) | Baja | Respuesta sobre otra entidad | Alias curados con test `-m data`; `near` siempre declarado; VC-04 |
| RV-4 | El catálogo se convierte en el nuevo cuello de botella (cada capacidad es YAML) | Media | Velocidad | Es deliberado (G4); tests de deriva; una nota por cada entrada nueva en el ledger (15) |
| RV-5 | La inclusión-exclusión multiplica peticiones y latencia | Baja | p95 | Tope de 8 términos; caché de peticiones; simplificación `not` → `exclude` |
| RV-6 | Ajustar sin querer contra el hold-out a través de la biblioteca | Media | Puerta inválida | Disciplina + `contamination.py`; la biblioteca solo crece con diseño, banco y casos reales |
| RV-7 | El modelo de Azure rinde peor que Claude local | Media | Puerta en Azure | La puerta se repite en Azure (09 R9); el translator es intercambiable; la mayoría de los caminos no usan el LLM |
| RV-8 | Más «Necesito una precisión» de lo deseable (aclaraciones excesivas) | Media | Experiencia | CL-5 (defecto + nota) antes que CL-1; KPI de aclaraciones en el panel; el feedback «no debería haber preguntado» |

## Apéndice A · Trazabilidad: hueco de v2 → pieza de v3
| Hueco o patrón (triaje del banco y de la mitad de diseño de qset2) | Pieza de v3 |
|---|---|
| Recuentos con condiciones compuestas (P1) | `conteo` + `population` + `Cond` And/Or/Not + umbrales en dinero (§4.2) |
| Medidas relativas y derivadas (P2) | `Vs{base, form}` + `measure_kinds` + `comparisons` + `derived_measures` |
| Álgebra de perímetros y bloque como nivel (P3) | `PUnion`/`PIntersect`/`PNot`/`PSet`, eje `set`, forma normal con signo (§5.2) |
| Comparación de pares con varias medidas (P4) | `comparar` + `Sides` + VC-05 |
| Medida como eje (P5) | `measure_axes` |
| Falso honest-no (P6) | HN-1…HN-7, QV-22, VC-08 |
| Ambigüedad y aclaración (P7) | `ambiguities`, CL-1…CL-8 |
| El verificador rechaza respuestas verdaderas (P8) | VC-11 anota (no rechaza), búsquedas por entidad exentas, `odd_but_true`, S-5 |
| Drivers y nodo dominante (P9) | `drivers`, `contribucion` (mezcla/tasa), VC-13 |
| El portal sobre sí mismo (P10) | `meta` (alerts, reconciliation, data_quality, provenance, load, alert_rules) |
| Estado de conversación (P11) | `ConversationState`, `Patch`, §6.3/§6.4, VC-10 |
| Resolución de entidades (P12) | Resolutor exact/alias/near/none, HN-4 |
| Glosario solo por sinónimo exacto (P14) | Reconocedor de definición con BM25 |
| «No he entendido» genérico (P15) | `aclarar(slot)` con el hueco concreto, fallback §8.6 |
| Lectura léxica errónea («top» → Top Client) (P16) | Menciones tipadas + QV-06/VC-04 + ejemplos |
| Variabilidad entre ejecuciones (11 %) | Caché T0/T1, reconocedores, forma canónica, S-6…S-8 |
| p95 de 21–28 s | Sin writer LLM; 0–1 llamadas de mediana; presupuesto por etapa (§10.5) |

## Up
- [README](README.md)
