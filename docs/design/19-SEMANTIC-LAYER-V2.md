---
title: 19 — Capa semántica v2 (diseño construible)
status: Draft v1.0 · 2026-10-30 · diseño, sin código
---

# 19 — Capa semántica v2: definiciones gobernadas, vocabulario, tiempo, entidades y diccionario

**Decisión que lo gobierna:** [ADR-0040](../../knowledge/decisions/adr-0040-semantic-layer-v2.md) (proposed; la acepta el usuario). **Extiende** [ADR-0024](../../knowledge/decisions/adr-0024-sqlite-local-store-semantic-compiler.md) (compilador semántico, sin cambiar el contrato de `AggregateRequest`) y §3.2 de [18-CONSULTA-V3](18-CONSULTA-V3-DESIGN.md). **Respeta** [ADR-0027](../../knowledge/decisions/adr-0027-configuration-panel-overrides-and-roles.md) (umbrales) y [ADR-0039](../../knowledge/decisions/adr-0039-api-first-agent-operable-modular-monolith.md) (API y MCP). **Owner:** el equipo del proyecto.

**Para quién:** ingenieros (Sonnet) que lo construyen fase a fase (§12). Todo lo que hay que decidir está decidido aquí o listado en §13. Si una fase necesita algo que no está escrito, se para y se pregunta.

**Precondición dura:** la fase S1 empieza **después** de fusionar en `main` las ramas `v3-p3`, `v3-p4`, `v3-p5` y `v3-fix1` (worktrees en `~/.claude/jobs/307544ce/tmp/wt/`). Esas ramas editan `semantic_layer.yaml`, `catalog_v3.py`, `qpl/catalog.py` y `resolve/lexicon.py`. Hasta entonces, nadie toca esos ficheros por este diseño.

## 0 · Resumen
| Hoy | v2 |
|---|---|
| Un `semantic_layer.yaml` de 947 líneas con definiciones y vocabulario mezclados | `config/semantic/business/*.yaml` (lo aprueba el controller) + `config/semantic/vocabulary/*.yaml` (crece con Consulta), un único `SemanticCatalog` tipado |
| KPI = clave, unidad y fórmula en texto | Registro completo: definición, fórmula **ejecutable y probada contra `kpis.py`**, grano, aditividad por dimensión y tiempo, sentido, significancia (ids de `params.yaml`), formato, variante, estado, dueño, versión y linaje |
| `catalog_version` = hash del fichero; sin aprobación | Versión semántica de negocio + hashes; `approvals.yaml` con quién aprueba y el impacto; versión en caches, turnos, trazas y API |
| Jerarquías en dimensiones, vistas y código | `hierarchies.yaml`: estrictas (medidas), rutas de lente y relaciones alternativas |
| Alias y clasificaciones de cliente reconstruidos en cada módulo | Maestro de entidades construido una vez por carga en la ingesta, detrás de `FinancialsRepository` |
| `time.loaded` fijado a Sep FY27 | `time.yaml`: año fiscal, MTD/QTD/YTD, flujo frente a saldo, perfil temporal detectado por carga |
| Sin superficie | API `/api/semantic/*`, herramientas MCP, página «Diccionario de métricas» |

**Garantía de la migración:** en cada paso, v2 y v3 siguen funcionando. Las cifras son idénticas byte a byte (§11.4) hasta el único cambio intencionado: la fila «Versión del catálogo» de la hoja «Ficha» del export, en S3, con un golden nuevo.

## 1 · Objetivos, no-objetivos y principios
### 1.1 Objetivos
- G1 · Separar lo que cambia poco y aprueba negocio de lo que crece con cada pregunta.
- G2 · Que cada cifra tenga una definición completa, versionada, aprobada y comprobada contra el motor y contra el PRD.
- G3 · Declarar jerarquías, tiempo y entidades una vez, para todos los módulos.
- G4 · Enseñarlo: API, MCP y diccionario.

### 1.2 No-objetivos
- No se cambia `AggregateRequest` ni el SQL del compilador (ADR-0024).
- No se mueven los umbrales fuera de ADR-0027.
- No se editan las vistas generadas (`config/views/*.yaml`, ADR-0002).
- No se adopta MetricFlow, Cube ni Fabric (ADR-0040, con disparadores).
- No se cambia ninguna cifra existente.

### 1.3 Principios (vinculantes)
- **SP-1 · `kpis.py` calcula; el catálogo describe y se prueba.** La fórmula del catálogo es ejecutable (mini-lenguaje `expr.py`) y un test la compara con `compute_kpis` (§6.1). Para las medidas derivadas que no están en `kpis.py` (las de §3.2 de 18), la expresión del catálogo **es** el cálculo, como ya hace v3.
- **SP-2 · El vocabulario solo referencia ids de negocio.** No define unidades, fórmulas, conjuntos ni valores por defecto que cambien una cifra. Si un valor por defecto del vocabulario codifica una decisión de negocio (`bw_variant` → estándar, ADR-0003), un test exige que coincida con la decisión declarada en `business/`.
- **SP-3 · Sin cifras ni umbrales en el catálogo.** Solo nombres, fórmulas, referencias e ids de parámetros. Los valores observados (cardinalidad y valores medidos en Sep FY27) viven en `vocabulary/observed.yaml` durante la transición y después salen del perfil de la carga (S4).
- **SP-4 · Falla al arrancar, nunca en una pregunta.** Toda referencia rota, unidad mezclada o métrica sin linaje rompe la carga del catálogo y su test.
- **SP-5 · Falla cerrado ante datos que no encajan.** Una columna de linaje ausente deja la métrica en «Sin fuente»; un perfil temporal desconocido deja MTD y QTD en «Sin fuente».

## 2 · Disposición de ficheros
```
backend/config/semantic/
  catalog.yaml                 # manifiesto: schema_version, business_version, orden de ficheros, flags
  approvals.yaml               # de solo añadir: una entrada por versión de negocio (§5)
  business/                    # cambios = PR + aprobación del controller
    rules.yaml                 # textos de las reglas de negocio (K-030, K-013, K-050, K-060…)
    measures.yaml              # columnas de Book1 medibles: unidad, aditividad, tipo de fila, queryable, motivo de rechazo
    metrics.yaml               # registro completo de cada KPI y medida derivada + measure_kinds
    comparisons.yaml           # (métrica, base, forma) -> métrica ejecutable + motivos sin fuente
    dimensions.yaml            # columnas dimensión: tipo, agrupable, requires_filter, ignoradas con motivo
    hierarchies.yaml           # jerarquías estrictas, rutas de lente y relaciones (§7)
    sets.yaml                  # conjuntos con nombre (small_accounts, top_client, mid_market, industrial, responsable_block)
    axes.yaml                  # ejes de medida (backlog por trimestre / horizonte)
    populations.yaml           # universos de conteo
    time.yaml                  # calendario fiscal, granos, agregación temporal, política de carga (§9)
    entities.yaml              # cómo se construye el maestro de clientes (columnas, padres, clasificaciones, reglas) (§8)
    coverage.yaml              # temas que el extracto no cubre (K-079) -> honest-no
  vocabulary/                  # cambios = PR + tests + banco de Consulta; sin aprobación del controller
    synonyms.yaml              # sinónimos es/en por id (dimensiones, métricas, medidas, conjuntos, ejes, derivadas)
    aliases.yaml               # alias curados de cliente -> id de cliente (Master Client Level 1#)
    industry_words.yaml        # palabras de industria -> valor(es) de Sub-CG o id de conjunto
    glossary.yaml              # términos del producto y su respuesta, sin cifras
    ambiguities.yaml           # política CL-* (18 §9.2)
    lexicon.yaml               # lexicon_extras (vs_plan, vs_lfy, forms, outputs, refs)
    no_source_text.yaml        # textos de «Sin fuente» por tema de coverage + periodo
    lenses_text.yaml           # descripción de las lentes para el prompt de v2
    observed.yaml              # TRANSITORIO: cardinalidad y valores medidos (Sep FY27) para el prompt de v2
backend/app/semantic/catalog/
  __init__.py                  # load_catalog(), catalog_version(), business_version()
  schema_business.py           # modelos pydantic de business/ (§3)
  schema_vocabulary.py         # modelos pydantic de vocabulary/ (§3.9)
  loader.py                    # lee, valida esquemas, referencias cruzadas SV-* (§3.10), congela
  legacy.py                    # proyector -> dict idéntico al semantic_layer.yaml legado (§11.2)
  versioning.py                # hashes canónicos, semver, comprobación de approvals (§5)
  impact.py                    # CLI: informe de impacto de una versión sobre la carga actual (§5.4)
  export.py                    # (S6, opcional) exportador a MetricFlow / Cube (ADR-0040)
backend/app/semantic/entities.py   # construcción del maestro en la ingesta (§8)
backend/app/semantic/timegrain.py  # perfil temporal y predicados de grano (§9)
backend/app/api/routers/semantic.py
frontend/src/app/diccionario/page.tsx  (+ componentes en src/components/dictionary/)
```

**Mapa de secciones legadas → ficheros nuevos** (el proyector, §11.2, hace el camino inverso exacto):

| Sección de `semantic_layer.yaml` | Destino | Notas |
|---|---|---|
| `version` | `catalog.yaml: legacy_version` | se mantiene `1` en la proyección |
| `time` | `business/time.yaml: legacy` + `vocabulary/no_source_text.yaml: period` | S5 sustituye `loaded` por el perfil de la carga |
| `rules` | `business/rules.yaml` | texto, mismo orden |
| `entities.master_client_l1` (column, id_column, auto_alias) | `business/entities.yaml` | |
| `entities.master_client_l1.aliases` | `vocabulary/aliases.yaml` | S1 por nombre (paridad); S4 pasa a id |
| `lenses` | `vocabulary/lenses_text.yaml` | |
| `leaders` | `business/hierarchies.yaml: responsable.members` + `vocabulary/glossary.yaml: leaders_note` | |
| `no_source` | `business/coverage.yaml` (topic) + `vocabulary/synonyms.yaml` + `vocabulary/no_source_text.yaml` | |
| `industry_words` | `vocabulary/industry_words.yaml` | el conjunto «industrial» es de negocio (`sets.yaml`) |
| `dimensions[*]` column/groupable/requires_filter/kind | `business/dimensions.yaml` | |
| `dimensions[*].hierarchy` | `business/hierarchies.yaml` (forma nueva) + se proyecta al campo legado | |
| `dimensions[*]` es/en | `vocabulary/synonyms.yaml` | |
| `dimensions[*]` cardinality/values | `vocabulary/observed.yaml` | transitorio |
| `ignored_columns` | `business/dimensions.yaml: ignored` | |
| `measures[*]` | `business/measures.yaml`; `es` → `vocabulary/synonyms.yaml` | |
| `kpis[*]` | `business/metrics.yaml`; `synonyms` → `vocabulary/synonyms.yaml` | `formula` legado = `legacy_formula_text` |
| `glossary` | `vocabulary/glossary.yaml` | |
| `measure_kinds` | `business/metrics.yaml: kinds` | |
| `derived_measures` | `business/metrics.yaml` (`kind: derived`); `phrases` → synonyms | |
| `comparisons` (+ `no_source_reasons`) | `business/comparisons.yaml` | |
| `named_sets` | `business/sets.yaml`; `phrases` → synonyms | |
| `measure_axes` | `business/axes.yaml`; `phrases` → synonyms | |
| `populations` | `business/populations.yaml` | |
| `ambiguities` | `vocabulary/ambiguities.yaml` | |
| `lexicon_extras` | `vocabulary/lexicon.yaml` | |

