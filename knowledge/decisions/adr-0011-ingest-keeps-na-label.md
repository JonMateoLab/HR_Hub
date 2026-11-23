---
type: decision
title: "ADR-0011 Ingesta conserva "N/A" como etiqueta"
slug: adr-0011-ingest-keeps-na-label
status: accepted
last_updated: 2026-10-26
tags: [decision, ingest]
---

# ADR-0011 Ingesta conserva "N/A" como etiqueta

## Context
Con los valores por defecto de pandas, el texto `N/A` de Book1 (Country / Location = "N/A") se leía como vacío y desaparecía de las agrupaciones. Excel lo trata como una etiqueta más (commit `f4b62d4`).

## Decision
`read_excel(..., keep_default_na=False, na_values=[""])`: solo una celda realmente vacía es faltante; `N/A`, `NA` y `None` son etiquetas.

## Alternatives
| Opción | Por qué no |
|---|---|
| Dejar los defaults de pandas | Pierde una etiqueta real y cambia los subtotales por país respecto al PRD |
| Reemplazar `N/A` por otro texto tras la carga | Parche opaco; rompe la comparación raw de la reconciliación |

## Consequences
**Más fácil:** las agrupaciones coinciden con las dinámicas de Excel. **Más difícil:** un `N/A` que fuera de verdad un dato faltante ya no se detecta como vacío; el informe DQ debe vigilar las columnas donde `N/A` es frecuente. Toda columna nueva con texto tipo `NA` se trata igual sin aviso.

## Evidence
- `backend/app/ingest/loader.py:37-39`
- `backend/tests/test_ingest.py:110-125 (regresión N/A)`
- `commit f4b62d4`
- Ledger: K-007, K-008

## Up
- [[00-decisions-MOC]]
