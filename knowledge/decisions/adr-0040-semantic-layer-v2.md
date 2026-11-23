---
type: decision
title: "ADR-0040 Capa semántica v2: definiciones de negocio gobernadas, separadas del vocabulario de Consulta, con versión, aprobación y diccionario de métricas"
slug: adr-0040-semantic-layer-v2
status: proposed
last_updated: 2026-10-30
tags: [decision, architecture, semantic, governance]
---

# ADR-0040 Capa semántica v2: definiciones de negocio gobernadas, separadas del vocabulario de Consulta, con versión, aprobación y diccionario de métricas

## Contexto
- **Hoy hay un solo fichero para dos cosas que cambian a ritmos distintos.** `backend/config/semantic_layer.yaml` (947 líneas) mezcla:
  - **definiciones de negocio**: medidas, KPIs, unidades, aditividad, tipo de fila, variantes B/(W), conjuntos con nombre y comparaciones;
  - **vocabulario de Consulta**: sinónimos, alias de cliente, palabras de industria, glosario, ambigüedades y señales del léxico.

  Las definiciones de negocio cambian pocas veces y debería aprobarlas el controller. El vocabulario crece con cada pregunta real. Cada frase nueva que añade v3 es hoy un cambio en el mismo fichero que define el CCI%.
- **El registro de cada métrica está incompleto.** Un KPI tiene clave, unidad y una fórmula en texto libre. No declara:
  - el grano ni la aditividad por dimensión y por tiempo;
  - qué sentido es «mejor»;
  - su regla de significancia, que hoy vive en `params.yaml`, `kpis.py` y el código de cada lente;
  - el formato de presentación, el dueño, la versión ni el linaje hasta las columnas de Book1.

  La fórmula escrita y la de `engine/kpis.py` solo coinciden por disciplina. El test de deriva compara las claves, no la aritmética.
- **No hay versión ni aprobación.** `catalog_version()` es el hash del fichero (`v3/cache/store.py:63`): cambia igual con un sinónimo que con una fórmula. Nadie registra quién aprobó una definición. La caché de respuestas de v3 no lleva la versión del catálogo en su clave (§4.6 de 18), así que un cambio de fórmula podría servir una respuesta antigua.
- **Las jerarquías y las entidades están repartidas.**
  - Sub-CG → Sub-Ind → cliente, Segment → MM-Cluster y bloque → Sub-Ind viven en parte en `hierarchy` de las dimensiones, en parte en `config/views/*.yaml` y `lenses.yaml`, y en parte en código: `catalog_v3.block_sub_inds`, `app/parallel.py`, `lenses/*.py` y `diagnostico/owners.py`.
  - El maestro de clientes (alias, Top Client, Diamond…) se reconstruye en cada módulo. `client_alias_index` lo usan v2, v3, las lentes, Missing Rev y el borrador de cierre, cada uno con su propia lectura de las clasificaciones.
- **El tiempo está fijado a mano.** `time.loaded: {fy: FY27, month: Sep, quarter: Q1}` está escrito en el YAML.
  - Las vistas MTD/QTD del SG filtran `Month ≠ 0` y `Quarter = Q1` (K-014). Con un solo mes eso es MTD, pero con dos meses cargados dejaría de serlo.
  - El backlog y el Missing Rev son saldos (no se suman entre meses), y nada lo declara.
  - El segundo mes (K-077) romperá esto si no se diseña antes.
- **El riesgo RV-4 de 18-CONSULTA-V3 se está cumpliendo:** el catálogo es el cuello de botella de v3 («cada capacidad es YAML»), y tres agentes (P3, P4, P5) lo están editando a la vez.
- **El usuario aceptó mejorar la capa semántica** (2026-10-30), con prioridad en acertar antes que en el coste (ADR-0038). Además, quiere enseñar en el portal cómo se calcula cada cifra.

## Decisión
1. **Una capa semántica propia, en YAML versionado en git y en dos partes, con un único cargador tipado.**
   - Las definiciones de negocio van en `backend/config/semantic/business/*.yaml`: medidas, métricas, comparaciones, dimensiones, jerarquías, conjuntos, ejes, poblaciones, tiempo, entidades, cobertura y reglas.
   - El vocabulario de Consulta va en `backend/config/semantic/vocabulary/*.yaml`: sinónimos, alias, palabras de industria, glosario, ambigüedades, léxico, textos de «Sin fuente» y valores observados.
   - Ambas partes se cargan en un único `SemanticCatalog` (pydantic, `extra="forbid"`) que valida todas las referencias cruzadas al arrancar.
   - El vocabulario solo puede referenciar ids de negocio, nunca definir una fórmula, una unidad ni un conjunto.