## 3 · Esquema (pydantic v2)
Todos los modelos heredan de `_S` (`ConfigDict(extra="forbid", frozen=True)`). Las listas son `tuple` (orden significativo: el léxico de v3 desempata por orden de catálogo).

### 3.1 Comunes
```python
# backend/app/semantic/catalog/schema_business.py
Unit = Literal["k$", "k€", "ratio", "pp", "months", "count"]
RowType = Literal["MMB", "EAC", "Missing Revenues"]
Status = Literal["approved", "provisional", "assumption", "deprecated"]
# approved: aprobada por el controller en una versión · provisional: en uso, sin validar (D5)
# assumption: supuesto documentado en un ADR (p. ej. ADR-0017 BD en k€) · deprecated: no se usa en nada nuevo
KId = Annotated[str, StringConstraints(pattern=r"^[KA]-\d{3}$")]
AdrId = Annotated[str, StringConstraints(pattern=r"^ADR-\d{4}$")]
ParamId = str            # id de config/params.yaml (validado en SV-12)
SemVer = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$")]

class Owner(_S):
    business: Literal["controller-spp"] = "controller-spp"       # rol; la persona vive en el store de usuarios (ADR-0036)
    technical: Literal["maintainer"] = "maintainer"

class Text(_S):
    es: str
    en: str | None = None
```

### 3.2 Medidas base (columnas de Book1) · `business/measures.yaml`
```python
class BaseMeasure(_S):
    column: str                              # nombre exacto en config/columns.yaml
    unit: Literal["k$", "k€", "ratio", "%", "unknown"]
    additive: bool
    queryable: bool
    row_type: tuple[RowType, ...] = ()       # () = cualquiera (solo para no consultables)
    kpi: str | None = None                   # clave de métrica que la expone (legado: campo `kpi`)
    derived_from: str | None = None          # texto legado (K-050…); la identidad ejecutable va en Metric.identity
    refuse_reason: str | None = None         # obligatorio si queryable=false (SV-05)
    time_aggregation: Literal["sum", "last"] = "sum"   # flujo / saldo (§9.4); default sum = comportamiento actual
    ledger: tuple[KId, ...] = ()
```

### 3.3 Métricas · `business/metrics.yaml`
```python
class MeasureKind(_S):                        # = catalog_v3.MeasureKind (mismos campos; se reexporta)
    units: tuple[str, ...]
    forms: tuple[str, ...]
    keys: tuple[str, ...] = ()

class Grain(_S):
    row_types: tuple[RowType, ...]            # filas que lee (K-060)
    evaluated_on: Literal["row_sum", "group_sums"] = "group_sums"   # ratios y derivadas: sobre SUMAS (K-013)
    perimeter_note: str | None = None         # p. ej. «MM-Cluster solo con Segment = MM-PRD»

class Additivity(_S):
    kind: Literal["additive", "non_additive"]
    over_dims: Literal["all"] | tuple[str, ...] = "all"   # dimensiones sobre las que se puede sumar
    over_time: Literal["sum", "last", "recompute"]        # flujo, saldo, ratio recalculado sobre las sumas de la ventana
    combine: Literal["same_unit", "never"] = "same_unit"  # never = no se suma con real ni plan (K-050)
    note: str | None = None

class Sign(_S):
    better: Literal["higher", "lower", "neutral"]
    note: str | None = None                   # p. ej. «positivo = por encima del plan»

class Significance(_S):
    rule: Literal["none", "gilc", "base_min", "div_zero_flag"]
    base: str | None = None                   # métrica o columna denominador (GILC: Revenue Prior Year)
    params: tuple[ParamId, ...] = ()          # ids de params.yaml; el valor vigente sale de config efectiva (ADR-0027)
    applies_to: tuple[Literal["display", "ranking", "alerts", "consulta"], ...] = ("display",)
    label: str = "no significativo"

class Display(_S):
    format: Literal["amount", "percent", "pp", "bps", "multiple", "months", "count"]
    decimals: int = 2                         # = engine display (frontend/src/lib/format.ts: 2 decimales)
    scale: float = 1.0                        # ratio/pp -> x100 en pantalla
    symbol: str                               # "k$", "k€", "%", "pp", "x", "meses"

class Variant(_S):
    family: str                               # p. ej. "revenue_bw_plan"
    name: Literal["estandar", "operations"]
    default: bool                             # ADR-0003: estándar por defecto
    sheets: tuple[str, ...]                   # hojas del PRD que usan esta variante

class ColumnRef(_S):
    column: str
    row_type: RowType
    role: Literal["value", "numerator", "denominator", "input"]

class Lineage(_S):
    columns: tuple[ColumnRef, ...]            # SV-07: = columnas hoja de `formula`, mismas unidades
    ledger: tuple[KId, ...] = ()
    adrs: tuple[AdrId, ...] = ()
    # las hojas/cabeceras del PRD NO se escriben: se calculan de config/views/*.yaml (columns[].kpi) al cargar

class Reconcile(_S):
    expected_sheets: tuple[str, ...]          # hojas en las que la métrica debe reconciliar (§6.2)
    documented_gaps: tuple[KId, ...] = ()     # diferencias explicadas (p. ej. K-017 MM)

class Metric(_S):
    key: str                                  # clave pública ESTABLE (= kpis.py, QPL, vistas): "CCI%"
    id: str                                   # slug para URL: "cci-pct"
    label: Text
    definition: Text                          # definición de negocio, sin cifras
    kind: Literal["simple", "ratio", "difference", "derived"]
    formula: str                              # expr.py: sum/sub/div/const/ifzero/na sobre medidas y métricas
    legacy_formula_text: str                  # el `formula` legado (texto del prompt v2), para paridad (§11.2)
    identity: str | None = None               # identidad fila a fila comprobada en cada carga (K-050: sub(Revenue, Revenue Plan))
    engine: Literal["kpis", "expr"]           # kpis = existe en KPI_BY_KEY (SV-08); expr = la calcula expr.py (v3)
    unit: Unit
    measure_kind: str                         # clave de `kinds`
    grain: Grain
    additivity: Additivity
    sign: Sign
    significance: Significance = Significance(rule="none")
    display: Display
    variant: Variant | None = None
    status: Status
    open_questions: tuple[str, ...] = ()      # D2, D6… (decisiones de negocio pendientes)
    owner: Owner = Owner()
    since: SemVer = "1.0.0"
    changed_in: SemVer | None = None
    lineage: Lineage
    reconcile: Reconcile | None = None        # None = no aparece en el PRD (p. ej. Backlog Months)

class MetricsFile(_S):
    kinds: dict[str, MeasureKind]
    metrics: tuple[Metric, ...]
```

**Ampliación del mini-lenguaje** (`app/semantic/expr.py`, S2; compatible hacia atrás):
- `ifzero(x, a, b)`: `a` si `x == 0` (tras `ZERO_EPS`, ADR-0014); si no, `b`.
- `na()`: `None`, el #DIV/0! de Excel, con DQ flag.

Con ellas se escriben literalmente los campos calculados de K-012. Por ejemplo, `Rev GILC%` = `ifzero(Revenue Prior Year, const(0), sub(div(Revenue Restated, Revenue Prior Year), const(1)))`. Las unidades se comprueban como hoy: `ifzero` exige que `a` y `b` tengan la misma unidad, y `na` es comodín.

### 3.4 Comparaciones · `business/comparisons.yaml`
```python
class ComparisonsFile(_S):
    comparisons: dict[str, dict[Literal["plan", "lfy"], dict[Literal["abs","pct","pp","bps","attainment"], str]]]
    no_source_reasons: dict[str, str]
    # SV-09: cada destino es una métrica o una expresión válida; unidad coherente con la forma (QV-08 de 18)
```
Es la sección `comparisons` actual, tal cual. Se añade `prior_month` como base en S5 (§9.6); hasta entonces el `Literal` solo admite `plan` y `lfy`.

### 3.5 Dimensiones · `business/dimensions.yaml`
```python
class Dimension(_S):
    column: str
    kind: Literal["category", "id", "time", "row_type"] = "category"
    groupable: bool = True
    requires_filter: dict[str, str] = {}      # MM-Cluster -> {Segment: MM-PRD} (K-059)
    label: Text | None = None

class IgnoredColumn(_S):
    column: str
    reason: str

class DimensionsFile(_S):
    dimensions: tuple[Dimension, ...]
    ignored: tuple[IgnoredColumn, ...]
```

### 3.6 Jerarquías y relaciones · `business/hierarchies.yaml`
```python
class Level(_S):
    dim: str | None = None                    # columna de Book1
    set: str | None = None                    # o un conjunto (responsable_block)
    label: Text

class StrictHierarchy(_S):                     # dependencia funcional hijo -> padre, MEDIDA en cada carga
    id: str
    kind: Literal["strict"] = "strict"
    child: str
    parent: str
    max_exceptions: int                        # K-057: 1 excepción tolerada
    scope_row_types: tuple[RowType, ...] = ("MMB",)
    ledger: tuple[KId, ...]

class DrillPath(_S):                           # ruta de navegación de una lente: los totales salen de filas (K-058)
    id: str
    kind: Literal["drill"] = "drill"
    levels: tuple[Level, ...]
    perimeter: str | None = None               # conjunto que delimita la ruta (mid_market)
    used_by: tuple[str, ...]                   # lentes / vistas (lenses.yaml, views/*.yaml): SV-14 lo comprueba
    ledger: tuple[KId, ...] = ()

class Relationship(_S):                        # dos lecturas del mismo concepto
    id: str
    kind: Literal["alternative_reading", "cross"]
    a: str                                     # dim o set
    b: str
    default: str                               # cuál manda (D6: el bloque de la lente)
    note: str
    ledger: tuple[KId, ...] = ()
    adrs: tuple[AdrId, ...] = ()

class BlockSource(_S):                         # de dónde salen los miembros de los bloques (D6)
    members: tuple[str, ...]                   # NS, JMP, AM, AG, BP, JC, MO
    views_glob: str = "views/responsable-{code}.yaml"   # Sub-Ind de cada bloque: filters.Sub-Ind.include
    complement: Text                           # «Fuera de portfolio» (K-078)
    lens_order_from: str = "lenses.yaml:responsable.block_order"

class HierarchiesFile(_S):
    strict: tuple[StrictHierarchy, ...]
    drill: tuple[DrillPath, ...]
    relationships: tuple[Relationship, ...]
    responsable: BlockSource
    legacy_dimension_hierarchy: dict[str, dict[str, str]]   # el campo `hierarchy` por dimensión, para el proyector
```

