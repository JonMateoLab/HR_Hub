# SPP Monitor — CLAUDE.md

Centro de Gobierno Agéntico SPP · Fase 1 (Consulta + Diagnóstico) sobre el cierre PRD real. Local-first; migración posterior a Azure con la arquitectura de BigDealHunter.

## Empieza aquí (read-first)
| Pregunta | Documento |
|---|---|
| ¿Por qué existe y qué entra / qué no? | `docs/design/01-PRODUCT-STRATEGY.md` → `docs/design/02-PRD.md` §0-5, §17 |
| ¿Se sostiene? | `docs/design/10-VIABILITY.md` (léelo primero) |
| ¿De dónde sale cada número o regla? | `docs/design/15-KNOWLEDGE-LEDGER.md` (K-001…K-045) |
| ¿Cómo se construye cada motor? | `docs/design/03-TECHNICAL-DESIGN.md` §4-7 |
| ¿Cómo sabemos que el LLM y las alertas funcionan? | `docs/design/06-EVALUATION.md` |
| ¿Qué hay que construir ahora? | `HANDOFF.md` + `knowledge/plans/master-plan.md` |
| ¿Qué está roto o abierto? | `knowledge/reviews/known-issues.md` |
| ¿Cómo eran las dinámicas del PRD? | `../sources/reference/prd-close/FY27-09-Sep/pivot-definitions.txt` |
| ¿Semántica k$/k€ y GILC? | `../sources/n8n/conversational-qa-agent-v0.1-prompts.txt` · brain `offerings/_reference/accenture-management-reporting-metrics.md` |

## No negociables (PRD §4)
1. Todo número es trazable hasta las filas de Book1.
2. Motor determinista; **el LLM nunca calcula cifras**.
3. Reconciliación contra el PRD de referencia ≥98 % por hoja, con las diferencias explicadas, como puerta.
4. Unidades: k$ (Sales/Revenue/CCI/backlog) frente a k€ (Restated/PY). Nunca se mezclan.
5. Datos confidenciales: solo local; excepción: en Azure, solo dentro del tenant Accenture con private endpoints, West Europe, conforme a `docs/design/09-AZURE-ARCHITECTURE.md` §3 — requiere aprobación del data owner de SPP antes de M0. `../sources/`, `data/`, `exports/` y `reports/*.json` nunca van a git. Al LLM solo le llegan agregados.
6. Ninguna cifra inventada: un KPI sin fuente se muestra como "Sin fuente".
7. Acceso a datos tras `FinancialsRepository`; ni la UI ni el motor conocen Excel.

## Comandos de verificación
- `make setup`: uv venv con Python 3.12 (no el 3.14 del sistema) + `npm ci` en `frontend/`.
- `make verify`: `pytest -m "not data and not evals"` + `pytest -m data` (reconciliación real; se salta con aviso si faltan `../sources/`) + lint (ruff, eslint `--max-warnings 0`).
- `make dev`: API en `127.0.0.1:8000` + portal en `localhost:3001` (el 3000 lo usa otra app local).
- `python3 knowledge/_meta/audit.py` tras cualquier edición del vault (exit 0).

## Riesgos conocidos del entorno
- Proyecto en `~/Desktop/Song/Solutions/Internal Tools/SPPMonitor` desde el 2026-10-27 (ADR-0031; lectura y escritura verificadas). `~/Documents/SPPMonitor` es un enlace simbólico a esa carpeta, solo por compatibilidad.
- El PRD original (`../sources/reference/prd-close/FY27-09-Sep/PRD … (001).xlsx`) está **cifrado** (etiqueta de sensibilidad). Úsese `../sources/reference/prd-close/FY27-09-Sep/PRD … Unlocked.xlsx` como referencia.
- Excel: no automatizar con AppleScript (dejó libros abiertos y cerró uno sin guardar el 2026-10-26).
- El vault global (brain) en el Escritorio solo es accesible mediante `obsidian` CLI.
- Nunca dos `next dev` desde `frontend/` a la vez: comparten `.next` y el portal se rompe (páginas sin estilo, 404 en rutas nuevas, llamadas a la API equivocada) sin que sea un fallo del producto (ISSUE-188). Si hace falta un segundo servidor, arráncalo con su propio `NEXT_DIST_DIR` (p. ej. `NEXT_DIST_DIR=.next-test`, como hacen los tests); para grabar vídeo, un solo servidor.

