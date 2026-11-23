---
title: SPP Monitor — Knowledge ledger
status: v1.0
date: 2026-10-26
---

# Knowledge ledger — SPP Monitor

Cada hecho, regla o número del PRD/TDS apunta a una fila de aquí. Tiers: `delivered` (hecho y usado en real) · `measured` (medido por nosotros en esta sesión sobre los datos reales) · `proposed` (propuesta, nunca prueba) · `public` · `assumption` (→ PRD §15).

Rutas relativas a `~/Documents/SPPMonitor/`.

## A. Datos de entrada (Book1)

| id | hecho / regla / número | fuente | tier | usado en |
|---|---|---|---|---|
| K-001 | Book1 = extracto plano de 13.026 filas × 95 columnas (A–CQ), hoja `Sheet1`, cabecera en la fila 1 | `../sources/data/FY27-09-Sep/Book1.xlsx` | measured | PRD §8, TDS §4 |
| K-002 | Book1 es la hoja `database` del PRD: ambas cachés de las dinámicas apuntan a `database!A3:CQ…` con las mismas 95 columnas | `../sources/reference/prd-close/FY27-09-Sep/pivot-definitions.txt` | measured | TDS §4 |
| K-003 | Un único mes: Month = Sep (13.009 filas) / 0 (17 filas); Quarter = Q1; Client Group = "SPP PRD"; Country = Spain 12.018 · Portugal 985 · 0 17 · vacío 6 | Book1 (perfilado) | measured | PRD §5 OUT, §8 |
| K-004 | Columna `B` = origen de la fila: MMB 9.120 · EAC 3.870 · Missing Revenues 36. Las métricas de P&L solo vienen en MMB; CTD/EAC solo en EAC; Missing Rev/CCI solo en las filas "Missing Revenues" | Book1 | measured | TDS §4 |
| K-005 | Totales MMB del mes: Sales 31.116,94 · Revenue 68.491,32 · CCI 20.940,73 · Rev Plan 73.864 · Rev B/(W) Plan −5.372,28 · Rev B/(W) Plan Ops −5.284,67 · Missing Rev 1.253,61 · Total Backlog 1.098.223,89 · BD 3.457,42 | Book1 + PRD hoja Summary/Client Segment | measured | Test de reconciliación |
| K-006 | ~27 columnas de clasificación (Industry, Portfolio PTF.\*, G Bucket, Sub-CG, Sub-Ind, Cluster, Segment, Segment Classification-NEW, MM-Cluster, Client Designation…) + jerarquía cliente/contrato/WBS | Book1 | measured | PRD §8 |
| K-007 | Calidad: etiquetas incoherentes (INDUSTRIALS/Industrials · TECHNOLOGY SERVICES/Technology Services · Internat. Managed/International Managed · "Consumer " con espacio final); valores 0 usados como "sin asignar" | Book1 | measured | FR-02 |
| K-008 | Sub-CG = 0 concentra 30.071 de Sales Plan y 5.809 de Rev Plan sin asignar | Book1 | measured | FR-02, alerta DQ |

## B. Lógica del PRD Close

