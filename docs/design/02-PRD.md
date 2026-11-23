---
title: PRD — SPP Monitor (Centro de Gobierno Agéntico · Fase 1)
slug: spp-monitor-prd
status: Draft · v1.0 · 2026-10-26
---

# PRD — SPP Monitor

**Owner:** el equipo del proyecto (Accenture Song Iberia) · **Consumers:** primarios, los líderes de SPP Products por nivel (CG Lead, Top Clients, Clusters, Mid Market, responsables de portfolio); secundario, el equipo de control/PMO que hoy prepara el PRD Close · **Related:** `docs/design/01-PRODUCT-STRATEGY.md` (aprobado 2026-10-26), `docs/design/15-KNOWLEDGE-LEDGER.md`, `docs/design/10-VIABILITY.md`, `../sources/vision/spp_presentation.html`.

## 0 · North Star
**El cierre PRD de SPP sin Excel manual.** Se carga el Book1 del mes y en menos de un minuto cada líder ve su cierre reconciliado con el PRD oficial, las desviaciones que importan y la causa, y puede preguntar en lenguaje natural. *Duda que elimina:* "¿esto del gobierno agéntico es real o es una presentación?". *En qué se convierte:* la Fase 1 del Modelo de Gobierno Agéntico (K-040). Con la migración a Azure (arquitectura BigDealHunter, K-043) pasa a ser el portal `spp…/governance` alimentado por MMS/MMB/MME.

## 1 · Lema — superficie simple, motor potente
- **Un botón:** "Cargar Book1" (o el fichero ya en `data/inbox/`). Todo lo demás se calcula.
- **Por defecto:** el último mes cargado y la lente del usuario; cero configuración para el primer uso.
- **La máquina a un clic:** cada cifra abre su desglose (grupo → cliente → contrato → filas de Book1) y la fórmula aplicada.
- **El LLM explica, el motor calcula.**

## 2 · Problema
- **Para SPP:** el cierre mensual es un Excel cifrado de 12 hojas de dinámicas que se envía por email. Cada líder busca su parte, las desviaciones no llegan priorizadas y los comités se dedican a reportar (K-040).
- **Para nuestro equipo:** demostrar con los datos reales de septiembre que el gobierno agéntico funciona, antes de pedir conectores e inversión.

## 3 · Personas y JTBD
| id | Persona | Modo de consumo | Abandona si… |
|---|---|---|---|
| P1 | **CG Lead** (Head of Products SPP) | 2 minutos en el portátil antes del Comité Ejecutivo mensual | Tiene que hacer clic más de 2 veces para saber "¿dónde estamos vs plan y qué se tuerce?" |
| P2 | **Responsable de portfolio / cuenta** (NS, JMP, AM…, Top Clients) | Revisa su bloque y sus clientes | Ve cifras distintas de las del PRD oficial |
| P3 | **Líder de Cluster / Mid Market** | Revisa el cluster y los clientes Accenture Edge / ELE | No puede filtrar su segmento |
| P4 | **Controller / PMO** | Carga el Book1, revisa la calidad del dato, rellena Missing Rev, exporta | La carga falla sin explicar por qué, o la exportación no se parece al PRD |

- **JTBD-1 (P1):** "Cuando llega el cierre, quiero ver en una pantalla los 4 KPIs vs plan y vs el año anterior y las 3 desviaciones principales con su causa, para decidir en qué centrar el comité."
- **JTBD-2 (P2/P3):** "Quiero ver solo mi perímetro y bajar hasta el contrato que explica la desviación."
- **JTBD-3 (P4):** "Quiero saber antes de distribuir qué filas están sin mapear o son incoherentes."
- **JTBD-4 (todos):** "Quiero preguntar 'qué cliente explica la caída de CCI% en I&S' y recibir la respuesta con la cifra exacta."

**Escenarios fixture:**
- **F1:** Book1 de Sep FY27 real (feliz).
- **F2:** Book1 con una columna renombrada (la carga debe fallar con un mensaje claro).
- **F3:** un perímetro sin desviaciones. Estado vacío legítimo: "Sin alertas: todo dentro de umbral", con los umbrales visibles.
- **F4:** Portugal solo (filtro país).
- **F5:** Sub-CG = 0 (calidad).

