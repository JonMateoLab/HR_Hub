# Workforce Intelligence · Chargeability Monitor — diagnóstico y plan

Revisión del 23/11/2026 sobre lo recibido en `Forja HR`: `Cargable/`, `platform-20261117/` y la PPT
*Chargeability Monitor: el cargable sin Excel manual*. Todo verificado en local sobre el corte del **15/11/2026**.

---

## 0. El hallazgo que cambia el encuadre

**`Cargable` y `platform-20261117` no son dos assets: son el mismo repositorio.**

De 1.066 ficheros de `Cargable`, **877 son idénticos byte a byte** a los de `platform`. De los 128 que difieren, **94 lo
hacen solo por una anonimización** (un nombre propio sustituido por «controller»). `Cargable` contiene el backend de
`platform` **entero**, incluido el pipeline de consulta `agents/consulta/v4` (89 ficheros, ~1,4 MB), el módulo `panel/`
de vistas guardadas, `inbox/`, `lenses/` y `users/`.

Lo que `Cargable` **añade** son 61 ficheros: el módulo `backend/app/cargable/` (15 ficheros), su configuración, sus
tests y un frontend nuevo que sustituye al de `platform`. El único cambio funcional en el backend heredado es un port a
Windows (`agents/consulta/v2/llm.py`: `msvcrt` en vez de `fcntl`).

**Consecuencia práctica:** la pregunta no es «¿qué copiamos de `platform`?», sino «¿qué parte del código que ya
tenemos encendemos?». Casi todo el inventario de `platform` ya está en el disco; lo que falta es cablearlo al dominio de
cargabilidad y darle frontend.

---

## 1. Qué hay realmente en cada pieza

### `Cargable/` — no es una maqueta, es un producto que funciona

Portal local real: FastAPI (`app.cargable.api`, 127.0.0.1:8100) + Next.js 15 (localhost:3001), con **5 cortes
quincenales reales** del 15/09 al 15/11/2026. Seis pestañas: Resumen, Explorar, Evolución, Alertas, Calidad, Consulta.
527 tests pasando al recibirlo.

**El motor es fiable.** Verificado de forma independiente, sin usar el código del proyecto
(`sum(Chg Hrs)/sum(Standard Available Hrs)` directamente sobre el Excel):

| Cifra (15/11, PTD) | Informe oficial | Motor | |
|---|---|---|---|
| Chargeability Iberia | 85,7 % | 85,71 % | ✅ |
| Objetivo oficial | 86,1 % | 86,15 % | ✅ |
| QTD | 84,5 % | 84,49 % | ✅ |
| FTE | 9.827 | 9.827,0 | ✅ |
| Monetizada PTD / QTD | −194,9 / −3.022,3 $K | idem | ✅ |
| España / Portugal / Andorra | 8.831 @ 85,4 % · 970 @ 87,7 % · 26 @ 89,6 % | 85,43 / 87,71 / 89,58 % | ✅ |

Las 5.588 filas hoja suman **exactamente** la fila raíz en FTE, horas estándar, horas cargadas y monetizada (delta
< 1e-6). `kpis.py` hace lo correcto: nunca promedia porcentajes, pondera el objetivo por horas disponibles, y
`goal_source` (oficial / dinámico / sin objetivo) viaja siempre con la cifra.

### `platform-20261117/` — el mismo código con el frontend completo

Aporta sobre todo **patrones de frontend** que `Cargable` no tiene: lentes por perímetro, «Mi panel», bandeja de avisos,
borrador de cierre, usuarios y permisos, configuración con historial, y un chat mucho más rico
(`ClarifyOptions`, `ContextLine`, `NextSteps`, `FeedbackBar`, `ConversationsPanel`).

### La PPT — hoja de ruta, no inventario

5 slides. Promete: carga, cuadre, lentes por perfil, alertas con causa, consulta en lenguaje natural con LLM vía MCP,
trazabilidad hasta la fila, «Mi panel», exportación, y el panal de temas (Cargable → Supply & Demand → Talent
Acquisition → HC Plan). La slide 4 es **una maqueta estática**; las propias notas del ponente lo dicen
(«los botones no funcionan todavía»). El objetivo de **<60 s** del extracto al portal es, también según las notas, «un
objetivo de diseño, todavía sin medir».

---

## 2. Diagnóstico cruzado

