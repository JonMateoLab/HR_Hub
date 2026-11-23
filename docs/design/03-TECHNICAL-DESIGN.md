---
title: TDS — SPP Monitor
slug: spp-monitor-tds
status: Draft · v1.0 · 2026-10-26
---

# TDS — SPP Monitor

**Companion to:** `docs/design/02-PRD.md` · **Product:** SPP Monitor (Centro de Gobierno Agéntico, Fase 1) · **Owner:** el equipo del proyecto · **Reviewers:** controller (producto y cifras), un controller de SPP (piloto).

## Qué cambió respecto al PRD
- La lente **Responsable** (P2) se añadió durante el diseño: la hoja tiene 7 bloques por líder (K-018). Ya está reflejada en PRD FR-06.
- Las vistas no se escriben a mano: se **generan** desde las definiciones de las dinámicas del PRD (§5.1). Así la reconciliación es una propiedad del sistema y no un esfuerzo manual.

## Review log (Step 5)
| Gate | Veredicto | Nota |
|---|---|---|
| Provenance | pass | Toda cifra del PRD/TDS cita una fila K-/A- |
| Reconciliation | pass | Cifras de la demo de PRD §9 = K-005 (68.491 · −5.372 · 31.117 · 1.254). −5.372 / 73.864 = −7,3 %. CCI% 20.941 / 68.491 = 30,6 % |
| Falsifiability | pass | S1-S5 y NFR-01…09 con umbral |
| Trace | pass | Tabla FR → TDS en el Apéndice A |
| Differentiation | pass | Los 7 "solo nosotros" del ledger aparecen en §4, §5, §6 y §7 |
| Invariants | pass | §9 lista los invariantes y su test |
| Evaluation | pass | `docs/design/06-EVALUATION.md` cubre Diagnóstico y Consulta |
| Domain expert | warn | No hay una skill experta en finanzas de gestión Accenture (MMB/PRD). Se genera `accenture-mgmt-reporting-expert` (Step 5) desde el ledger |

## 0 · Contenido
1 Arquitectura · 2 Frontend · 3 Backend · 4 Ingesta + calidad · 5 Motor PRD Close · 6 Diagnóstico · 7 Consulta · 8 API · 9 Invariantes y tests · 10 Seguridad · 11 Despliegue y migración · 12 Fallos · 13 Hitos · 14 Matriz de prioridades · 15 Preguntas abiertas · Apéndices.

## 1 · Arquitectura del sistema
```
 Book1.xlsx ──► [Ingesta+DQ] ──► FinancialsRepository ──► [Motor PRD Close] ──► vistas (DataFrame)
  (data/inbox)    validate/normalise   (interfaz)             config/views/*.yaml      │
                                       ├ ExcelParquetRepo (local)                     ├► [Diagnóstico] → alertas
 PRD ref .xlsx ─► [Extractor de        └ PostgresRepo (Azure, v2)                     ├► [Reconciliación] → informe
                  dinámicas] → config/views/*.yaml                                    ├► [Exportador xlsx]
                                                                                       └► FastAPI ─► Next.js portal
                                                       claude -p ─► MCP server (tools sobre FastAPI/motor) ◄┘ Consulta
```
- **Límites:** solo la ingesta conoce Excel. El motor trabaja sobre un `pandas.DataFrame` con columnas canónicas. La UI habla únicamente con la API.
- **Estado:** `data/` (gitignored) guarda `loads/<load_id>/fact.parquet`, `manifest.json` (hash, fecha, filas) y `missing_rev_tracking.sqlite`.

## 2 · Frontend
- **Stack:** Next.js 15 (App Router) + React 19 + TypeScript + Tailwind 4, como BigDealHunter (K-043). `lib/api.ts` con `apiFetch`; nada de `fetch` directo (convención de BigDealHunter).
- **Pantallas ↔ PRD §9:**
  - `/` (carga + estado)
  - `/quality`
  - `/lens/[cg-lead|top-clients|clusters|mid-market|responsable]`
  - `/alerts`
  - `/explore/[view]?path=…` (desglose)
  - `/missing-rev`
  - `/ask` (Consulta)
  - `/reconciliation`
