# La capa semántica del cargable: mapa contra la que ya existe

**Qué es esto.** Un inventario de los conceptos del Chargeability Monitor puestos uno a uno frente a la capa
semántica que este repositorio ya tiene construida para el otro producto (`backend/config/semantic_layer.yaml`,
1.015 líneas, consumida por `app/agents/consulta/`). Para cada concepto: **dónde está escrito hoy**, **cómo se
diría en esa capa** y **si la capa sabe expresarlo**.

**Qué NO es.** No es la decisión de hacerlo. No hay aquí ninguna línea de YAML nueva ni ningún cambio de código:
esto es el documento que se lleva a la conversación para decidir con el inventario delante.

**Por qué hace falta un mapa y no una traducción directa.** La maquinaria se reaprovecha entera; el vocabulario,
nada. Esa capa describe un extracto financiero —Sales, Revenue, CCI%, clientes, k$ frente a k€—. La palabra
«chargeability» aparece tres veces en sus mil líneas, y ninguna es una definición.

---

## 1. Punto de partida: hay dos Consultas en este repositorio, y no se parecen

| | Consulta del otro producto | Consulta del cargable |
|---|---|---|
| Dónde | `backend/app/agents/consulta/` | `backend/app/cargable/ask.py` + `understand.py` |
| Tamaño | 38.688 líneas (v4: 27.520) | 838 líneas |
| Cómo entiende | LLM que traduce a un plan (QPL) validado contra la capa | Intenciones por expresión regular + parser de nombres |
| Capa semántica | `config/semantic_layer.yaml` (21 secciones) | **ninguna**: el vocabulario está repartido por el código |
| LLM | sí, solo para nombrar ids (ADR-0006) | no |
| Decisiones | ADR-0004, 0006, 0007, 0009, 0010, 0021, 0024, 0025, 0038, 0040, 0041, 0043 | — |
| Pruebas | 356 ficheros + suite de evals | las de `tests/cargable/` |

La del cargable es honesta y rápida, y nunca inventa: lo que no sabe colocar lo dice y ofrece lo que sí sabe
contestar (`ask.SUGGESTIONS`). Su techo es que solo contesta lo que se le enseñó, una expresión regular por tema:
servicios, niveles, categorías de horas, alertas, evolución, calidad.

---

## 2. El esqueleto que hay que rellenar

Las secciones de primer nivel de `semantic_layer.yaml`, con lo que le tocaría a cada una en el cargable:

| Sección | ¿Aplica? | Qué pondría el cargable | Dónde está hoy |
|---|---|---|---|
| `version` | sí | — | — |
| `time` | **a medias** | PTD/QTD **y** el eje de cortes (ver §6.5) | `ingest.PERIODS`, `repo.StoredLoad` |
| `rules` | sí | las once reglas de §5 | repartidas en los *docstrings* de `kpis.py`, `views.py`, `perimeter.py` |
| `entities` | **no** | el cargable no tiene maestro de clientes | — |
| `lenses` | **no** | las lentes son del otro portal | — |
| `leaders` | **no** | — | — |
| `no_source` | sí | lo que el extracto no trae (coste, cliente, proyecto) | implícito: hoy simplemente no se contesta |
| `industry_words` | **a medias** | `industry` aquí es una columna del extracto, no una lente | `ingest.DETAIL_COLS` |
| `dimensions` | sí | seis, más el árbol (§3) | `views.DIMENSIONS`, `perimeter.DETAIL_FILTERS`, `ingest.ORG_COLS` |
| `ignored_columns` | sí | las 11 columnas `None` de `ingest.METRICS` | `ingest.METRICS` |
| `measures` | sí | diez aditivas y quince porcentajes por hoja (§4) | `ingest.METRICS`, `ingest.ADDITIVE`, `kpis.SUM_COLS` |
| `kpis` | sí | chargeability, objetivo efectivo, variaciones (§4.3) | `app/cargable/kpis.py` |
| `glossary` | sí | «banquillo», «directos», «corte», «PTD» | `views.CATEGORY_LABELS_LONG`, textos del portal |
| `measure_kinds` | sí | `hours`, `fte`, `pct_ratio`, `pp`, `amount` (k$) | `fmt.py` |
| `derived_measures` | sí | `div(chg_hrs, std_hrs)` y los repartos | `kpis.py` |
| `comparisons` | **distinto** | aquí la base no es el plan: es el **objetivo** y el **corte anterior** | `kpis.with_effective_goal`, `views.evolution` |
| `named_sets` | sí | «los servicios por debajo del objetivo», «las unidades sin gente» | `alerts.py`, `views.no_people_units` |
| `measure_axes` | sí | «por categoría de horas» → las cinco columnas | `ingest.HOUR_CATEGORIES` |
| `populations` | sí | hojas, nodos, personas (FTE no es un recuento de personas) | `ingest.is_leaf` |
| `ambiguities` | sí | «nivel» (hay dos), «industria», un nombre que es unidad y valor | `understand.py` ya resuelve parte |
| `lexicon_extras` | sí | «frente a», «por», «dentro de» | `understand.DIMENSIONS` |