| Capacidad de la PPT | Qué hace hoy Cargable | Qué aporta platform-20261117 | Brecha o mejora concreta | Evidencia |
|---|---|---|---|---|
| **Carga** del extracto quincenal | Hecho. Lee los 5 Excel, valida cabecera (87 columnas exactas o para), normaliza, calcula DQ y guarda en Parquet. Idempotente por sha256 | Nada que falte | **Ingesta solo por CLI**: no hay subida desde el portal. HR depende de alguien con consola | `app/cargable/ingest.py`, `repo.py`; `preparar-entorno.ps1:34` |
| **Cuadre** con el informe oficial | Hecho y verificado al 100 % en todas las cifras del correo. Pestaña Calidad con manifiesto y 9 comprobaciones | `engine/reconcile.py` (33 KB), informe de reconciliación hoja a hoja | Poco que ganar: el cuadre **no es el cuello de botella** | `tests/cargable/test_cargable_report_data.py`; verificación independiente 23/11 |
| **Vistas por perfil** (HR / leadership / lead) | **No existe.** Hay vistas por dimensión, no por perfil. Todo el mundo ve todo | `app/lenses/` + `config/lenses.yaml` + `LensPage.tsx`: 5 lentes con perímetro propio. `api/identity.py` con deny-by-default | **Adaptar el patrón**, no el código: las lentes de `platform` son de ventas. El perímetro de un lead de unidad es un `path` del árbol | `backend/app/lenses/*` (ya en `Cargable`), `config/lenses.yaml` |
| **Navegación ejecutivo → detalle** | Parcial y rota. Resumen baja solo a L4 y ahí se corta; la tabla de nivel **no es clicable**; **los filtros se pierden al cambiar de pestaña** | `FilterBar`, `FilterHeader`, `ViewPicker` | **Era la brecha mayor. Resuelta en esta sesión** (ver §4) | `lib/cut.ts:36-38` (solo propaga `period` y `as_of`); `ReportPage.tsx:144` (nivel no clicable) |
| **Alertas** con causa y acción | Hecho y bueno. Alertas de negocio con «Causa» y de calidad con «Evidencia». Caché por corte (~7 s) | `agents/diagnostico/` (ya presente) | Falta separar **hecho / explicación / acción de validación** de forma explícita, y falta destinatario | `app/cargable/alerts.py`, `components/alerts/AlertCards.tsx:73,204` |
| **Consulta** en lenguaje natural | **Determinista, por palabras clave, SIN LLM y SIN memoria.** Contesta bien una pregunta aislada; **se rompe en la primera repregunta** | `agents/consulta/v4`: traductor LLM → QPL → compilador → ejecutor → verificador. **Ya está en `Cargable`, pero muerto** | **La brecha más grande.** Ver §3: la dependencia es el CLI de Claude Code | `app/cargable/ask.py`; `CLAUDE.md:43`; grep: `app/cargable/` no importa `agents.consulta` |
| **Trazabilidad** hasta la fila | **No existía** en ninguna pantalla de datos. Solo en Consulta, y limitada a volcar `tool_calls` | — | **Resuelta en esta sesión** para el recorrido de Foco | `AskPage.tsx:144-165` |
| **«Mi panel»** / vistas guardadas | **No existe.** Cero `localStorage`, cero endpoints, cero export. La URL es el único mecanismo, y `router.replace` rompe el botón Atrás | `app/panel/` completo: SQLite, máx. 50 tarjetas, **guarda la definición y recalcula al pintar**, nunca la cifra (ADR-0042) | **Reutilizar código**, adaptando `service.py` (hoy depende de `V3Engine` y `app.lenses`) | `backend/app/panel/*` (ya en `Cargable`); `api/main.py` lo monta, pero en la app SPP del :8000, no en la de cargable del :8100 |

**¿Dónde está el cuello de botella?** No en los datos ni en el cuadre: ambos son sólidos. Está, por este orden, en
**(1) la consulta**, que no sostiene una conversación, y **(2) la navegación**, que perdía el contexto y no llegaba al
detalle ni a la evidencia.

---

## 3. Las dos cosas que no se sostienen tal y como están

### 3.1 El chat no puede responder a un visitante de la web

El pipeline v4 de `platform` traduce la pregunta a un plan con un LLM, y ese LLM se invoca **lanzando el binario del CLI
de Claude Code** por `subprocess`:

```
claude -p --output-format json --strict-mcp-config --tools "" --permission-mode dontAsk … --model sonnet
```