2. **Registro completo por métrica.** Cada métrica declara:
   - la definición de negocio, la fórmula en el mini-lenguaje ya existente (`app/semantic/expr.py`, ampliado con `ifzero` y `na`) y el grano (tipo de fila, sumas del grupo);
   - la aditividad por dimensión y por tiempo (flujo que se suma frente a saldo que toma el último);
   - qué sentido es mejor y la regla de significancia, que referencia los ids de `params.yaml` sin copiar sus números;
   - el formato, la unidad, la familia y la variante (estándar u Operations);
   - el estado (aprobada, provisional, supuesto), el dueño, la versión desde la que existe y el linaje a columnas de Book1, a K-ids y a hojas del PRD.

   **La fórmula del catálogo se ejecuta en un test contra `engine/kpis.py`** con miles de vectores de sumas aleatorias: la documentación y el código no pueden divergir. `kpis.py` sigue siendo el único punto de cálculo de cada cifra mostrada (CLAUDE.md, convención).
3. **Versión y aprobación.**
   - El negocio lleva versión semántica: MAJOR si cambia lo que significa una cifra, MINOR si se añade algo, PATCH si solo cambia texto.
   - Cada versión tiene una entrada en `semantic/approvals.yaml`, de solo añadir, con: hash del contenido, quién la propone, **quién la aprueba (el controller SPP)**, fecha, canal, cambios e informe de impacto en cifras.
   - `make verify` falla si el hash de `business/` no tiene entrada.
   - La promoción y el despliegue exigen que la versión esté en estado `approved`. Con una versión `pending`, el portal lo muestra («Definiciones v1.1 · pendiente de aprobación»).
   - La versión del catálogo es compuesta: `<semver>+<hash de negocio>.<hash de vocabulario>`. Viaja:
     - en las claves T0 y T1 (completa);
     - en la caché de respuestas (la parte de negocio);
     - en cada turno, cada traza y cada respuesta de la API;
     - y, en una fase posterior, en la hoja «Ficha» del export.
4. **Los umbrales siguen en ADR-0027.** `params.yaml`, `alerts.yaml` y `signals.yaml` con sus overrides auditados siguen siendo la única fuente de umbrales. El catálogo los referencia por id y nunca lleva un número de umbral (hay un test que lo comprueba). Guardar un override cambia `config_version()`, no la versión del catálogo; las respuestas registran las dos.
5. **Tests por métrica.**
   - La reconciliación se agrega por métrica: cada métrica declara sus hojas del PRD y debe cumplir ≥ 98 % en cada una, o tener un hueco documentado con su K-id.
   - Cada carga comprueba los invariantes del ledger que el catálogo declara (K-050, K-051, K-052, K-057).
   - Un test de deriva salta si Book1 cambia de columnas: una columna de linaje que falta deja esa métrica en «Sin fuente», nunca en cero.
6. **Jerarquías, relaciones y maestro de entidades formales.**
   - `business/hierarchies.yaml` declara tres tipos de jerarquía:
     - estrictas, con dependencia funcional medida y excepciones toleradas (K-057);
     - rutas de navegación de lentes, donde los totales salen de filas (K-058);
     - relaciones alternativas (bloque frente a Portfolio, D6).
   - Los miembros de los bloques se siguen leyendo de `views/responsable-*.yaml`, como hoy (D6): el catálogo nombra la fuente, no copia los Sub-Ind.
   - El **maestro de clientes** se construye una vez por carga, en la ingesta, desde Book1:
     - id, nombre canónico y variantes, padre (L2 y customers), alias (curados por id y automáticos) y clasificaciones (Sub-CG, Top Client, Client Classification, Segment, G Bucket, designaciones, bloques), con la regla de la clasificación dominante;
     - se guarda junto al fact (`entity_client`, `entity_alias`);
     - se expone por `FinancialsRepository.entities()` (no negociable 7).
