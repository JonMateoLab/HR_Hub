---
type: decision
title: "ADR-0059 Ask transversal del HR Hub: el modelo encamina, el motor calcula y el código escribe las cifras"
slug: adr-0059-ask-transversal-hr-hub
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, ask, agente, llm, hr-hub, capa-semantica, transversal]
---
# ADR-0059 Ask transversal del HR Hub: el modelo encamina, el motor calcula y el código escribe las cifras

> **Aprobado por Jon el 3/12/2026. Etapa 0 construida; de la 1 en adelante, nada.** El documento legible es
> `../../docs/design-cargable/02-ASK-TRANSVERSAL.md`; el prototipo visual estático está en
> `../product/wireframes/ask-global/index.html`. El estado de ejecución está al final.

## Contexto

El HR Hub tiene hoy **cinco Ask independientes** (`app/cargable/ask.py` y sus hermanos de `attrition`, `hcplan`,
`supply`, `talent`), deterministas y sin modelo: palabras clave → una vista → sus cifras formateadas. Cada uno
contesta de su área y de nada más. Lo que falta es una pregunta que atraviese áreas, que mantenga el hilo y que
redacte una conclusión ejecutiva.

En el mismo repositorio vive el **agente de consulta del portal financiero** (`app/agents/consulta/`, ~40 000
líneas, 76 ficheros de pruebas), montado solo sobre `app.api.main` (puerto 8000), cuyo frontend no está en esta
copia. Ya resolvió una vez el problema: traducir una pregunta a un plan tipado, ejecutarlo contra el motor y
verificar la respuesta. Es la referencia obligada, no el punto de partida.

El no negociable 2 (**el LLM nunca calcula cifras**) y el 6 (**ninguna cifra inventada**) mandan sobre el diseño.
El 5 (datos confidenciales; al LLM solo agregados) decide hasta dónde se puede llegar sin permiso.

## Decisión

### D-1. La forma: cuatro pasos, y el modelo no escribe dígitos

```
pregunta → [1 ENTENDER: el modelo emite un PlanHR tipado, solo ids del catálogo]
         → [2 EJECUTAR: el código llama a los endpoints existentes; cada cifra es un Hecho]
         → [3 REDACTAR: el modelo escribe prosa con HUECOS; el código los rellena con Hechos]
         → [4 VERIFICAR: todo número del texto es un Hecho, o no se publica]
```

El paso 3 es lo que convierte el no negociable 2 de promesa en **imposibilidad estructural**: el redactor está
obligado a emitir `{h1}`, `{h2}`…; es el renderizador quien sustituye. Un modelo que escriba un dígito falla la
verificación y su respuesta se descarta.

*Alternativa descartada:* darle las herramientas al modelo y verificar después (lo que hace hoy
`agents/consulta/agent.py`). Funciona, pero la garantía pasa a ser «lo hemos comprobado luego» en lugar de «no
podía». Para cifras que se citan en comité, gana la garantía fuerte.

### D-2. El plan es un esquema cerrado generado desde `hr_semantic`

`PlanHR`: intención, de 1 a 4 pasos (área, métricas, desglose, filtros, periodo, referencia a un paso anterior) y
un cruce opcional. **Todo valor posible es un enum del catálogo.** Un área, una métrica o un cruce inventados son
un error de validación (pydantic, `extra="forbid"`), no una respuesta equivocada. Como mucho **una** reparación
con los hallazgos, como ya hace `v4/translate/backends.py::Translator.translate`.

### D-3. El cruce entre áreas es narrativo, nunca aritmético

Un cruce solo se permite sobre un par declarado en el catálogo, y en v1 solo en forma **narrativa**: las dos
cifras una al lado de la otra, cada una con su fuente y su corte; se puede decir que coinciden, **no se puede
dividir una entre otra**. Un cruce aritmético exige una métrica derivada declarada con definición y dueño
funcional, y **hoy no existe ninguna**.

Motivo: las cuatro áreas vivas traen cuatro árboles de organización incompatibles
(`Org Unit Level 3-7` / `Org. Unit Level 01-03` / `SUP.ORG1-3` / `Org 2-5`), dos escalafones que no encajan
(Attrition funde SMD y MD en «Accenture Leadership»; Talent no tiene grupo, solo nivel fino), cuatro relojes
distintos, y **dos homónimos**: plantilla (HC Plan `end` / Attrition `hc_end` / Chargeability `fte`) y rotación
(HC Plan `attr_rate`, salidas ÷ media de FTE, frente a Attrition `total_rate_12m`, bajas ÷ plantilla activa media).
El detalle está en `../../docs/design-cargable/02-ASK-TRANSVERSAL.md` §2.4.

