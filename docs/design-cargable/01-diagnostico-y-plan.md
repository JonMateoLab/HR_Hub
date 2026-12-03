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
- **(24/11)** El reparto del tiempo no cargable distingue la causa por unidad: a Supply Chain le sobra PD&R (+3,3 pp
  frente a Iberia), a Finance S&U (+5,3 pp), a Song ausencia (+4,0 pp) y a Client Groups BD (+47,3 pp, que en 98 FTE de
  desarrollo de negocio es su trabajo, no un problema).
- **(24/11)** La identidad mix/tasa cuadra sobre datos reales: +0,825 pp = +0,764 tasa + 0,061 mix, residuo < 10⁻⁹.
- **(24/11)** *Digital Core* marca +0,1 pp en agregado con 4.331 FTE y esconde −4.750 h en 2 de sus 9 unidades.
- **(24/11)** *Digital Core > AI and Data* lleva los cinco cortes por debajo y empeorando (−5,1 → −8,9 pp).
- **(24/11)** El ruido propio separa una unidad de 38 personas (σ 7,8 pp por corte) de una de 4.331 (σ 0,9 pp).
- **(24/11)** `analysis.by_node` da la misma cifra, el mismo objetivo y la misma procedencia que `views.by_service` en
  todos los servicios, y `chg_by_node` (el atajo rápido) coincide con él nodo a nodo (diferencia 0,0).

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

---

## 11. Datos visibles y análisis (sesión del 24/11)

El encargo fue explícito: mejorar **los datos visibles** y **el análisis**. Lo primero que hice fue mirar qué trae el
fichero y no llega a pantalla, y qué se puede concluir de los cinco cortes que hoy nadie concluye. Las diez mejoras
salieron de ahí, no de una lista de deseos; todas las cifras de esta sección están medidas sobre el corte del 15/11.

### 11.1 Lo que estaba en el fichero y no se veía

| | Qué faltaba | Qué se ve ahora |
|---|---|---|
| **A1** | El déficit decía **cuánto** falta, nunca **de qué** está hecho | «A dónde van las horas» en Foco, para el perímetro y para cada fila, **con el total de Iberia como referencia**. `focus.py` ya devolvía `categories` por fila y `CategoryBar` ya tenía un prop `reference` sin usar: era cableado |
| **A2** | La **ausencia** se ingería, se sumaba y no aparecía en ninguna pantalla | `pct_absence`, siempre aparte de las cinco categorías porque está **fuera de la base** de horas disponibles. 26,9 % de la capacidad en el 15/11 frente al 8,4 % del 31/10: es la razón por la que dos quincenas no son comparables sin verla |
| **A3** | Las horas de S&U solo existían como un segmento de una barra | **Capacidad sin asignar en FTE equivalentes**: `susp_hrs × fte / std_hrs`. 617 FTE en Iberia (6,3 % de la capacidad), bajando desde 857 en el 15/09. Finance tiene el 11,6 % de su capacidad ahí |
| **A4** | Cinco columnas ingeridas con **cero consumidores**: `bd_prev`, `mdi_prev`, `mo_prev`, `susp_prev`, `pdr_prev` | El reparto del periodo anterior, para decir de qué se mueve el cargable **dentro del propio corte**: en Finance el banquillo sube 2,6 pp |
| **A5** | Solo se publicaba el **neto** | Déficit **bruto frente a neto** del desglose: −5.637 h de las unidades por debajo frente a +1.816 h de las de encima. La compensación tapa el 32 % del trabajo que hay dentro |

Una cautela que va escrita en la pantalla y en el `LEEME`: el reparto del periodo anterior es una **estimación** (la
fuente da esos porcentajes por hoja, sin horas detrás, igual que el «anterior» del cargable), y «capacidad sin asignar»
es un **proxy**: *Susp and Unassign* incluye suspendidos, no solo gente disponible sin proyecto.

### 11.2 Lo que los cinco cortes permiten concluir y nadie concluía

Módulo nuevo `backend/app/cargable/analysis.py` y pestaña **Análisis** (`/analisis`). Lee **todos** los cortes, así que
no sigue al corte elegido arriba, solo al periodo; la pantalla lo dice.

- **B1 · Cronicidad.** El gap de cada nodo en los cinco cortes. 14 nodos llevan por debajo **todos** los cortes en los
  que aparecen; 26 mejoran y 6 empeoran. `Finance > Reinvented Finance Core` lleva 5/5 (−33,2 → −14,0 pp) pero
  **recuperándose**, y `Digital Core > AI and Data` lleva 5/5 **empeorando**: hoy las dos producen la misma alerta.
- **B2 · Mix frente a tasa.** `R₁ − R₀ = Σ w₁(r₁ − r₀) + Σ (w₁ − w₀)r₀`. La subida de Iberia (+0,83 pp) es casi toda
  tasa (+0,76) y casi nada mix (+0,06), pero por unidad el mix pesa: **Song mejora su propio cargable y aun así resta
  −0,51 pp porque pierde peso** (11,4 % → 10,8 %). Lo que no cuadra se declara en `residual_pp`; **nunca se reparte**.
- **B3 · Agregados que esconden.** Servicios ordenados por el déficit bruto que tienen dentro. *Digital Core* es el
  primero: **+0,1 pp en agregado, −4.750 h por dentro**. Es el caso que obliga a bajar al detalle, y hasta ahora había
  que tropezarse con él.
