---
type: architecture
title: "Modelo de datos"
slug: data-model
status: active
last_updated: 2026-10-26
tags: [data]
---
# Modelo de datos

**Fuente:** PRD §8 · K-001, K-004, K-006, K-030.

- **Hecho:** `fact_row` = una fila de Book1 (95 columnas), con `period` (FY27-Sep), `load_id` y `row_source` (columna B: MMB 9.120 / EAC 3.870 / Missing Revenues 36).
- **Dimensiones** (~27, K-006): Industry, Portfolio, G Bucket, Sub-CG, Sub-Ind, Cluster, Segment, Segment Classification-NEW, MM-Cluster, Country, Service Dimension, Service Group, Type of Work, Client Classification, Responsible Delivery. Jerarquía: Master Client L1, Customer, Master Contract, Contract, Parent WBS.
- **Medidas base:** Sales, Restated, PY, Plan; B/(W) estándar y Operations; Revenue (ídem); Contract CI (Plan, PY); backlogs Q1-Q4/FY/Next/Total; BD, BD Plan, BD Actual restated; Missing Revenues/CCI; CTD/EAC Rev/CI.
- **Unidades:** k$ en Sales/Revenue/CCI/backlog; k€ en Restated/PY (K-030). Ver `../domain/concept-k-usd-vs-k-eur.md`.
- **KPIs derivados:** fórmulas K-012 sobre sumas del grupo (K-013).
- **Estado editable:** `missing_rev_tracking` (contrato, ¿recuperable?, fecha, comentario, autor, timestamp).
- **Datos sintéticos:** ninguno en v1 (solo en fixtures unit, etiquetados).
- Un único mes hoy (K-003); el modelo admite N meses.

## Up

[[00-architecture-MOC]]