### D-4. La capa semántica es el contrato, y le faltan cinco campos

`backend/config/hr_semantic/<área>/` se conserva tal cual y se extiende:

| Campo nuevo | Para qué |
|---|---|
| **Enlace métrica → llamada** | Hoy `engine: chg` nombra un campo interno, no una petición. Falta ruta, parámetros y campo de la respuesta. Es el hueco mayor |
| **Declaración del corte** | De qué petición y de qué campo sale el `as_of` de cada área y con qué grano, para citarlo sin inventarlo |
| **Tabla de cruces válidos** | Qué pares de dimensiones son unibles, con su aviso. Sin ella el agente cruzaría lo que no debe |
| **Marca de homónimos** | Que plantilla y rotación son **homónimos, no sinónimos**, y hay que decir cuál se usó |
| **Ruta de reenvío** y `min_base` | `no_source` pasa de texto a `route_to: <área>`; la materialidad («solo desde 50 FTE») pasa de prosa a campo que el ejecutor impone |

Y la auditoría del catálogo debe fallar si a un área le falta cualquiera de los cinco, igual que hoy falla con una
referencia rota. El vocabulario, hoy no servido por `GET /api/semantic/hr/{área}`, pasa a servirse: es lo que
desambigua una palabra que pertenece a dos áreas.

### D-5. Supply & Demand queda fuera de alcance

No tiene carpeta en `hr_semantic` y el área está parada a propósito. El agente responderá que está en
construcción y sin datos publicados. Entra cuando se reanude y tenga diccionario.

### D-6. La capa de proveedor sube a `app/llm/`

`v4/translate/backends.py` **resuelve la forma pero no la cobertura**: la clase base, el `complete()`, la
`version` en las claves de caché y el ciclo de reparación son correctos, y `ReplayTranslator` /
`RecordingTranslator` ya son el proveedor simulado y su grabador. Pero el único proveedor vivo lanza el CLI
`claude` como proceso hijo (exige la herramienta instalada y con sesión, y arrastra sus rarezas: los reintentos
por «Not logged in» y los cerrojos de concurrencia de `v2/llm.py`), Azure es solo interfaz sin transporte, y no
hay proveedor HTTP de Anthropic, ni corporativo de Microsoft, ni local.

Se sube a `app/llm/` como **única puerta a cualquier modelo** del backend, con `replay` (por defecto),
`claude-cli`, `anthropic-http`, `azure-openai` y `openai-compatible`, un solo `config/llm.yaml` y un campo
`estructurada: nativa | parseada` porque la salida estructurada es desigual en modelos locales. El resto del
sistema no nombra nunca un proveedor.

### D-7. Qué se reutiliza, qué se adapta y qué se descarta

| | Qué |
|---|---|
| **Tal cual** | `cargable/kit.py::result` (el sobre que la pantalla ya pinta), `AskPage.tsx` y sus piezas, los endpoints de las cuatro áreas **como herramientas** (no se recalcula nada), `hr_semantic/catalog.py`, la fontanería de `v2/llm.py` (motivos cerrados, reintento de auth, cerrojos de concurrencia, aislamiento, tope de gasto, Windows), `ReplayTranslator` / `RecordingTranslator`, la forma de `consulta/store.py` |
| **Adaptado** | La capa de proveedor (D-6); la **idea** del plan tipado de `v4/qpl/schema.py` con un esquema nuevo y pequeño; cuatro o cinco comprobaciones de `v4/verify/checks.py`; el patrón de `v4/meta/sources.py` (cada fuente llama a la función que llama la pantalla; sin dato → «no medido»); el vallado de `agents/consulta/server.py` (datos marcados como datos, solo agregados, 200 filas, unidad en cada valor) servido en proceso |
| **Descartado** | `agents/consulta/agent.py` como forma de ejecutar (un proceso del CLI y un servidor MCP por pregunta; ata el hub a la herramienta de escritorio y no funciona en la copia congelada); todo el camino v2 (`v2/pipeline.py`, `v2/semcheck.py`: juzgaba prosa con regex, ya superado por ADR-0041); `v4/resolve/` (~4 000 líneas afinadas a entidades de Book1); `config/semantic_layer.yaml` y `agents/consulta/semantic.py`; `consulta/runner.py` y `api/routers/consulta.py` (sirven a la otra aplicación) |