- **B4 · Una sola lista de prioridad.** Foco enseña honestamente que los tres rankings del gap no coinciden y deja la
  decisión al lector; esta lista la toma con un criterio que cabe en una línea: **horas de déficit sostenidas** =
  `déficit × cortes por debajo ÷ cortes`. Una multiplicación, no un índice con pesos a dedo, y el déficit crudo viaja
  al lado para poder discrepar del orden.
- **B5 · Ruido medido, no umbrales nuevos.** Cada alerta dice cuánto se mueve **ese** nodo de un corte al siguiente
  (σ de los saltos) y si el último salto es excepcional para él. **No cambia qué alertas saltan** (hay un test que lo
  fija): los umbrales siguen siendo los provisionales de `alerts.yaml`, que es una decisión de negocio pendiente.

### 11.3 Dos decisiones de motor que importan más de lo que parecen

1. **`by_node` agrega el SUBÁRBOL, no el camino exacto de la hoja.** `aggregate(by=["node_path"])` agrupaba por el
   camino completo de cada hoja, que es solo la gente colgada de ese nodo —los «(directos)» de `views.tree`—. Medido
   así, *Digital Core* daba 60,3 % en vez de 88,8 %. El primitivo nuevo cuenta cada hoja una vez por cada antepasado, y
   hay un test que lo contrasta contra `views.by_service` y `views.tree`: cero diferencias.
2. **Un nodo de profundidad 1 conserva el objetivo OFICIAL.** `with_effective_goal` tiene ahora rama propia para
   `by=["node_path"]`: sin ella, agrupar por nodo le daba a los servicios el objetivo dinámico y la pantalla nueva
   habría discrepado de las anteriores sobre el mismo servicio. Ningún otro punto del código agrupaba así, de modo que
   el cambio no toca ninguna cifra ya publicada.

Y una de rendimiento con una razón de fondo: `volatility` no usa `by_node` sino `chg_by_node`, un atajo que solo calcula
`Σ chg_hrs / Σ std_hrs`. Importa porque las alertas se calculan **al publicar** y los 32,6 s del extracto al portal son
una cifra publicada: medido, el ruido añade **0,27 s (PTD) y 0,24 s (QTD)** sobre los ~11,2 s de cada periodo de alertas
—un 2,3 %—, así que el recorrido pasa a **~33,1 s**. Por el camino largo habría costado segundos. Un test contrasta el
atajo con el camino largo nodo a nodo.

El análisis en sí **no se paga al publicar**: se calcula al arrancar (`CARGABLE_WARM_ALERTS=1`) y se sirve de caché en
~70 ms. En frío cuesta 4,4 s por periodo (8,9 s los dos). Primero costaba 15,2 s porque `priorities` volvía a recorrer
los cinco cortes para recalcular la cronicidad que `analyse` ya tenía; ahora la recibe hecha.

### 11.4 Qué sigue sin poder hacerse

Nada de esto acerca las vías de **Automatización** y **Predicción**: siguen necesitando el extracto de asignaciones, que
es una conversación, no un desarrollo. «Capacidad sin asignar» es lo más cerca que se puede estar con este fichero, y es
un proxy agregado, no una lista de personas en banquillo.

### 11.5 Verificación

- `tests/cargable/test_cargable_analysis.py`: 19 tests sintéticos (la identidad mix/tasa cuadra, con menos de tres
  cortes no se inventa tendencia ni ruido, las unidades ocultas no se nombran, el ruido no cambia qué alertas saltan).
- `tests/cargable/test_cargable_analysis_data.py`: 11 tests contra los cinco cortes reales, que fijan las cifras de
  §11.1 y §11.2 una a una.
- Recorrido completo en navegador sobre el portal de producción (`/analisis`, `/foco`, `/foco?path=Finance`,
  `/alertas`): sin errores de consola y con las frases de causa, el bruto/neto y el ruido en pantalla.

## 12. Segunda vuelta de la revisión del 24/11: el escalafón, el nombre y el lateral

Tras ver el portal con los cinco cortes dentro, cuatro cambios pedidos y uno que salió de medir el fichero. Ninguno toca
una cifra; tres tocan cómo se lee y uno es un fallo de presentación que el motor estaba corrigiendo y el cliente
deshacía.

### 12.1 La dimensión se llama Management Level Group

«Nivel de gestión» era una traducción nuestra. En la fuente la columna es `Management Level Group` y así se la nombra en
la conversación de negocio, así que ese es el nombre en pantalla, en los títulos de tabla, en las alertas y en lo que
escribe Consulta. Leer la pregunta no cambia: `understand.py` ya aceptaba «management level group» como sinónimo.

### 12.2 El orden es el escalafón, y se decide en un solo sitio

Las listas de niveles salían **por FTE**: Analyst arriba (3.599 FTE) y Accenture Leadership abajo (191). Una lista que se
lee como un escalafón ordenada por tamaño obliga a recorrerla dos veces. Ahora `views.sort_rows(rows, dim)` es la única
función que ordena filas en todo el motor: FTE descendente salvo `level` y `mgmt_level`. Las cuatro pantallas que
enseñan niveles (Resumen, Explorar, Foco y las vistas de la API) la comparten, así que no pueden discrepar.