### 3.7 Conjuntos, ejes y poblaciones
`sets.yaml`, `axes.yaml` y `populations.yaml` son las secciones v3 actuales (`NamedSetSpec`, `MeasureAxisSpec`, `PopulationSpec` de `catalog_v3.py`) **sin `phrases`**, que pasan a `vocabulary/synonyms.yaml`. A cada conjunto se le añaden `definition: Text`, `status`, `ledger` y `adrs`.

Para la paridad, el proyector reinyecta `phrases` con la semántica actual: si en el vocabulario no hay entrada, el campo queda en `None` (fallback del lector); si la entrada es `[]`, queda en `()` («ninguna, a propósito»; ese es el caso de `industrial`).

### 3.8 Tiempo, entidades y cobertura
Los modelos de `time.yaml` están en §9.2, los de `entities.yaml` en §8.2, y `coverage.yaml` es `tuple[{topic, reason, ledger}]`.

### 3.9 Vocabulario · `vocabulary/*.yaml`
```python
# backend/app/semantic/catalog/schema_vocabulary.py
class Words(_S):
    es: tuple[str, ...] = ()
    en: tuple[str, ...] = ()
    phrases: tuple[str, ...] | None = None     # solo para sets/ejes/derivadas (semántica None vs () de catalog_v3)

class SynonymsFile(_S):
    dimensions: dict[str, Words]               # clave = column (SV-20)
    metrics: dict[str, Words]                  # clave = Metric.key (el legado `synonyms` = es)
    measures: dict[str, Words]                 # clave = column (el legado `es`)
    sets: dict[str, Words]
    axes: dict[str, Words]
    coverage: dict[str, Words]                 # topic -> sinónimos del tema

class AliasesFile(_S):
    master_client_l1: dict[str, str]           # alias -> nombre (S1, paridad) | id "Master Client Level 1#" (S4)
    target: Literal["name", "id"] = "name"

class IndustryWord(_S):
    sub_cg: str | tuple[str, ...] | None = None
    set: str | None = None                     # S4: «industrial» -> set industrial (SV-21); exclusivo con sub_cg
    words: tuple[str, ...]

class GlossaryEntry(_S):
    term: str
    synonyms: tuple[str, ...]
    answer: str                                # SV-22: sin dígitos salvo códigos (Sub-CG «0», Q1…)
    refs: tuple[str, ...] = ()                 # ids de negocio que explica (para enlazar desde /diccionario)

class Observed(_S):                            # TRANSITORIO (SP-3)
    measured_on: str                           # "Sep FY27"
    dimensions: dict[str, dict[str, Any]]      # column -> {cardinality, values}
```
`ambiguities.yaml` y `lexicon.yaml` reutilizan `AmbiguitySpec` y el `dict` de `lexicon_extras` de `catalog_v3.py`.

### 3.10 Validación cruzada al cargar (SV-*)
| Id | Regla |
|---|---|
| SV-01 | Cada columna de `config/columns.yaml` está exactamente una vez en `measures`, `dimensions` o `ignored` (hoy, `test_every_book1_column_is_classified_exactly_once`) |
| SV-02 | `Metric.key` y `Metric.id` son únicos; `id` cumple `^[a-z0-9-]+$` |
| SV-03 | Toda métrica con `engine: kpis` está en `KPI_BY_KEY`, y su unidad es la de `UNITS[key]` |
| SV-04 | Toda clave de `KPI_BY_KEY` tiene una métrica (no hay KPI del motor sin registro) |
| SV-05 | `queryable: false` exige `refuse_reason`; no aditiva implica no consultable |
| SV-06 | `formula` se parsea con `expr.parse`, y su unidad inferida es `Metric.unit` (k$ con k€ lanza un error) |
| SV-07 | `lineage.columns` = columnas hoja de `formula` (resueltas recursivamente a través de métricas), con el `row_type` de la medida base |
| SV-08 | `ifzero`/`na` solo donde K-012 tiene `IF(...)`: lista blanca por clave en el test (evita guardas inventadas) |
| SV-09 | `comparisons`: cada destino existe y su unidad es coherente con la forma (`pp` sobre `pct_ratio`, `abs` sobre `amount`…) |
| SV-10 | `variant`: una sola variante `default: true` por familia; la estándar es la default (ADR-0003) |
| SV-11 | `Additivity.kind == "non_additive"` implica `grain.evaluated_on == "group_sums"` y `over_time == "recompute"` |
| SV-12 | `significance.params` existen en `params.yaml`; **ningún número de umbral** en `business/*.yaml` (escaneo: ningún valor numérico en claves fuera de `decimals`, `scale` y `max_exceptions`) |
| SV-13 | `hierarchies`: todos los `dim` y `set` existen; `requires_filter` coherente con `DrillPath.perimeter` |
| SV-14 | `DrillPath.used_by` coincide con `lenses.yaml` (partes y `levels`) y con `rows` de la vista |
| SV-15 | `BlockSource.members` = `lenses.yaml:responsable.parts[*].label` y cada `views/responsable-<code>.yaml` existe |
| SV-16 | `sets`, `axes` y `populations`: las mismas comprobaciones que hoy en `load_v3_sections` |
| SV-17 | `reconcile.expected_sheets` ⊆ hojas de `SHEET_ORDER` (`engine/reconcile.py`) donde la vista tiene una columna con ese `kpi` |
| SV-20 | Toda clave de `vocabulary/synonyms.yaml` existe en `business/`; ningún sinónimo colisiona entre dos dimensiones (test actual) |
| SV-21 | `industry_words`: valores de Sub-CG existentes o set existente |
| SV-22 | `glossary.answer` sin cifras (regex `\d` salvo la lista de códigos permitidos) |
| SV-23 | `ambiguities`: los defaults que codifican negocio coinciden con `business/` (`bw_variant.pick 0` = variante default; `cartera_bloque` = `Relationship.default`) |

## 4 · Ejemplos con métricas reales
Extractos de `business/metrics.yaml`, válidos contra §3. Las cifras de los comentarios son las de Sep FY27, para orientar; nunca van en el fichero.