En todo `backend/` no hay **ni una** aparición de `ANTHROPIC_API_KEY`, `api.anthropic.com` ni `bedrock`
(`translate/backends.py`). `AzureOpenAITranslator` existe solo como interfaz: su `complete()` lanza `LlmUnavailable` si
no se le inyecta un transporte.

**Qué significa:** el chat del portal exige que **la máquina que sirve la API tenga el CLI `claude` instalado y
autenticado**, con un límite de 4 procesos concurrentes, ~7-18 s y ~0,02-0,07 USD por respuesta. Para un portal con
varios usuarios no sirve. **La dependencia exacta a resolver es una clase traductora nueva (~40 líneas) contra la API de
Anthropic con API key o contra Azure OpenAI**; la abstracción `Translator.complete()` hace el cambio barato. Lo caro no
es eso: es la capa semántica (§5.2).

### 3.2 Los datos no soportan media hoja de ruta

El extracto es un **pivot jerárquico agregado**, no un detalle por persona. 15.944 filas × 87 columnas, con la clave
`Org Unit L3..L7 × Management Level Group × País × Management Level × Job Family Group × Industria`.

**No existe** en el fichero: clave de persona, `Client Name`, `myScheduling`, proyecto, asignación, ni fecha de
roll-off. Por tanto, y hay que decirlo antes de prometerlo:

- **«Qué clientes concentran la desviación» no se puede responder.** No hay cliente en los datos.
- **«Personas con base positiva y cero horas cargadas» no se puede responder.** No hay personas. La Consulta actual
  rechaza bien esta pregunta, lo cual es correcto.
- **La vía de Automatización** (asignados sin carga / disponibles que cargan) **está bloqueada por falta de datos**, no
  por falta de desarrollo. Necesita el extracto de asignaciones.
- **La vía de Predicción** necesita roll-offs y demanda vendida: tampoco están.
- **No hay YTD**, solo PTD y QTD: FY27 empezó el 1/09, así que hoy YTD = QTD. Cinco cortes quincenales sí dan una serie
  corta real (`/evolution`).

Dos avisos más del contraste con tu guion:

- **«Front End España» no existe en estos ficheros.** Busqué el término en los cinco niveles de la jerarquía: cero
  coincidencias. El control del 94,7 % viene de otro ejercicio o de otra fuente; **no lo he usado y no he ajustado nada
  para cuadrarlo**.
- **El perímetro cargado es Iberia, no Digital Core.** Digital Core es una unidad L3 **dentro** de Iberia, con 4.331 de
  9.827 FTE (44,1 %). Las cifras del portal son de Iberia; la pantalla nueva marca siempre qué parte del total estás
  mirando.

Un apunte de calidad, y esta vez a favor: el docstring de `ingest.py:5-6` dice que las columnas de detalle «solo se
expanden para parte de la población (hoy solo Accenture Leadership)». **Ya no es cierto en ninguno de los cinco
cortes.** Medido sobre FTE PTD:

| Corte | FTE | País | Management Level | Job Family | Industria |
|---|---|---|---|---|---|
| 15/09 | 10.275 | 100 % | 100 % | 100 % | 100 % |
| 30/09 | 10.288 | 100 % | 100 % | 100 % | 100 % |
| 15/10 | 9.664 | 100 % | 100 % | 100 % | 100 % |
| 31/10 | 9.650 | 100 % | 100 % | 100 % | 100 % |
| 15/11 | 9.827 | 100 % | 100 % | 99,87 % | 100 % |

Es decir: **los cortes por país, nivel, job family e industria son fiables sobre toda la población**, no sobre una
muestra. El comentario del código está obsoleto y conviene corregirlo, porque hoy hace desconfiar de unas vistas que sí
son sólidas.

---

## 4. Recomendación priorizada

Ordenadas por valor y dependencia. Las cifras ya cuadran, así que la prioridad pasa a navegación y consulta.

### 1. Recorrido unidad → nivel → detalle → evidencia, con filtros que no se pierden — **HECHA en esta sesión**

- **Problema que resuelve.** En una reunión, un lead veía el total, bajaba a su unidad y ahí se quedaba: no podía cruzar
  unidad × nivel, perdía el filtro al cambiar de pestaña y no podía comprobar ninguna cifra. Eso obliga a pedirle a HR
  otro Excel.
- **Qué se aprovecha.** El motor entero (`kpis.py`, `views.py`) y el sistema de componentes (`DataTable`, `KpiTile`,
  `Delta`, `GoalBadge`). El cruce unidad × nivel **ya estaba calculado** en `/views/service-level`: el frontend
  simplemente no lo llamaba.
