---
type: decision
title: "ADR-0032 Borrador del comentario de cierre"
slug: adr-0032-close-commentary-draft
status: accepted
last_updated: 2026-10-27
tags: [decision, close-commentary, fr-15]
---

# ADR-0032 Borrador del comentario de cierre

## Contexto
El controller (Amancio de Paz) envía cada mes un comentario narrativo del cierre con imágenes de tablas (K-070, K-071). Lo pidió la persona controller y la reunión del 2026-10-26; el usuario aprobó construirlo. Casi todas sus cifras salen de Book1 y coinciden con el motor (K-072); otras no están en este extracto de Book1 (K-075, K-079: CoPQ, Forecast, LCI%, TOW/S&C Mix, BD%, QTD/YTD) y las causas (K-076) son juicio del controller.

## Decision
- **Generador determinista** `backend/app/close_draft/`, sin LLM por defecto, sin reloj ni azar. Lee `FinancialsRepository.aggregate` y `compute_kpis` sobre sumas (K-013); ninguna cifra se calcula en otro sitio (la única derivada es la diferencia de dos KPI del motor, CCI% con MR menos CCI%).
- **Secciones en el orden del controller:** SALES · REVENUES & GILC · PROFITABILITY CCI% · MISSING REVENUES · ADDITIONAL INDICATORS YTD · SUMMARY MTD/QTD/YTD (tablas por Service Dimension/SG, Sub-CG, Cluster, Client segment, País, MM y Top 10 clientes, con las mismas 15 columnas del email).
- **Mejor/peor vs plan** por Sub-CG, SG e Industry; la cartera "0" (K-074) se cuenta aparte como "Pequeñas cuentas (sin cliente)" y el puente total = pequeñas cuentas + rendimiento se escribe en k$ exactos (precisión mostrada, `split_display`). B2B bajos = Sub-CG con B2B menor que la mitad del total (regla editorial, máx. 4).
- **Unidades:** el texto escribe M$ (k$/1.000, misma moneda, K-073; por debajo de 1.000 k$ se queda en k$); GILC y Prior Year (k€/k€) solo como %; CCI% en % y diferencias en bps. k$ y k€ nunca se mezclan.
- **Huecos visibles, nunca inventados:** `[requiere dato externo: …]` (CoPQ, Forecast, LCI%, TOW/S&C Mix, BD% Rev, BAU de Missing Revenues, QTD/YTD) y `[causa: completar]`. Cada hueco queda en `placeholders[]` con su pista; la UI los resalta. BD% Rev queda como hueco porque el ledger (K-075) lo trata como dato externo con plan pendiente, aunque Business Development / Revenue de Book1 da 5,05 % (decisión de negocio pendiente: definirlo como KPI del motor).
- **Cada cifra citada es un hecho** (`facts[]`: `display` con precisión del motor y `short` como se escribe en el texto).
- **Prosa opcional** ("Redactar en prosa (beta)", `?prose=true`, apagada por defecto): reutiliza las reglas "No negociables" del Writer de Consulta v2 (extraídas de `writer.md`) y el verificador de Consulta (`verify.verify`): cada cifra debe estar en los hechos y cada hueco debe conservarse literal una vez; un reintento; si falla o no hay CLI, esa sección queda determinista y se explica por qué (`prose.sections`).
- **API:** `GET /api/close-draft` (admin o controller; lector 403) devuelve `{sections[{id,title,paragraphs,components}], placeholders, facts, prose, ...}` con componentes de Consulta (`table`, `kpi`) que el portal ya sabe pintar. `GET /api/close-draft.md` y `.eml` descargan; el `.eml` es un borrador sin destinatarios con `X-Unsent: 1`. Nada se envía (coherente con ADR-0029).
- **Roles:** hoy solo existe `admin`/`viewer` (ADR-0027); el endpoint admite también un rol `controller` si se añade más adelante.
- **Frontend:** página `/cierre/borrador` (entrada "Borrador de cierre" en el menú de usuario, solo administradores), copiar como HTML y como texto, huecos resaltados y lista de huecos pendientes.

