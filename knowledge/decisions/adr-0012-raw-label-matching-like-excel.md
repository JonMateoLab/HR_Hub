---
type: decision
title: "ADR-0012 Vistas: coincidir etiquetas raw como las dinámicas de Excel"
slug: adr-0012-raw-label-matching-like-excel
status: accepted
last_updated: 2026-10-26
tags: [decision, engine]
---

# ADR-0012 Vistas: coincidir etiquetas raw como las dinámicas de Excel

## Context
Las dinámicas de Excel agrupan elementos sin distinguir mayúsculas (Industrials = INDUSTRIALS) pero conservan los espacios finales ("Consumer " ≠ "Consumer"). El TDS §5.3 solo hablaba de datos normalizados. Para reconciliar celda a celda hay que replicar esa semántica (commit `d8da7c9`).

## Decision
Con `match: raw` (valor por defecto de las vistas generadas) las vistas agrupan por la columna `*_raw`, con clave `casefold()`, sin `strip`. Con `match: norm` se usan etiquetas normalizadas. La reconciliación usa `match_labels: casefold`, y solo aplica `strip` a nivel de comparación (diferencia de clase `label`).

## Alternatives
| Opción | Por qué no |
|---|---|
| Siempre normalizar (strip + alias) | Las hojas del PRD no cuadrarían: el PRD separa "Consumer " y "Consumer"; ocultaría la diferencia en lugar de explicarla |
| Coincidencia exacta sensible a mayúsculas | Duplicaría Industrials/INDUSTRIALS, que Excel fusiona |

## Consequences
**Más fácil:** reconciliación 100 % en 10 de 12 hojas y trazabilidad de la etiqueta original. **Más difícil:** el portal puede mostrar una etiqueta con espacio final o la variante de capitalización que ganó la primera aparición; hay que decidir si la presentación usa la etiqueta normalizada (pendiente, ver revisión 2026-10-26). Dos modos de coincidencia aumentan la superficie de test.

## Evidence
- `backend/app/engine/views.py:54`
- `backend/app/engine/views.py:103-117`
- `backend/app/engine/pivot_extract.py:189`
- `backend/app/engine/pivot_extract.py:262`
- `backend/app/engine/reconcile.py:119-123`
- Ledger: K-007, K-008, TDS §5.3

## Up
- [[00-decisions-MOC]]
