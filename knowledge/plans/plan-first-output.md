---
type: plan
title: "Plan: primer output (camino más corto)"
slug: plan-first-output
status: active
last_updated: 2026-10-26
tags: [plan]
---
# Plan: primer output (camino más corto)

Objetivo: la primera cifra real de punta a punta, antes de construir portal o agentes.

1. **Ingerir Book1** (`engine-ingesta-calidad`): validar 95 columnas, `fact.parquet`, `manifest.json`.
2. **KPIs** (`engine-prd-close`, `kpis.py`): fórmulas K-012 con tests de las cifras K-005 y del Apéndice B del TDS.
3. **Vista Sub CG** generada desde la dinámica (extractor mínimo para esa hoja).
4. **Informe de reconciliación**: Sub CG **215/215** (K-016); documentar las diferencias de K-017.
5. **CLI print**: imprimir el árbol de la vista y el informe en terminal.

Puerta: la reconciliación de Sub CG vuelve a dar 215/215 desde código, no desde la medición en sesión. Si no, se para (ver [[plan-not-now]] y [[master-plan]]).

Después: resto de hojas hasta 12/12, luego API y Diagnóstico.

## Up

[[00-plans-MOC]]