El caso del **Management Level** es el que lo justifica del todo: sus valores llegan como `5-Associate Director`,
`6-Senior Manager`, … `12-Associate`, más `Senior Managing Director` y `Managing Director` sin número. Alfabéticamente
`10-Senior Analyst` va antes que `5-Associate Director`, y por FTE el escalafón sale desordenado. El número **es** el
career level, así que `ingest.value_rank` lo lee del propio valor y solo mantiene a mano los dos que no lo traen. No hay
tabla CL↔grupo escrita a mano: eso no está en el extracto y sería una clasificación inventada dentro del portal.

Medido de paso, y conviene saberlo: ese campo fino llegó a venir **solo para Accenture Leadership** (191 FTE, el 1,9 %) y
en los cinco cortes actuales **cubre el 100 % de los FTE** (igual que país e industria; job family, el 99,9 %). La vista
por Management Level, que nació casi vacía, hoy sirve para todo Iberia: 11-Analyst 2.171 FTE, 9-Team Lead/Consultant
2.153, 10-Senior Analyst 1.428, 8-Associate Manager 1.298, 7-Manager 1.119, 6-Senior Manager 622, 12-Associate 532,
5-Associate Director 314, MD 185 y Senior MD 6.

Y un fallo de presentación que salió al comprobarlo en el navegador: el motor ordenaba bien y **la tabla del desglose de
Foco lo deshacía**, porque tenía `initialSort` por déficit. Un escalafón ya no se reordena en el cliente.

### 12.3 Calidad sale del menú

Calidad tenía pestaña propia, al lado de las vistas de negocio, siendo una comprobación técnica del fichero. Pasa al pie
de página, con la frase de que no es una vista oficial, y sigue accesible desde Cargar antes de publicar. No se quita
nada: ni la página, ni la ruta, ni las alertas de calidad.

### 12.4 El armazón pasa a un lateral

Las secciones, el periodo y el corte estaban en una cabecera de dos filas, y cada pantalla repetía debajo su perímetro y
sus filtros. Ahora el lateral izquierdo reúne las dos cosas que no son cifras —dónde estoy y qué estoy mirando— y la
pantalla queda entera para los números. El panel de la página viaja por **portal** (`ui/SidePanel.tsx`): la página sigue
siendo dueña de su estado y el armazón no sabe nada de Foco. Por debajo de `lg` el lateral vuelve a ser cabecera, con las
secciones en una fila que se desplaza (en móvil, sin scroll horizontal de página).

La regla de qué va al lateral es: **lo que elige qué se mira, no lo que se mira**. Foco pone ahí el perímetro con sus
filtros acumulados, las cuatro medidas del nodo y el selector de desglose (su centro arranca con el nombre del perímetro,
y sigue con «a dónde van las horas», los tres rankings y la tabla); Resumen, los filtros de país y servicio; Explorar, la
lente, con la misma forma que el «desglosar por» de Foco. La ruta del árbol y las cifras del nodo de Explorar se quedan
en el centro, porque son lo que se está mirando, no lo que lo elige.

### 12.5 El perfil del escalafón

Del cargable rudimentario que se enviaba antes (`Dashboard_Productivity_Digital_Core`) se recoge lo que ahí se leía de un
vistazo y aquí no: **la distribución de FTE** y **el desvío frente al objetivo por nivel**. Son dos medidas de escalas
distintas, así que son **dos gráficos que comparten las filas** —nunca dos ejes en uno—, con el número al lado de cada
barra y la tabla completa debajo (`charts/LevelProfile.tsx`). El desvío va a cada lado de un cero, con la misma escala
entre filas, y el color nunca es la única información.

### 12.6 Verificación

- `tests/cargable/test_cargable_level_order.py` (9 sintéticos): el mismo orden en las cuatro pantallas, un valor
  desconocido al final sin desaparecer, el resto de dimensiones de mayor a menor, y las mismas horas que antes.
- `tests/cargable/test_cargable_level_order_data.py` (6 contra los cortes reales): los seis grupos son los del
  escalafón, todo Management Level tiene sitio en él, y la cobertura del campo fino supera el 99 %.
- Recorrido en navegador sobre el portal de producción (Resumen, Foco, Foco por nivel, Explorar por nivel y por
  Management Level, Análisis, Alertas, Evolución, Mi panel, Calidad y Consulta), más una pasada a 390 px: sin errores de
  consola y sin scroll horizontal.

## 13. Tercera vuelta: del clic a dónde están las horas

### 13.1 Lo que se pidió y lo que se puede

Cinco cosas: que al clicar una unidad se vea también su escalafón, poder filtrar desde el lateral, que al clicar una
categoría de horas se abra su detalle, que la industria baje **hasta el cliente**, y entender Mi panel. Más marca.

De todas, una no se puede con estos ficheros: **el cliente no existe**. El extracto trae 11 identificadores (Org Unit L3
a L7, Management Level Group, País, Management Level, Job Family Group, Industria) y ninguno es cliente, proyecto ni
persona; tampoco lo trae ningún otro fichero de la carpeta (se comprobó el simulador de excepciones: no hay datos de
cliente). Así que la industria es la última parada y **la pantalla lo dice ahí mismo**, nombrando lo que haría falta: un
extracto con cliente por hoja y estas mismas horas. Lo demás sí sale del dato.