De las veintiuna: **tres no aplican** (`entities`, `lenses`, `leaders`), **una significa otra cosa** aquí
(`comparisons`: la base no es el plan), **dos se quedan cortas** (`time` e `industry_words`) y **las quince
restantes se rellenan con lo que ya está escrito en el código**, solo que hoy en *docstrings* y constantes en vez de
en un contrato.

---

## 3. Las dimensiones

### 3.1 Las seis planas

Las cinco de detalle más la que se deduce del árbol. Hoy están escritas **tres veces y las tres con distinta
longitud**, que es el síntoma: `views.DIMENSIONS` tiene cuatro (el nivel va por su propia vía, `by_level`),
`perimeter.DETAIL_FILTERS` tiene cinco y `understand.DIMENSIONS` tiene seis, con las expresiones regulares que las
reconocen en una pregunta. Una capa semántica es, literalmente, la cuarta lista —pero la única.

| Clave | Etiqueta | Escalafón | Nota para la capa |
|---|---|---|---|
| `level` | Management Level Group | sí, `ingest.LEVEL_ORDER` | ordena por rango, no alfabético |
| `mgmt_level` | Management Level | sí, `ingest.value_rank` | «SMD» y «MD» por delante de los CL numerados |
| `country` | País | no | el dato dice `Spain`, el usuario dice «España» (`understand.COUNTRY_ALIASES`) |
| `job_family` | Job Family Group | no | choca con «nivel» al nombrarla: ver ambigüedades |
| `industry` | Industria | no | columna del extracto, no una lente |
| *(árbol)* | Unidad organizativa | por FTE | §3.2 |

Dos avisos que la capa tendría que llevar escritos:

- **`(sin dato)` es un valor, no un nulo.** Las cuatro columnas de `ingest.DETAIL_COLS` solo están expandidas para
  parte de la población. Una hoja sin país no es un error de carga: es una hoja cuyo país no viene. El portal la
  agrupa bajo `views.NO_DATA` y se puede filtrar por ella. Una capa que lo declare como nulo hará que el modelo
  pida «excluir los vacíos» y cambie la cifra sin decirlo.
- **«Nivel» es ambiguo y ya lo era.** `understand.DIMENSIONS` tiene que poner `mgmt_level` **antes** que `level` y
  exigir que «management level» no vaya seguido de «group». Eso es exactamente una entrada de `ambiguities`.

### 3.2 El árbol: lo que la capa actual no sabe decir

En el cargable la unidad organizativa no es una columna: es un **camino** (`node_path`), de profundidad variable,
con separador ` > ` (`ingest.NODE_SEP`), construido de `l3`…`l7` (`ingest.ORG_COLS`). Cinco cosas van con él:

1. Un nodo **incluye su subárbol** (`perimeter.apply`), no solo lo que cuelga directamente de él.
2. Los **`(directos)`** (`views.DIRECT`) son las personas colgadas del nodo exacto, para que un nodo siempre sea la
   suma de sus hijos. No son un nodo navegable y **no heredan el objetivo oficial del servicio** (ADR-0050 §3).