- **Estética:** el **sistema de diseño de la casa** (`~/.claude/skills/deliver/references/design-system.md` + `product-ui-reference.md`, app de referencia ChurnSight): light-default calmo (canvas #FAFAF9, ink #1A1A1A, hairlines), **un solo acento desaturado**, tokens de dinero (positive/negative/warning) solo para P&L, Geist con numerales tabulares, cards `rounded-2xl` con moderación. La maqueta de la presentación (fondo oscuro + morado Accenture) **no** es la referencia visual; solo inspira la estructura (niveles, agentes, tarjetas de estado). *(Amended 2026-10-26 por ADR-0008, petición del usuario.)*
- **Formato:** números `es-ES` con unidad explícita (k$, k€, %, pp); valores negativos en rojo más el signo, nunca solo color (NFR-09).
- **Estado:** URL como fuente de verdad (lente, filtros y ruta de desglose), para poder compartir enlaces.
- **i18n:** UI en español; las etiquetas del dato se muestran tal cual.

## 3 · Backend
- **Stack:** Python 3.12 + FastAPI + pandas + pyarrow + openpyxl, con pydantic para las configuraciones. `uv` (o venv) con dependencias fijadas. El Python 3.14 del sistema no se usa (BigDealHunter lo excluye).
- **Capas:**
  - `app/ingest/` (lectura, validación y normalización)
  - `app/repo/` (interfaz `FinancialsRepository` + `ParquetRepository`)
  - `app/engine/` (kpis, views, pivot_extract, reconcile, export)
  - `app/agents/diagnostico/`
  - `app/agents/consulta/` (MCP server + wrapper CLI)
  - `app/api/routers/`
- **Configuración sobre código:**
  - `config/columns.yaml` (esquema esperado + tipos);
  - `config/normalisation.yaml` (alias de etiquetas);
  - `config/views/*.yaml` (generado);
  - `config/lenses.yaml`;
  - `config/alerts.yaml`.

## 4 · Motor: Ingesta y calidad (FR-01, FR-02)
- **Entrada:** `.xlsx` con cabecera en la fila 1 (K-001). Lectura con `pandas.read_excel(engine="openpyxl", keep_default_na=False, na_values=[""])`: solo la celda vacía es faltante; "N/A" es una etiqueta real (Country/ Location). *(Amended 2026-10-26 by ADR-0011.)* Se normalizan los nombres de columna (`' '.join(c.split())`, lo que convierte el `\n` de "CTD\nRev" en espacio).
- **Validación:** el conjunto de columnas debe coincidir con `columns.yaml` (95). Error 422 con `missing`/`unexpected`. Las métricas deben ser numéricas o vacías; los vacíos se tratan como 0 en las sumas.
- **Normalización** (no destructiva):
  - columna `*_raw` para cada dimensión modificada;
  - `strip()` y colapso de espacios;
  - alias de `normalisation.yaml` (p. ej. `Industrials→INDUSTRIALS`, `Technology Services→TECHNOLOGY SERVICES`, `International Managed→Internat. Managed`).
  - El valor `0` se conserva como categoría (el PRD lo muestra como "0") y se etiqueta en la UI como "Sin asignar (0)".
  - Para reconciliar se comparan los valores *raw*. Las vistas de negocio usan los normalizados, salvo que `views/*.yaml` diga `match: raw`.
- **Calidad** (`reports/dq.json`):
  1. Dimensiones con 0 o vacío, con su impacto en Sales/Rev/Plan.
  2. Familias de alias detectadas (variantes de mayúsculas o espacios).
  3. KPIs no definidos (denominador 0 con numerador ≠ 0, el caso #DIV/0! o GILC absurdo con PY≈0). Umbral: |GILC| > 10 → flag "GILC no significativo".
  4. Filas con Month/Quarter = 0.
  5. Coherencia B/(W) estándar vs Operations (K-015).
- **Salida:** `fact.parquet` + `manifest.json` (sha256 del fichero, n.º de filas por `B`, periodo detectado = Quarter/Month mayoritario).
- **Anclas:** K-001, K-003, K-004, K-007, K-008.

## 5 · Motor: PRD Close (FR-03, FR-04, FR-05, FR-12)
### 5.1 Extractor de dinámicas (`engine/pivot_extract.py`)
- Lee un PRD de referencia desbloqueado (zip OOXML) y para cada `pivotTable*.xml` obtiene: hoja, nombre, `location`, `rowFields`, `pageFields` (selección + elementos ocultos), elementos ocultos de las filas y `dataFields` (nombre mostrado → campo de caché).
- Atención: el índice `item` de un `pageField` apunta a `pivotField.items[i].x`, no directamente a `sharedItems`. Hay que resolver el doble salto. Sin hacerlo, el filtro de MM se leería como "G2K" en vez de "MM-PRD".
- Escribe `config/views/<sheet>[-<block>].yaml`, que se versiona. Se regenera solo si cambia el PRD de referencia, y el diff se revisa.
- Prototipo: `../sources/reference/prd-close/FY27-09-Sep/pivot-definitions.txt` (generado en sesión).

### 5.2 KPIs (`engine/kpis.py`)
Función pura `compute_kpis(sums: Series) -> dict`. Literales del PRD (K-012), siempre sobre sumas del grupo (K-013):
```
CCI%            = 0 if Rev==0 else CCI/Rev
B2B             = 0 if Rev==0 else Sales/Rev
Sales GILC%     = 0 if SalesPY==0 else SalesRestated/SalesPY − 1        # k€/k€ (K-030/031)
Rev GILC%       = 0 if RevPY==0 else RevRestated/RevPY − 1
CCI% Plan       = 0 if RevPlan==0 else CCIPlan/RevPlan
CCI% B/(W) Plan = CCI% − CCI% Plan                                      # pp
CCI% LFY        = 0 if RevPY==0 else CCIPY/RevPY
CCI% B/(W) LFY  = CCI% − CCI% LFY
RevTot          = Rev + MissingRev
CCI% inclMR     = 0 if RevTot==0 else (CCI+MissingCCI)/RevTot
Rev GILC% inclMR= 0 if RevPY==0 else (RevTot·RevRestated/Rev)/RevPY − 1  # Rev=0 → 0 (Excel #DIV/0! → flag DQ)
BD B/(W) Plan   = BDPlan − BDActualRestated                          # k€ (SUPUESTO A-005, ADR-0017)
CTD CCI% LM     = 0 if CTDRev==0 else CTDCI/CTDRev ;  EAC CCI% LM idem
Sales/Rev B/(W) Plan = columna base (estándar u Operations según la vista, K-015)
```
- **Unidades:** cada KPI declara su unidad (k$, k€, ratio, pp) en `kpis.py`. La API la devuelve con el valor.
- **Una función, un punto de cálculo** por cantidad mostrada (lección de ChurnSight).
- **Residuo flotante:** toda suma con |x| < `ZERO_EPS = 1e-9` se trata como 0 antes de aplicar las guardas `IF(x=0,0,...)`, igual que Excel. *(Amended 2026-10-26 by ADR-0014.)*

### 5.3 Vistas (`engine/views.py`)
- **Una vista se define por:** `filters` (dimensión → `include` / `exclude`, incluidos los ocultos), `rows` (lista ordenada de dimensiones), `hidden_row_items`, `columns` (lista de KPIs con nombre mostrado y variante B/(W)), `subtotals: true` y `grand_total: true`.
- **Algoritmo:**
  1. Filtrar. Con `match: raw` las etiquetas se comparan como Excel: sin distinguir mayúsculas (Industrials = INDUSTRIALS) y conservando espacios finales ("Consumer "). *(Amended 2026-10-26 by ADR-0012.)*
  2. `groupby(rows, dropna=False)` sobre las medidas base.
  3. Subtotales por nivel con `groupby` de los prefijos.
  4. `compute_kpis` en cada nodo.
  5. Ordenar como Excel: según el `sortType` de la dinámica (por etiqueta o por KPI) y, si no declara ninguno, por primera aparición en Book1; no alfabético por defecto. *(Amended 2026-10-26 by ADR-0013.)*
- **Salida:** un árbol `ViewNode{path, label, level, kpis, children}`.
- **Responsable:** 7 vistas, una por bloque, con `rows: [Sub-Ind, Master Client]` e `include` = los Sub-Ind visibles de cada bloque (K-018).
- **SG:** 3 vistas (MTD/QTD/YTD) + 3 por país (caché 3).
- **Summary:** no es una dinámica; es un alias de la vista SG-YTD (K-021). Se implementa como `view: summary` con `source_view: sg-ytd`, sin definición propia. *(Amended 2026-10-26 by ADR-0016.)*
- **Filtros globales (FR-12):** se aplican antes del filtro de la vista, igual que un filtro de página.

### 5.4 Reconciliación (`engine/reconcile.py`)
- Lee cada hoja del PRD de referencia (valores), localiza la fila de cabecera (la que contiene el nombre del primer `rowField`) y empareja filas por la ruta de etiquetas (rellenando hacia abajo las celdas vacías de los niveles superiores, como hace el diseño tabular de Excel) y columnas por el nombre mostrado tras `strip()`.
- **Compara** con tolerancia 0,05 en importes y 0,005 en ratios. Excel `#DIV/0!` ↔ motor `None` cuenta como coincidencia más un flag DQ.
- **Etiquetas y diagnóstico:** `config/reconcile.yaml` declara equivalencias de etiqueta (MM: "0" ↔ "Consumer "); `engine/prd_cache.py` lee la caché del PRD solo para diagnosticar (con sus etiquetas MM y Cluster cuadran al 100 %, K-061). MM queda como brecha documentada con suelo del 90 % en los tests; el resto exige ≥ 98 %. *(Amended 2026-10-26 by ADR-0015.)*
- **Clasifica** cada diferencia en: `reclasificación` (la misma cifra aparece en otro grupo hermano), `etiqueta` (alias o espacio), `desconocida`.
- **Salida:** `reports/reconciliation.md` + `.json` con el % por hoja. Medición actual: Sub CG 215/215 (K-016, viability B1).

### 5.5 Exportador (`engine/export.py`)
- openpyxl, una hoja por vista, la misma cabecera de columnas que el PRD y filas con sangría por nivel. Sin dinámicas reales: valores estáticos y una hoja `_meta` (load hash, fecha, versión del motor).
- Determinista: sin timestamps dentro de las celdas, y el `docProps` modified se fija al timestamp de la carga.

## 6 · Agente Diagnóstico (FR-09, FR-10)
- **`config/alerts.yaml`:**
```yaml
- id: rev-vs-plan
  metric: Revenue B/(W) Plan %      # (Rev − RevPlan) / RevPlan
  levels: [summary, sub_cg, cluster, mm_cluster, responsable_block]
  threshold: {lt: -0.05}
  severity_bands: {alerta: -0.10, revisar: -0.05}
  min_abs: 100          # k$; ignora desviaciones irrelevantes
  explain_by: [Master Client Level 1 Name, Contract Name]
  action_template: "Revisar con el responsable de {top1} el gap de {gap} k$ vs plan."
  status: provisional   # D5
```
  *(Amended 2026-10-26 by ADR-0018: `min_abs` por regla con nota; reglas `cci-vs-lfy` y `missing-rev-client` deshabilitadas con motivo; niveles `sub_ind` y `client` excluidos; `suppress_unmapped`; tarjetas con B/(W) estándar; `value`/`threshold`/`gap_abs` en la unidad de `unit`, `gap_abs` = desviación frente a plan.)*
  Reglas iniciales (D5): Rev B/(W) Plan %, CCI% B/(W) Plan (pp), Sales B/(W) Plan %, CCI% B/(W) LFY, Missing Rev por cliente > 100 k$, DQ sin mapear > 0 y coherencia B/(W).
- **Algoritmo:** para cada nivel y cada nodo, calcular la métrica y comparar con el umbral (y `min_abs`). Si se dispara, la **causa** es el top 3 de hijos por contribución a la desviación: Δ del hijo / Δ del padre. Para métricas en pp, la contribución es `(CCI_hijo − CCIPlan%·Rev_hijo)`. La acción sale de la plantilla.
- Determinista: sin LLM en v1.
- **Severidad:** ALERTA / REVISAR / OK por nivel (tarjetas de la maqueta).
- **Salida:** `Alert{id, rule, level, path, value, threshold, gap_abs, unit, severity, contributors[3], action, drill_link}`.
- **Estado vacío:** si un nivel no tiene alertas, se muestran el mensaje "Sin alertas" y los umbrales activos.

## 7 · Agente Consulta (FR-11)
- **Runtime local:** `claude -p "<pregunta>" --output-format json --mcp-config config/mcp.json --allowedTools "mcp__spp__*" --append-system-prompt-file app/agents/consulta/prompts/v1/system.md` (los flags exactos se verifican en el build con `claude --help`). Lo invoca la API (`POST /api/ask`) como subproceso, con timeout de 60 s (NFR-06).
- **Servidor MCP `spp`** (Python, stdio). Herramientas de solo lectura sobre el motor:
  - `list_dimensions()`
  - `list_values(dimension, filter?)`
  - `get_kpis(filters, group_by?)`
  - `get_view(view_id, path?)`
  - `top_contributors(metric, filters, by, n)`
  - `get_alerts(level?)`
  - `explain_kpi(name)`
  - `make_table(view_or_metric, filters, by, columns?)` → `TableSpec{id, title, columns[{key, label, unit}], rows[]}` y `make_kpi(metric, filters)` → `KpiSpec{id, label, value, unit, vs}`; ambos con valores del motor (ADR-0010)
  - `make_chart(kind, metric, filters, by, n?)` → `ChartSpec{id, kind: bar|line|stacked_bar|waterfall, title, unit, series[{name, points[{label, value}]}], source:{tool, args_hash}}` — los valores los calcula el motor (FR-13, ADR-0007)

  Todas devuelven agregados (máximo 200 filas) y nunca filas de Book1 con datos de contrato completos. Cada llamada se registra (`logs/consulta.jsonl`: pregunta, tools, argumentos, hash de la respuesta).
- **Capa semántica (ADR-0010):** `config/semantic_layer.yaml` es la fuente única de dimensiones, jerarquías válidas (Cluster no cuelga de Sub-Ind, K-058), medidas con unidad y aditividad (K-056), sinónimos ES/EN y alias de entidades. Las herramientas MCP validan contra él y el prompt se renderiza desde él. *(Amended 2026-10-26 by ADR-0010.)*
- **Prompt v1** (versionado en una carpeta, con frontmatter): semántica de negocio y sinónimos de K-032, reglas de moneda de K-030 (k$ por defecto; k€ solo para GILC/restated), "toda cifra debe venir de una herramienta; si no la hay, di que no lo sabes", formato en español con unidades y la vista enlazada.
- **Fencing:** las etiquetas del dato (nombres de cliente o contrato) se tratan como contenido no confiable, delimitado y nunca instrucción.
- **Verificación post-respuesta:** cada número de la respuesta debe aparecer en algún resultado de herramienta de la misma sesión (con redondeo). Si no, la respuesta se marca "no verificada" y no se muestra. No hay fallback silencioso.
- **Formato de salida (FR-13):** `answer_md` es GFM. Los gráficos se insertan como bloque ```` ```chart {"id": "<ChartSpec.id>"} ```` ````; el LLM solo referencia el `id` devuelto por `make_chart`, nunca escribe valores. La API resuelve cada id contra el registro de llamadas de la sesión y devuelve `charts[]` y `components[]` (table, kpi, chart, alert_list; bloque ```` ```ui {"id"} ````, ADR-0010); un id desconocido marca la respuesta como no verificada.
- **Render (frontend):** `react-markdown` + `remark-gfm`, con `skipHtml` y sin `rehype-raw` (contenido no confiable); enlaces internos solo a rutas del portal. Gráficos con Recharts, paleta del sistema de diseño, unidad en el eje y pie "Fuente: motor · <tool>"; accesibles (tabla de datos alternativa).
- **Historial por usuario (FR-14, ADR-0009):** `ConversationStore` (interfaz) con `SqliteConversationStore` en `data/consulta.sqlite` (local) y `PostgresConversationStore` en Azure. Tablas `conversation(id, user, title, created_at, updated_at, load_id, context)` y `turn(id, conversation_id, seq, question, answer_md, charts_json, components_json, tool_calls_json, verified, error, created_at)`, con `components_json` y `error` anulables *(Amended 2026-10-26: columnas confirmadas en `backend/app/consulta/store.py:40-52`; el TDS no las listaba)*; índice `(user, updated_at)`; FK con borrado en cascada. **Identidad** en un único punto (`app/api/identity.py`): local = `SPP_USER` o el login del sistema; Azure = cabecera de Easy Auth `X-MS-CLIENT-PRINCIPAL-NAME` (nunca un parámetro que mande el navegador). Toda consulta al store filtra por usuario. Retención: sin caducidad en v1 (ISSUE-011; propuesta en ADR-0023). Clave de usuario en Azure: ADR-0022 (`oid`).
- **Migración:** la interfaz `ConsultaBackend` tiene la implementación `ClaudeCodeCli` (local) y `AzureOpenAI`. *(Amended 2026-10-26: `ConsultaBackend` **aún no es una interfaz**. Hoy `POST /api/ask` llama a `app/consulta/runner.py: run_consulta`, que usa `agents/consulta/agent.py: answer()` por subproceso `claude -p`. Extraer la interfaz es el paso M1 de 09 §9 / §8.2.)*
- **Runtime en Azure (contraparte de `claude -p`):** *(Amended 2026-10-26 por `09-AZURE-ARCHITECTURE.md` §7, ADR-0021.)* `AzureOpenAI` ejecuta un bucle de function calling contra el despliegue `consulta` con las mismas herramientas `ConsultaTools` **en proceso** (sin MCP ni `claude`), autenticado con token de Entra de la identidad gestionada (sin claves, `disableLocalAuth`), por private endpoint, SKU `DataZoneStandard` West Europe. Selector `SPP_CONSULTA_BACKEND` (`claude-cli` | `azure-openai`). Se conservan verificación, fence de etiquetas y "no verificada = oculta". Requiere aprobación del data owner de SPP; el golden set se mide de nuevo sobre el modelo de Azure.

## 8 · Contrato de API (FastAPI)
| Método | Ruta | Respuesta |
|---|---|---|
| POST | `/api/loads` (multipart o `{path}`) | `Load{id, period, rows_by_source, sha256, dq_summary}` |
| GET | `/api/loads/current` | Load |
| GET | `/api/quality` | DQReport |
| GET | `/api/views` · `/api/views/{id}?filters=…&path=…` | lista · ViewNode (árbol, profundidad 2 a partir de `path`) |
| GET | `/api/lenses/{lens}` | `{cards[KpiCard], view, alerts[]}` |
| GET | `/api/drill?view=…&path=…` | filas hijas + filas de Book1 (paginado) + fórmula |
| GET | `/api/alerts?level=…` | Alert[] |
| GET/PUT | `/api/missing-rev` | filas + tracking |
| POST | `/api/ask` (`{question, conversation_id?, context?}`) | `{conversation_id, turn_id, answer_md, charts[ChartSpec], components[UiComponent], tool_calls[], verified: bool} *(Amended 2026-10-26 by ADR-0010.)*` |
| GET | `/api/me` | `{user, source: local|easy-auth}` |
| GET | `/api/conversations` | `[{id, title, created_at, updated_at, turns, load_id}]` del usuario actual |
| GET/PATCH/DELETE | `/api/conversations/{id}` | turnos completos · renombrar · borrar (solo propietario; ajeno → 404) |
| GET | `/api/reconciliation` | informe por hoja |
| GET | `/api/export.xlsx` | fichero |

`KpiCard{kpi, value, unit, vs_plan, vs_lfy, severity}`.

## 9 · Invariantes y plan de tests
- **Invariantes** (test de propiedades, pytest + hypothesis):
  1. La suma de las medidas base de los hijos = la del padre en cada nodo.
  2. El grand total de una vista sin filtros = el total MMB de Book1.
  3. Los ratios se calculan sobre las sumas, nunca como suma de ratios.
  4. Ninguna operación mezcla columnas k$ y k€ (test sobre la tabla de unidades de `kpis.py`).
  5. Determinismo: mismo hash de salida en dos ejecuciones.
  6. Ningún `.xlsx`/`.parquet` en git.
- **Carriles:**
  - `pytest -m "not data"`: unit con fixtures sintéticos pequeños, etiquetados como sintéticos;
  - `pytest -m data`: reconciliación contra `../sources/` reales, que se salta con aviso explícito si faltan (no "pasa");
  - `pytest -m evals`: golden set de Consulta, que llama a `claude` y es opt-in.
- **Ensayo:** guion de PRD §9 con F1-F5. Playwright smoke de las 5 lentes.

## 10 · Seguridad y privacidad
- Los datos financieros son confidenciales de Accenture. Solo local; `../sources/`, `data/`, `reports/*.json` y `exports/` en `.gitignore`.
- La API escucha solo en `127.0.0.1`. CORS restringido a `localhost:3000`.
- **Variante Azure** *(Amended 2026-10-26 por `09-AZURE-ARCHITECTURE.md` §2-3, §6; ADR-0019, ADR-0021)*: ya no es solo `127.0.0.1`. Todo dentro del tenant Accenture, West Europe, sin réplicas geo. Postgres, Blob, Key Vault y Azure OpenAI con acceso público desactivado y private endpoints en una VNet; sin claves de Storage ni de OpenAI (identidad gestionada). Solo el frontend tiene ingreso externo, con Easy Auth de Entra ID y acceso por grupo; la API es interna y recibe `X-MS-CLIENT-PRINCIPAL-NAME` del proxy del frontend (el navegador nunca la alcanza). Clasificación C3 (nivel contrato) / C2 (agregados) / C1 (sin datos); la telemetría solo lleva hashes. Prerrequisito: aprobación del data owner de SPP antes de M0.
- El LLM recibe solo agregados (D3, ADR-0004). Las herramientas MCP limitan filas y columnas.
- El PRD original cifrado nunca se procesa (no es legible). La copia desbloqueada se usa solo como referencia de reconciliación.

## 11 · Despliegue, empaquetado y migración
- **Local:** `make setup` (uv + npm ci), `make dev` (uvicorn :8000 + next dev :3000), `make verify`. Sin Docker obligatorio. `docker-compose.yml` opcional con la misma paridad que BigDealHunter.
- **Migración a Azure** *(Amended 2026-10-26: sustituye la mención a `docs/azure-migration.md`; la nota vigente es `docs/design/09-AZURE-ARCHITECTURE.md`, con Bicep v0 en `infra/azure/`, validado con `az bicep build` y **nunca desplegado**)*. Resumen (detalle, costes y riesgos en 09):

| Local | Azure |
|---|---|
| ParquetRepository | Postgres Flexible Server 16 (`loads`, `fact`, `current_load`; ADR-0020 pendiente de M2) + snapshot Parquet en Blob |
| Book1 y exportaciones en disco | Blob con contenedores por sensibilidad: `book1-raw`, `loads`, `reference` (C3) y `exports` (C2); la subida pasa por la API, sin SAS desde el navegador |
| uvicorn | Container App API (ingreso interno) |
| next | Container App frontend (ingreso externo, Easy Auth) |
| ClaudeCodeCli | AzureOpenAI por identidad gestionada (ADR-0021) |
| sqlite tracking y conversaciones | Postgres |
| login local | Entra ID, Easy Auth, acceso por grupo (ADR-0019) |

  Secretos en Key Vault (RBAC, solo privado) vía referencias; VNet con private endpoints para Postgres, Blob, OpenAI y Key Vault; App Insights y Log Analytics. **Sin Redis, Celery ni worker:** la ingesta mensual es un Container Apps Job (manual por defecto, idempotente por `sha256`), igual que `migrate` (Alembic).
- **Preflight:** comparar la cabeza de migraciones con la imagen desplegada (K-044).

## 12 · Comportamiento ante fallos
| Fallo | Comportamiento |
|---|---|
| Book1 inválido | Rechazo con el diff de columnas; se mantiene la carga anterior |
| PRD de referencia ausente | El portal funciona; reconciliación "no disponible" (no 100 %) |
| `claude` no instalado, sin sesión o timeout | `/ask` responde "Consulta no disponible: <motivo>"; nunca una cifra |
| Respuesta no verificada | Se oculta y se registra |
| KPI con denominador 0 | 0 como Excel, más el flag DQ "no significativo" |

## 13 · Hitos (master plan)
- **T1 · Día 1 — Motor:** ingesta + DQ + kpis + extractor + vistas + reconciliación de las 12 hojas. Puerta: S1 y S4.
- **T2 · Día 2 — API + exportación + Diagnóstico.** Puerta: alertas de F1 entre 3 y 10 por lente.
- **T3 · Día 3 — Portal** (5 lentes, desglose, calidad, Missing Rev, reconciliación). Puerta: guion de la demo.
- **T4 · Día 4 — Consulta** (MCP + CLI + verificación) + golden set. Puerta: S3.
- **T5 · Día 5 — Endurecer:** gates de persona/adversarial, nota de migración + Bicep v0, vault auditado y ensayo.

## 14 · Matriz de prioridades
| Capacidad | v1 | Post-v1 | Después | Motivo |
|---|---|---|---|---|
| Ingesta + DQ | ✅ | | | Base |
| 12 vistas + reconciliación | ✅ | | | Credibilidad |
| Exportación xlsx | ✅ | | | Compatibilidad con la distribución actual |
| 5 lentes + desglose | ✅ | | | JTBD-1/2 |
| Diagnóstico por reglas | ✅ | Calibración con CG Lead | | Fase 1 (K-040) |
| Consulta (Claude Code CLI) | ✅ | Azure OpenAI | | Fase 1 |
| Missing Rev editable | ✅ | | | Sustituye columnas manuales |
| Multimes / Evolution real | | ✅ | | Necesita más Book1 |
| Previsión / Seguimiento | | | ✅ | Fase 2 |
| Pipeline (MME) / Talento (HR) | | | ✅ | Sin fuente |
| SSO, emails, conectores | | ✅ (Azure) | | Migración |

## 15 · Preguntas abiertas → `knowledge/reviews/known-issues.md`
D1 email · D5 umbrales · D6 nombres de responsables · ¿la exportación debe incluir dinámicas reales? (v1: no).

## Apéndice A · Trazabilidad FR → TDS
FR-01→§4 · FR-02→§4 · FR-03→§5.1-5.3 · FR-04→§5.4 · FR-05→§5.5 · FR-06→§2, §8 lenses · FR-07→§8 drill, §9 inv. 1 · FR-08→§8 missing-rev · FR-09→§6 · FR-10→§4 (DQ 5), §6 · FR-11→§7 · FR-12→§5.3.

## Apéndice B · Ejemplo trabajado (Sub CG → Top Client)
Sales 15.377,74 · Rev 24.550,79 · CCI 7.576,37. CCI% = 7.576,37 / 24.550,79 = 0,3086 (el PRD muestra 0,31). B2B = 15.377,74 / 24.550,79 = 0,6264 (0,63). Missing Rev 587,11 → RevTot 25.137,90 (el PRD muestra 25.137,91 por redondeo de visualización; diferencia < 0,05, dentro de tolerancia).