```yaml
kinds:
  amount:    {units: [k$, k€], forms: [abs, pct, attainment]}
  pct_ratio: {units: [ratio], forms: [pp, bps]}
  multiple:  {units: [ratio, months], forms: [abs, pct], keys: [B2B]}

metrics:
  - key: "Revenue"
    id: revenue
    label: {es: "Revenue", en: "Revenue"}
    definition: {es: "Ingreso reconocido del periodo de la carga en moneda global: suma de la columna Revenue de las filas de P&L (MMB)."}
    kind: simple
    formula: "Revenue"
    legacy_formula_text: "suma de la columna 'Revenue'"
    engine: kpis
    unit: k$
    measure_kind: amount
    grain: {row_types: [MMB], evaluated_on: row_sum}
    additivity: {kind: additive, over_dims: all, over_time: sum}
    sign: {better: higher}
    display: {format: amount, decimals: 2, symbol: "k$"}
    status: approved
    lineage:
      columns: [{column: Revenue, row_type: MMB, role: value}]
      ledger: [K-012, K-030, K-073]
    reconcile: {expected_sheets: [Summary, Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, Evolution, SG]}

  - key: "Revenue B/(W) Plan"
    id: revenue-bw-plan
    label: {es: "Revenue B/(W) Plan", en: "Revenue better/(worse) than plan"}
    definition: {es: "Diferencia entre el Revenue real y el plan, fila a fila (columna de Book1). Positivo = por encima del plan. Variante estándar, la de casi todas las hojas del PRD."}
    kind: difference
    formula: "Revenue B/(W) Plan"            # columna propia de Book1: es la cifra
    identity: "sub(Revenue, Revenue Plan)"   # K-050, se comprueba fila a fila en cada carga (§6.3)
    legacy_formula_text: "Revenue - Revenue Plan (estándar, ADR-0003); es derivada: nunca se suma a real ni a plan (K-050)"
    engine: kpis
    unit: k$
    measure_kind: amount
    grain: {row_types: [MMB], evaluated_on: row_sum}
    additivity: {kind: additive, over_dims: all, over_time: sum, combine: never,
                 note: "Se suma entre grupos, pero nunca con Revenue ni con Revenue Plan (K-050)."}
    sign: {better: higher, note: "positivo = por encima del plan"}
    display: {format: amount, decimals: 2, symbol: "k$"}
    variant: {family: revenue_bw_plan, name: estandar, default: true,
              sheets: [Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, Evolution, Client Detail PRD]}
    status: approved
    open_questions: [D2]                     # Negocio no ha fijado la variante oficial
    lineage:
      columns: [{column: Revenue B/(W) Plan, row_type: MMB, role: value}]
      ledger: [K-050]
      adrs: [ADR-0003]
    reconcile: {expected_sheets: [Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry]}

  - key: "Revenue B/(W) Plan Operations"
    id: revenue-bw-plan-operations
    label: {es: "Revenue B/(W) Plan (Operations)", en: "Revenue B/(W) Plan, Operations variant"}
    definition: {es: "Variante Operations de la desviación de Revenue frente al plan: la columna que usan Summary y SG. Da una cifra ligeramente distinta de la estándar para el mismo cierre."}
    kind: difference
    formula: "Revenue B/(W) Plan Operations"
    identity: null                           # NO es Revenue - Revenue Plan: la incoherencia se alerta (dq.bw_coherence, ADR-0003)
    legacy_formula_text: "variante 'Operations' (hojas Summary y SG)"
    engine: kpis
    unit: k$
    measure_kind: amount
    grain: {row_types: [MMB], evaluated_on: row_sum}
    additivity: {kind: additive, over_dims: all, over_time: sum, combine: never}
    sign: {better: higher}
    display: {format: amount, decimals: 2, symbol: "k$"}
    variant: {family: revenue_bw_plan, name: operations, default: false, sheets: [Summary, SG]}
    status: approved
    open_questions: [D2]
    lineage:
      columns: [{column: Revenue B/(W) Plan Operations, row_type: MMB, role: value}]
      ledger: [K-021, K-050]
      adrs: [ADR-0003, ADR-0016]
    reconcile: {expected_sheets: [Summary, SG]}

  - key: "CCI%"
    id: cci-pct
    label: {es: "CCI% (margen)", en: "Contract CI margin"}
    definition: {es: "Margen de contribución del contrato sobre el ingreso: Contract CI / Revenue, calculado sobre las sumas del grupo, nunca como media de ratios. Si el Revenue del grupo es 0, vale 0 (como Excel)."}
    kind: ratio
    formula: "div(Contract CI, Revenue)"
    legacy_formula_text: "IF(Revenue=0, 0, Contract CI / Revenue), calculado sobre las SUMAS del grupo (K-013), nunca como media de ratios"
    engine: kpis
    unit: ratio
    measure_kind: pct_ratio
    grain: {row_types: [MMB], evaluated_on: group_sums}
    additivity: {kind: non_additive, over_time: recompute,
                 note: "Se recalcula con las sumas de cada grupo y ventana; nunca se suman ni se promedian CCI%."}
    sign: {better: higher}
    significance: {rule: base_min, base: Revenue, params: [rank_min_base], applies_to: [ranking, consulta]}
    display: {format: percent, decimals: 2, scale: 100, symbol: "%"}
    status: approved
    lineage:
      columns: [{column: Contract CI, row_type: MMB, role: numerator}, {column: Revenue, row_type: MMB, role: denominator}]
      ledger: [K-012, K-013]
    reconcile: {expected_sheets: [Summary, Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, Evolution, SG]}

  - key: "B2B"
    id: b2b
    label: {es: "B2B (book-to-bill)", en: "Book-to-bill"}
    definition: {es: "Sales / Revenue sobre las sumas del grupo: cuánto se contrata por cada unidad facturada. Es un múltiplo, no un porcentaje (0,5 = la mitad). No es la columna «Book to Bill» de Book1."}
    kind: ratio
    formula: "div(Sales, Revenue)"
    legacy_formula_text: "IF(Revenue=0, 0, Sales / Revenue)"
    engine: kpis
    unit: ratio
    measure_kind: multiple
    grain: {row_types: [MMB], evaluated_on: group_sums}
    additivity: {kind: non_additive, over_time: recompute}
    sign: {better: higher, note: "> 1 = la cartera crece"}
    significance: {rule: base_min, base: Revenue, params: [rank_min_base], applies_to: [ranking, consulta]}
    display: {format: multiple, decimals: 2, scale: 1, symbol: "x"}
    status: approved
    lineage:
      columns: [{column: Sales, row_type: MMB, role: numerator}, {column: Revenue, row_type: MMB, role: denominator}]
      ledger: [K-012, K-054]
    reconcile: {expected_sheets: [Summary, Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, SG]}

  - key: "Rev GILC%"
    id: rev-gilc-pct
    label: {es: "Rev GILC%", en: "Revenue growth in local currency"}
    definition: {es: "Crecimiento del Revenue frente al año pasado en moneda local: Revenue Restated / Revenue Prior Year − 1, ambos en k€, sobre las sumas del grupo. Con una base del año pasado diminuta, no es significativo y no se muestra."}
    kind: ratio
    formula: "ifzero(Revenue Prior Year, const(0), sub(div(Revenue Restated, Revenue Prior Year), const(1)))"
    legacy_formula_text: "IF(Revenue Prior Year=0, 0, Revenue Restated / Revenue Prior Year - 1), en k€/k€ (K-030/031)"
    engine: kpis
    unit: ratio
    measure_kind: pct_ratio
    grain: {row_types: [MMB], evaluated_on: group_sums}
    additivity: {kind: non_additive, over_time: recompute}
    sign: {better: higher}
    significance: {rule: gilc, base: Revenue Prior Year, params: [gilc_max_abs, gilc_min_py],
                   applies_to: [display, ranking, alerts, consulta]}
    display: {format: percent, decimals: 2, scale: 100, symbol: "%"}
    status: approved
    lineage:
      columns: [{column: Revenue Restated, row_type: MMB, role: numerator}, {column: Revenue Prior Year, row_type: MMB, role: denominator}]
      ledger: [K-012, K-030, K-031, K-055]
    reconcile: {expected_sheets: [Summary, Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable, Industry, SG]}

  - key: "Backlog Months"
    id: backlog-months
    label: {es: "Meses de backlog", en: "Backlog months"}
    definition: {es: "Backlog del año fiscal en curso dividido por el Revenue del periodo de la carga. Con un solo mes cargado equivale a meses de cobertura al ritmo de ese mes."}
    kind: derived
    formula: "div(Current FY Backlog, Revenue)"
    legacy_formula_text: "div(Current FY Backlog, Revenue)"
    engine: expr                             # no está en kpis.py; la calcula expr.py (v3, = v2 derive=backlog_meses)
    unit: months
    measure_kind: multiple
    grain: {row_types: [MMB], evaluated_on: group_sums}
    additivity: {kind: non_additive, over_time: recompute,
                 note: "Con varios meses: saldo de backlog al cierre / Revenue de la ventana × meses de la ventana (S5, §9.4)."}
    sign: {better: higher}
    display: {format: months, decimals: 2, symbol: "meses"}
    status: provisional                      # definición de producto, no del PRD; la valida el controller en v1.0.0
    lineage:
      columns: [{column: Current FY Backlog, row_type: MMB, role: numerator}, {column: Revenue, row_type: MMB, role: denominator}]
      ledger: [K-051]
    reconcile: null                          # no está en el PRD

  - key: "Missing Revenues"
    id: missing-revenues
    label: {es: "Missing Rev", en: "Missing revenues"}
    definition: {es: "Ingreso pendiente de facturar o recuperar al cierre: suma de la columna Missing Revenues de las filas de tipo «Missing Revenues». No está incluido en el Revenue."}
    kind: simple
    formula: "Missing Revenues"
    legacy_formula_text: "suma de la columna 'Missing Revenues'"
    engine: kpis
    unit: k$
    measure_kind: amount
    grain: {row_types: [Missing Revenues], evaluated_on: row_sum}
    additivity: {kind: additive, over_dims: all, over_time: last,
                 note: "Es un saldo al cierre: con varios meses no se suman (D-SL-3)."}
    sign: {better: lower, note: "más Missing Rev = más ingreso por recuperar"}
    significance: {rule: none}
    display: {format: amount, decimals: 2, symbol: "k$"}
    status: approved
    open_questions: [D-SL-3]
    lineage:
      columns: [{column: Missing Revenues, row_type: Missing Revenues, role: value}]
      ledger: [K-060, K-076]
    reconcile: {expected_sheets: [Missing Rev], documented_gaps: []}
```
La regla de alerta de Missing Rev (ALERTA ≥ 500 k$) sigue en `alerts.yaml` (ADR-0035); el catálogo no la copia (SV-12).

**Jerarquías reales** (`business/hierarchies.yaml`):
```yaml
strict:
  - {id: subind-subcg, child: Sub-Ind, parent: Sub-CG, max_exceptions: 1, ledger: [K-057]}
  - {id: customer-client, child: Customer Name, parent: Master Client Level 1 Name, max_exceptions: 1, ledger: [K-057]}
  - {id: wbs-contract, child: Parent WBS, parent: Contract Name, max_exceptions: 1, ledger: [K-057]}
drill:
  - id: industria
    levels: [{dim: Sub-CG, label: {es: Sub-CG}}, {dim: Master Client Level 1 Name, label: {es: Cliente}}]
    used_by: [sub-cg, cg-lead, top-clients]
  - id: sub-industria
    levels: [{dim: Sub-Ind, label: {es: Sub-Ind}}, {dim: Master Client Level 1 Name, label: {es: Cliente}}]
    used_by: [sub-ind]
  - id: cluster
    levels: [{dim: Sub-Ind, label: {es: Sub-Ind}}, {dim: Cluster, label: {es: Cluster}}, {dim: Master Client Level 1 Name, label: {es: Cliente}}]
    used_by: [cluster, clusters]
    ledger: [K-058]                       # Cluster no cuelga de Sub-Ind: los totales salen de filas
  - id: mid-market
    perimeter: mid_market                  # Segment = MM-PRD (K-059)
    levels: [{dim: MM-Cluster, label: {es: MM-Cluster}}, {dim: Segment Classification-NEW, label: {es: Segmento}},
             {dim: Master Client Level 1 Name, label: {es: Cliente}}]
    used_by: [mm, mid-market]
  - id: responsable
    levels: [{set: responsable_block, label: {es: Bloque}}, {dim: Sub-Ind, label: {es: Sub-Ind}},
             {dim: Master Client Level 1 Name, label: {es: Cliente}}]
    used_by: [responsable-ag, responsable-am, responsable-bp, responsable-jc, responsable-jmp, responsable-mo, responsable-ns, responsable]
  - id: servicio
    levels: [{dim: Service Dimension, label: {es: Dimensión de servicio}}, {dim: Service Group, label: {es: SG}}]
    used_by: [sg-mtd, sg-qtd, sg-ytd, summary, cg-lead]
relationships:
  - {id: bloque-vs-portfolio, kind: alternative_reading, a: responsable_block, b: Portfolio, default: responsable_block,
     note: "«Cartera» = bloque de la lente; Portfolio (PTF.NS…) es otra lectura (D6, D-V3-8).", adrs: [ADR-0038]}
  - {id: subcg-vs-industry, kind: cross, a: Sub-CG, b: Industry, default: Sub-CG,
     note: "Sub-CG no cuelga de Industry (7 de 12); «Life Sciences» = Sub-CG LS.", ledger: [K-058]}
responsable:
  members: [NS, JMP, AM, AG, BP, JC, MO]
  complement: {es: "Fuera de portfolio"}
```

## 5 · Versionado y aprobación
### 5.1 Versiones
- `business_version` (semver), en `catalog.yaml`:
  - **MAJOR** si cambia la cifra o el significado de una métrica existente (fórmula, grano, aditividad, variante por defecto o miembros de un conjunto);
  - **MINOR** si se añade una métrica, dimensión, jerarquía, conjunto o comparación;
  - **PATCH** si solo cambia texto (definición, etiqueta, nota).
- `business_hash`: sha256 del JSON canónico (`sort_keys=True`, separadores compactos) del modelo validado de `business/*`. Es independiente de comentarios y formato.
- `vocabulary_hash`: lo mismo sobre `vocabulary/*`.
- `catalog_version()` = `f"{business_version}+{business_hash[:8]}.{vocabulary_hash[:8]}"`, por ejemplo `1.0.0+3fa2c91e.77b0d1aa`. Sustituye al hash del fichero de `v3/cache/store.py:63`.
- Un test (`test_semver_bump`) compara contra la última entrada de `approvals.yaml`. Si cambió el `business_hash` sin subir el semver, falla. Si la diferencia toca `formula`, `grain`, `additivity`, `variant.default` o `sets.*.values` y solo se subió MINOR o PATCH, también falla.

