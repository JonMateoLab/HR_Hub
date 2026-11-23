---
type: decision
title: "ADR-0006 El LLM nunca calcula cifras"
slug: adr-0006-llm-never-computes-numbers
status: active
last_updated: 2026-10-26
tags: [adr]
---
# ADR-0006 El LLM nunca calcula cifras

## Contexto
Los controllers confían en cifras exactas; un LLM puede inventar o mezclar k$ con k€ (riesgo del PRD §12).

## Decisión
Todo cálculo es del motor determinista. El LLM (Consulta) solo llama a herramientas y redacta; cada número de su respuesta debe aparecer en un resultado de herramienta, si no se oculta como "no verificada".

## Alternativas
| Alternativa | Por qué no / veredicto |
|---|---|
| Chat con SQL libre sobre la tabla | Permite agregaciones erróneas y mezcla de monedas |
| LLM calcula sobre un extracto | Rompe determinismo y confianza |
| Solo herramientas deterministas (elegida) | Coherente con el no negociable 2 |

## Consecuencias
Determinismo byte a byte; golden set medible; Diagnóstico sin LLM en v1.

**Qué se vuelve más difícil:** Cada nueva pregunta que requiera un cálculo nuevo obliga a añadir una herramienta; menos flexibilidad que un chat libre.

## Evidencia
docs/design/02-PRD.md:18 · docs/design/02-PRD.md:46 · docs/design/02-PRD.md:149 · docs/design/02-PRD.md:182 · docs/design/03-TECHNICAL-DESIGN.md:177-179 · docs/design/01-PRODUCT-STRATEGY.md:41

## Up

[[00-decisions-MOC]]