## Chargeability Monitor y su Consulta (esta copia en Windows)
- Esta copia del proyecto tiene el portal de **Cargable** (`frontend/`, API `app.cargable.api` en `127.0.0.1:8100`, rutas `/api/cargable/*`). El portal SPP (Book1, `app.api.main`, puerto 8000) está en el backend pero **su frontend no está aquí**.
- **Arranque con un comando:** `powershell -ExecutionPolicy Bypass -File ..\arrancar-cargable.ps1` (compila el portal la primera vez, arranca API + portal en producción y abre http://localhost:3001; `-Parar` los cierra, `-Recompilar` fuerza `next build` tras cambiar el front). En producción el front no se recarga solo.
- **Foco (`/foco`, `app/cargable/focus.py`, `GET /api/cargable/focus`):** un perímetro que ACUMULA filtros (nodo del árbol + `level` + `country` + `mgmt_level` + `job_family` + `industry`), su desglose por cualquier dimensión y la evidencia de cada cifra («Ver cálculo»: corte, filtros, fórmula, numerador, denominador, objetivo y su procedencia, filas hoja y filas del Excel, fichero y sha256). Añade el **déficit neto en horas** (`chg_hrs − objetivo × std_hrs`) junto al gap en pp y a la monetizada, y los enseña juntos porque ordenan distinto (15/11: por horas Supply Chain and Engineering, por pp Client Groups, por monetizada Industry and Enterprise). No calcula nada: todo sale de `kpis.aggregate` + `with_effective_goal`, y hay tests que lo contrastan con `views`. **Un recorte filtrado nunca hereda el objetivo oficial** (spec §2.3) y la cobertura sobre Iberia está siempre a la vista. Tests: `test_cargable_focus.py`.
- **Consulta con hilo (`followup.py`):** la Consulta sigue **sin estado en el servidor**; el contexto viaja en `POST /api/cargable/ask` (`context` = los filtros de la pantalla, `previous` = el ámbito de la respuesta anterior, devuelto en `context_used`). El hilo manda sobre la pantalla. Las continuaciones se reconocen por **marcas explícitas** (`followup.MARKERS`), nunca por longitud ni por falta de verbo, y se dividen en las que **estrechan** («solo España»: sin contexto se NIEGAN, porque sin saber qué estrechaban no significan nada) y las que solo **añaden un corte** («y por país»: responden sobre Iberia y lo nombran). Lo que no sabe hacer (`followup.UNSUPPORTED`: ordenar, referirse a una fila por su posición, exportar, graficar) lo dice con nombre y sin perder el hilo. **Heredar nunca es silencioso**: va en `understood` y en `assumptions`. Antes de esto, «solo España» caía en las reglas por palabras clave y devolvía el ranking de países de toda Iberia sin avisar: una respuesta plausible y equivocada. `understand.read_scope` es la mitad de `parse` que lee el ámbito sin exigir intención ni dimensión. Tests: `test_cargable_followup.py`.
- **Consulta (`/ask`) es de Cargable, no del motor de SPP:** `app/cargable/ask.py` + `POST /api/cargable/ask`. Determinista y sin estado, sin LLM: mapea la pregunta por palabras clave a una vista (`views`/`alerts`) y formatea sus cifras; lo que no entiende lo rechaza con sugerencias. Para añadir una pregunta, añade un intent en `ask.answer` y un test en `tests/cargable/test_cargable_ask.py`.
- **Resumen (la home) = informe filtrable:** `GET /api/cargable/report?period&country&l3&as_of` (`app/cargable/report.py`, `ReportPage.tsx`), con la estructura del resumen ejecutivo del correo: tarjetas PTD y QTD, FTE (con reparto por país), variación monetizada, tiempo no cargable, conclusiones automáticas por reglas, tablas por servicio / nivel / país y la tendencia por corte; todo sigue los filtros. Filtro L3 → la tabla pasa a sus **Org Unit L4** (los «(directos)» son personas del propio L3); filtro país (con o sin L3) → objetivo **dinámico** (estimado, «~»: no hay objetivo oficial por país). Sin filtros coincide exactamente con `/views/service` y `/summary`. Los filtros viven en la URL (`?country=&l3=`). Las tres tablas salen ordenadas por FTE descendente (se puede reordenar con las cabeceras). La barra de tiempo no cargable usa escala ampliada: la barra completa es el 20 % de las horas disponibles (`CategoryBar scaleMax={0.2}`; si la selección supera el 20 % la escala crece sola y una nota la indica). **Solo PTD y QTD: YTD no existe en los ficheros** (FY27 empezó el 1/09, hoy sería igual a QTD); se añadirá cuando haya trimestres cerrados. Las unidades ocultas no se ofrecen como filtro. Tests: `test_cargable_report.py` y `test_cargable_report_data.py` (este contrasta con las cifras del correo oficial).
- **Consulta lee la pregunta por piezas** (`app/cargable/understand.py` + `explain.py`, antes que las reglas por palabras clave de `ask.py`): QUÉ se pide (problemas / por qué / dónde subió o bajó / un desglose «por X»), SOBRE QUÉ (un nodo con su ruta —«AI&Data de Digital Core» = «Digital Core > AI and Data»—, un país, una industria, un nivel) y CÓMO se corta (Job Family Group, país, nivel, industria…). Los nombres salen de los datos del corte; «&» = «and», sin acentos, y un nombre de ≥3 palabras responde a sus iniciales («HPS»). **Si un nombre es ambiguo no se adivina**: devuelve botones (`clarify_options[].question` lleva la pregunta completa) —p. ej. HPS es industria y unidad organizativa; «como industria» decide—. Lo que no sabe ubicar (sin ningún nombre) cae en las reglas antiguas. Las cifras son las de las vistas del portal. **Banco de preguntas:** `test_cargable_understand.py` (lectura), `test_cargable_explain.py` (respuestas, sintético) y `test_cargable_question_bank_data.py` (preguntas reales, contrastadas con las vistas): cuando una pregunta falle, se añade ahí con la respuesta que debía dar.
- **Alertas con caché:** `alerts.evaluate_for(repo, load, period)` calcula una vez (unos 7 s por periodo) y sirve de memoria; la clave es corte + corte anterior + periodo + fecha de `config/cargable/alerts.yaml`, así que un corte nuevo o editar las reglas recalcula solo. Con `CARGABLE_WARM_ALERTS=1` (lo ponen `arrancar-cargable.ps1` y `.claude/cargable-api.mjs`) la API las calcula al arrancar; la primera petición espera ~7-14 s y las siguientes tardan ~100 ms. El dict devuelto es compartido: no se muta.
- **Unidades ocultas (Commercial, Strategy & Consulting):** `config/cargable/hidden_units.yaml`, dos listas. `hidden_units`: no se listan ni se nombran en servicios, árbol, puente, evolución, calidad (evidencia, comprobaciones de la ingesta y su recuento) ni Consulta (que solo responde «No se muestran datos de X»). `no_people_units` (solo Commercial): además, si tiene FTE en el PTD de un corte salta la alerta de calidad `unit-with-people` (ALERTA), la única forma en que se nombra y sin ninguna cifra (valor 1/0, evidencia solo con el nombre); con los datos reales salta en los cortes del 15/09 y del 15/10. Los totales de Iberia las siguen incluyendo (reconcilian con el informe oficial). Para ocultar otra unidad, una línea en el YAML. Las horas sin FTE no disparan `unit-with-people` (las cubre `qtd-hours-without-fte`).
- **Tests en Windows:** `SPP_CLAUDE_SLOT_DIR` a una carpeta limpia y `--basetemp` propio si `%TEMP%` da `PermissionError`. `llm.py` usa `msvcrt` en lugar de `fcntl`; los tests POSIX (uid, modos, `SIGALRM`) se saltan en Windows. Sin `../sources/` los tests `-m data` se saltan. `test_glossary_has_no_figures` prohíbe cifras del cierre en el glosario pero admite los ejemplos de formato de B2B (decisión 2026-11-16, ISSUE-181) y las referencias `(K-nnn)`.

## Convenciones (de BigDealHunter)
- Frontend: `lib/api.ts` → `apiFetch`, nunca `fetch` directo.
- Una función, un punto de cálculo por cantidad mostrada (`engine/kpis.py`).
- ADR por cada decisión (`knowledge/decisions/adr-NNNN-*.md`). Las issues viven en `knowledge/reviews/known-issues.md`.
- Al final de cada sesión: actualizar `.claude/sessions.md`.