### 13.2 Dónde están esas horas

Las horas de cada categoría ya venían por hoja (`bd_hrs`, `mdi_hrs`, `mo_hrs`, `susp_hrs`, `pdr_hrs`, `absence_hrs`), así
que partirlas no necesitaba ninguna cifra nueva: `views.hours_split` agrega con `kpis.aggregate` por cada dimensión y la
pantalla `/horas` las enseña todas a la vez, con la serie por cortes encima.

Lo que sí es una decisión es **enseñar dos medidas por fila** (ADR-0046): el peso dentro de la fila y el volumen sobre el
nodo. Con S&U por industria en el 15/11 se ve por qué: *Financial Services* concentra el 31,4 % de las horas con un peso
del 5,1 %, y *Cross Industries* tiene el 21,8 % de peso con el 2,1 % del volumen, porque son 64 FTE. Con una sola medida,
una de las dos desaparece de la conversación.

La serie dice lo demás: el banquillo de Iberia viene bajando, 8,3 % → 6,3 % de las horas disponibles en cinco cortes. Un
corte donde el nodo no existía se salta, no se rellena con un cero.

### 13.3 La ficha de una unidad, y filtrar desde el lateral

`focus.focus` con `by=org` devuelve ahora también el mismo perímetro por **Management Level Group** (`secondary`),
calculado con la misma función que el desglose principal, porque las subunidades solas no dicen dónde está el problema:
un servicio puede ir en objetivo y tener un nivel entero por debajo.

Y `options` dice qué se puede elegir todavía en cada filtro, calculando cada dimensión **sin su propio filtro**: así
elegir otro valor nunca lleva a un perímetro vacío. Es lo que alimenta los seis selectores del lateral (unidad, Management
Level Group, país, Management Level, job family, industria), que es lo que se pidió: filtrar sin salir de la pantalla.

### 13.4 Marca y paleta

El acento del portal pasa al morado de Accenture (`#A100FF`, 5,3:1 sobre blanco, legal también para texto) con `#7B00C7`
de hover —un paso más oscuro, no más claro— y la marca «> Accenture · Iberia» en la cabecera del lateral. Fondo claro: el
morado oscuro del simulador se queda para la marca, no para las superficies.

De paso, al revalidar las series con el validador de paletas salió un problema que ya estaba: las cinco categorías de la
barra de tiempo no cargable fallaban la separación para daltonismo con un ΔE de **2,2** (gris contra azul grisáceo). La
paleta nueva (`#A100FF`, `#0891B2`, `#B45309`, `#C966FF`, `#BE185D`) pasa las cinco comprobaciones en todas las parejas
adyacentes (peor caso 15,2 en deuteranopia); entre todas las parejas queda una floja, BD contra S&U (14,3 de 15 para
visión normal), que nunca son adyacentes en la barra y llevan nombre y cifra en la leyenda.

### 13.5 Mi panel

No se entendía, así que deja de ser una sección: se va al pie, junto a Calidad, como **«Mis vistas guardadas»**, y su
página lo explica en una frase: guarda la PREGUNTA, no la respuesta; al abrirla se recalcula, y cada tarjeta dice si
sigue al último corte o congela una quincena.

### 13.6 Verificación

- `tests/cargable/test_cargable_hours_split.py` (11 sintéticos): cada dimensión suma las horas del nodo y los `share`
  suman 1, `pct` y `share` son lo que dicen ser, los escalafones mantienen su orden, una categoría a cero contesta igual,
  la ausencia viaja marcada, la serie va en orden y se salta el corte sin nodo, y las unidades ocultas no se nombran.
- `tests/cargable/test_cargable_hours_split_data.py` (13 contra los cinco cortes reales): las cifras de §13.2 una a una,
  las seis categorías cuadrando en todas las dimensiones, un nodo filtrado, y la ruta de la API (200, 400 con una
  categoría que no existe, 404 con un nodo que no existe).

## 14. Cuarta vuelta: el armazón lleva la marca y las píldoras hablan distinto

Lo que se pidió: «que en el lateral sea más corporativo los colores, haya diferencias entre las píldoras de info». Las
dos cosas eran el mismo problema de fondo: el lateral de §12.4 resolvió **dónde** va cada cosa, no **cómo se lee**.

### 14.1 Una banda de marca, el único fondo oscuro del portal

La cabecera del lateral pasa a ser una banda a sangre en `#460073` —el extremo oscuro de la familia Accenture— con el
cuadro de la marca en blanco, el glifo en `#A100FF` (5,3:1 dentro del cuadro) y el nombre en blanco (**13,9:1**; el
«Accenture · Iberia» al 70 %, **7,2:1**). Esto revisa la frase de §13.4 y de ADR-0045 de que el morado oscuro «se queda
para la marca, no para las superficies»: **es una superficie, la del armazón**, y sigue sin tocar ninguna cifra.

El lateral estrena además su propia superficie, `--rgb-shell` `#F7F5FA`: un blanco frío que no es el lienzo del
contenido (`#FAFAF9`, cálido) ni una tarjeta (`#FFFFFF`). La diferencia es mínima a propósito —1,04:1 contra el lienzo y
1,08:1 contra una tarjeta—: no se ve como color, se nota como profundidad, y hace que cada `select` y cada píldora
blanca de dentro se lean como algo que se puede tocar. Los rótulos de sección del lateral (`aside .eyebrow`) van en el
morado oscuro, **12,9:1** sobre el cromo.