- **Cambio.** Ver §5.
- **Verificación.** 17 tests nuevos, 2 contra el corte real; recorrido completo en navegador sin errores de consola.
- **Beneficio observable.** Un lead resuelve su propia pregunta de perímetro sin pedir un Excel. Se mide contando
  peticiones de detalle a HR por quincena.

### 2. Encender la Consulta conversacional sobre el motor de cargabilidad — **2(a) HECHA en esta sesión**

- **Problema.** La Consulta se rompía en la primera repregunta, y **lo hacía en silencio**: a «solo España» después de
  preguntar por Digital Core respondía con un ranking de países de toda Iberia, sin avisar de que había perdido el
  contexto. Una respuesta plausible y equivocada es peor que un «no sé».
- **Qué se aprovecha.** La arquitectura v4 **ya está en el disco**: traductor → QPL → compilador → ejecutor →
  verificador, con el principio correcto (el LLM solo nombra identificadores, nunca calcula). El esquema `TurnPlan`, las
  cachés y el contrato de salida se reutilizan tal cual.
- **Cambio.** (a) **Hecho**: el contexto viaja con la pregunta y una repregunta que no se puede resolver se rechaza
  diciendo por qué (ver §6). (b) Pendiente, a medio plazo: capa semántica de cargabilidad (medidas, dimensiones, léxico,
  plantillas) y traductor contra API con key, para preguntas abiertas de verdad.
- **Dependencias.** La (b) necesita decisión sobre el proveedor de LLM y sobre dónde corre.
- **Verificación.** 32 tests nuevos, 2 contra el corte real, con el hilo de tres turnos completo.
- **Beneficio.** Autonomía del lead medida como: ¿resuelve una consulta de tres turnos sin pedir ayuda?

### 3. Vistas por perfil y perímetro, separadas de los permisos

- **Problema.** Hoy todo el mundo ve todo. Un lead de unidad quiere entrar y ver **lo suyo**, no filtrar cada vez.
- **Qué se aprovecha.** El patrón de `platform` (`config/lenses.yaml` + `LensPage.tsx`) y `api/identity.py`, que ya es
  deny-by-default. **Adaptar el patrón, no el código**: las lentes de `platform` son de ventas.
- **Cambio.** Un perfil = un `path` del árbol + filtros por defecto, sobre el endpoint de Foco que ya existe.
- **Dependencia.** Decidir si la selección de perfil es solo una vista (rápido) o un permiso real (necesita identidad).
  Mantenerlas separadas desde el principio, como hace `platform`.

### 4. «Mi panel»: guardar una vista y distinguir la quincena del recálculo — **HECHA en esta sesión**

- **Problema.** Nada sobrevivía al cierre del navegador. No se podía llevar un análisis al comité siguiente.
- **Qué se aprovecha.** El **patrón** de `app/panel/store.py`, no el fichero: sus dos garantías buenas (toda consulta
  filtra por dueño; una tarjeta es una definición, nunca una cifra) con reglas propias de cargabilidad y base de datos
  separada, como pedía el encargo respecto al asset original.
- **Cambio.** Ver §7.
- **Verificación.** 27 tests nuevos, 1 contra el corte real; ciclo completo probado en navegador.

### 5. Subida del extracto desde el portal, con cuadre antes de publicar — **HECHA en esta sesión**

- **Problema.** La carga era por consola. Mientras siguiera así, la quincena dependía de una persona con terminal.
- **Qué se aprovecha.** `ingest.py` ya validaba la cabecera, calculaba la calidad y era idempotente por sha256.
- **Cambio.** Ver §8. La regla: **subir no es publicar**.
- **Verificación.** 25 tests nuevos, 1 contra los ficheros reales; ciclo completo probado en navegador. Y por fin el
  objetivo de los 60 s **medido**: 32,6 s de punta a punta sobre un corte nunca visto.

**Importante al medir eficiencia:** separar el **tiempo técnico** (lo que tarda el Excel en procesarse, segundos) de las
**horas-persona de HR** (preparar y rehacer el análisis, el verdadero ahorro). Y no atribuir a HR ahorros del asset de
ventas: son productos distintos sobre la misma base.

---

## 5. Lo construido en esta sesión

Rama `foco-deficit-evidencia` sobre el baseline intacto (`8d39de1`, el prototipo tal y como se recibió).

### Backend