3. La **profundidad importa para el objetivo**: solo la raíz y un servicio de profundidad 1 tienen objetivo oficial
   (`perimeter.scope_for`).
4. Hay **unidades que no se publican** (`views.hidden_units`): ni se listan ni se alcanzan, y el error es
   indistinguible del de un nodo inexistente (ADR-0050 §8).
5. Hay **unidades sin gente** (`views.no_people_units`), que son un caso legítimo y no un fallo de datos.

La capa actual tiene `hierarchy: {kind: nested|cross|flat, parent: <columna>}`: describe **qué columna cuelga de qué
columna**. Aquí el valor mismo es un camino y la jerarquía es el dato. **Esto es un campo nuevo, no una traducción.**

---

## 4. Las medidas

### 4.1 Las aditivas (se suman, siempre)

`ingest.ADDITIVE` + `ingest.HOUR_CATEGORIES`, tal y como las agrega `kpis.SUM_COLS`:

| Columna del extracto | Clave | Unidad | Nota |
|---|---|---|---|
| `FTE` | `fte` | FTE | **no es un recuento de personas**: va a `populations` |
| `Standard Available Hrs` | `std_hrs` | horas | el denominador de todo |
| `Chg Hrs` | `chg_hrs` | horas | el numerador |
| `BD Hrs` | `bd_hrs` | horas | desarrollo de negocio |
| `MD & I Hrs` | `mdi_hrs` | horas | marketing, desarrollo e innovación |
| `M & O Hrs` | `mo_hrs` | horas | gestión y operaciones |
| `Susp and Unassign Hrs` | `susp_hrs` | horas | el «banquillo» |
| `Prof Dev and Recr Hrs` | `pdr_hrs` | horas | formación y selección |
| `Absence and Non Std Hrs` | `absence_hrs` | horas | **fuera de la base de horas disponibles** |
| `Var Monetized Chg $ (000s)` | `mon_var_kusd` | k$ | valor de la fuente: **solo se suma** |

Dos reglas que no son opcionales y que hoy solo viven en un comentario:

- **`absence_hrs` está fuera de la base.** `ingest.py:120` lo dice en una línea de comentario. Si el modelo puede
  sumar ausencias a las cinco categorías y dividir por `std_hrs`, el reparto deja de cuadrar y nadie se entera.
- **`mon_var_kusd` va contra el objetivo DINÁMICO**, no contra el oficial, y **nunca se recalcula**. Es una cifra
  que trae la fuente.

### 4.2 Los porcentajes por hoja (no se agregan nunca)

Quince columnas del extracto son porcentajes a nivel de hoja **sin horas detrás**: `Curr Chg %`, `Prev Chg %`,
`Var Target Chg %`, `Var Prev Chg %`, `Var Dynamic Chg Goal %` y los `Curr …%` / `Prev …%` de las cinco categorías.
(Las otras dos columnas de porcentaje con nombre, `Official Target %` y `Dynamic Chg Goal %`, son los objetivos:
van a §4.3 y tienen su propia regla de alcance.)

La capa actual ya tiene el sitio exacto para esto, y es el mismo patrón que usa con `* CCI % Backlog`:

```yaml
- column: "Curr Chg %"
  additive: false
  queryable: false
  refuse_reason: "porcentaje por hoja, sin horas detrás; no se promedia.
                  Alternativa: el KPI «chargeability» = suma(chg_hrs)/suma(std_hrs)."
```

Un bloque de periodo tiene **38 columnas**: 27 con nombre interno y **11 marcadas como ignoradas** en
`ingest.METRICS` (los seis `∆` y las cinco `Var Prev …%` de cada categoría). Esas once van a `ignored_columns` con
su motivo, que es justo lo que impide que alguien las «recupere» más adelante sin saber por qué se dejaron fuera.

### 4.3 Los KPIs

Aquí está el núcleo, y es lo que `app/cargable/kpis.py` llama «un solo punto de cálculo por cifra mostrada».