7. **Semántica de tiempo.**
   - `business/time.yaml` declara el año fiscal de Accenture (septiembre a agosto, Q1 = Sep-Nov), los granos MTD, QTD y YTD como predicados sobre las columnas Month y Quarter relativos al mes de cierre de la carga, y la agregación temporal de cada medida (flujo o saldo).
   - La ingesta detecta el **perfil temporal** de cada carga: acumulada con filas por mes, mensual o foto YTD. Si no lo puede probar, lo deja como desconocido, y entonces MTD y QTD responden «Sin fuente» en vez de adivinar.
   - Con una sola carga de un solo mes, el resultado es idéntico al de hoy (es la prueba de paridad).
8. **Expuesta como producto (ADR-0039).**
   - Un API de solo lectura: `/api/semantic/catalog`, `/metrics/{id}`, `/hierarchies`, `/time`, `/entities` y `/versions`.
   - Herramientas MCP con el mismo contrato pydantic.
   - Una página del portal, «Diccionario de métricas» (`/diccionario`), generada del catálogo. Por métrica muestra:
     - la definición, la fórmula legible y la unidad;
     - el linaje a Book1 y las hojas del PRD;
     - el porcentaje de reconciliación de esa métrica;
     - el estado de aprobación;
     - la regla de significancia con su valor vigente;
     - un ejemplo calculado por el motor sobre la carga actual, con procedencia.
   - Ninguna respuesta del API de catálogo lleva filas de Book1; los ejemplos son agregados del motor.
9. **Migración sin cambio de cifras.**
   - Un proyector reconstruye, desde los ficheros nuevos, el diccionario exacto que hoy da `semantic_layer.yaml`, con el mismo orden de claves y listas. `load_semantic_layer()`, `load_layer()` y `load_v3_sections()` pasan a leer del proyector detrás de un flag.
   - Durante la transición, `semantic_layer.yaml` se genera y no se edita; se retira cuando v3 llegue a R3.
   - La puerta es que estas salidas sean idénticas byte a byte:
     - el hash del export PRD;
     - la reconciliación (99,25 %);
     - los JSON de las cinco lentes;
     - el prompt de vocabulario de v2;
     - el `lexicon_hash` de v3;
     - las respuestas deterministas de v2 y v3.
   - **La fase 1 empieza después de fusionar las ramas `v3-p3`, `v3-p4`, `v3-p5` y `v3-fix1`**, que están editando código que lee el catálogo.

**Diseño construible:** [`docs/design/19-SEMANTIC-LAYER-V2.md`](../../docs/design/19-SEMANTIC-LAYER-V2.md). Contiene los esquemas pydantic, los ejemplos con métricas reales, el orden de la migración y sus pruebas, el flujo de aprobación, el tiempo, el maestro de entidades, los contratos de API, MCP y página, las fases con esfuerzo y las decisiones abiertas.

## Alternativas
| Opción | Qué daría | Por qué no ahora |
|---|---|---|
| **dbt Semantic Layer / MetricFlow** | Estándar de facto para definir métricas (semantic models, entities, measures, metrics simple/ratio/derived), con SQL generado y un ecosistema de consumidores | Exige un proyecto dbt y uno de sus warehouses soportados; nuestro almacén local es SQLite (ADR-0024) y el destino es Postgres dentro del tenant. No expresa nuestras guardas: k$ frente a k€ como error de compilación, ámbito por tipo de fila (K-060), coincidencia raw como las dinámicas de Excel (ADR-0012), `ZERO_EPS` (ADR-0014), `IF(den=0,0)` frente a #DIV/0! ni variantes B/(W) por hoja (ADR-0003). Habría que reimplementarlas fuera de MetricFlow, y con ellas la puerta de reconciliación. La API cloud del Semantic Layer es un servicio de dbt Labs fuera del tenant (no negociable 5) |
| **Cube (semantic layer + API)** | Modelo de cubos en YAML/JS, API SQL, REST y GraphQL, caché y pre-agregaciones; consumible desde BI y LLM | Es otro servicio (Node) que desplegar, asegurar y aprobar con el data owner, justo lo que ADR-0039 evita: un borde de red más para un dominio único y casi de solo lectura. Las cifras se calcularían fuera de `kpis.py` (se rompe «un punto de cálculo por cifra») y sus pre-agregaciones serían otra caché que invalidar por carga |
| **Modelo semántico de Power BI / Fabric** | Lo que el negocio ya conoce, con DAX, RLS y consumo directo desde Excel y Power BI | Las medidas en DAX serían un segundo motor que reconciliar contra el nuestro y contra el PRD; necesita capacidad Fabric y llevar los datos allí (aprobación del data owner, región, private endpoints); el LLM no puede validar un plan contra DAX como valida QPL contra el catálogo. Encaja como **consumidor** futuro, no como fuente de verdad |
| Seguir con un solo `semantic_layer.yaml` y añadir campos | Cero migración | Mantiene el acoplamiento que hoy bloquea a tres agentes en paralelo; no separa quién aprueba qué; el hash del fichero sigue mezclando sinónimos con fórmulas |
| Definiciones en base de datos editables desde `/config` | Edición por negocio sin git | ADR-0027 excluye a propósito fórmulas, unidades y mapeos del panel; una fórmula debe pasar tests y reconciliación antes de existir, y eso es un cambio de código revisado, no un formulario |