### 5.2 `approvals.yaml` (de solo añadir)
```python
class FigureImpact(_S):
    metric: str
    perimeter: str                 # "total" | "Sub-CG=LS" …
    before: float | None
    after: float | None
    unit: Unit
    load_id: str

class Change(_S):
    id: str                        # Metric.key, set, dim…
    kind: Literal["add", "change", "deprecate", "text"]
    summary: str

class Approval(_S):
    version: SemVer
    business_hash: str             # sha256 completo
    status: Literal["pending", "approved", "rejected"]
    proposed_by: str               # login de GitHub (ADR-0036)
    proposed_at: date
    approved_by: str | None = None # login del controller SPP
    approved_at: date | None = None
    channel: Literal["email", "meeting", "portal"] | None = None
    evidence: str | None = None    # referencia local (asunto del email, fecha de la reunión); nunca cifras confidenciales en git
    changes: tuple[Change, ...]
    impact_report: str | None = None   # ruta local data/semantic/impact-<version>.json (gitignored)
    reconciliation_total: str | None = None   # "99,25 %" (porcentaje, no cifras de negocio)
```
- Nunca se edita una entrada. Para aprobar una `pending` se añade otra con el mismo `version` y `business_hash` y `status: approved`. Una nueva propuesta abre otra versión.
- **Regla de `make verify`** (`test_business_hash_registered`): el `business_hash` actual debe tener una entrada, `pending` o `approved`. Sin entrada, el test falla y dice qué comando ejecutar (§5.4).
- **Regla de promoción** (puerta R3 de v3, despliegue en Azure y export oficial): el `business_hash` desplegado debe estar `approved`. `GET /api/semantic/catalog` devuelve `approval: {status, approved_by, approved_at}`. Con `pending`:
  - el portal muestra una insignia en el diccionario y en el pie de Consulta («Definiciones v1.1.0 · pendiente de aprobación»);
  - el export añade esa misma línea a la hoja «Ficha».
- **El vocabulario no se aprueba.** Lo gobiernan los tests (SV-20…23), el banco y el golden de Consulta, y la regla de mejora continua de ADR-0038.

### 5.3 Quién aprueba y cómo se registra
| Cambio | Propone | Aprueba | Registro |
|---|---|---|---|
| `business/*` (fórmula, grano, conjunto, variante…) | maintainer (o un agente en un PR) | **controller SPP** | `approvals.yaml` + commit del maintainer citando el canal |
| `business/*` solo texto (PATCH) | maintainer | controller SPP (puede aprobarse en lote en la siguiente sesión) | igual |
| `vocabulary/*` | maintainer / agentes de Consulta | nadie (tests + banco) | git |
| Umbrales y significancia (valores) | admin en `/config` | admin, «Marcar como validado» (ADR-0027) | `data/config.sqlite: config_change` |
| Exposición externa (MCP a asistentes externos) | maintainer | data owner SPP (ADR-0039) | ADR propio |

**Flujo (local, S3):**
1. PR con el cambio en `business/` y el semver subido.
2. `uv run python -m app.semantic.catalog.impact --propose 1.1.0 --by <login>` añade la entrada `pending` y genera el informe de impacto local (§5.4).
3. El maintainer envía al controller el enlace a `/diccionario?version=1.1.0` (vista de diferencias) y el informe.
4. El controller responde por email o en reunión.
5. El maintainer añade la entrada `approved` (`impact --approve 1.1.0 --by <controller> --channel email --evidence "RE: Definiciones v1.1, 2026-11-05"`) y la commitea.

En Azure, más adelante, el paso 5 puede ser un botón «Aprobar versión» en `/diccionario` para el rol `controller` (D-SL-1). El endpoint escribiría la misma entrada en Postgres (`semantic_approval`, mismo esquema) y un job la volcaría al repositorio.

### 5.4 Informe de impacto
`impact.py` carga el catálogo de la versión aprobada anterior (`git show <commit>:backend/config/semantic/...`) y el actual. Para cada `Change` de tipo `change` o `add`, calcula con el motor, sobre la carga actual, la métrica antes y después en el total y por Sub-CG. Escribe `data/semantic/impact-<version>.json`, que **nunca va a git** (no negociable 5), y lo resume en el diccionario: «CCI% LS: 30,12 % → 30,12 % (sin cambio)». Si un `change` no mueve ninguna cifra, el informe lo dice; eso confirma que era un PATCH o un MINOR mal clasificado.

### 5.5 Interacción con ADR-0027
- El catálogo **referencia** `gilc_max_abs`, `gilc_min_py` y `rank_min_base` por id (SV-12). El valor vigente sale de `config_store.effective.param()`. El diccionario lo muestra con su estado («provisional» o «validado por X») y un enlace a `/config` para los administradores.
- Guardar un override cambia `config_version()` y no `catalog_version()`. Las cachés de respuesta ya dependen de la config efectiva a través de `ExecContext` (los parámetros viajan en `postops`). Se añade `config_version` a la clave de la caché de respuestas (§5.6) para que no dependa de que el router la vacíe.
- El panel `/config` no puede editar nada de `semantic/` (ya lo excluye ADR-0027 §1).

### 5.6 Dónde viaja la versión
| Sitio | Campo | Fase |
|---|---|---|
| T0 / T1 (`v3/cache/store.py`) | `catalog_version` completo (negocio + vocabulario) | S3 |
| Caché de respuestas v3 | se añaden `business_hash[:16]` y `config_version` a `AnswerKey` | S3 |
| Traza v3 (`trace.py`) y `shadow_turn` | `catalog_version`, `config_version` | S3 |
| Turno guardado (`ConversationStore.turn`) | columna anulable `catalog_version` | S3 |
| `/api/ask` respuesta | campo opcional `catalog_version` (no rompe el contrato, ADR-0038 §8) | S3 |
| Lentes (`/api/lenses/*`) | `meta.catalog_version` | S6 |
| Export PRD, hoja «Ficha» | fila «Versión del catálogo» (+ «pendiente de aprobación» si aplica) | S3, **cambio intencionado de bytes con golden nuevo** |
| Snapshots de evaluación (06-EVALUATION) | `catalog_version` + `config_version` en la cabecera del informe | S3 |

## 6 · Tests por métrica y de deriva
### 6.1 Fórmula del catálogo frente al motor (`tests/semantic/test_metric_formulas.py`, sin datos)
- Para cada métrica con `engine: kpis`, se generan 5.000 vectores de sumas (semilla fija):
  - `0` exacto en cada denominador con probabilidad 0,1;
  - valores en `±1e-10` para probar `ZERO_EPS`;
  - el resto en `±1e6`.
- Se compara `expr.evaluate(metric.formula, sums)` con `compute_kpis(sums, [key])[key]` con una tolerancia de `1e-12`, y `None` debe coincidir con `None`.
- Si falla, se imprime la clave y el contraejemplo. Este test es la razón de que la documentación no pueda mentir.
- Para `engine: expr` se comprueba que la clave no esté en `KPI_BY_KEY` (no puede haber dos puntos de cálculo).

### 6.2 Reconciliación por métrica (`-m data`)
- Se amplía `engine/reconcile.py`: `SheetResult` añade `by_kpi: dict[str, {cells, matched}]`, contando también las celdas que coinciden, no solo los `Diff`. Es aditivo, no cambia `total` ni `cells_matched`. `test_data_parity` sigue comparando los campos de hoy.
- Test nuevo `test_metric_reconciliation`: para cada métrica con `reconcile`, y en cada hoja de `expected_sheets`, `matched / cells ≥ 0,98`, o la diferencia está explicada por un K-id de `documented_gaps` (p. ej. K-017 en MM).
- El diccionario muestra el porcentaje por métrica y hoja desde `reports/reconciliation.json` (local).

### 6.3 Invariantes por carga (ingesta, DQ)
`business/*` declara invariantes ejecutables que la ingesta evalúa fila a fila o sobre totales y escribe en `dq["semantic_invariants"]`:

| Invariante | Fuente | Fallo |
|---|---|---|
| `identity` de cada métrica `difference` (K-050), fila a fila | `Metric.identity` | DQ «error»: la métrica sale con un aviso en el diccionario |
| `Current FY Backlog = Q1+Q2+Q3+Q4` (K-051) | `axes.backlog_trimestre` | DQ «error» |
| `Total Backlog ≥ Current FY + Next FY` (K-052) | `axes.backlog_horizonte` | DQ «aviso» |
| Excepciones de jerarquía estricta ≤ `max_exceptions` (K-057) | `hierarchies.strict` | DQ «aviso» + lista de excepciones |
| `MM-Cluster` relleno solo en `Segment = MM-PRD` (K-059) | `requires_filter` | DQ «aviso» |

Ya existe `dq.check_bw_coherence`: se reutiliza y se declara, no se duplica.

### 6.4 Deriva de Book1 (ingesta + test)
- **Columnas:** si Book1 trae una columna nueva sin clasificar, la ingesta la acepta como ignorada y avisa en DQ, y `test_every_book1_column_is_classified_exactly_once` falla en CI hasta que se clasifica. Si falta una columna de `lineage.columns`, la carga se guarda con `manifest.semantic.unavailable_metrics = [...]`. Esas métricas responden «Sin fuente: la columna X no está en este Book1» en las lentes, en Consulta (honest-no tipado `metric`) y en el diccionario. **Nunca valen 0.**
- **Valores:** los valores de las dimensiones con conjunto declarado (Sub-CG, Segment, bloques) se comparan con la carga anterior. Un valor nuevo de Sub-CG sin `industry_words` ni conjunto da un aviso en DQ, y se abre una issue en `known-issues.md` según la regla «documentar siempre».
- **Unidades:** se comprueba que la unidad declarada de cada medida no contradiga la de `columns.yaml` (test actual `test_measure_units_agree_with_engine_currency`).

## 7 · Jerarquías: qué cambia en el código
- `catalog_v3.block_sub_inds()` pasa a `SemanticCatalog.block_sub_inds()`, que lee `BlockSource`. La fuente siguen siendo las vistas (D6). Consumidores a migrar en S4, uno por PR, con un test de paridad cada uno: `v3/qpl/catalog.py`, `v3/compile/perimeter.py`, `v2/blocks.py`, `diagnostico/owners.py` y `api/lenses.py`.
- `app/parallel.py` se queda como está (sin dependencias, a propósito), pero su constante `OUT_OF_PORTFOLIO` se valida contra `BlockSource.complement` (test).
- El campo legado `hierarchy` de cada dimensión se proyecta desde `legacy_dimension_hierarchy` en S1. En S4 se deriva de `strict` + `relationships`, con un test que compruebe que la proyección no cambia (el prompt de v2 la usa).
- Las rutas `drill` no se ejecutan: describen. El test SV-14 garantiza que coinciden con `lenses.yaml` y las vistas. El diccionario las dibuja.

## 8 · Maestro de entidades (clientes)
### 8.1 Por qué en la ingesta
Hoy, cada módulo indexa nombres de cliente a su manera (`client_alias_index` en v2, el léxico en v3, `lenses/top_clients.py`, `api/missing_rev.py`, `close_draft/generator.py`, `ingest/dq.py`). El maestro se construye **una vez por `load_id`**, de forma determinista, y se guarda con el fact. Todos lo leen por `FinancialsRepository.entities(load_id)`.