- **`backend/app/cargable/focus.py`** (nuevo). Un perímetro que **acumula** filtros: nodo del árbol + nivel + país +
  management level + job family + industria, todos a la vez. Devuelve el desglose por cualquier dimensión, las **tres
  medidas del gap** y la **evidencia** de cada cifra.
  Ninguna cifra se calcula aquí: todas salen de `kpis.aggregate` + `with_effective_goal`, así que Foco y el resto del
  portal no pueden discrepar (hay un test que lo comprueba contra `views.summary` y `views.by_service`).
- **`GET /api/cargable/focus`** en `api.py`.
- **`tests/cargable/test_cargable_focus.py`**: 17 tests, 2 contra el corte real del 15/11.

Dos decisiones de dominio, ambas con test:

1. **Un recorte filtrado nunca hereda el objetivo oficial** (spec §2.3). El objetivo oficial solo existe para Iberia y
   para un servicio L3 sin filtrar. En cuanto se filtra por nivel o país, se usa el dinámico y se marca como estimación.
2. **La cobertura siempre está a la vista** y un perímetro filtrado lleva escrito «Esta cifra NO es el total de Iberia».

**La métrica nueva: déficit neto en horas** = `horas cargadas − objetivo × horas disponibles`. Se muestra junto al gap
en pp y a la monetizada porque **ordenan distinto**, y elegir una u otra cambia a quién se revisa primero:

| Medida (PTD, 15/11) | Unidad peor situada |
|---|---|
| Déficit neto en horas | **Supply Chain and Engineering** (−1.951 h) |
| Gap en puntos porcentuales | **Client Groups** (−12,6 pp, pero solo 98 FTE) |
| Variación monetizada | **Industry and Enterprise** (−122,6 $K) |

Y el caso que mejor ilustra por qué hace falta bajar: **Digital Core parece sano en agregado** (88,8 %, +0,1 pp,
+152 h). Dentro, **AI and Data acumula −4.508 h y −178,3 $K** sobre 839 FTE. Una sola unidad dentro del mayor servicio.

### Frontend

- **`frontend/src/components/pages/FocusPage.tsx`** y la ruta `/foco`, más una pestaña **Foco** en el menú.
  - **Barra de contexto permanente**: «Estás mirando» con un chip por filtro (cada uno se quita con un clic), el corte y
    el periodo, la cobertura sobre Iberia y **«Volver al total»**.
  - **Selector de desglose** que no vuelve a ofrecer lo que ya está filtrado.
  - **Tabla** donde cada fila **añade** un filtro en vez de sustituirlo, con columna de déficit en horas, y el total del
    perímetro fijado al pie.
  - **«Ver cálculo»** desplegable, por fila y para el perímetro: corte, filtros aplicados, fórmula, numerador,
    denominador, resultado, objetivo y su procedencia, fórmula del déficit, **filas hoja sumadas y rango de filas del
    Excel**, fichero y sha256.
- `types.ts`: tipos `FocusView`, `FocusRow`, `Evidence`, `FocusChip`.

**Qué NO se ha tocado:** las seis pestañas originales, el motor, la ingesta, las alertas y la Consulta. `focus.py` solo
**lee** de `views.py` y `kpis.py`.

### Cómo probarlo en menos de tres minutos

Entorno ya preparado en esta máquina (`uv` y Node.js instalados, dependencias y datos cargados).

```powershell
powershell -ExecutionPolicy Bypass -File "C:\Users\jon.mateo\Desktop\Forja HR\Cargable\arrancar-cargable.ps1"
```

Se abre <http://localhost:3001>. Pestaña **Foco**:

1. Se ve Iberia: 85,7 % frente a 86,1 %, **−2.738 h** de déficit, 9.827 de 9.827 FTE (100 %).
2. El bloque «Quién va peor, según qué medida» avisa de que las tres medidas **no coinciden**.
3. Clic en **Supply Chain and Engineering** → todo cambia y el chip queda arriba: 915 FTE, 9,3 % de Iberia, «Esta cifra
   NO es el total de Iberia».
4. Clic en **Nivel de gestión** → el filtro de unidad se mantiene. Clic en **Analyst** → los filtros se **acumulan**
   (332 FTE, 3,4 %) y el desglose pasa a País, que aún no estaba usado.
5. **«Ver cálculo»** → `Chg Hrs 18.110 h / Standard Available Hrs 22.475 h = 80,58 %`, objetivo dinámico 86,30 %,
   déficit −1.286 h, **221 filas hoja, filas 13.372–15.356** de `Detalle_Cargable_261115.xlsx`, sha256.
