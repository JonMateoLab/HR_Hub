---
type: decision
title: "ADR-0013 Orden de filas: sortType de la dinámica o primera aparición"
slug: adr-0013-row-order-pivot-sort-or-first-appearance
status: accepted
last_updated: 2026-10-26
tags: [decision, engine]
---

# ADR-0013 Orden de filas: sortType de la dinámica o primera aparición

## Context
El TDS §5.3 dice "alfabético ascendente salvo `order`". Según las dinámicas y su caché, Excel conserva el orden de la caché (primera aparición en Book1) cuando la dinámica no declara `sortType`, y ordena por medida cuando lo declara con `autoSortScope` (commit `d8da7c9`).

## Decision
El extractor lee `sortType` y `autoSortScope` de cada `rowField` y escribe `sort` en el YAML. Si hay `sort`, se ordena por etiqueta o por KPI (ascendente/descendente), con la etiqueta como desempate. Si no hay, se conserva el orden de primera aparición en Book1. Nunca alfabético por defecto.

## Alternatives
| Opción | Por qué no |
|---|---|
| Alfabético por defecto (TDS original) | Ordena distinto que el PRD; el controller compara hojas visualmente |
| Orden fijo por vista en YAML a mano | Se desincroniza de la dinámica; ADR-0002 exige generar desde el PRD |

## Consequences
**Más fácil:** las hojas se leen igual que el PRD. **Más difícil:** el orden depende de la carga (si Book1 cambia el orden de filas, cambia el orden mostrado en vistas sin `sortType`); no es estable entre meses. Los tests de orden deben fijar filas sintéticas.

## Evidence
- `backend/app/engine/pivot_extract.py:157-165`
- `backend/app/engine/views.py:141-150`
- `backend/app/engine/views.py:226-229`
- Ledger: TDS §5.3

## Up
- [[00-decisions-MOC]]