## 4 · No negociables
1. **Trazabilidad:** todo número baja hasta las filas de Book1 que lo componen.
2. **Determinismo:** el mismo Book1 produce el mismo resultado, byte a byte en la exportación. El LLM nunca calcula.
3. **Reconciliación como puerta:** ninguna versión se entrega si la reconciliación contra el PRD de referencia baja del umbral (NFR-01).
4. **Unidades honestas:** k$ para Sales/Revenue/CCI y k€ para Restated/PY. Nunca se mezclan (K-030).
5. **Local y confidencial:** los datos no salen del portátil, salvo agregados al agente Consulta (D3 aprobado). Los ficheros fuente nunca se commitean.
6. **Sin cifras inventadas:** un KPI sin fuente se muestra como "Sin fuente", nunca con mock.
7. **Portabilidad a Azure:** acceso a datos tras una interfaz de repositorio; ningún código de UI ni de motor conoce Excel.

## 5 · Alcance
**IN (v1):**
1. Ingesta y validación de Book1.
2. Informe de calidad del dato.
3. Motor PRD Close de las 12 vistas.
4. Exportación `.xlsx`.
5. Portal con 5 lentes: CG Lead, Top Clients, Clusters, Mid Market y Responsable.
6. Explorador con desglose.
7. Agente Diagnóstico por reglas.
8. Seguimiento Missing Rev (campos editables).
9. Agente Consulta vía Claude Code CLI.
10. Informe de reconciliación.
11. Nota de migración a Azure con Bicep v0, sin desplegar.

**OUT:**
| Elemento | Motivo |
|---|---|
| Agentes Previsión, Simulación, Estrategia, Talento y Seguimiento | Fases 2-3 (K-040); requieren pipeline (MME), HR o histórico |
| Pipeline y Utilización | Sin fuente en Book1 (K-042) |
| Tendencia multimes | Solo hay un mes (K-003); el modelo ya admite N meses |
| Conectores MMS/MMB/MME, SSO, emails automáticos y despliegue cloud | Migración (ver TDS §11) |

