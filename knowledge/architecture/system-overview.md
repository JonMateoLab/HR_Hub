---
type: architecture
title: "Visión general del sistema"
slug: system-overview
status: active
last_updated: 2026-10-26
tags: [overview]
---
# Visión general del sistema

**Fuente:** TDS §1.

```
 Book1.xlsx ──► [Ingesta+DQ] ──► FinancialsRepository ──► [Motor PRD Close] ──► vistas (DataFrame)
  (data/inbox)    validate/normalise   (interfaz)             config/views/*.yaml      │
                                       ├ ExcelParquetRepo (local)                     ├► [Diagnóstico] → alertas
 PRD ref .xlsx ─► [Extractor de        └ PostgresRepo (Azure, v2)                     ├► [Reconciliación] → informe
                  dinámicas] → config/views/*.yaml                                    ├► [Exportador xlsx]
                                                                                       └► FastAPI ─► Next.js portal
                                                       claude -p ─► MCP server (tools sobre FastAPI/motor) ◄┘ Consulta
```

## Límites
- Solo la ingesta conoce Excel. El motor trabaja sobre un `pandas.DataFrame` con columnas canónicas. La UI habla solo con la API.
- Estado en `data/` (gitignored): `loads/<load_id>/fact.parquet`, `manifest.json` (hash, fecha, filas) y `missing_rev_tracking.sqlite`.

## Motores
Ver `../engines/00-engines-MOC.md`: ingesta-calidad, prd-close, reconciliación, exportador, diagnóstico, consulta.

## Notas hermanas
[[stack]] · [[data-model]] · [[api-contract]] · [[security-privacy]] · [[azure-migration]]

## Up

[[00-architecture-MOC]]