### D-8. El contexto entre turnos, y de dónde salen las cifras de un seguimiento

Estado por usuario con el último plan, el foco (área + filtros + periodo) y los hechos del turno anterior con sus
ids. Un seguimiento se intenta primero como **parche determinista** sobre el plan anterior («¿y por país?» = cambiar
el desglose, sin modelo) y solo va al modelo si el parche no encaja. Regla heredada de `agent.py` y conservada
literalmente: **la respuesta anterior sirve para entender a qué te refieres, nunca como fuente de cifras**; los
hechos se vuelven a pedir.

### D-9. Fuente, corte y límites se construyen por código, siempre

Bloque fijo de tres líneas, nunca plegado, generado desde los hechos usados: **Fuentes** (una línea por área, con
su fichero de `rules.yaml::source.file` y la petición), **Corte** (una línea por área con su fecha y su grano —dos
áreas son siempre dos fechas, y se ven a la vez—) y **Límites** (reglas que aplicaron, estimaciones, materialidad
no alcanzada, unidades ocultas dentro de los totales, y «sin fuente» para lo que ninguna área tiene). El modelo no
escribe este bloque.

### D-10. Convive con el Ask actual, por decisión explícita

No se toca ni se retira ningún `ask.py` ni la pantalla. Cada Ask de área sigue siendo la respuesta determinista de
su área y pasa a ser además el **respaldo cuando no hay modelo**. El agente nuevo es el único que encamina *entre*
áreas. Los dos leen el mismo catálogo.

## Lo que esto cuesta en la regla de «un sitio para cada cosa»

Queda **una duplicidad conocida y aceptada**: hay dos encaminadores de pregunta — las palabras clave de `ask.py` y
el plan del modelo. No hay duplicidad de **cálculo** (el agente no calcula: llama a los mismos endpoints que la
pantalla), ni de **definición** (ambos leen `hr_semantic`), ni de **presentación** (ambos emiten `kit.result`).
Se acepta porque Jon pidió explícitamente que el Ask actual no se toque, y se revisa cuando el agente nuevo esté
medido (etapa 3 del plan).

## Etapas y puertas

| Etapa | Qué | Puerta |
|---|---|---|
| **0** Contrato | Los cinco campos de D-4; servir el catálogo entero; Supply fuera | La auditoría falla si a un área le falta uno, y una prueba recorre **toda** métrica, llama al endpoint declarado y encuentra el campo |
| **1** Ejecutor | `PlanHR`, ejecutor, Hecho, bloque de fuentes, sobre de respuesta. Planes escritos a mano | ~20 planes a mano cuya **cada cifra coincide con la de la pantalla**, y el bloque de corte da las fechas correctas. Cero modelos |
| **2** Primera versión | Datos sintéticos + `replay` + los dos encargos al modelo + verificador + `POST /api/hub/ask` y el panel, tras un interruptor apagado | 30 preguntas (10 de un área, 10 de seguimiento, 10 de cruce **de las que 5 deben rechazarse**) de punta a punta; toda cifra traza a un hecho; **ninguna cifra que no sea un hecho**; en CI **sin modelo y sin red** |
| **3** Modelo real, datos sintéticos | Proveedor `claude-cli` y luego el aprobado. Medir plan válido a la primera, reparaciones, fallos, tiempo y coste | ≥90 % de planes válidos con una reparación; p95 < ~15 s; y **cero** cifras no-hecho publicadas (no el 90 %) |
| **4** Datos reales | Solo con el sí del data owner. Solo agregados, tope de hechos enviados | La puerta de la 3 aguanta con dato real y las cifras reconcilian con las pantallas |
| **5** Cruces firmados | Solo los que firmen los dueños funcionales; cada uno con definición, dueño y prueba | Todo cruce publicado tiene dueño en el catálogo; uno sin firmar se rechaza diciendo por qué |

Una etapa no empieza con la puerta de la anterior en rojo. **Si el permiso del data owner es «no», esto se queda en
la etapa 2 y no es un fracaso**: es el punto de parada que el diseño contempla.

## Consecuencias

- **Nada se implementa hasta que Jon apruebe.** Este ADR nace `proposed`.
- **Permisos antes que código a partir de la etapa 4**: data owner de SPP (el que bloquea), privacidad de datos de
  empleado, quien gobierne el acceso a IA (recurso de Azure OpenAI en el tenant, West Europe), y los dueños
  funcionales de cada área — estos últimos no por el modelo sino para **firmar qué cruces valen**.
