---
type: decision
title: "ADR-0003 B/(W): replicar cada hoja y alertar la incoherencia"
slug: adr-0003-bw-variant-replicate-per-sheet
status: active
last_updated: 2026-10-26
tags: [adr]
---
# ADR-0003 B/(W): replicar cada hoja y alertar la incoherencia

## Contexto
Summary y SG usan B/(W) Plan Operations (Rev -5.284,67); el resto, la estándar (-5.372,28). El negocio no ha definido cuál es la oficial (D2).

## Decisión
Decisión del usuario 2026-10-26: replicar cada hoja tal cual (cada vista declara qué columna usa) y emitir una alerta de coherencia en la lente del Controller (FR-10).

## Alternativas
| Alternativa | Por qué no / veredicto |
|---|---|
| Unificar en estándar | Dejaría de reconciliar Summary y SG |
| Unificar en Operations | Dejaría de reconciliar 8 hojas |
| Replicar y alertar (elegida) | Reconcilia todo y expone la incoherencia en vez de esconderla |

## Consecuencias
Reconciliación 12/12 posible; la incoherencia es visible y accionable.

**Qué se vuelve más difícil:** Dos cifras de Rev B/(W) conviven en el portal y hay que explicarlo; cuando negocio decida habrá que cambiar vistas y regenerar.

## Evidencia
docs/design/02-PRD.md:164 (D2) · docs/design/01-PRODUCT-STRATEGY.md:25 · docs/design/15-KNOWLEDGE-LEDGER.md:35 (K-015) · docs/design/03-TECHNICAL-DESIGN.md:89,116

## Up

[[00-decisions-MOC]]