| id | hecho / regla / número | fuente | tier | usado en |
|---|---|---|---|---|
| K-010 | El PRD Close tiene 12 hojas: Summary, Sub CG, Sub Ind, Cluster, Client Segment, MM, Responsable (7 bloques), Industry, Evolution, SG (MTD/QTD/YTD + país), Client Detail PRD (433 filas de contrato) y Missing Rev | `../sources/reference/prd-close/FY27-09-Sep/PRD … Unlocked.xlsx` | measured | FR-03 |
| K-011 | 21 tablas dinámicas sobre 2 cachés; filas, filtros de página, elementos ocultos y campos de datos extraídos en un fichero | `../sources/reference/prd-close/FY27-09-Sep/pivot-definitions.txt` | measured | TDS §5 |
| K-012 | Campos calculados (literales de la caché): CCI% = IF(Rev=0,0,CCI/Rev) · B2B = IF(Rev=0,0,Sales/Rev) · Sales GILC% = IF(Sales PY=0,0,Sales Restated/Sales PY−1) · Rev GILC% = IF(Rev PY=0,0,Rev Restated/Rev PY−1) · CCI% Plan = IF(Rev Plan=0,0,CCI Plan/Rev Plan) · CCI% B/(W) Plan = CCI% − CCI% Plan · CCI% LFY = IF(Rev PY=0,0,CCI PY/Rev PY) · CCI% B/(W) LFY = CCI% − CCI% LFY · Rev Total (incl. MR) = Rev + Missing Rev · CCI% (incl. MR) = IF(RevTot=0,0,(CCI+Missing CCI)/RevTot) · Rev GILC% (MR incl) = IF(Rev PY=0,0,(RevTot·Rev Restated/Rev)/Rev PY−1) · BD B/(W) Plan = BD Plan − BD Actual restated · CTD/EAC CCI% LM = CI/Rev | pivotCacheDefinition1.xml | measured | TDS §5.2 |
| K-013 | Las ratios se calculan sobre sumas del grupo (semántica de campo calculado de Excel), nunca como suma de ratios | semántica Excel + reconciliación MM | measured | TDS §5.2 |
| K-014 | Filtros por hoja. Sub CG/Sub Ind/Cluster/Client Segment/Industry/Responsable: G Bucket excluye vacíos. MM: Segment = MM-PRD, oculta Segment Class. 0 y Large Enterprise. Cluster oculta Cluster = Top Client. SG oculta Service Dimension 0/Not assigned/N/A/vacío; MTD Month = Sep, QTD Quarter = Q1. Client Detail: Month excluye 0/vacío | pivot-definitions.txt | measured | TDS §5.3 |
| K-015 | B/(W) Plan: Summary y SG usan las columnas *Operations*; el resto de hojas, las estándar. Decisión del usuario (2026-10-26): replicar cada hoja tal cual y señalar la incoherencia | pivot-definitions + respuesta del usuario | measured | ADR-0003 |
| K-016 | Reconciliación MM Transportation/Accenture Edge desde Book1 = PRD exacto (Sales 12,34 · Rev 511,10 · CCI 11,03 · Sales B/(W) −891,30 · Rev B/(W) −60,47 · BD 33,20 · Backlog FY 6.149,74 / Total 15.030,14) | cálculo en sesión | measured | S1 |
| K-017 | Diferencias conocidas Book1 ↔ PRD: 174,8 de Sales y 170,6 de backlog en PRD-Portugal (Book1) frente a Consumer (PRD); "Consumer " aparece como 0 en el PRD | cálculo en sesión | measured | Informe de reconciliación |
| K-018 | Responsable: 7 bloques (NS, JMP, AM, …), cada uno = una dinámica Sub-Ind × Master Client con un conjunto propio de Sub-Ind visibles (equivale al portfolio del líder) | pivot-definitions.txt (pivotTable6–12) | measured | FR-06 lente Líder |
| K-019 | Missing Rev: lista manual con columnas ¿Recuperable?, Fecha de recuperación y Comentarios; totales por SG en K$ (AMS 61,97 · IMS 25,06 · SI 201,15 · SC 215,85 · CON 739,70 · BPMS 9,88 = 1.253,61) | hoja Missing Rev | measured | FR-08 |
| K-020 | El PRD original está cifrado (CDFV2, etiqueta de sensibilidad); solo Excel con la cuenta del usuario lo abre. La copia desbloqueada la generó el usuario | `file` + sesión | measured | NFR-05 |
| K-021 | La hoja **Summary** no es una dinámica: son referencias de celda (`=+SG!AQ11…`) al bloque YTD de la hoja SG (pivotTable17). Por eso hereda B/(W) *Operations* | `Summary` fórmulas (openpyxl) | measured | TDS §5.3 |

## B2. Estructura de Book1: qué columna se descompone en cuál (medido 2026-10-26 · test `backend/tests/test_data_book1_structure.py`)