| Clave | Fórmula | Lo que la capa tiene que declarar además |
|---|---|---|
| `chg` | `suma(chg_hrs) / suma(std_hrs)` | calculado sobre las **sumas** del grupo, nunca media de porcentajes |
| `goal` | oficial si la fuente lo da para ese alcance; si no, dinámico; si no, sin objetivo | **`goal_source` viaja siempre con la cifra** |
| `var_pp` | `display_var_pp`: resta de los dos porcentajes **ya redondeados** a un decimal | es la del informe oficial (82,4 − 83,4 = −1,0 aunque el hueco exacto sea −1,08) |
| `var_goal_pp` | la diferencia exacta | **otra cifra a propósito**: la capa tiene que decir cuál contesta «cuánto le falta» |
| `prev_chg` | media ponderada por las horas de AHORA | **estimación**, ±0,43 pp medido en la raíz real |
| *reparto previo* | ídem por categoría | **estimación**; sirve para «de qué se mueve», no para la cifra |
| *% de categoría* | `horas_categoría / std_hrs` | la base es `std_hrs`, no la suma de las cinco |

### 4.4 `comparisons` significa otra cosa aquí

En el otro producto, comparar es contra el **plan**: `(medida, base, forma) → clave ejecutable`, con
`Revenue B/(W) Plan`, `vs Plan %`, `Attainment`. En el cargable hay **dos bases** y ninguna es un plan:

- **contra el objetivo** (con su procedencia, que puede cambiar según el perímetro);
- **contra el corte anterior** (`views.evolution`), que es exacto, frente a `prev_chg`, que es una estimación
  dentro del propio corte.

La forma de la sección vale; el contenido es nuevo.

---

## 5. Las once reglas que tendrían que estar escritas en la capa

Hoy viven en *docstrings* y en ADRs. Son lo que un traductor no puede poder saltarse:

1. Chargeability es suma dividida por suma; los porcentajes no se promedian.
2. El objetivo efectivo es oficial → dinámico → sin objetivo, y `goal_source` viaja con la cifra.
3. El objetivo **oficial** solo existe en la raíz y en un servicio de profundidad 1 **sin filtros de detalle**
   (ADR-0050 §4 y `perimeter.scope_for`). Cualquier recorte usa el dinámico, marcado como estimación.
4. `absence_hrs` está fuera de la base de horas disponibles.
5. `mon_var_kusd` va contra el objetivo dinámico y solo se suma.
6. `prev_chg` y los repartos previos son estimaciones ponderadas; nunca se presentan como exactos.
7. El objetivo dinámico agregado también es una estimación (±0,07 pp de media, 0,19 pp como máximo).
8. Los `(directos)` no heredan el objetivo oficial de su servicio y no son un nodo navegable.
9. Una unidad que no se publica no se lista, no se alcanza por su ruta, y el error no la distingue de una
   inexistente.
10. Una tabla de una dimensión no aplica su propio filtro: es donde se elige esa dimensión (ADR-0050 §4).
11. `(sin dato)` es un valor consultable, no una fila a descartar.

---

## 6. Los siete huecos: lo que la capa actual no sabe expresar

Esto es el resultado útil del mapa. Cinco de los siete son campos nuevos, no traducciones.

**6.1 Un camino como valor de dimensión.** §3.2. `hierarchy` relaciona columnas; aquí la jerarquía es el valor.

**6.2 El alcance de una medida.** `goal` existe o no según **qué perímetro** se pida, y cambia de procedencia. La
capa actual tiene `row_type` (en qué tipo de fila vive una medida) pero nada que diga «esta medida es oficial solo
para estos perímetros y estimada para el resto».

**6.3 La procedencia pegada a la cifra.** `goal_source` tiene que llegar hasta la frase redactada. La capa sabe
declarar unidades y formas; no sabe declarar que un valor arrastra una etiqueta de origen que hay que decir.

**6.4 Estimaciones con error medido.** `prev_chg` es ±0,43 pp; el dinámico agregado, ±0,07 pp. Hoy eso está en el
*docstring* de la función. Hace falta un campo: aproximado sí/no, y cuánto.