**Recomendación:** construir la capa propia, pero **con forma exportable**. Los conceptos del esquema se alinean con los de MetricFlow y Cube (semantic model, entity, dimension, measure, metric simple/ratio/derived, time grain). Así, un exportador (`python -m app.semantic.export --format metricflow|cube`) puede generar sus ficheros desde el catálogo el día que haga falta, sin rediseñar. El catálogo sigue siendo la fuente; un producto externo sería un consumidor.

**Disparadores para revisar esta decisión** (cualquiera exige un ADR nuevo):
1. **Otra herramienta de Accenture consume las mismas definiciones** más allá de nuestro API y MCP; por ejemplo, un informe Power BI del cierre SPP o el agente SQL de n8n. Se evalúa primero el exportador y, si no basta, un modelo semántico compartido.
2. **La migración a Azure (M0–M2)** si el tenant de destino adopta Fabric o un warehouse soportado por MetricFlow para el reporting de gestión, o si ADR-0020 se resuelve hacia un almacén donde MetricFlow o Cube funcionen sin un servicio extra.
3. **Una segunda fuente además de Book1** (MME pipeline, RR. HH. o CoPQ, K-079) que exija joins entre modelos semánticos, que es donde un producto estándar empieza a ahorrar trabajo.

## Consecuencias
- **Más fácil:**
  - El vocabulario de Consulta crece sin tocar definiciones aprobadas, y varios agentes pueden trabajar en paralelo sobre ficheros distintos.
  - El controller ve y aprueba exactamente qué cambió y cuánto mueve cada cifra.
  - Cada respuesta dice con qué versión de las definiciones se calculó.
  - El segundo mes de datos tiene semántica declarada antes de llegar.
  - El diccionario de métricas es un escaparate que ningún producto estándar da gratis: cada cifra, con su fórmula, su linaje hasta Book1 y su reconciliación contra el PRD.
- **Más difícil:**
  - Son más ficheros y un proyector de compatibilidad que mantener durante la transición.
  - La aprobación añade un paso humano a cada cambio de negocio. Se mitiga con el estado `pending`, que no bloquea el desarrollo local, y con el informe de impacto generado.
  - La caché T0/T1 se vacía una vez al cambiar el cálculo de `catalog_version`.
  - La hoja «Ficha» del export cambia una vez, a propósito, con un golden nuevo.
- **Riesgos:**
  - El formato del Book1 de octubre puede no ser ninguno de los tres perfiles previstos. Se mitiga fallando de forma cerrada: perfil desconocido, y MTD y QTD en «Sin fuente».
  - El controller puede no tener tiempo de aprobar. Entonces la v1.0.0 se aprueba en una sesión única con el diccionario delante.

## Evidencias
- `backend/config/semantic_layer.yaml` (secciones v2 y v3), `backend/app/semantic/{layer,compiler,catalog_v3,expr}.py`, `backend/app/agents/consulta/semantic.py`, `backend/app/agents/consulta/v4/qpl/catalog.py`, `backend/app/agents/consulta/v4/resolve/lexicon.py`, `backend/app/agents/consulta/v4/cache/store.py:63` (`catalog_version`) y `backend/app/engine/kpis.py`.
- `backend/config/views/sg-mtd.yaml` (`Month` excluye vacío y 0) y `sg-qtd.yaml` (`Quarter = Q1`); K-003 y K-014 (un solo mes cargado).
- `docs/design/18-CONSULTA-V3-DESIGN.md` §3.2, §4.6 y §14.2 RV-4; ADR-0024, ADR-0027, ADR-0038 y ADR-0039; ledger K-012, K-013, K-030, K-050…K-061, K-074, K-077, K-078 y K-079.
- Petición del usuario, 2026-10-30 (alcance A1–A4 y B5–B8).

## Up

[[00-decisions-MOC]]