- **Coste**: dos llamadas por pregunta; según lo medido en este mismo repositorio (`v4/translate/backends.py`,
  0,018-0,024 USD en caliente, topes de 0,10-0,25), del orden de céntimos por pregunta y pocas decenas de dólares
  al mes con uso de equipo pequeño. El coste no decide; el permiso sí.
- **Methodology**: a partir de la etapa 0, ampliar el catálogo toca definiciones y límites de área, así que cada
  cambio arrastra su entrada en `frontend/src/lib/methodology.ts` y la fecha `reviewed`, por la regla de
  mantenimiento de `CLAUDE.md`.
- **Duplicidad de encaminadores** aceptada y con fecha de revisión (etapa 3), arriba.
- **Supply & Demand** sigue fuera mientras esté en pausa, y el agente lo dice en vez de callarlo.
- El prototipo visual estático (`../product/wireframes/ask-global/index.html`) es lo único construido en este
  encargo y **no toca ninguna pantalla viva**.

## Estado de ejecución

**Etapa 0 — hecha (3/12/2026).** El contrato de D-4 está escrito y probado; no hay ni una línea de agente.

| Qué | Dónde |
|---|---|
| Enlace métrica → llamada | `api: {query, field, at?, with?}` en los cuatro `metrics.yaml`, y un **`queries.yaml` nuevo por área** con la ruta, los parámetros (con `example`) y dónde viven las cifras en la respuesta (`returns: {object\|rows, under?}`) |
| Declaración del corte | `as_of: {query, field, grain, text}` en cada `queries.yaml` |
| Tabla de cruces y homónimos | **`config/hr_semantic/crosswalk.yaml`**, un solo fichero para todo lo transversal |
| Ruta de reenvío y materialidad | `route_to` en cada `no_source`; bloque `materiality` en cada `rules.yaml` |
| Validación | `catalog._validate_contract` (por área) y `catalog.crosswalk()` (entre áreas): un contrato incompleto **para el arranque**, nunca una pregunta |
| Se sirve entero | `GET /api/semantic/hr/<área>` añade `queries`, `as_of`, `served_metrics` y `vocabulary`; `GET /api/semantic/hr` añade el contrato transversal |
| Puerta | `tests/hr_semantic/test_queries_bind.py` (toda métrica llega a su campo llamando al endpoint sobre datos sintéticos) y `test_crosswalk.py` (el crosswalk contra las constantes de los motores). 61 pruebas en verde, sin modelo, sin red y sin datos reales |

**Dos cosas que encontró la prueba puerta y que el diseño no había visto:**

1. En HC Plan las cifras **no están en la fila**, sino bajo `cur` dentro de ella (`prior` es el año anterior al lado).
   De ahí el `under` de `returns`. Un enlace escrito «a ojo» habría apuntado a la nada.
2. HC Plan y Talent Acquisition usan **los mismos nombres internos de columna** (`l1`, `l2`, `l3`) para campos de
   origen **distintos** (`Org. Unit Level 01-03` frente a `SUP.ORG1-3`). Un cruce entre esas dos parecería
   trivialmente correcto en el código y sería falso en el dato. Queda escrito en `crosswalk.yaml` (`org_trees.trap`)
   y lo fija una prueba.

**Un hallazgo del escalafón que mejora el diseño:** Chargeability y Attrition usan **exactamente** los mismos seis
grupos de nivel (`ingest.LEVEL_ORDER == attrition.engine.LEVELS`), así que ese cruce no necesita equivalencia
ninguna; solo HC Plan la necesita (parte «Accenture Leadership» en SMD + MD y añade un «NA» que queda fuera). El
documento de diseño decía «a grueso con avisos»: es más preciso que eso, y está declarado y probado.

**Pendiente, dicho y no resuelto por cuenta propia:** la regla de mantenimiento de `CLAUDE.md` pide escribir en
`frontend/src/lib/methodology.ts` todo cambio que toque un umbral o un límite. Aquí los umbrales de materialidad
se han **transcrito** desde el código al contrato, sin cambiar ningún comportamiento ni nada de lo que la página
ya muestra (`MethodologyPage` pinta `rules.rules`, que no se ha tocado). Añadirlos a la página es un cambio de
producto, y la sesión principal está congelando el portal en estos momentos: se deja para la etapa 1, con la
fecha `reviewed` movida entonces.

---