Debajo de `lg` la banda ocupa el ancho de la cabecera y el periodo y el corte bajan a su propia fila: la cabecera crece
unos 60 px y a cambio la marca no comparte sitio con un desplegable.

### 14.2 Cuatro familias de píldora, separadas por la forma

El portal decía cuatro cosas distintas con el mismo aspecto —redonda, borde gris, fondo gris—, así que había que
**leerlas** para saber cuál se podía clicar. Ahora cada familia tiene su forma (`app/globals.css`, `@layer components`):

| Familia | Qué dice | Cómo se ve | Medido |
|---|---|---|---|
| `.pill-filter` | un filtro **puesto**, que se puede quitar | redonda, tinte `#EDD6FF`, borde del morado al 45 %, aspa | texto 10,4:1; su etiqueta al 70 %, 5,2:1; **borde 3,3:1** contra el cromo |
| `.pill-choice` | una **opción** de un grupo donde manda una | redonda y hueca; la elegida se rellena de acento, con `aria-current` | hueca 5,7:1; elegida 5,3:1 |
| `.pill-tag` | una **etiqueta** que solo informa | esquina recta, sin borde, fondo hundido, tinta plena | 15,4:1 |
| `.pill-state` | un **estado** o de dónde sale una cifra | cuadrada y pequeña (severidad, origen del objetivo) | la de cada familia, ya medida |

Y lo que **ejecuta** algo —«Esta quincena», «Siempre el último corte», los ejemplos de Consulta— pasa a la forma de los
botones (`--radius-md`) aunque esté en la misma fila: antes era redondo y se confundía con una opción.

Dos decisiones de detalle que conviene no deshacer:

- **Las clases van en `@layer components`.** El CSS sin capa gana siempre al CSS en capa, así que una píldora definida
  fuera de capa no se podría retocar con una utilidad suelta (`font-normal` en el origen del objetivo, por ejemplo).
- **El borde de la píldora hueca se queda en el de los controles** (`--rgb-border`, 1,4:1 sobre el cromo) y no se
  oscurece para llegar a 3:1. Una píldora se identifica por su texto y su relleno, no por su contorno; subirlo dejaría
  el lateral más pesado que cualquier otro control del portal. Lo que sí se subió es el borde del **filtro**, que sí
  necesita separarse del cromo.

### 14.3 Verificación

- `tsc --noEmit` y `npm run lint` limpios.
- Recorrido del navegador sobre la compilación de producción (`scratchpad/check4.mjs`): la banda es `rgb(70, 0, 115)`,
  el nombre da 13,9:1 medido en el DOM, los rótulos 12,9:1, el cromo y el lienzo son distintos, y las cinco familias
  salen con la forma y el relleno esperados (`tag` 4 px / hundido / tinta, `choice` 9999 px / blanca / borde,
  `choice[aria-current]` 9999 px / `#A100FF` / blanco, `filter` 9999 px / `#EDD6FF` / morado con aspa y enlace,
  `state` 4 px). Diez pantallas sin errores de consola.
### 14.4 Y en un móvil, el panel detrás de las cifras

Medir la cabecera destapó lo que §12.4 se había dejado: al convertir el lateral en cabecera por debajo de `lg` se iba
con él **todo** el panel de la página, así que en Foco había **~1.190 px** de filtros, medidas y selectores antes de la
primera cifra. En un portátil no se nota; en un móvil es la pantalla entera tres veces.

`AppShell` reserva ahora **dos huecos** —`#panel-lateral`, en la columna, y `#panel-lateral-movil`, entre el contenido y
el pie— y `SidePanel` elige uno según el ancho, con el mismo corte con el que el armazón cambia de forma
(`(min-width: 64rem)`). Tres cosas que importan de cómo está hecho:

- **El contenido existe una sola vez en el DOM.** Son dos puntos de montaje, no dos copias: nada duplicado para un
  lector de pantalla y ningún `<select>` repetido con la misma etiqueta.
- **Es la única media query que el portal escucha desde JavaScript**, y se escucha porque un portal necesita un **nodo**,
  no una clase. No es estado de la página ni un menú que abrir y cerrar; al cambiar el ancho el panel se muda sin
  recargar.
- **El hueco del móvil es su propio `<aside>` etiquetado**, así que las dos colocaciones son un *landmark* anunciado y
  los rótulos de sección siguen cogiendo el morado de `aside .eyebrow`.

Se descartó plegarlo en un `<details>`: hace falta JavaScript igual —un `<details>` cerrado no se abre desde CSS y en
escritorio tiene que estar siempre abierto— y encima deja un estado que el usuario puede dejar cerrado sin querer. Y se
descartó montarlo en los dos huecos escondiendo uno con CSS: duplica el contenido en el DOM, con dos veces cada
`<select>` y cada enlace para un lector de pantalla.

