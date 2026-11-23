---
type: meta
title: "Ontología"
slug: ontology
status: active
last_updated: 2026-10-26
tags: [meta]
---
# Ontología

## Tipos de entidad
persona · engine · concept · decision (ADR) · plan · review/issue · product · architecture · reference (ledger, viabilidad, fuente) · lens (vista por rol, descrita en product/ y engines/).

## Relaciones (en texto, no wikilinks entre ramas)
| Relación | Ejemplo |
|---|---|
| `consumed_by` | engine-diagnostico consumed_by lente CG Lead |
| `powered_by` | lente powered_by engine-prd-close |
| `defined_by` | vista defined_by dinámica del PRD (ADR-0002) |
| `decided_by` | stack decided_by ADR-0001 |
| `anchored_in` | engine anchored_in K-0xx del ledger |
| `explains` | concept-* explains una fórmula de kpis.py |
| `blocks` | ISSUE-NNN blocks thrust Tn |

## Reglas
Una fórmula vive en un solo concepto y en un solo punto de cálculo (`kpis.py`). Las unidades pertenecen al KPI, no a la pantalla.

## Up

[[00-index]]