## Alternatives
| Opción | Por qué no |
|---|---|
| Que un LLM escriba el comentario entero | Rompe "el LLM nunca calcula cifras" (PRD §4) y no puede saber CoPQ ni causas |
| Esconder lo que falta | El controller enviaría un comentario incompleto sin saberlo |
| Rellenar huecos con las cifras del email de septiembre | Serían del mes pasado: inventar un número |
| Enviar el correo desde el portal | Fuera de alcance; datos confidenciales solo locales |

## Consequences
- **Gate `-m data`** (`tests/close_draft/test_close_draft_real_data.py`): extrae del `.eml` real las cifras del comentario y las compara con el borrador a la precisión mostrada. Coinciden Revenue 68,5 M$, CCI% 30,6 %, B2B 0,45, B/(W) Plan −40,4 / −5,4 M$, −203 y −251 bps, MR 1,3 M$, Revenue con MR 69,7 M$, CCI% con MR 31,8 %, GILC +0,8 %, LS/Top Client/CGS y A&D/Portugal. **Discrepancias conocidas (el texto del email, no el motor):** Sales 31,2 M$ en el texto frente a 31,1 M$ del motor (su propia tarjeta dice $31,117K); "-102 bps" (Mobility) y "-105 bps" (AUTO SUPP) en el texto frente a -10,2 y -10,1 pp de su tabla; "120 bps" de impacto de MR frente a +125 bps del motor (el controller restó porcentajes ya redondeados). El test las fija con su causa: una nueva falla, y una resuelta también.
- **Más fácil:** el controller parte de un borrador con sus cifras y ve qué debe completar.
- **Más difícil:** mantener el texto en sincronía con el estilo del controller; QTD/YTD siguen siendo huecos hasta que haya extracto multimes (K-077).

## Update 2026-10-27 — BD% Rev, TOW Mix y S&C Mix YTD ya salen del motor
- **BD% Rev = KPI del motor** (`engine/kpis.py`, `ratio`): `Business Development / Revenue` sobre las **sumas** del grupo (K-013), ambas columnas en **k$** (BD Plan / BD Actual restated, k€ de A-005, no intervienen). Está en el semantic layer (Consulta lo responde) y sustituye al hueco del borrador (Summary y Additional Indicators). Sep FY27 real: 3.457,42 / 68.491,32 = **5,05 %**; el email del controller dice 5,0 %, y el gate `-m data` lo extrae del `.eml` y lo compara a su precisión (1 decimal). Queda como hueco solo el *plan de referencia* ("plan benchmarks pending" en el propio email).
- **TOW Mix YTD y S&C Mix YTD: implementados, la definición se deduce de las cifras y las reproduce.** TOW Mix = peso del Type of Work `Consulting` en Sales / Revenue (Book1 real: 37,6 % / 49,3 %; email 38 % / 49,3 %). S&C Mix = peso de Service Dimension `STRATEGY & CONSULTING` (18,0 % / 16,5 %; email 18 % / 17 %). La alternativa (Managed Services = 62,4 % / 50,7 %) no coincide. Fórmula: `mix_share` (razón de sumas, misma columna y moneda). El email los llama YTD y Book1 solo trae el mes: coincide porque septiembre es el primer mes del FY (Book1 = Month Sep, Quarter Q1; K-014), así que YTD = MTD. **Salvaguarda:** si la carga no es solo el primer mes del FY, el borrador vuelve al hueco `[requiere dato externo: …YTD…]` (no se etiqueta como YTD un MTD de otro mes). El *plan* (50,8 %) y el *objetivo* (20 %) del email no están en Book1: siguen como hueco.
- Gate `-m data`: `test_bd_pct_rev_and_mixes_match_the_real_email`.

## Up

[[00-decisions-MOC]]
