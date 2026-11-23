---
type: architecture
title: "Contrato de API (FastAPI)"
slug: api-contract
status: active
last_updated: 2026-10-26
tags: [api]
---
# Contrato de API (FastAPI)

**Fuente:** TDS §8.

| Método | Ruta | Respuesta |
|---|---|---|
| POST | `/api/loads` (multipart o `{path}`) | `Load{id, period, rows_by_source, sha256, dq_summary}` |
| GET | `/api/loads/current` | Load |
| GET | `/api/quality` | DQReport |
| GET | `/api/views` · `/api/views/{id}?filters=…&path=…` | lista · ViewNode (árbol, profundidad 2 desde `path`) |
| GET | `/api/lenses/{lens}` | `{cards[KpiCard], view, alerts[]}` |
| GET | `/api/drill?view=…&path=…` | filas hijas + filas de Book1 (paginado) + fórmula |
| GET | `/api/alerts?level=…` | Alert[] |
| GET/PUT | `/api/missing-rev` | filas + tracking |
| POST | `/api/ask` | `{answer_md, tool_calls[], verified: bool}` |
| GET | `/api/reconciliation` | informe por hoja |
| GET | `/api/export.xlsx` | fichero |

`KpiCard{kpi, value, unit, vs_plan, vs_lfy, severity}`. Invariante: la API devuelve siempre la unidad con el valor.

Trazabilidad FR a TDS en el Apéndice A del TDS.

## Up

[[00-architecture-MOC]]
