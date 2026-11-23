---
type: engine
title: "Motor: Reconciliación"
slug: engine-reconciliacion
status: active
last_updated: 2026-10-26
tags: [engine]
build_status: built (con brecha)
---
# Motor: Reconciliación

**Estado de build:** built (con brecha) · **Fuente:** TDS §5.4 · FR-04, FR-10 · NFR-01

## Propósito
Comparar cada hoja calculada con el PRD de referencia y explicar toda diferencia. Es la puerta de entrega: ninguna versión sale si baja del umbral.

## Entradas
Vistas calculadas + PRD de referencia (valores, hoja a hoja).

## Algoritmo
1. Localizar la fila de cabecera (la que contiene el nombre del primer `rowField`).
2. Emparejar filas por ruta de etiquetas (rellenando hacia abajo niveles superiores, como el diseño tabular de Excel) y columnas por nombre mostrado tras `strip()`.
3. Comparar con tolerancia 0,05 en importes y 0,005 en ratios. Excel `#DIV/0!` frente a motor `None` = coincidencia + flag DQ.
4. Clasificar cada diferencia: `reclasificación` (misma cifra en otro grupo hermano), `etiqueta` (alias/espacio), `desconocida`.

## Configuración
Tolerancias en config; umbral NFR-01 >=98 % por hoja con 100 % de diferencias explicadas.

## Salidas
`reports/reconciliation.md` + `.json` con % por hoja. Medición actual: Sub CG 215/215 (K-016, viabilidad B1). Sin PRD de referencia: "no disponible", nunca 100 %.

## Invariantes
- No se ajustan tolerancias para pasar.
- Una diferencia `desconocida` en una hoja <98 % detiene el build.

## Anclas de ledger
K-016, K-017, K-002. Ver `../domain/concept-mmb-extract.md`.

## Estado real (2026-10-26)
Medido en vivo: 10 de 12 hojas al 100 %, Cluster 98,36 %, MM 90,41 % (brecha documentada, ADR-0015, K-061). NFR-01 no se cumple en MM.

Evidencia de build: commits `e9f3aa6` (12 hojas celda a celda), `a3d9fa6` (lane de datos reales), `bfd2a17`.

## Up

[[00-engines-MOC]]