Medido en el navegador sobre la compilación de producción (`scratchpad/check5.mjs`), a 390 × 844: la cabecera pasa de
**~1.190 px a 162 px** y el título del contenido queda a 186 px, en las cuatro pantallas que usan el panel (Foco,
Resumen, Explorar y Dónde están esas horas); el panel va siempre detrás de `main` y las secciones aparecen **en un
hueco u otro, nunca en los dos** (7 y 0 en Foco, y al revés en escritorio). Al pasar de 390 a 1440 px y volver, el panel
se muda sin recargar. En escritorio no cambia nada: el lateral sigue siendo una columna pegajosa de 280 px que no se va
al bajar 600 px, con el perímetro y los filtros dentro, y el hueco del móvil en `display: none`. Sin errores de consola.

## 15. Quinta vuelta: enseñárselo a alguien que no lo tiene instalado

El portal estaba listo para que otro diera su opinión y no había forma de enseñárselo: instalarlo son treinta minutos
(uv, Node, el extracto), abrirlo por la red está descartado —son cortes reales y el API escucha solo en `127.0.0.1`— y
unas capturas sueltas en un correo pierden justo lo que hay que revisar, que es el recorrido. La decisión está en
ADR-0048; aquí queda cómo se hace y qué se midió.

### 15.1 Dos ficheros, cada uno para una forma de revisar

`tools/revision/` monta dos HTML autocontenidos, los dos **sin una sola petición a la red** (hoja de estilos en línea,
fuentes y capturas en `data:`), para que se abran con doble clic en una máquina sin internet y no salga el aviso de
«contenido bloqueado» en el correo:

| | Qué lleva | Para qué |
|---|---|---|
| **`demo.mjs`** → `Demo-Chargeability-Monitor-<fecha>.html` | El **DOM de verdad** de 50 pantallas —el hub y las 49 del área—, ~4 MB | **Enseña la herramienta**: el menú, el índice, los enlaces de las tablas y los **269 «Ver cálculo»** |
| **`capturas.mjs` + `montar.py`** → `Revision-Chargeability-Monitor-<fecha>.html` | **Cuatro páginas** y 7 capturas, ~1 MB | **La explica**: qué es y el alcance, lo que hemos cambiado y mejorado, hasta dónde se puede llevar y lo que conviene saber antes de opinar |

La separación es deliberada, y cada fichero hace **una sola** cosa. Una captura no deja opinar sobre el rumbo, y una
demo no explica por qué el detalle para en la industria. Por eso la demo se quedó **sin nada de la revisión** —ni
preguntas por pantalla, ni dudas abiertas, ni «dime qué está mal»—: un fichero que enseña el producto y a la vez pide
opinión hace las dos cosas peor, y quien lo abre no sabe si está mirando una herramienta o un cuestionario. Todo el
marco de la revisión vive en el documento, que es donde se puede leer entero y en orden.

**Y el documento son cuatro páginas, con el tope como parte del diseño.** La primera versión salía en 18, una por
pantalla: completo, y un manual que nadie pasa antes de una reunión. Ahora la página 1 es qué es y el **alcance** —lo
que contesta y, enfrente, lo que el extracto no permite—, la 2 **lo que hemos cambiado y mejorado** (siete bloques con
su *antes*, su *ahora* y por qué importa, cada uno con su captura al lado en dos columnas), la 3 **hasta dónde se puede
llevar** —ordenado por lo que hace falta para hacerlo: lo que sale con los datos de hoy, lo que necesita otro extracto
(cliente, asignaciones, roll-offs) y lo que es una decisión de negocio y no una tarea de desarrollo— y la 4 las
decisiones que no son errores y lo que sigue sin decidir. Cuando en un corte haya algo más que contar, **se resume
dentro de las cuatro**: el detalle pantalla a pantalla ya está en la demo, clicable, y un documento que lo repite
compite con ella y pierde. `comprobar.mjs` avisa si pasan de cuatro. Cada fichero dice en su portada qué es el otro,
porque viajan juntos.

El texto está **solo en `notas.json`**, que leen los dos: la fecha del corte, qué es el proyecto, el alcance, los
bloques de `cambios` con su *antes* / *ahora* / pregunta, las decisiones, las mejoras y las dudas abiertas. Es lo único
que se toca en un corte nuevo, y así el documento y la demo no pueden contar cosas distintas. La demo usa solo `corte`;
el documento lo usa entero.

### 15.2 La demo no es una maqueta

Playwright abre cada pantalla con el motor detrás y se queda con el HTML que produjo, después de fijar lo que React
guarda como propiedad y no como atributo (el valor de cada `select`, de cada `input`, el texto de cada `textarea`), que
si no se pierde al serializar. **No hay un segundo sitio donde se sumen horas**: las cifras son las que calculó el
motor en ese corte, así que la demo no puede desviarse del portal. Reescribir las pantallas a mano sí habría creado ese
segundo punto de cálculo, que es lo que todo el proyecto evita.

Lo que sobrevive al congelado es más de lo que parecía: **«Ver cálculo» y «Causa» son `<details>` nativos** (269 y 23
en el fichero), así que se abren sin JavaScript. La decisión de ADR-0045 de usar HTML en vez de un desplegable con
estado es lo que hace que la evidencia —fórmula, numerador, denominador, filas del Excel— se pueda revisar fuera de
esta máquina. También sobrevive el diseño adaptable: la misma hoja de estilos responde al ancho, y la mudanza del panel
de la pantalla (§14.4) se repite a mano con la misma media query, porque ahí no hay React que la decida.