**6.5 El segundo eje de tiempo.** `time:` está congelado a un cierre (`{fy: FY27, month: Sep, quarter: Q1}`) con una
nota de texto para cuando preguntan por otro. El cargable tiene **dos** ejes: el periodo dentro del corte (PTD/QTD)
y el corte mismo, y la evolución es moverse por el segundo. No hay campo para eso.

**6.6 `(sin dato)` como valor.** §3.1.

**6.7 La guarda de confidencialidad.** `no_source` dice «de eso no hay fuente». Lo que falta es «existe, y no se
puede nombrar», con un mensaje **indistinguible** del de lo inexistente. Y tiene que validarse al **compilar el
plan**, antes de tocar datos: no es algo que se pida por prompt.

---

## 7. Lo que se reaprovecha tal cual, y lo que no

**Tal cual** (nada que tocar): el esquema QPL (`v4/qpl/`), el compilador, el ejecutor, los constructores de salida,
el verificador, la caché, el estado conversacional, y `v4/translate/backends.py` —la llamada al modelo con esquema
JSON, con su *replay* para que CI no gaste ni dependa de la red—.

**Hay que escribirlo**: la capa, y el punto donde el resolutor de medidas apunta a `app/cargable/kpis.py` en vez de
a `app/engine/kpis.py` (`v4/compile/measures.py` lo tiene fijado al motor del otro producto).

**No se reaprovecha**: `entities` (clientes y alias), `lenses`, `leaders`, `industry_words` como lente,
`measure_kinds` con k$/k€, las `comparisons` contra plan, y los `named_sets` y `populations` financieros.

---

## 8. Si se decide hacerlo, este sería el orden

1. **La capa sin vocabulario**: dimensiones, medidas y las once reglas. Se puede validar contra el extracto real
   sin tocar ningún LLM.
2. **La prueba de deriva**, que es lo que mantiene el mapa cierto: cada columna del extracto clasificada como
   dimensión, medida o ignorada **con motivo**, y los KPIs declarados comparados con `app/cargable/kpis.py`. La otra
   capa ya tiene esa prueba (`test_semantic_layer.py`); sin ella, el YAML y el código divergen en una semana.
3. **Las guardas, antes del vocabulario**: alcance del objetivo (§6.2) y unidades ocultas (§6.7), validadas al
   compilar el plan. Si esto no está, no se enchufa el traductor.
4. **El léxico**, que es casi todo rescate: lo que `understand.py` ya reconoce.
5. **El traductor**, y solo entonces.

Nota sobre el paso 5: ese traductor nació llamando al CLI de Claude con `--json-schema`. La API hace eso hoy de
forma nativa —salidas estructuradas y `strict` en las herramientas—, así que sería una llamada directa en lugar de
un proceso aparte, con la misma garantía sobre la forma del plan.

Y una advertencia sobre el punto de partida: **ADR-0040** («capa semántica v2: definiciones de negocio gobernadas,
separadas del vocabulario, con versión y aprobación») está en `status: proposed`, y `backend/config/semantic/` no
existe. Lo que funciona es la v1: un fichero único donde conviven la definición del CCI% y los sinónimos. Si el
cargable arranca su capa ahora, puede nacer ya con la separación que ese ADR describe en vez de heredar la mezcla.

---

## 9. Cómo se comprueba que este mapa sigue siendo cierto

Todo lo de aquí sale de código leído, no de memoria. Las rutas, para releerlas:

- `backend/app/cargable/ingest.py` — columnas, aditividad, escalafones, separador del árbol
- `backend/app/cargable/kpis.py` — los KPIs y las estimaciones con su error
- `backend/app/cargable/views.py` — dimensiones, `(sin dato)`, `(directos)`, ocultas, sin gente
- `backend/app/cargable/perimeter.py` — el perímetro y el alcance del objetivo (ADR-0050)
- `backend/app/cargable/understand.py` + `ask.py` — el vocabulario que ya se reconoce
- `backend/config/semantic_layer.yaml` — el esqueleto de §2
- `backend/app/agents/consulta/v4/` — la maquinaria que se reaprovecha
- `knowledge/decisions/adr-0006…`, `adr-0038…`, `adr-0040…`, `adr-0050…`