6. **«Volver al total»** devuelve a Iberia.

Para pararlo: el mismo comando con `-Parar`.

---

## 6. La Consulta con hilo (segunda mejora de la sesión)

El fallo corregido es el más peligroso que encontré: una respuesta plausible y equivocada, sin aviso.

**La regla, en una línea: o hereda el contexto, o lo dice. Nunca contesta otra cosa.**

La Consulta **sigue siendo sin estado**: el servidor no recuerda nada entre preguntas. El contexto viaja en la
petición, en dos campos opcionales de `POST /api/cargable/ask`:

- `context` — el perímetro que el usuario tiene en pantalla (los filtros de Foco);
- `previous` — el ámbito que usó la respuesta anterior, que la propia API devuelve en `context_used`.

El hilo manda sobre la pantalla. El portal guarda `context_used` del último turno y lo reenvía; «Limpiar» lo borra.

**Una distinción que importa.** No todas las continuaciones son iguales:

| Tipo | Ejemplo | Sin contexto |
|---|---|---|
| **Estrecha** | «solo España», «dentro de eso», «la segunda» | **Se niega.** Sin saber qué estrechaba, la pregunta no significa nada |
| **Añade un corte** | «y por país», «ahora por nivel» | **Responde**, y nombra su perímetro: Iberia |
| **No sabe hacerlo** | «ahora ordénalo por horas» | Lo dice **con nombre**: «me pides ordenar la tabla, que todavía no sé hacer» |

**Heredar nunca es silencioso.** Cuando hereda, lo dice en «He entendido» y lo repite como supuesto: *«Hereda Digital
Core (unidad) de la pregunta anterior. Si no era eso, hazme la pregunta completa.»* Heredar a escondidas sería el mismo
pecado que responder otra cosa a escondidas.

**Y el objetivo oficial no se hereda.** Al estrechar un servicio con un país, el objetivo pasa de oficial a dinámico y
se marca como estimado (spec §2.3). Hay un test que lo fija.

El hilo real, probado sobre el corte del 15/11:

1. «Dame el cargable de Digital Core por nivel de gestión» → 88,8 % · objetivo 88,7 %
2. «solo España» → hereda Digital Core · **88,3 %, objetivo estimado 88,7 %**
3. «y por industria» → conserva Digital Core **y** España, cambia el corte
4. «ahora ordénalo por horas» → dice que eso aún no sabe hacerlo, **sin perder el hilo**

Y desde **Foco**, el enlace «Preguntar sobre esto» lleva el perímetro a la Consulta: con *AI and Data · Senior Manager*
en pantalla, «¿dónde tengo los problemas?» —sin nombrar nada— responde sobre ese perímetro y dice qué ha heredado. Una
barra arriba muestra el perímetro activo y permite soltarlo con un clic.

**Ficheros:** `backend/app/cargable/followup.py` (nuevo), `ask.py`, `understand.py` (`Scope` con `mgmt_level` y
`job_family`, y `read_scope` separado de `parse`), `explain.py`, `api.py`; en el portal, `AskPage.tsx`, `FocusPage.tsx`
y `ask-types.ts`. Tests: `tests/cargable/test_cargable_followup.py`.

**Lo que esto NO es.** No es comprensión abierta: sigue sin haber LLM. Entiende continuaciones por marcas explícitas
(«solo», «y», «ahora», «ese»…). Una pregunta realmente abierta sigue necesitando la recomendación 2(b).

---

## 7. Mi panel (tercera mejora de la sesión)

Una tarjeta **nunca guarda una cifra**, solo la definición: al abrir la página se vuelve a calcular con el mismo motor
que el resto del portal. Eso evita el fallo clásico del Excel guardado, que enseña cifras viejas con aspecto de nuevas.

De ahí sale la única decisión que gobierna el módulo, y es la que pedía el encargo —distinguir el resultado de una
quincena de una consulta recalculada para el corte siguiente—: **al guardar, la pregunta no es dónde ponerla, es sobre
qué tiempo quieres mirarla.**

| Modo | Qué es | Qué hace |
|---|---|---|
| **Esta quincena** (`pinned`) | El resultado de ese corte, congelado | Siempre el mismo corte, pase lo que pase |
| **Siempre el último corte** (`latest`) | Una pregunta viva | Se recalcula, y **avisa** si el corte ya no es el de cuando se guardó |

Las dos son útiles y se confunden con facilidad, así que la tarjeta lo dice siempre con una píldora en la cabecera y,
cuando se ha movido, con una frase entera.