### 8.2 Definición (`business/entities.yaml`)
```python
class Classification(_S):
    name: str                       # "sub_cg", "client_classification", "segment", "g_bucket", "designation_h1", "designation_sep", "country"
    column: str                     # columna de Book1
    resolution: Literal["dominant", "all"] = "dominant"
    dominant_by: Literal["abs_revenue", "rows"] = "abs_revenue"   # D-SL-4
    row_types: tuple[RowType, ...] = ("MMB",)
    flags: dict[str, str] = {}      # etiqueta derivada -> valor: {"top_client": "Top Client"} sobre sub_cg

class ClientEntitySpec(_S):
    id_column: str = "Master Client Level 1#"
    name_column: str = "Master Client Level 1 Name"
    children: tuple[dict[str, str], ...] = (
        {"level": "l2", "id": "Master Client Level 2 #", "name": "Master Client L2 Name"},
        {"level": "customer", "id": "Customer #", "name": "Customer Name"},
    )
    auto_alias: bool = True         # simplify_name (sin sufijo legal, acentos, puntuación)
    excluded_from_rankings: tuple[str, ...] = ("Not Assigned",)   # = named_sets.not_assigned
    classifications: tuple[Classification, ...]
    derived: tuple[dict[str, str], ...] = (
        {"name": "blocks", "from": "Sub-Ind", "via": "responsable"},   # bloques a los que pertenece por sus Sub-Ind
    )
```

### 8.3 Construcción (`app/semantic/entities.py`, llamada desde `ingest.pipeline.build_load`)
1. Se agrupan las filas por `id_column`, tomando el valor normalizado. Book1 de Sep FY27 tiene 429 ids y 432 nombres (`observed.yaml`):
   - un id con varios nombres guarda el nombre canónico (el de más filas MMB, con desempate por primera aparición) y los demás como `name_variants`;
   - un nombre con varios ids (o sin id) se registra en `dq["entity_conflicts"]`, nunca se fusiona.
2. Cada clasificación con `dominant` toma el valor con más |Revenue| (o más filas, si `dominant_by: rows`) y `mixed = len(values) > 1`. Las cifras de peso **no se guardan**, solo el valor y la marca `mixed`.
3. Alias: los automáticos (`simplify_name`, solo si son únicos, como hoy), más los curados de `vocabulary/aliases.yaml` resueltos a id, más el propio nombre y sus variantes. Un alias curado cuyo destino no existe en la carga da un aviso en DQ (hoy es un test `-m data`).
4. Hijos: L2 y customers con su id y nombre, para responder «¿de qué cliente es el customer X?».
5. Salida determinista: se ordena por `first_row`; el hash del maestro va a `manifest.semantic.entities_hash`.

### 8.4 Almacenamiento (SQLite local; mismo DDL en Postgres, a añadir a 09 §5 en S4)
```sql
CREATE TABLE entity_client (
  load_id TEXT NOT NULL, client_id TEXT NOT NULL, name TEXT NOT NULL,
  name_variants TEXT NOT NULL,          -- JSON array
  classifications TEXT NOT NULL,        -- JSON {name: {value, mixed}}
  flags TEXT NOT NULL,                  -- JSON {top_client: true, not_assigned: false}
  blocks TEXT NOT NULL,                 -- JSON array de códigos
  first_row INTEGER NOT NULL,
  PRIMARY KEY (load_id, client_id));
CREATE TABLE entity_alias (
  load_id TEXT NOT NULL, alias_folded TEXT NOT NULL, client_id TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('name','variant','curated','auto')),
  PRIMARY KEY (load_id, alias_folded, client_id));
CREATE TABLE entity_child (
  load_id TEXT NOT NULL, level TEXT NOT NULL, child_id TEXT NOT NULL, child_name TEXT NOT NULL, client_id TEXT NOT NULL,
  PRIMARY KEY (load_id, level, child_id));
```
`ParquetRepository` guarda los mismos tres datasets como `entities/*.parquet` en la carpeta de la carga.

### 8.5 Interfaz
```python
# app/repo/base.py (añadido a FinancialsRepository)
def entities(self, load_id: str | None = None) -> EntityMaster: ...

# app/semantic/entities.py
@dataclass(frozen=True)
class ClientEntity:
    client_id: str; name: str; name_variants: tuple[str, ...]
    classifications: Mapping[str, ClassValue]; flags: Mapping[str, bool]; blocks: tuple[str, ...]

class EntityMaster:
    def get(self, client_id: str) -> ClientEntity | None: ...
    def resolve(self, text: str) -> Resolution: ...      # exact | alias | near (similitud ≥ 0,9, sin sustituir en silencio) | none
    def alias_index(self) -> Mapping[str, str]: ...      # = client_alias_index (compatibilidad v2/v3)
    def with_flag(self, flag: str) -> tuple[ClientEntity, ...]: ...
```
**Migración de consumidores (S4):** primero `client_alias_index()` se reimplementa como `repo.entities().alias_index()`, con un test que compruebe que el índice es idéntico sobre la carga real. Después se migran, uno por PR: el léxico de v3, `v2/perimeter.py`, `lenses/top_clients.py`, `api/missing_rev.py` y `close_draft/generator.py`. Cada PR lleva su test de paridad (hash del JSON de la lente o de la salida).

## 9 · Semántica de tiempo
### 9.1 Lo que sabemos
- Book1 de Sep FY27 tiene una sola etiqueta de mes: Month = Sep (13.009 filas) o 0 (17), y Quarter = Q1 (K-003).
- Las hojas SG MTD, QTD e YTD filtran por esas columnas (K-014): MTD = `Month ∉ {vacío, 0}`, QTD = `Quarter = Q1`, YTD = sin filtro.
- Con un solo mes, las tres coinciden salvo por las 17 filas «0».
- Septiembre es el primer mes del FY de Accenture, así que YTD = QTD = MTD (K-075 actualizado).
- **No sabemos** cómo llegará el Book1 de octubre (D-SL-2).

### 9.2 `business/time.yaml`
```python
Month = Literal["Sep","Oct","Nov","Dec","Jan","Feb","Mar","Apr","May","Jun","Jul","Aug"]

class FiscalCalendar(_S):
    start_month: Month = "Sep"                                     # FY de Accenture: Sep-Aug
    quarters: dict[str, tuple[Month, ...]] = {
        "Q1": ("Sep","Oct","Nov"), "Q2": ("Dec","Jan","Feb"), "Q3": ("Mar","Apr","May"), "Q4": ("Jun","Jul","Aug")}
    fy_label: str = "FY{yy}"                                       # FY27 = Sep 2026 – Aug 2027

class GrainDef(_S):
    id: Literal["mtd", "qtd", "ytd"]
    label: Text
    months: Literal["as_of", "quarter_to_as_of", "fy_to_as_of"]   # ventana relativa al mes de cierre de la carga

class PeriodColumns(_S):
    month: str = "Month"
    quarter: str = "Quarter"
    zero_labels: tuple[str | None, ...] = (None, "0")              # filas sin periodo (K-003: 17 filas «0»)

class ViewTimeBinding(_S):                                         # vistas generadas cuyo filtro literal es un grano
    view: str
    grain: Literal["mtd", "qtd", "ytd"]
    literal_filter: dict[str, Any]                                 # el filtro tal como lo generó pivot_extract (para el test de equivalencia)

class TimeFile(_S):
    calendar: FiscalCalendar
    grains: tuple[GrainDef, ...]
    columns: PeriodColumns
    default_grain: Literal["ytd"] = "ytd"                          # lo que muestran hoy lentes y Consulta (= carga completa)
    view_bindings: tuple[ViewTimeBinding, ...]                     # sg-mtd, sg-qtd, sg-ytd, sg-country-*, summary, evolution
    profiles_allowed: tuple[Literal["single_month","cumulative","monthly","ytd_snapshot"], ...]
    legacy: dict[str, Any]                                         # el bloque `time` legado (proyector; S5 lo deriva del manifiesto)
```

### 9.3 Perfil temporal de una carga (ingesta, `timegrain.detect_profile`)
El manifiesto gana `period_profile`:
```json
{"fy": "FY27", "as_of_month": "Sep", "quarter": "Q1",
 "months_present": ["Sep"], "zero_period_rows": 17,
 "profile": "single_month", "prior_load_id": null, "evidence": "1 mes con filas; sin carga anterior del FY"}
```
Algoritmo (determinista; los umbrales son de exactitud, no de negocio):
1. `months_present` = valores de Month con filas, fuera de `zero_labels`, en orden fiscal. `as_of_month` = el último. El año fiscal sale del nombre del fichero o de la pregunta de la ingesta; si no se puede saber, `fy: null`.
2. Si hay un solo mes, el perfil es **`single_month`**, el de hoy.
3. Si hay más de un mes, el perfil es **`cumulative`** (Book1 trae filas de cada mes del FY): MTD = filas del `as_of_month`, QTD = meses del trimestre hasta `as_of`, YTD = todas.
4. Con un solo mes nuevo y una carga anterior del mismo FY (`prior_load_id` = la carga con el mes inmediatamente anterior), se comparan las sumas de flujo:
   - Si la nueva es mayor o igual que la anterior en ≥ 95 % de los clientes con Revenue en ambas, y las medidas de saldo cambian, el perfil es **`ytd_snapshot`**: cada Book1 es una foto acumulada con la etiqueta del último mes. Entonces MTD = esta carga − la anterior (solo flujos) e YTD = esta carga.
   - Si no, el perfil es **`monthly`**: cada Book1 es un mes. Entonces YTD = suma de las cargas del FY, MTD = esta carga, QTD = suma de las cargas del trimestre.
5. Si nada encaja (meses no contiguos, FY desconocido con más de una carga, o contradicción con la carga anterior), el perfil es **`unknown`**: YTD = la carga tal cual, con la etiqueta «periodo de la carga», y MTD y QTD dan «Sin fuente: no se puede determinar el mes de esta carga» (SP-5). Se abre una issue.

El controller confirma el perfil en la primera carga de octubre (D-SL-2). Una vez confirmado, `time.yaml: profiles_allowed` se restringe a ese perfil y a `single_month`, y cualquier otro pasa a `unknown`.

### 9.4 Flujos y saldos
| Agregación temporal | Medidas | Ventana con varios meses |
|---|---|---|
| `sum` (flujo) | Sales, Revenue, Contract CI, planes, B/(W), Restated, Prior Year, Business Development, BD Plan/Actual, Missing CCI* | suma de los meses de la ventana |
| `last` (saldo) | Total/Current FY/Next FY/FYQn Backlog, Missing Revenues (D-SL-3), CTD Rev y CTD Contract CI, EAC Rev y EAC Contract CI | valor del último mes de la ventana; **nunca se suman meses** |
| `recompute` (ratio o derivada) | CCI%, B2B, GILC%, CCI% Plan/LFY, Backlog Months… | la fórmula sobre las sumas (flujo) o los últimos valores (saldo) de la ventana |

\* Missing CCI sigue a Missing Revenues (saldo), a confirmar en D-SL-3.

`Backlog Months` con una ventana de n meses: `last(Current FY Backlog) / (sum(Revenue) / n)`. La fórmula del catálogo pasa a `div(Current FY Backlog, div(Revenue, const(months_in_window)))`, con `months_in_window` como constante que inyecta el ejecutor. Con un solo mes es la fórmula de hoy (paridad).