## 6 · Requisitos funcionales
| FR | Enunciado | Aceptación | Ledger |
|---|---|---|---|
| FR-01 | Cargar un Book1 (`.xlsx`) y validar su esquema (95 columnas esperadas, tipos numéricos) | F1 carga en <30 s. F2 falla con el nombre exacto de la columna que falta o sobra. La carga se registra con hash y fecha | K-001, A-001 |
| FR-02 | Normalizar etiquetas y producir un informe de calidad | Detecta los 4 tipos de K-007 y el bucket Sub-CG 0 (K-008) con el importe afectado. La normalización es una tabla YAML versionada, nunca un parche en el código | K-007, K-008 |
| FR-03 | Motor PRD Close: calcular las 12 vistas con sus filas, filtros, elementos ocultos y KPIs | Cada vista se define en YAML generado a partir de las definiciones de dinámicas (K-011/014). Fórmulas de K-012 | K-010…K-015 |
| FR-04 | Reconciliación automática contra un PRD de referencia | Informe por hoja: celdas comparadas, % de coincidencia y lista de diferencias con la causa conocida (K-017) | K-016, K-017 |
| FR-05 | Exportar el cierre calculado a `.xlsx` con una hoja por vista y la misma cabecera de columnas que el PRD | El fichero abre en Excel. Las celdas numéricas coinciden con el motor | K-010 |
| FR-06 | Portal con lentes: CG Lead (Summary + Sub CG), Top Clients (Sub-CG = Top Client × Master Client), Clusters (Cluster), Mid Market (MM), Responsable (bloques K-018) | Cada lente muestra las tarjetas Revenue vs plan, CCI% vs plan, Sales y B2B, Backlog y Missing Rev, más la tabla de su vista | K-040, K-018 |
| FR-07 | Desglose: cualquier celda → filas hijas → filas de Book1, mostrando la fórmula | Desde Summary hasta el contrato en ≤3 clics. La suma de las filas hijas = la celda padre (invariante) | No neg. 1 |
| FR-08 | Missing Rev: lista de filas Missing Revenues con campos editables (¿Recuperable?, Fecha, Comentarios), persistidos por mes | Lo editado sobrevive a recargar el mismo mes y se exporta en la hoja Missing Rev | K-019 |
| FR-09 | Agente Diagnóstico: evaluar reglas YAML (umbral, métrica, nivel) y generar alertas por excepción | Cada alerta lleva métrica, valor, umbral, desviación, top 3 contribuyentes (cliente/contrato), una acción sugerida de plantilla y un enlace al desglose. F3 → estado vacío legítimo | K-040, B3 |
| FR-10 | Alertas de coherencia: incoherencia B/(W) Operations vs estándar (K-015) y diferencias de reconciliación | Aparecen en la lente del Controller | K-015 |
| FR-11 | Agente Consulta: pregunta en lenguaje natural → Claude Code CLI (`claude -p`) con herramientas MCP del motor → respuesta con cifras, unidades y un enlace a la vista | Solo recibe agregados. Cada cifra de la respuesta procede de una llamada a herramienta registrada. Golden set ≥8/10 (S3) | K-030, K-032, B4 · *(Amended 2026-10-26 by ADR-0010: las herramientas validan contra `semantic_layer.yaml`)* |
| FR-13 | Conversación enriquecida: la respuesta se **renderiza como Markdown** (GFM: títulos, listas, negrita, tablas) y puede incluir **gráficos** (barras, líneas, barras apiladas, waterfall de desviación) | El Markdown se renderiza sin HTML crudo (saneado). Cada gráfico procede de la herramienta `make_chart` del motor: sus valores son datos del motor, verificados igual que las cifras del texto; un gráfico no verificado no se dibuja. Unidad y fuente visibles en el gráfico. *(Amended 2026-10-26 by ADR-0010: además de gráficos, el motor genera componentes `table`, `kpi` y `alert_list`, referenciados con ```` ```ui {"id"} ````; una tabla Markdown con cifras escrita por el LLM marca la respuesta como no verificada.)* | Usuario 2026-10-26 · ADR-0007 |
| FR-14 | **Historial de conversaciones por usuario:** cada conversación de Consulta se guarda con su usuario, título (primera pregunta), fecha, turnos (pregunta, `answer_md`, `charts`, `tool_calls`, `verified`) y perímetro; el usuario ve **solo sus** conversaciones, puede reabrirlas, continuar, renombrar y borrar | Recargar el portal conserva el historial. Otro usuario no ve ni puede abrir conversaciones ajenas (403/404). Borrar elimina de verdad. Las respuestas reabiertas se muestran tal como se verificaron (no se recalculan); si la carga de datos ha cambiado, se avisa "respuesta sobre la carga <periodo/id>". Solo local en v1 (`data/`, fuera de git) | Usuario 2026-10-26 · ADR-0009 |
| FR-12 | Filtros globales: país, Service Dimension, Service Group, Quarter/Month, G Bucket, igual que los filtros de página del PRD | Aplicar un filtro recalcula todas las tarjetas y tablas de forma coherente | K-014 |

## 7 · Requisitos no funcionales
| NFR | Umbral |
|---|---|
| NFR-01 | Reconciliación ≥98 % de las celdas numéricas por hoja (tolerancia 0,05 en importes y 0,005 en ratios), con el 100 % de las diferencias explicadas. Hoy: Sub CG 215/215 |
| NFR-02 | Ingesta + cálculo de las 12 vistas + alertas en <60 s para 13k filas en un portátil M-series |
| NFR-03 | Navegación del portal: <500 ms por cambio de lente o filtro con el dataset cargado |
| NFR-04 | Determinismo: dos ejecuciones sobre el mismo Book1 dan el mismo hash de la salida del motor |
| NFR-05 | `../sources/`, `data/` y las exportaciones están en `.gitignore`. Test que falla si hay un `.xlsx` versionado |
| NFR-06 | Consulta: coste ≤ 0,10 € por pregunta y timeout de 60 s. Sin respuesta → mensaje explícito, nunca una cifra |
| NFR-07 | Cada cifra mostrada lleva su unidad (k$ / k€ / % / pp) |
| NFR-08 | Una regla de alerta nueva = una entrada YAML, cero código |
| NFR-09 | Accesibilidad WCAG 2.1 AA en el portal: contraste, teclado y no depender solo del color en las alertas |

## 8 · Modelo de datos
- **Hecho:** `fact_row` = una fila de Book1 (95 columnas), con `period` (FY27-Sep), `load_id` y `row_source` (columna B: MMB / EAC / Missing Revenues).
- **Dimensiones** (K-006):
  - Industry, Portfolio, G Bucket, Sub-CG, Sub-Ind, Cluster, Segment, Segment Classification-NEW, MM-Cluster, Country, Service Dimension, Service Group, Type of Work, Client Classification, Responsible Delivery;
  - jerarquía Master Client L1 → Customer → Master Contract → Contract → Parent WBS.
- **Medidas base:** Sales, Restated, PY y Plan; las B/(W) estándar y Operations; Revenue (ídem); Contract CI (Plan, PY); backlogs Q1-Q4/FY/Next/Total; BD, BD Plan y BD Actual restated; Missing Revenues/CCI; CTD/EAC Rev/CI.
- **Unidades:** k$ en Sales/Revenue/CCI/backlog; k€ en Restated/PY (K-030).
- **KPIs derivados:** las fórmulas de K-012, siempre sobre las sumas del grupo (K-013).
- **Estado editable:** `missing_rev_tracking` (contrato, ¿recuperable?, fecha, comentario, autor, timestamp).
- **Datos sintéticos:** ninguno. v1 usa solo datos reales.

## 9 · Flujo UX (demo de 5 minutos)
1. **Inicio** → "Cargar Book1 Sep FY27". *"Este es el extracto que hoy se convierte a mano en el PRD Close."*
2. **Calidad** → 4 avisos (Sub-CG 0 con 30.071 de Sales Plan, etiquetas incoherentes, KPIs no significativos, B/(W) Ops vs estándar). *"Antes de distribuir, sabemos qué está mal."*
3. **Lente CG Lead** → Revenue 68.491 k$ (−5.372 vs plan, −7,3 %), CCI% 30,6 %, Sales 31.117 k$, Missing Rev 1.254 k$. *"Lo mismo que el Summary del PRD, celda a celda."*
4. **Alertas** → top 3 con su causa. Clic en una → desglose hasta el contrato.
5. **Lente Mid Market** → cluster Transportation: CCI% 2 % en Accenture Edge.
6. **Consulta** → "¿Qué clientes explican la caída de Sales vs plan en Life Sciences?" → respuesta con cifras y enlace.
7. **Reconciliación** → "12 hojas, X % de celdas idénticas, diferencias explicadas". **Exportar** → el `.xlsx` del cierre.

## 10 · Métricas de éxito
| id | Métrica | Objetivo | Alarma |
|---|---|---|---|
| S1 | Reconciliación por hoja (NFR-01) | ≥98 % y 100 % explicadas | <98 % en cualquier hoja |
| S2 | Tiempo de carga a portal | <60 s | >120 s |
| S3 | Golden set de Consulta | ≥8/10 exactas | Cualquier cifra distinta de la del motor |
| S4 | Problemas de calidad detectados en F1: Sub-CG 0 · etiquetas incoherentes · KPIs no significativos (#DIV/0!, GILC con PY≈0) · B/(W) Operations vs estándar | 4/4 | <4 |
| S5 | Alertas por perímetro en F1 | 3–10 por lente | >15 (ruido) o 0 sin justificación |

- **Anti-métrica:** el número total de alertas no debe subir mes a mes sin que suban las desviaciones reales. Más alertas no es más valor.
- **Criterios de parada:** ver `docs/design/10-VIABILITY.md`. No se ajustan tolerancias para "pasar".

### 10b · Criterios de salida por fase
- **v1 local (este build):** S1-S5 en verde con F1; demo de 5 minutos ensayada; DoD (§16).
- **Piloto (post-v1):** dos meses de Book1 cargados; umbrales validados con CG Lead; 1 comité usando el portal.
- **Azure:** preflight OK, SSO, conectores. Fuera de este build.

## 11 · Equipo y esfuerzo
Construido por Claude Code (deliver/Shipwright) con revisión del controller. Estimación: unos 5 días de build. Revisores: producto y un controller de SPP (cifras, en el piloto).

## 12 · Riesgos
| Riesgo | Mitigación |
|---|---|
| El esquema de Book1 cambia | Validación en la carga (FR-01) y mapeo de columnas en YAML |
| El PRD tiene ajustes manuales no replicables | Informe de reconciliación con las diferencias explicadas; parar si no se explican |
| El LLM inventa cifras | Solo herramientas, golden set y fallo explícito (NFR-06) |
| Confidencialidad | Solo local, `.gitignore`, agregados al LLM |
| Bloqueo de macOS en Desktop | Proyecto en `~/Documents/SPPMonitor` (D4) |

## 13 · Plan de reuso
- **Otros Client Groups de SPP** (FS, RES, CMT): mismo formato de extracto MMB. Cambia el YAML de vistas y de lentes, no el código.
- **Song EMEA:** la semántica de `song_sales_reporting` (K-032/033) encaja con el mismo motor.

## 14 · Referencias cruzadas
Ledger K-001…K-045 · `docs/design/10-VIABILITY.md` · `docs/design/03-TECHNICAL-DESIGN.md` · `docs/design/06-EVALUATION.md` · brain `solutions/spp-agentic-governance-model.md` · BigDealHunter `platform/`.

## 15 · Decisiones necesarias antes de construir
| id | Decisión | Owner | Por defecto (si no hay respuesta) |
|---|---|---|---|
| D1 | Contenido del email `FW_ PRD SPP Sep FY27 Close.eml` (flujo de distribución) | Controller | Se construye sin él; la exportación `.xlsx` cubre la distribución actual |
| D2 | B/(W) oficial | Controller | **Decidido:** replicar cada hoja y alertar la incoherencia (ADR-0003) |
| D3 | Agregados a Claude | Controller | **Decidido:** sí, agregados vía Claude Code CLI (ADR-0004) |
| D4 | Ubicación | Controller | **Decidido:** `~/Desktop/Song/Solutions/Internal Tools/SPPMonitor` desde el 2026-10-27 (ADR-0031); antes `~/Documents/SPPMonitor` |
| D5 | Umbrales de alerta iniciales | CG Lead (vía controller) | Rev B/(W) Plan < −5 % · CCI% B/(W) Plan < −2 pp · Sales B/(W) Plan < −25 % · Missing Rev > 100 k$ por cliente · sin mapear > 0. Todos marcados como "provisional" |
| D6 | Nombres de las personas detrás de NS, JMP, AM… | Controller | Se muestran los códigos |

## 16 · Definition of done
- [ ] `make verify` (pytest unit + reconciliación + lint) en verde.
- [ ] Reconciliación ≥98 % por hoja en las 12 hojas, con las diferencias explicadas en `reports/reconciliation.md`. *(Sin ticar 2026-10-26: 11 de 12 hojas ≥ 98 %; MM 90,41 %, brecha documentada, ADR-0015.)*
- [ ] El portal arranca con un comando (`make dev`) y muestra las 5 lentes con F1.
- [ ] Alertas de F1 entre 3 y 10 por lente, cada una con causa y desglose.
- [ ] Golden set de Consulta ≥8/10 y 0 cifras inventadas.
- [ ] La exportación `.xlsx` abre en Excel y cuadra con el motor.
- [x] Ningún `.xlsx` ni dato en git (test). *(`backend/tests/test_hygiene.py`, commit `a3d9fa6`.)*
- [ ] Nota de migración a Azure + Bicep v0 (validado con `az bicep build` si está disponible; sin desplegar).
- [x] `knowledge/` auditado (`audit.py` = 0) y `known-issues.md` actualizado. *(2026-10-26.)*

## 17 · Qué NO construir (y por qué decimos que no)
- **Chat que calcule cifras con el LLM:** rompe el determinismo y la confianza del controller.
- **Réplica pixel a pixel del Excel:** el valor está en las alertas y el desglose; la exportación basta para la compatibilidad.
- **KPIs de mock** (pipeline, utilización) para que la pantalla "se parezca" a la maqueta: es exactamente lo que el brain avisa que no tiene base (K-041/042).
- **Previsión con un solo mes de datos:** sería una extrapolación sin fundamento.
- **Login y roles en local:** no aportan en un portátil; llegan con Easy Auth en Azure.