Probado con las dos tarjetas de la **misma** vista guardada sobre el corte del 31/10 (*AI and Data por nivel*):

| | Corte usado | Chargeability | Déficit | FTE |
|---|---|---|---|---|
| Esta quincena | 31 oct 2026 | 81,8 % | −4.164 h | 626 |
| Siempre el último | 15 nov 2026 | 80,7 % | −4.508 h | 839 |

Mismo guardado, cifras distintas. Sin la distinción visible, esa tarjeta engaña.

**Lo demás que trae:**

- Lo que no se puede recalcular (la unidad ya no existe, el corte fijado se ha borrado) vuelve **sin cifras**, con el
  motivo escrito. Nunca un número de otro perímetro.
- Guardar dos veces lo mismo no duplica; el mismo perímetro congelado y vivo sí son dos tarjetas distintas.
- Se puede cambiar una tarjeta de congelada a viva sin rehacerla, y no olvida sobre qué corte se guardó.
- Tarjetas de dos tipos: una vista de **Foco** y una **consulta** con su ámbito, que se vuelve a responder al pintarla.
- Las tarjetas de otro usuario no se ven ni se tocan (404, igual que si no existieran).

**Sobre el dueño, con franqueza:** hoy es un **espacio de nombres, no un permiso**. El portal es local y no tiene
autenticación: quien dice ser otro, lo es. Separar las tarjetas por dueño desde el principio es lo que permitirá
conectar esto con una identidad de verdad (`app/api/identity.py` del asset original, deny-by-default) sin rehacer los
datos. Mientras tanto no protege nada y no debe presentarse como si lo hiciera.

**Ficheros:** `backend/app/cargable/panel_store.py` y `panel.py` (nuevos), `api.py` (cinco rutas bajo
`/api/cargable/panel`); en el portal, `PanelPage.tsx`, la ruta `/mi-panel` y el botón de guardar en `FocusPage.tsx`.
Tests: `test_cargable_panel.py` y `test_cargable_panel_api.py`.

Un detalle que costó encontrar y conviene recordar: `api.py` usa `from __future__ import annotations`, así que FastAPI
resuelve los tipos contra los **globales del módulo**. Un alias de dependencia definido dentro de `create_app` no se
resuelve y el parámetro acaba tratándose como query obligatorio: 422 en todas las rutas. Los alias de dependencia van
a nivel de módulo.

---

## 8. Cargar un corte (cuarta mejora de la sesión)

La regla que gobierna la pantalla cabe en tres palabras: **subir no es publicar.**

Un fichero subido entra en un **área de preparación** (`<CARGABLE_DATA_DIR>/staging`) que ninguna vista del portal lee.
Se lee, se valida y se compara; y solo pasa a verse cuando alguien lo publica a propósito, mirando el cuadre. Un corte
con una comprobación de calidad **fallida no se puede publicar**, exactamente como la CLI se niega a guardarlo.

**El cuadre que se enseña antes de que una cifra llegue a nadie:**

- las comprobaciones de la ingesta, separadas en **fallos que impiden publicar** y **avisos que no**;
- las cifras de portada PTD y QTD, para reconocer el corte de un vistazo;
- **el movimiento frente al corte publicado anterior**: FTE y puntos, y qué unidades aparecen o desaparecen. Es lo que
  delata un fichero equivocado antes de que cause daño;
- si **reemplaza** a un corte ya publicado con la misma fecha;
- **cuánto ha tardado cada paso**.

**El objetivo de los 60 segundos, por fin medido.** Mientras la carga fuese por consola no se podía ni cronometrar.
Sobre el corte del 15/11 (6,0 MB, 15.938 filas), con los cuatro cortes anteriores ya publicados, de punta a punta y
**sobre un corte que el motor no había visto nunca**:

| Paso | Tiempo |
|---|---|
| Leer el Excel | 14,4 s |
| Validar y calcular | 0,7 s |
| Guardar y publicar | 0,1 s |
| Calcular las alertas de los dos periodos | 17,3 s |
| **Del extracto al portal con alertas** | **32,6 s** |

**Cumple el objetivo, con la mitad del margen.** Y deja claro dónde están las dos únicas palancas: leer el Excel
(openpyxl) y calcular las alertas. Un matiz honesto: si se vuelve a publicar un corte que el motor ya tenía en caché,
baja a ~18 s, pero ese no es el caso real de una quincena nueva. **La cifra que vale es 32,6 s.**