### 9.5 Cómo se aplica (sin tocar las vistas generadas)
- `AggregateRequest` no cambia. La ventana se traduce a `filters` sobre Month y Quarter (perfil `cumulative`) o a varias peticiones con distinto `load_id` (perfiles `monthly` e `ytd_snapshot`), que combina el ejecutor del motor. **Nunca el LLM.** La procedencia lista todas las `load_id` (18 §5.7).
- Las vistas SG MTD y QTD tienen filtros literales (`Month exclude [null,'0']`, `Quarter include [Q1]`). `views.build_view` consulta `time.yaml: view_bindings`:
  - con `single_month` aplica el filtro literal, igual que hoy;
  - con otro perfil, sustituye ese filtro por el predicado del grano.
  - El test de equivalencia comprueba que, con `single_month`, el predicado del grano y el filtro literal seleccionan exactamente las mismas filas sobre la carga real.
- Para los saldos con una ventana de varios meses, el compilador añade `Month = as_of` a la petición del saldo (perfil `cumulative`) o usa solo la última carga (resto de perfiles).

### 9.6 Consulta y comparaciones temporales
- QPL (v3) tiene `Time.period: loaded|q1|other`. En S5 se propone `Time{grain: mtd|qtd|ytd = ytd, month: Month|None, compare: none|prior_month}`, como QPL 3.1. **Es un cambio de v3 con su propio PR, que coordina el dueño de Consulta**, no esta capa.
- `comparisons.yaml` gana la base `prior_month` (forma `abs` en flujos; `pp` en ratios), solo disponible si `prior_load_id` o `months_present` lo permiten. Si no, `sin_fuente(period)` con el motivo «solo está cargado Sep FY27».
- `vocabulary/no_source_text.yaml: period` deja de llevar «Sep FY27» escrito: se renderiza desde `period_profile` («Sin dato para ese periodo: están cargados Sep y Oct FY27»).
- **Problema conocido que S5 corrige:** `no_source` incluye hoy «año pasado» entre los sinónimos de «otros periodos», mientras que `lexicon_extras.vs_lfy` lo lee como LFY. Gana LFY (ADR-0038 §2). El test SV-20 amplía la colisión de sinónimos a coverage frente a lexicon.

### 9.7 Runbook de la segunda carga
1. Se carga el Book1 de octubre (`make ingest`).
2. Se revisa `manifest.period_profile` y los avisos en DQ.
3. Si el perfil es `unknown`, se para y se pregunta al controller.
4. Se ejecuta `pytest -m data`: la reconciliación de septiembre sigue igual en su carga; la de octubre necesita su PRD de referencia.
5. Si llega el PRD de octubre, se regeneran las vistas con `pivot_extract` y se revisa el diff.
6. Se confirma el perfil (D-SL-2) y se restringe `profiles_allowed`.
7. Se cambia el selector de carga del portal (el actual) por el selector de grano (S5 frontend).

## 10 · Producto: API, MCP y diccionario
### 10.1 API (`app/api/routers/semantic.py`, solo lectura, todos los roles)
| Método | Ruta | Respuesta (pydantic) |
|---|---|---|
| GET | `/api/semantic/catalog` | `CatalogSummary{catalog_version, business_version, approval{status, approved_by, approved_at}, config_version, counts, families[{id, label, metrics[MetricCard]}]}` |
| GET | `/api/semantic/metrics/{id}` | `MetricDetail{record: Metric, formula_text_es, prd_columns[{sheet, header, view}], reconciliation[{sheet, cells, matched, pct}], significance_now{params[{id, label, value, unit, status}]}, example?: MetricExample, comparisons[{base, form, target}], synonyms[], glossary_refs[], history[{version, change}]}` |
| GET | `/api/semantic/metrics/{id}/example?perimeter=total` | `MetricExample{value, unit, inputs[{column, sum, unit}], n_rows, load_id, provenance{request_hashes[], row_types[]}}`. Lo calcula el motor (`FinancialsRepository.aggregate` + `compute_kpis`), nunca devuelve filas y solo admite perímetros de conjuntos o dimensiones, no clientes sueltos |
| GET | `/api/semantic/hierarchies` | `{strict[{…, exceptions_in_load}], drill[], relationships[], blocks[{code, sub_inds[]}]}` |
| GET | `/api/semantic/time` | `{calendar, grains, loads[{load_id, period_profile}]}` |
| GET | `/api/semantic/entities/resolve?q=` | `Resolution{kind: exact|alias|near|none, client_id?, name?, candidates[]}`, sin cifras |
| GET | `/api/semantic/entities/{client_id}` | `ClientEntity` (sin cifras) |
| GET | `/api/semantic/versions` | `approvals.yaml` (sin `impact_report`) + diff por versión `{added[], changed[], deprecated[]}` |
| GET | `/api/semantic/versions/{v}/diff` | diff de campos por métrica entre `v` y la anterior aprobada |

Contratos:
- Los modelos se espejan en `frontend/src/lib/semantic-types.ts`, protegidos por el test de contrato existente (`types.ts` frente a pydantic).
- Se publica un OpenAPI por versión (ADR-0039).
- `MetricCard = {id, key, label, unit, family, status, variant?, open_questions[]}`.

### 10.2 MCP (servidor `spp`, mismo contrato pydantic, envuelto en `<spp_data untrusted_labels="true">`)
| Herramienta | Entrada | Salida |
|---|---|---|
| `spp_metric_dictionary` | `{family?: str}` | lista de `MetricCard` + `catalog_version` |
| `spp_describe_metric` | `{metric: key\|id}` | `MetricDetail` sin `example` |
| `spp_metric_example` | `{metric, perimeter: set\|dim=value}` | `MetricExample` (agregado y procedencia) |
| `spp_resolve_client` | `{text}` | `Resolution` |
| `spp_periods` | `{}` | cargas y perfiles |

Reglas de ADR-0039 §3: deterministas, solo lectura, nunca filas de Book1, y cada cifra con procedencia. Se registran en `TOOL_NAMES` de `agents/consulta/server.py`.

### 10.3 Página «Diccionario de métricas» (`/diccionario`)
- **Entrada:** en el menú del portal, en «Gobierno» junto a Reconciliación y Calidad. Visible para todos los roles (D-SL-7).
- **Cabecera:** «Definiciones v1.0.0 · aprobadas por <controller> el <fecha>» o la insignia «pendiente de aprobación». Debajo, el enlace «Historial de versiones».
- **Lista:** familias (Volumen: Sales, Revenue, Contract CI; Margen: CCI% y sus variantes; Plan; Año pasado; Backlog; Missing Rev; Desarrollo de negocio; CTD/EAC). Tiene búsqueda por nombre o sinónimo (los sinónimos salen del vocabulario). Cada fila muestra la unidad (k$ o k€ con color propio, para que nunca se confundan), el estado y la variante.
- **Ficha de métrica** (`/diccionario/[id]`), en este orden:
  1. Nombre, unidad y estado.
  2. **Definición** (texto de negocio).
  3. **Cómo se calcula:** la fórmula en notación legible, generada desde `formula` y no escrita a mano. Por ejemplo: «CCI% = Contract CI ÷ Revenue · sobre las sumas del grupo · si Revenue = 0 → 0 (como Excel)».
  4. **Ejemplo en la carga actual:** total SPP con entradas y resultado, «Fuente: motor · carga <load_id> · N filas MMB».
  5. **Linaje:** columnas de Book1 con tipo de fila, hojas del PRD donde aparece (de las vistas) y **reconciliación por hoja** (p. ej. «Sub CG 100 % · MM 97,8 %, explicado K-017»).
  6. **Reglas:** aditividad («se suma entre grupos; no se suma entre meses»), sentido («más es mejor»), significancia con su valor vigente («no significativo si |GILC| > 100 % o PY < 50 k€ · provisional · editable en /config»), comparaciones disponibles (vs plan, vs LFY y sus formas) y variante («Operations en Summary y SG; Negocio no ha fijado la oficial, D2»).
  7. **Referencias:** K-ids y ADRs, como enlaces al ledger y a las decisiones.
  8. **Historial:** versiones en las que cambió.
- **Pestañas extra:** «Jerarquías» (rutas de lente dibujadas y estrictas con sus excepciones en la carga), «Periodos» (perfil de cada carga) y «Clientes» (buscador del maestro: nombre, alias, clasificaciones y bloques, sin cifras).
- **Reglas de la página:** `apiFetch` siempre; ninguna cifra que no venga de `/example`; una cifra no disponible muestra «Sin fuente»; accesible con teclado; el sistema de diseño de la casa (ADR-0008).

## 11 · Migración
### 11.1 Orden de los movimientos
| Paso | Qué | v2/v3 siguen funcionando porque… | Prueba de salida |
|---|---|---|---|
| M0 | Esperar a que `v3-p3`, `v3-p4`, `v3-p5` y `v3-fix1` estén en `main`. Congelar `semantic_layer.yaml` como `tests/semantic/fixtures/semantic_layer.legacy.yaml` y grabar las líneas base (§11.4) | nada cambia | líneas base grabadas |
| M1 | Añadir `config/semantic/**`, generado por `scripts/split_semantic_layer.py` (mecánico, determinista), y el paquete `app/semantic/catalog/` **sin consumidores** | nadie lo lee aún | `test_projection_equals_legacy` (§11.2) en verde; SV-* en verde |
| M2 | Cambiar los tres cargadores a una fuente común `legacy_source()`, con el flag `SPP_SEMANTIC_SOURCE=file\|catalog` (default `file`). `load_semantic_layer(path)`, `load_layer(path)` y `load_v3_sections(path)` **conservan el parámetro `path`**: si se pasa, leen ese fichero legado (los tests que usan YAML trucados siguen igual) | default = fichero actual | suite completa con `file` y con `catalog`; líneas base idénticas en ambos |
| M3 | Default `catalog`. `semantic_layer.yaml` pasa a **generado** (`make semantic-legacy`, cabecera `# GENERATED … do not edit`) y se commitea | los lectores que abren el fichero (grep, prompts, humanos) siguen viendo lo mismo | `test_legacy_file_is_generated` (fichero = proyección); líneas base idénticas |
| M4 | `catalog_version()` = versión compuesta (§5.1). La caché T0/T1 se vacía una vez: comprobar si `cache/store.py` persiste semillas fijadas con la clave antigua y re-sembrarlas desde la biblioteca de ejemplos | la caché se reconstruye sola | test de que T0/T1 cambian al tocar el vocabulario y la caché de respuestas al tocar negocio |
| M5 | Los consumidores pasan de `legacy_source()` al modelo tipado (`SemanticCatalog`), módulo a módulo (v3 `qpl/catalog.py` y `lexicon.py` primero, luego v2) | cada PR lleva su paridad | líneas base idénticas por PR |
| M6 | Retirar el fichero generado y el flag cuando v3 llegue a R3 y no quede ningún lector del dict legado (D-SL-5) | — | `grep semantic_layer.yaml` = 0 fuera de docs y fixtures |

**Regla para agentes durante M1–M5:** quien añada vocabulario (frases, sinónimos, ambigüedades) escribe en `config/semantic/vocabulary/`. Desde M3, editar `semantic_layer.yaml` a mano falla en `test_legacy_file_is_generated`, con un mensaje que indica el fichero correcto.