Lo que no puede funcionar sin servidor —los filtros de los desplegables, escribir en Consulta, cargar un corte— se
intercepta con un único oyente en captura y saca un aviso abajo diciendo qué sí se puede hacer. Dejarlo mudo parece
roto; deshabilitarlo en gris parece que no existe.

### 15.3 Comprobado, no supuesto

`comprobar.mjs <fichero>` abre el HTML montado por `file://` y mide lo que importa. En el corte del 15/11:

- **0 peticiones a la red** en los dos ficheros (todo lo que no sea `file:` o `data:` cuenta como fallo).
- La demo: **50 pantallas**, una sola visible a la vez, **5 fuentes incrustadas**, 0 imágenes, sin errores de consola.
- El menú navega (`/chargeability` → `/chargeability/alertas`), una fila de tabla lleva a su pantalla
  (`/chargeability/foco?path=Supply+Chain+and+Engineering` desde el ranking de Foco) y **«← Todas las áreas» vuelve
  al hub** (ADR-0049).
- Un «Ver cálculo» se abre con **517 caracteres de evidencia dentro**.
- Al tocar un filtro sale el aviso, no el silencio.
- **Ninguna de las unidades que no se publican aparece** en el HTML montado.
- A 390 px: cabecera de **162 px** y primer título a **186 px**, las mismas cifras que el portal (desde ADR-0049, con
  la banda de marca y la vuelta al hub, 166 px y 190 px).
- El documento: 7 imágenes todas cargadas y **4 páginas con una sola visible** (`comprobar.mjs` avisa si pasan de
  cuatro); el navegador se mueve con el botón, con la flecha derecha, con `End` y desde el índice. Tampoco aquí
  aparece ninguna unidad de las que no se publican.
- **Con JavaScript desactivado, las 4 páginas se ven** y el navegador desaparece: el fichero sigue siendo un documento
  completo en un visor de correo o al imprimir a PDF, con un salto de hoja entre páginas.
- La página de los cambios: **4.472 px** (7.722 en una sola columna → 5.253 poniendo el texto y su captura en dos
  columnas → 4.472 recortando la prosa a frases cortas). El documento entero, **9.563 px** frente a los 23.579 de la
  versión de 18 páginas: menos de la mitad, y en cuatro pasos en vez de dieciocho.
- En la demo, **ninguna de las cinco marcas del marco de revisión** («Qué te pregunto», «Lo que te pregunto», «qué está
  mal», «Cómo comentarlo», «sin decidir») aparece en el HTML montado.
- Las siete capturas son las que usa el documento y ninguna de relleno: Resumen, Foco, las horas y el análisis a
  1.440 × 900, el lateral completo, el móvil a 390 px y un «Ver cálculo» abierto (con el corte, la fórmula, el
  numerador, el denominador, las 5.588 filas sumadas y el sha256 del fichero).

### 15.4 Lo que no se versiona, y lo que sí

Los generadores son texto y no llevan ninguna cifra: se versionan. **La salida no entra en el repositorio nunca**: los
dos guiones comparan la ruta con la raíz y se niegan a escribir dentro, por defecto escriben en la carpeta de los
extractos (que no es un repositorio git) y `.gitignore` lleva además `tools/revision/*.html` y `revision-capturas/` por
si alguien fuerza la ruta. Los dos ficheros dicen en su primera caja que son cifras reales y que no salen de Accenture,
y llevan la fecha del corte en la barra, en la portada y en el pie, para que dentro de dos semanas se note que ya no
son lo último.

## 16. Sexta vuelta: el portal deja de ser la aplicación y pasa a ser un área

Un compañero pasó su propia demo, **HR Hub · Iberia**: estas mismas pantallas reordenadas como **un hub con un área
por proyecto** de RR. HH., porque van a convivir varios. Eso obliga a decidir algo que hasta ahora no se había
planteado: quién se queda con la raíz. La respuesta no puede ser «el primero que llegó».

### 16.1 Lo que se integra

- **`/` es el menú inicial** (`components/pages/HubPage.tsx`): una tarjeta por área, la banda de marca arriba y nada
  más. Ni secciones, ni periodo, ni corte: esas tres cosas son de **un** área, y por eso el armazón se mudó de
  `app/layout.tsx` a `app/chargeability/layout.tsx`.
- **El portal entero cuelga de `/chargeability`.** El prefijo lo pone `href()` con `AREA` y `areaPath()` de
  `lib/cut.ts`, así que las páginas siguen escribiendo `/foco` y `/horas`: mover el área es cambiar una constante.
  Nueve ficheros tenían enlaces internos y solo dos necesitaron tocarse a mano.
- **El periodo y el corte suben a la banda de marca**, con la vuelta al hub («← Todas las áreas») y el nombre del
  área. La banda es pegajosa, para que el corte que se mira esté a la vista en cualquier punto de una tabla larga.
  En el lateral, rodeados de filtros de pantalla, parecían un filtro más; mandan sobre el área entera.
- **Las secciones, en dos bloques con rótulo:** «Para empezar» (Resumen, Foco, Análisis, Consulta) y «Y además»
  (Explorar, Evolución, Alertas, Cargar). Eran ocho seguidas y todas pesaban igual.

