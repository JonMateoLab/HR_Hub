---
type: engine
title: "Motor: PRD Close (extractor + KPIs + vistas)"
slug: engine-prd-close
status: active
last_updated: 2026-10-26
tags: [engine]
build_status: built
---
# Motor: PRD Close (extractor + KPIs + vistas)

**Estado de build:** built · **Fuente:** TDS §5.1-5.3 · FR-03, FR-12

## Propósito
Calcular las 12 vistas del PRD Close desde `fact_row`, con sus filas, filtros, elementos ocultos y KPIs, definidas por YAML generado desde las dinámicas del PRD.

## Entradas
`fact.parquet`; PRD de referencia desbloqueado (OOXML) para el extractor; `config/views/*.yaml`.

## Algoritmo
**Extractor (`engine/pivot_extract.py`).** Lee cada `pivotTable*.xml` y obtiene hoja, nombre, `location`, `rowFields`, `pageFields` (selección + ocultos), ocultos de filas y `dataFields`. Cuidado: el índice `item` de un `pageField` apunta a `pivotField.items[i].x`, no a `sharedItems` (doble salto; si no, MM se lee "G2K" en lugar de "MM-PRD"). Escribe `config/views/<sheet>[-<block>].yaml`, versionado; se regenera solo si cambia el PRD de referencia y se revisa el diff.

**KPIs (`engine/kpis.py`).** Función pura `compute_kpis(sums) -> dict` con las fórmulas K-012 (CCI%, B2B, Sales/Rev GILC%, CCI% Plan, B/(W) Plan y LFY, RevTot, inclMR, BD B/(W), CTD/EAC CCI% LM), siempre sobre sumas del grupo (K-013). Cada KPI declara su unidad. Un punto de cálculo por cantidad mostrada.

**Vistas (`engine/views.py`).** Definidas por `filters` (include/exclude, incluyendo ocultos), `rows`, `hidden_row_items`, `columns`, `subtotals`, `grand_total`. Pasos: filtrar, `groupby(rows, dropna=False)`, subtotales por prefijos, `compute_kpis` por nodo, orden alfabético como Excel salvo `order`. Responsable: 7 vistas (K-018). SG: 3 vistas + 3 por país. Filtros globales antes que los de la vista.

## Configuración
`config/views/*.yaml` (generado), `config/lenses.yaml`.

## Salidas
Árbol `ViewNode{path, label, level, kpis, children}`.

## Invariantes
1. Suma de medidas base de los hijos = padre.
2. Grand total sin filtros = total MMB de Book1.
3. Ratios sobre sumas, nunca suma de ratios.
4. Nunca se mezclan k$ y k€.
5. Denominador 0 = 0 como Excel + flag DQ.

## Anclas de ledger
K-010, K-011, K-012, K-013, K-014, K-015, K-018. Ver `../domain/concept-bw-plan.md`, `../domain/concept-gilc.md`, `../domain/concept-cci-pct.md`.

## Estado real (2026-10-26)
Decisiones: ADR-0012 (raw), ADR-0013 (orden), ADR-0014, ADR-0016 (Summary), ADR-0017 (BD k€, supuesto A-005).

Evidencia de build: commits `04bcd39` (KPIs), `e8e14d5` (ZERO_EPS, ADR-0014), `d8da7c9` (extractor + vistas, 21 pivots), `bfd2a17` (Summary).

## Up

[[00-engines-MOC]]