El cálculo de alertas se hace **al publicar**, no al abrir la pestaña: si no, el cronómetro mentiría y el coste lo
pagaría el primero que entrase.

**Lo que se rechaza, siempre diciendo por qué:** lo que no es un `.xlsx` (por extensión y por contenido: se comprueba
la firma del zip), lo vacío, lo que pasa de 64 MB, y un Excel que no sea el extracto —«*el fichero no tiene la
estructura de un Detalle_Cargable: expected 87 columns, found 2*»—. No se adivina nada.

**Ficheros:** `backend/app/cargable/upload.py` (nuevo), cinco rutas bajo `/api/cargable/loads/staged`; en el portal,
`UploadPage.tsx` y la ruta `/cargar`. Tests: `test_cargable_upload.py` y `test_cargable_upload_api.py`.

La cabecera de `api.py` decía «read-only» y «the API never ingests». Ya no es cierto, así que está reescrita: tres
grupos escriben (el panel, la preparación de cortes y la CLI de siempre) y ninguno toca las cifras.

---

## 9. Qué está comprobado y qué sigue siendo hipótesis

**Comprobado con datos:**

- El motor reproduce el informe oficial del 15/11 en todas las cifras del correo (verificación independiente del Excel).
- Las hojas suman la raíz con error < 1e-6; las filas de cada desglose de Foco suman su nodo.
- Foco da exactamente la misma cifra que `views` para el mismo recorte.
- Los tres rankings del gap difieren entre sí sobre datos reales.
- El recorrido completo funciona en navegador, sin errores, y no rompe las seis pestañas anteriores.
- La Consulta ya mantiene el hilo tres turnos y, sin contexto, se niega en vez de responder otra cosa (§6).
- Una vista guardada da cifras distintas según el corte que siga, y la tarjeta lo dice (§7).
- **Los 60 segundos se cumplen: 32,6 s** de punta a punta sobre un corte nunca visto, alertas incluidas (§8).
- Los datos no contienen persona, cliente, proyecto ni asignación.

**Sigue siendo hipótesis:**

- El **ahorro de horas-persona de HR**. Esto es importante no confundirlo: los 32,6 s son **tiempo técnico**, lo que
  tarda la máquina. El ahorro real está en las horas que HR dedica a preparar y rehacer el análisis, y eso sigue sin
  medir. Hace falta una comparación antes/después sobre una quincena real.
- Que un lead **resuelva solo** su consulta. Hace falta ponerlo delante de dos o tres leads.
- Que la **capa semántica de cargabilidad** sea asumible. La de `platform` son 57 KB de YAML de ventas más ~150 KB de
  léxico y reconocedores: apuntar v4 a cargabilidad son semanas, no días.

## 10. Qué desarrollaría a continuación

De las cinco recomendaciones quedan cuatro hechas (1, 2a, 4 y 5). El recorrido de una quincena está completo de punta a
punta: **cargar → cuadrar → publicar → explorar → bajar al detalle → comprobar la cifra → preguntar → guardar.**

**La recomendación 3, vistas por perfil, es la única que queda** — y depende de una decisión que no es técnica: si la
selección de perfil es solo una vista o un permiso real. Mientras no haya identidad, lo honesto es dejarla como vista y
decirlo, igual que se ha hecho con el dueño de las tarjetas. El patrón de `config/lenses.yaml` + `LensPage.tsx` del
asset original sirve de guía, y el endpoint de Foco ya da el perímetro.

**Lo que haría antes que eso**, por orden de valor:

1. **Medir el ahorro real de HR.** Los 32,6 s son tiempo de máquina. Lo que justifica el asset son las horas-persona de
   preparar y rehacer el análisis, y eso no se ha medido. Una quincena cronometrada antes/después vale más que
   cualquier desarrollo nuevo.
2. **Poner Foco delante de dos o tres leads** y ver si resuelven su consulta sin pedir ayuda. Es la otra hipótesis
   abierta y se comprueba en media hora.
3. **Conseguir el extracto de asignaciones.** Sin él, dos de las tres vías del producto (Automatización y Predicción)
   no se pueden construir, por muchos desarrollos que se hagan. Esta no es una tarea de desarrollo: es una conversación.

Y una mejora técnica pequeña con efecto visible: **leer el Excel tarda 14,4 s de los 32,6**. `openpyxl` en modo
`read_only` o un paso previo a Parquet bajaría el total a la mitad, si en algún momento importa.