### 16.2 Lo que no se integra, y por qué

- **Los filtros por encima de las secciones.** Es el orden de su lateral y con cuatro secciones y cuatro filtros
  funciona. Aquí, medido en Foco: el panel de la página ocupa **1.113 px**, así que el menú quedaba a **1.129 px** de
  desplazamiento. Es el mismo error que ADR-0047 §7 corrigió en el móvil (~1.190 px antes de la primera cifra).
- **Quitar la evidencia.** Su demo no tiene **ni un solo** `<details>` en 8,6 MB: ningún «Ver cálculo», ninguna
  «Causa». Simplifica, y se lleva por delante lo único que este portal tiene y un cuadro de mandos no.
- **El inglés.** Se decide cuando el hub tenga más de un área dentro, no antes: es reescribir toda la copia.
- **Cifras en las áreas que no están construidas.** Las tarjetas de HC Plan, Supply & Demand, Talent Acquisition y
  Learning llevan su nombre y «Aún no integrada», sin un solo número. La de Chargeability lleva el titular de verdad
  del último corte, servido por `GET /api/cargable/report`.

### 16.3 Medido

- Foco, lateral: panel de **1.113 px**; con los filtros arriba, las secciones empezaban a **1.129 px**.
- Móvil (390 px): cabecera **107 px** + tira de secciones **59 px**, y el primer título a **190 px** frente a los
  186 px de la vuelta anterior: la vuelta al hub y la banda de marca cuestan 4 px.
- La demo pasa de 49 a **50 pantallas** (el hub es una más, y es la que abre) y `comprobar.mjs` añade una
  comprobación: desde el área se vuelve al hub.

## 17. Séptima vuelta: un solo perímetro, y viaja contigo

La comparación con la demo del compañero dejó una idea sin aplicar, y era la de fondo: en su portal el bloque de
filtros es **el mismo en todas las pantallas del área**. En el nuestro, «qué trozo de Iberia estoy mirando» estaba
escrito tres veces y las tres distinto —el Resumen por `country` + `l3`, Foco por `path` + cinco detalles, Horas y
Explorar solo por el nodo—, así que pasar de Foco al Resumen devolvía a Iberia entera y «Digital Core» ni siquiera se
escribía igual en las dos.

### 17.1 El modelo, una vez

`app/cargable/perimeter.py` es ahora el único sitio donde vive: un **nodo del árbol** con su ruta completa más los
**cinco filtros de detalle** que se le acumulan. Y con él, lo que se deduce del perímetro y antes se recalculaba en
cada módulo: qué filas lo componen, si le aplica un objetivo **oficial**, cómo se nombra y qué se puede seguir
eligiendo sin quedarse sin datos. No calcula ninguna cifra: elige filas.

- El **Resumen** lo adopta y pierde el suyo. `l3=` desaparece —un servicio es un nodo de profundidad 1— y la tabla
  principal pasa de «por l3 o por l4» a **los hijos del nodo**, que vale a cualquier profundidad (el árbol del
  extracto tiene L5 real) y en la raíz da exactamente las mismas filas que antes.
- Los **«(directos)»** se agrupan por su ruta, que nunca es un servicio, así que **no heredan el objetivo oficial**
  del padre. Y no llevan ruta en el payload: no son un nodo al que se pueda entrar.
- **Cada tabla ignora su propio filtro**, porque es donde se elige esa dimensión: con España puesto, la de países
  sigue entera y lo dice. Si lo aplicara, se quedaría con una fila y no habría desde dónde cambiar de país.
- El perímetro **viaja con cada enlace**, como el periodo y el corte.
- Lo dibuja **una sola pieza** (`components/shell/Perimetro.tsx`), que usan el Resumen y Foco con los mismos datos.

### 17.2 Lo que se midió

- Cuatro perímetros distintos sobre el corte del 15/11 —`Digital Core`+`Manager`, `Spain`, `Song`,
  `Digital Core > AI and Data`+`Spain`— dan en el Resumen y en Foco **la misma chargeability, el mismo FTE y la misma
  procedencia del objetivo**. Antes no había forma de comprobarlo: no se podía expresar el mismo perímetro en las dos.
- El Resumen pasa de **dos** dimensiones de corte a **seis**, sin un motor nuevo.

### 17.3 Un agujero que apareció por el camino

La lista de unidades que no se publican servía para **no listarlas**, y el único que además comprobaba lo que le
llegaba era el Resumen. En Foco, `?path=Commercial` entraba y la pantalla la enseñaba entera, con sus cifras y su
evidencia. Al vivir la guarda donde vive el perímetro (`perimeter.check`), vale para todas las pantallas a la vez, y
el error es el mismo que el de un nodo inexistente: así no se puede distinguir una unidad oculta de una que no existe.

### 17.4 Lo que queda a medias, a propósito

Horas y Explorar entienden el nodo pero no los filtros de detalle: sus motores cortan por unidad. Con un detalle
puesto sale un aviso que lo nombra, en vez de ignorarlo en silencio —que sería lo peor de los dos mundos: el perímetro
viaja, la pantalla lo ignora y las cifras no cuadran con las de la sección anterior sin que nada lo explique—.
Llevarles el perímetro completo obliga a tocar `views._subtree`, que usa media docena de vistas, y eso es un cambio
aparte.