**Etapa 1 — hecha (4/12/2026).** El ejecutor determinista está construido y se mueve con planes escritos a mano.
**Sigue sin haber ni un modelo, ni una llamada de red, ni un dato real.**

| Qué | Dónde |
|---|---|
| El esquema del plan | `app/hub_agent/plan.py`: pydantic `extra="forbid"`, `frozen=True`. Un plan **no tiene dónde poner un número**: intención, pasos (área, métricas, desglose, filtros, periodo, `ref`) y cruce, todo identificadores del catálogo |
| El modelo de Hecho | `app/hub_agent/facts.py`: valor, unidad, área, métrica, fila, petición, parámetros y corte. `display` se deriva de la **unidad que declara el catálogo**, nunca del valor |
| El ejecutor | `app/hub_agent/execute.py`: elige la consulta desde `api`, construye los parámetros desde los filtros declarados, llama y lee el campo. No suma, no promedia, no convierte y no busca una segunda ruta si la declarada falla |
| Fuentes, corte y límites | `app/hub_agent/sources.py`: cada línea de «límites» está porque **algo de este turno** la puso (una negativa del motor, una cifra marcada como reparto, una fila bajo la base mínima, el aviso de un cruce) |
| El sobre | `app/hub_agent/answer.py`: el sobre que ya pinta el portal, más los hechos y el bloque. Y `fill()`, la sustitución de huecos: **una prosa con un dígito no se publica** |
| Puerta | `tests/hub_agent/test_execute.py`: **26 planes a mano**, y para cada uno la petición de la pantalla escrita A MANO en el test. Las dos rutas son independientes a propósito. `test_plan.py` cubre las negativas. 79 pruebas en verde |

**Dos cosas que encontró la puerta de la etapa 1, las dos de fondo:**

1. **Ninguna consulta de Chargeability aceptaba filtros.** La etapa 0 había enlazado las métricas de cabecera a
   `/api/cargable/summary`, que solo toma periodo. Con eso el agente no podía responder «¿cómo va España?» en
   absoluto: tendría que haber pedido el total y recortarlo él, que es exactamente lo que no debe hacer. Las
   métricas de cabecera pasan a `/api/cargable/report`, **que es lo que llama la pantalla Summary**, y el caso
   `cg-state` del test las contrasta contra `summary` para comprobar que sin filtros siguen coincidiendo.
2. **`forbidden` no es una lista de parejas de áreas prohibidas, y tratarlo así se contradecía con sus propias
   palabras.** Cada negativa termina ofreciendo «te doy las dos cifras por separado», y con la prohibición por
   pareja **cinco de las seis parejas del cruce declarado `by-country` quedaban inservibles**. Ahora cada negativa
   nombra las **métricas** de las dos caras del cálculo que no vale: la plantilla de HC Plan junto a la de
   Attrition es una lectura legítima; **las dos tasas de rotación** siguen siendo la pregunta que se rechaza.

**Decisiones nuevas de esta etapa:**

- **D-11. Un filtro lleva UN valor por dimensión, no una lista** (el §3.2 del diseño decía lista). Toda consulta
  declarada admite un valor por parámetro, así que una lista serían varias peticiones disfrazadas de una lectura.
  Varios valores son varios pasos.
- **D-12. Un desglose lee OTRA consulta, y el ejecutor comprueba en vez de suponer.** `by_dimension` devuelve los
  mismos campos de fila que `report`, pero el catálogo no lo promete: el campo se busca en la primera fila y una
  métrica que no está se rechaza **por su nombre**, nunca vuelve vacía.
- **D-13. Un parámetro obligatorio que nadie ha rellenado es un error de plan, no un valor por defecto.** La única
  excepción está declarada, no inventada: el corte se lee con el `example` que escribe el propio contrato, porque
  qué periodo pidas no cambia qué corte contesta.

**Límite conocido, dicho y no tapado:** Attrition y Talent Acquisition **no declaran ninguna consulta desglosada**
(sus tablas viven dentro de la respuesta principal, en otro sitio del objeto). Un plan que pida «attrition por
país» se rechaza con su razón —«ninguna petición de esa área lo devuelve, y yo no agrupo cifras»— en vez de
devolver nada. Declararlas es trabajo de la etapa 2.

**Sigue pendiente, igual que en la etapa 0:** `frontend/src/lib/methodology.ts` no se ha tocado. El portal sigue
congelándose en la sesión principal y nada de esta etapa cambia una cifra ni una pantalla.


## Up

[[00-decisions-MOC]]
