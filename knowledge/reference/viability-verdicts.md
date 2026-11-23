---
type: reference
title: "Veredictos de viabilidad B1-B7"
slug: viability-verdicts
status: active
last_updated: 2026-10-26
tags: [viability]
---
# Veredictos de viabilidad B1-B7

Fuente: `docs/design/10-VIABILITY.md`. Medido sobre datos reales.

| # | Apuesta | Resultado | Veredicto |
|---|---|---|---|
| B1 | El PRD Close se reproduce de forma determinista desde Book1 | Sub CG 215/215 exactas; MM con diferencias conocidas de 174,8 (K-017) | holds |
| B2 | Book1 es el único input necesario | Mismas 95 columnas que `database`; totales Summary cuadran | holds |
| B3 | Hay desviaciones reales que justifican alertas | Rev B/(W) -5.372 (-7,3 %); Sales B/(W) -40.354 (-56 %); 30.071 sin Sub-CG | holds |
| B4 | Consulta responde con cifras correctas usando solo herramientas | Sin medir sobre este dataset | **weak** (golden set, puerta S3) |
| B5 | Las 4 lentes se alimentan con Book1 | 4/4 con datos; pipeline y utilización sin fuente | holds con recorte |
| B6 | La Fase 1 aporta valor con un solo mes | Vs plan y vs LFY sí; tendencia no | holds |
| B7 | Ejecución 100 % local con datos confidenciales | Viable con "solo agregados al LLM" (D3) | holds |

**Qué nos haría parar:** hoja <98 % sin regla que explique; una cifra de Consulta distinta del motor; cambios recurrentes de esquema sin aviso.

## Up

[[00-reference-MOC]]
