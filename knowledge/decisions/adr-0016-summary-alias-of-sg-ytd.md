---
type: decision
title: "ADR-0016 Summary es un alias de sg-ytd"
slug: adr-0016-summary-alias-of-sg-ytd
status: accepted
last_updated: 2026-10-26
tags: [decision, engine]
---

# ADR-0016 Summary es un alias de sg-ytd

## Context
La hoja Summary no es una dinámica: son referencias de celda (`=+SG!AQ11…`) al bloque YTD de SG (K-021, ISSUE-008). Reconcilia 150/150 (commit `bfd2a17`).

## Decision
`views/summary.yaml` declara `source_view: sg-ytd` y se resuelve contra las definiciones; no tiene filtros, filas ni columnas propias. Hereda B/(W) Operations de SG (K-015). Las cabeceras renombradas de Summary se mapean en `reconcile.py`.

## Alternatives
| Opción | Por qué no |
|---|---|
| Definir Summary como vista independiente | Duplica filtros y se desincroniza de SG |
| Omitir Summary | Es la hoja que el lead abre primero (S1 exige las 12) |

## Consequences
**Más fácil:** una sola definición y Summary reconcilia por construcción. **Más difícil:** un cambio en SG-YTD cambia Summary sin aviso; y Summary muestra B/(W) Operations mientras las tarjetas del portal usan el estándar (ver ADR-0018 y revisión 2026-10-26).

## Evidence
- `backend/app/engine/views.py:65`
- `backend/app/engine/views.py:97-98`
- `backend/app/engine/views.py:170-172`
- `backend/config/views/summary.yaml`
- `commit bfd2a17`
- Ledger: K-015, K-021, ISSUE-008

## Up
- [[00-decisions-MOC]]