### 11.2 El proyector (`catalog/legacy.py`)
- `legacy_view(catalog) -> dict` reconstruye el dict que `yaml.safe_load(semantic_layer.yaml)` devuelve hoy, **con el mismo orden de claves y de listas**.
- `test_projection_equals_legacy` compara `json.dumps(legacy_view(c), ensure_ascii=False)` con `json.dumps(yaml.safe_load(legacy_fixture), ensure_ascii=False)`. **Sin `sort_keys`**: el orden importa, porque el léxico de v3 desempata por orden de catálogo.
- Los campos que solo existen en v2 (`legacy_formula_text`, `legacy_dimension_hierarchy`, `time.legacy`, `observed`) existen exactamente para esta igualdad. Se retiran en M6.
- Valores nulos frente a ausentes: el proyector emite una clave solo si estaba en el legado (`es` vacío frente a ausente, `phrases: []` frente a ausente). El script de división conserva esa marca (`Words.phrases = None` frente a `()`).

### 11.3 Script de división (`scripts/split_semantic_layer.py`)
- Lee el legado y escribe `config/semantic/**`. Para los campos nuevos del registro completo (definition, sign, additivity…) escribe `TODO`, y el esquema de S1 los declara opcionales. **S2 los vuelve obligatorios** al rellenarlos.
- Es idempotente: ejecutarlo dos veces da los mismos ficheros. Se ejecuta una sola vez en M1; después, los ficheros nuevos son la fuente.

### 11.4 Pruebas de que las cifras son idénticas
Las líneas base se graban en M0 en `data/baselines/semantic-v2/` (gitignored, no negociable 5) con `scripts/semantic_baseline.py --record`. Los tests `-m data` se saltan con aviso si faltan datos, como el resto.

| # | Prueba | Qué compara | Marca |
|---|---|---|---|
| B1 | Proyección = legado | dict ordenado (§11.2) | sin datos |
| B2 | Prompt v2 | `sha256(render_vocabulary())` | sin datos |
| B3 | Léxico v3 | `Lexicon.build(...).hash` sobre la carga real y sobre `tests/consulta/v4/resolve/_fakes` | `-m data` + sin datos |
| B4 | Export PRD | `sha256(build_prd_close(real_repo, fy="FY27", tracking_db=None, reconciliation=report))` = línea base | `-m data` |
| B5 | Reconciliación | `total` y `(cells_compared, cells_matched)` por hoja = línea base (99,25 %) | `-m data` |
| B6 | Lentes | `sha256` del JSON canónico de las cinco lentes y sus bloques (como el test de ADR-0027 «idéntico a defaults») | `-m data` |
| B7 | Consulta v2 determinista | salidas de `v2/deterministic.py`, `glossary.py` y `guards.py` sobre su batería de tests (sin LLM) | sin datos |
| B8 | Consulta v3 determinista | `plan_hash` y hash del `AnswerDoc` de los reconocedores y de los ejemplos trabajados de 18 §3.4 (sin LLM), más la validación de las semillas de `tests/consulta/v4/translate/seeds.py` | sin datos + `-m data` |
| B9 | Golden y banco | `pytest -m evals` como guardia de regresión (con LLM; no exige igualdad de bytes, sí la misma nota por caso en mayoría de 3) | evals, al final de cada fase |
| B10 | Alertas | lista `(lente, regla, nodo, severidad)` = línea base | `-m data` |

Desde M4, B8 se re-graba **una vez**, porque `catalog_version` entra en los hashes de traza. En S3, B4 se re-graba **una vez**, por la fila nueva de la «Ficha». Cada re-grabación queda documentada en el PR con el motivo.

## 12 · Fases, esfuerzo y tests de salida
Los esfuerzos son en días de ingeniero (Sonnet + revisión). S4 y S5 pueden ir en paralelo tras S3; S6 necesita S2 y S3 (y S4 para la pestaña Clientes).

| Fase | Contenido | Esfuerzo | Tests de salida |
|---|---|---|---|
| **S0 · Precondición** | Fusionar `v3-p3`/`p4`/`p5`/`fix1`; congelar el legado; grabar las líneas base B1–B10 | 0,5 d | líneas base grabadas; `make verify` en verde sobre `main` |
| **S1 · División y compatibilidad** (M1–M3) | Esquemas pydantic (campos nuevos opcionales), script de división, `legacy.py`, flag, cargadores con `path`, fichero legado generado | 3 d | B1–B8 y B10 idénticos con `file` y con `catalog`; SV-01…07, 09, 13…16 y 20…21; suite completa en verde |
| **S2 · Registro completo de métricas** | Rellenar las 36 métricas de `KPI_SPECS` y las 7 derivadas; `ifzero`/`na` en `expr.py`; campos obligatorios; reconciliación por métrica (`by_kpi`); invariantes por carga; deriva de columnas | 4 d | `test_metric_formulas` (§6.1); `test_metric_reconciliation`; SV-08, 10, 11, 12, 17 y 22…23; B1–B10 idénticos (el proyector ignora los campos nuevos) |
| **S3 · Versión y aprobación** (M4) | `versioning.py`, `approvals.yaml`, `impact.py`, versión compuesta en las cachés, trazas, turnos, `/api/ask` y Ficha; propuesta v1.0.0 al controller | 2 d | `test_business_hash_registered`, `test_semver_bump`; T0/T1 y caché de respuestas se invalidan según §5.6; B4 re-grabado una vez; entrada `pending` de v1.0.0 |
| **S4 · Jerarquías y maestro de entidades** | `hierarchies.yaml` completo; `block_sub_inds` en el catálogo; `entities.py` en la ingesta (SQLite + Parquet); `FinancialsRepository.entities()`; aliases por id; migrar consumidores uno a uno; DDL a 09 | 4 d | `alias_index()` idéntico a `client_alias_index` en la carga real; B3, B6 y B8 idénticos tras cada consumidor; invariantes K-057 en DQ |
| **S5 · Tiempo** | `time.yaml`, `detect_profile`, `period_profile` en el manifiesto, `view_bindings`, flujo/saldo en el compilador del motor, textos de periodo desde el manifiesto; propuesta QPL 3.1 al dueño de v3 | 4 d (+ esperar al Book1 de octubre) | con `single_month`, B4–B6 y B10 idénticos; equivalencia predicado = filtro literal en la carga real; fixtures sintéticas de dos meses para `cumulative`, `monthly` e `ytd_snapshot` (MTD/QTD/YTD esperados escritos a mano sobre datos inventados); `unknown` da «Sin fuente» |
| **S6 · Producto** | Router `/api/semantic/*`, herramientas MCP, `semantic-types.ts`, `/diccionario` y fichas, pestañas Jerarquías, Periodos y Clientes; exportador opcional | 4 d | test de contrato TS frente a pydantic; tests del API (403 nunca, sin filas, `/example` con procedencia); tests MCP; Playwright (cada métrica del catálogo tiene ficha; ninguna cifra sin procedencia; teclado); revisión con `accenture-mgmt-reporting-expert` (modo ADVISE) |
| **Total** | | **21,5 d** | |

Puerta de cierre del programa: v1.0.0 `approved` por el controller con el diccionario delante, B1–B10 en verde y la issue de la segunda carga cerrada o con fecha.

## 13 · Decisiones abiertas para el usuario
| Id | Pregunta | Opciones | Recomendación |
|---|---|---|---|
| D-SL-1 | ¿Quién aprueba las definiciones de negocio y por qué canal? | (a) el controller SPP, registrado por el maintainer en `approvals.yaml` (email o reunión); (b) botón en `/diccionario` con rol `controller` | **(a) ya**; (b) en Azure, con GitHub SSO (ADR-0030) y un rol `controller` en el store de usuarios |
| D-SL-2 | ¿Cómo llegará el Book1 de octubre? | `cumulative` / `monthly` / `ytd_snapshot` | **Preguntar al controller ya** (con K-077, «la database que utilizo») y pedir un Book1 de octubre de muestra; el diseño soporta los tres y falla cerrado |
| D-SL-3 | ¿Missing Rev (y Missing CCI) es saldo o flujo entre meses? | saldo (`last`) / flujo (`sum`) | **Saldo**, provisional: es lo pendiente al cierre. A confirmar en la sesión de v1.0.0 |
| D-SL-4 | Clasificación de un cliente con filas en varios valores (p. ej. Sub-CG) | dominante por |Revenue| + `mixed` / todas / por filas | **Dominante por |Revenue| con marca `mixed`**; el diccionario lo explica |
| D-SL-5 | ¿Cuándo se retira el `semantic_layer.yaml` generado? | en S1 / al llegar v3 a R3 | **En R3 de v3**: protege a los lectores legados mientras v2 sea el default |
| D-SL-6 | ¿Producto estándar? | MetricFlow / Cube / Fabric / propio | **Propio, con forma exportable**; revisar con los tres disparadores de ADR-0040 |
| D-SL-7 | ¿Quién ve el diccionario? | todos / solo admin | **Todos**: no muestra nada que las lentes no muestren ya (agregados con procedencia) |
| D-SL-8 | Decisiones de negocio que el diccionario hará visibles como «pendiente»: la variante oficial de B/(W) (D2) y el conjunto «Industriales» | dejarlas pendientes / cerrarlas en la sesión de v1.0.0 | **Llevarlas a la sesión de v1.0.0** con el controller; el diccionario es el mejor soporte para decidirlas |
| D-SL-9 | Esquema de versiones | semver con regla MAJOR por cifra / contador | **Semver** (§5.1), con el test de subida obligatoria |

## 14 · Riesgos
| Id | Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|---|
| RS-1 | La división rompe el orden del catálogo y cambia el desempate del léxico de v3 | Media | Respuestas distintas | B1 sin `sort_keys` + B3 + B8 antes de cambiar el default |
| RS-2 | Los agentes de v3 siguen editando `semantic_layer.yaml` tras M3 | Alta | Cambios perdidos | Test del fichero generado con mensaje que indica el fichero correcto; nota en `HANDOFF.md` y en 18 §3.2 |
| RS-3 | El controller no aprueba a tiempo | Media | Insignia «pendiente» visible | `pending` no bloquea el desarrollo local; sesión única con el diccionario |
| RS-4 | El Book1 de octubre no encaja en ningún perfil | Media | MTD/QTD sin dato | Perfil `unknown`, «Sin fuente» e issue; nunca una cifra adivinada |
| RS-5 | Duplicar la significancia (hoy en `api/nodes.py`, `analysis/analyzer.py`, `consulta/tools.py`, `v3/execute/postops.py` y `lenses/top_clients.py`) | Alta | Reglas que divergen | El catálogo la declara una vez (S2); consolidar en un evaluador único es un refactor aparte, con B6 y B10 como paridad |
| RS-6 | La caché T0/T1 se vacía y sube la latencia unos días | Baja | p95 | Re-sembrar desde la biblioteca de ejemplos en M4 |

## Up
- [README](README.md)