| id | hecho / regla | evidencia | tier | usado en |
|---|---|---|---|---|
| K-050 | `X B/(W) Plan` = `X` − `X Plan` (Sales, Revenue, Contract CI), fila a fila (100 % de las filas MMB). Es derivada: nunca se suma a real ni a plan | test | measured | kpis, Diagnóstico |
| K-051 | `Current FY Backlog` = Q1 + Q2 + Q3 + Q4 | test | measured | vistas |
| K-052 | `Total Backlog` = Current FY + Next FY + **años posteriores** (387.000 k$ más allá de FY28 en Sep FY27) | test | measured | vistas, Consulta |
| K-053 | `Market Unit Controllable Income` = CCI − Business Development − Overhead | test | measured | Consulta (futuro) |
| K-054 | La columna `Book to Bill` de Book1 **no** es el B2B del PRD (33.664 frente a Sales 31.117); el KPI B2B = Sales / Revenue (K-012) | test | measured | kpis |
| K-055 | Las columnas `Sales GILC` / `Revenue GILC` **no** son Restated − PY; el GILC% se calcula con Restated / PY (K-012) | test | measured | kpis |
| K-056 | Las columnas `* CCI % Backlog` son **porcentajes por fila, no aditivos** (su suma es −17.477.075): no se agregan nunca | test | measured | Consulta (lista negra de agregación) |
| K-057 | Jerarquía estricta: Sub-Ind → un solo Sub-CG; Customer → Master Client; Parent WBS → Contract (1 excepción en cada uno) | test | measured | desglose |
| K-058 | **Cluster no cuelga de Sub-Ind** (14 de 19 clusters cruzan Sub-Ind, p. ej. International Delivery) y **Sub-CG no cuelga de Industry** (7 de 12): son agrupaciones transversales; sus totales se construyen desde filas, nunca sumando otra vista | test | measured | vistas |
| K-059 | `MM-Cluster` solo tiene sentido en Segment = MM-PRD (100 % relleno); en el resto, mayoritariamente vacío | perfilado | measured | lente Mid Market |
| K-060 | El tipo de fila (`B`) separa medidas: P&L solo en MMB; CTD/EAC solo en EAC; Missing Rev/CCI solo en "Missing Revenues". Nunca se suman entre tipos | K-004 + motor | measured | ingesta |
| K-061 | **Versión Book1 ↔ PRD:** la caché del PRD tiene las mismas 13.026 filas y las 53 medidas idénticas; solo difieren 5 columnas de clasificación (MM-Cluster 355 filas, 330 "Consumer " → 0; Cluster 10; Client Designation ×2, 10; Status 36 #N/A). Con las etiquetas de la caché, MM y Cluster reconcilian al 100 % → la diferencia es re-etiquetado manual en el PRD, no lógica | `app/engine/prd_cache.py` + test | measured | reconciliación, ISSUE-004 |
| K-062 | **askLUKA** (`song_chatbot_fe`, `client/src/components/chat/ChatMessage.tsx`) renderiza con `react-markdown` + `remark-gfm` + Tailwind prose. Nuestro renderer coincide y añade `skipHtml`, enlaces solo internos y bloques `chart`/`ui` verificados contra el motor | lectura del repositorio de askLUKA | measured | FR-13, ADR-0007, ADR-0010 |

## C. Unidades y semántica (conocimiento propio previo)

| id | hecho / regla / número | fuente | tier | usado en |
|---|---|---|---|---|
| K-030 | Sales, Revenue y Contract CI se expresan en moneda global **k$**; Revenue Restated y Revenue PY en moneda local **k€**. Nunca se suman ni restan k$ con k€ | flujo n8n "Conversational Q&A Agent v0.1" (Song Semantic SQL Agent), `../sources/n8n/` | delivered | NFR-07, TDS §7 |
| K-031 | GILC = crecimiento en moneda local: (Restated − PY) / PY. Coincide con el campo calculado del PRD (K-012) | n8n + K-012 | delivered | TDS §5.2 |
| K-032 | Patrón de agente Q&A ya construido: pregunta en lenguaje natural → semántica de negocio → consulta sobre una tabla única (`song_sales_reporting`) → solo el resultado, redondeado a 2 decimales. Sinónimos de negocio→columna definidos | n8n Conversational Q&A v0.1 | delivered | TDS §7 (Consulta) |
| K-033 | "Financial Data Uploader v0.1" (n8n): carga de xlsx Trend FY25/FY26 a Supabase `song_sales_reporting` en lotes de 5.000 filas | `../sources/n8n/financial-data-uploader-v0.1.json` | delivered | TDS §4 (ingesta), migración |

## D. Visión y contexto

| id | hecho / regla / número | fuente | tier | usado en |
|---|---|---|---|---|
| K-040 | Modelo de Gobierno Agéntico: 7 agentes (Consulta, Previsión, Simulación, Diagnóstico, Estrategia, Talento, Seguimiento), 4 niveles (CG Lead, Top Clients, Clusters, Mid Market), flujo ingesta → señal → umbral → alerta con causa y recomendación. Fase 1 (meses 1-2) = fuentes + métricas/umbrales + prototipo Consulta y Diagnóstico | `../sources/vision/spp_presentation.html` | proposed | PRD §0, §5 |
| K-041 | El brain registra el modelo como propuesta *candidate*, sin build ni piloto; las cifras de impacto (−80 % de tiempo en comités, ×10 de velocidad, +100 % de tiempo de MD) no tienen baseline | brain `solutions/spp-agentic-governance-model.md` | proposed | PRD §10 (no usarlas) |
| K-042 | La maqueta del portal usa KPIs de mock (Revenue vs plan 94 %, Margen 31,2 %, Pipeline €142M, Utilización 78 %); pipeline y utilización no están en el extracto Book1 (K-079) | presentación + K-006 | measured | PRD §5 OUT |
| K-043 | Arquitectura destino: FastAPI + Next.js 15 + Postgres 16; Container Apps, Key Vault, Blob, Azure OpenAI; Bicep en `infra/azure/`; GitHub Actions con OIDC; tests con pytest en carriles unit/db/evals | BigDealHunter `platform/` (brief de arquitectura) | delivered | TDS §11, nota de migración |
| K-044 | Lecciones de BigDealHunter: la imagen desplegada se quedó por detrás de main; migración sin aplicar en la BD viva → preflight que compara la cabeza de migraciones con la imagen | BigDealHunter `RESUME-2026-10-01.md` | delivered | TDS §11 |
| K-045 | Value pools SPP FY27 (25 pools con owner y ambición); contexto para lentes futuras, no para v1 | brain `offerings/_reference/spp-iberia-priority-value-pools-fy27.md` | delivered | PRD §13 (reuso) |

## D2. El email de cierre del controller (`../sources/email/FW_ PRD SPP Sep FY27 Close.eml`, leído 2026-10-26)

| id | hecho | evidencia | tier | usado en |
|---|---|---|---|---|
| K-070 | El cierre lo prepara **Amancio de Paz (CGFL – PRD Iberia)** y lo distribuye por email (9 Oct 2026) a ~100 destinatarios (líderes, industry captains, RPs). Hay dos envíos al mes en FY27: **Preclose** y **Close**. La nueva versión del fichero FY27 añade Sub Ind (detalle Top Clients), Mid Market, Industry y Responsible | email | delivered | PRD §2, persona P4 |
| K-071 | El email trae un **comentario narrativo** por bloque: Sales, Revenues & GILC, Profitability (CCI%), Missing Revenues, indicadores YTD y resumen MTD/QTD/YTD, más imágenes de las tablas por SG, Sub CG, Cluster, Client segment, Country, MM y Top 10 Sales | email | delivered | FR-15 (propuesta) |
| K-072 | **Todas las cifras del comentario que salen de Book1 coinciden con el motor**: Sales 31,2 M$ / −40,4 M$; Revenue 68,5 M$ / −5,4 M$; GILC +0,8 %; CCI% 30,6 % / −203 bps plan / −251 bps LFY; B2B 0,45; Missing Rev 1,3 M$ → Revenue incl. MR 69,7 M$ y CCI% incl. MR 31,8 %; LS −1,2 M$, Top Client −0,6 M$ y CGS +2,9 M$ vs plan; A&D Sales 2,2 M$; Portugal 2,4 M$; Travel CCI% 19,8 % | email + motor | measured | golden set (06-EVALUATION) |
| K-073 | **Unidades confirmadas por el controller:** usa $ (M$) para Sales, Revenue y CCI, lo que confirma k$ (K-030) | email | delivered | NFR-07 |
| K-074 | **Sub-CG "0" = cartera de pequeñas cuentas**: plan a nivel de cartera sin cliente ("the $30M Sales shortfall vs plan in the small accounts portfolio"; Sub-CG 0 Sales Plan = 30.071 k$). No es un error de mapeo. Corrige el enfoque "plan sin asignar" de K-008 y de la revisión F-01 | email + Book1 | delivered | ISSUE-013 |
| K-075 | El comentario usa **datos que el extracto Book1 no incluye** (K-079): CoPQ (~−1 M$, ~−100 bps; principales RENFE y Ferrovial), Forecast de septiembre, LCI% YTD (25,3 %, 17 M$), TOW Mix YTD, S&C Mix YTD y BD% Rev (5,0 % MTD, benchmarks de plan pendientes). Book1 solo tiene MTD de Sep. **Actualizado 2026-10-27 (ADR-0032):** BD% Rev (5,05 %), TOW Mix y S&C Mix (septiembre = primer mes del FY, YTD = MTD) salen ya de Book1; solo sus planes/objetivos siguen externos | email | delivered | PRD §5 OUT, FR-15 |
| K-076 | **El "por qué" de Amancio:** Travel con B2B 9 % y conversión pipeline→revenue débil; Mobility; MRs muy por encima de lo habitual (1,3 M$ frente a 0,4 M$, 120 bps); reversión de revenue por CoPQ | email | delivered | Diagnóstico (causas) |
| K-077 | Amancio anuncia en su reenvío que mandará "**la database que utilizo**" en otro email: posible extracto multimes o más amplio que Book1 | email | delivered | ISSUE-001 → seguimiento |
| K-078 | **Cuentas paralelas a los portfolios:** los Sub-Ind que ningún bloque de Responsable incluye (Airbus, TRV, PORTUGAL, Amadeus, Sonae, SONACA...) no son datos sin mapear: se gestionan en paralelo a los 7 portfolios (NS, JMP, AM, JC, BP, AG, MO). La UI dice «Fuera de portfolio · <nombre>»; el responsable se asigna en Usuarios y bloques. En la carga de sep. FY27 son Airbus, Amadeus, PORTUGAL, Sonae y TRV | user 2026-10-27 | delivered | ISSUE-027, ADR-0035, ADR-0036 |
| K-079 | **Book1 es una extracción de MMS, MMB, MME (y otros), no una fuente aparte.** Lo que no trae (pipeline, utilización, talento, CoPQ, forecast enviado…) es por el alcance del extracto, no por falta de sistema; la salida correcta sigue siendo "Sin fuente" y el remedio es ampliar el extracto o conectar el sistema | usuario 2026-10-27 | delivered | textos "Sin fuente" (lentes, Consulta, borrador de cierre), PRD §5 OUT |
| K-080 | **El B2B (book to bill) se escribe como un número con 2 decimales, sin «%» ni «x»**: «0,45», «1,05»; su desviación frente al plan es la diferencia de dos números («−0,12»); los umbrales también («B2B < 0,50»; Consulta entiende «80 %» = 0,80 y contesta 0,80). Decisión validada del controller 2026-11-16 (el correo de cierre del controller ya lo escribía así, K-072); cierra el «pendiente de validar» de ISSUE-102. Backlog Months no cambia | decisión de producto + correo del controller | decided | lentes, señales, Consulta, borrador de cierre, graders (ISSUE-181) |

## E. Supuestos (→ PRD §15)

| id | supuesto | por qué importa |
|---|---|---|
| A-001 | Cada mes llega un Book1 con las mismas 95 columnas | Si cambia el esquema, la ingesta falla; se valida en la carga (FR-01) |
| A-002 | Los umbrales de alerta iniciales (p. ej. Rev B/(W) Plan < −5 %, CCI% B/(W) Plan < −2 pp) son razonables | Los fija negocio; v1 los deja en YAML y los marca como provisionales |
| A-003 | Los 7 bloques de Responsable corresponden a líderes de portfolio identificables por el código (NS, JMP, AM…) | Los nombres de las personas no están en los datos; v1 muestra los códigos |
| A-004 | ~~El email describe el flujo de distribución~~ **Resuelto 2026-10-26:** leído (K-070…K-077) | — |
| A-005 | **SUPUESTO sin confirmar:** `BD Plan` y `BD Actual restated` están en k€ (moneda local) y `BD B/(W) Plan` = Plan − Actual restated se muestra en k€ | Si fueran k$, la unidad y magnitud de BD B/(W) cambian; hoy el KPI vale 0,0 en todos los nodos (ADR-0017, ISSUE-012) |

## Frameworks que reutilizamos
- **Semántica de métricas k$/k€ y GILC** (K-030/031): las reglas de moneda del agente SQL de n8n.
- **Patrón de agente Q&A sobre tabla única** (K-032), ahora sobre herramientas deterministas en vez de SQL libre.
- **Arquitectura BigDealHunter** (K-043/044) como destino de la migración.
- **Alerta por excepción con causa** (K-040): señal → umbral → alerta → top contribuyentes.

## Lo que solo sabemos nosotros
1. Las fórmulas exactas de los campos calculados (25 en la caché, varios restos rotos #NAME?; 13 alimentan los KPIs) del PRD Close (K-012) y los filtros y elementos ocultos de las 21 dinámicas (K-014), extraídos del fichero cifrado.
2. Que Book1 es la hoja `database` del PRD (K-002), así que el cierre se reproduce entero de forma determinista.
3. La reconciliación celda a celda ya demostrada en MM (K-016) y las diferencias reales entre versiones (K-017).
4. La semántica de moneda k$/k€ y la definición de GILC (K-030/031), de nuestro propio flujo n8n.
5. El patrón de agente Q&A ya probado en Song EMEA (K-032).
6. Los problemas de calidad reales del dato de septiembre (K-007/008): 30.071 de Sales Plan sin Sub-CG.
7. El mapeo Responsable → conjunto de Sub-Ind por líder (K-018).

Son 7 filas, no es un build commodity: nadie fuera del equipo puede reproducir el PRD Close sin K-002, K-012 y K-014.
