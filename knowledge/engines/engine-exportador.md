---
type: engine
title: "Motor: Exportador xlsx"
slug: engine-exportador
status: proposed
last_updated: 2026-10-26
tags: [engine, spec]
build_status: spec (not built)
---
# Motor: Exportador xlsx

**Estado de build:** spec (not built) · **Fuente:** TDS §5.5 · FR-05

## Propósito
Exportar el cierre calculado a `.xlsx` compatible con la distribución actual por email.

## Entradas
Vistas calculadas + manifest de la carga.

## Algoritmo
openpyxl, una hoja por vista, misma cabecera de columnas que el PRD, filas con sangría por nivel. Sin dinámicas reales: valores estáticos y hoja `_meta` (hash de carga, fecha, versión del motor). Incluye la hoja Missing Rev con los campos editables (FR-08).

## Configuración
Cabeceras desde `views/*.yaml`.

## Salidas
`exports/*.xlsx` (gitignored).

## Invariantes
- Determinista byte a byte: sin timestamps en celdas; `docProps` modified = timestamp de la carga.
- Las celdas numéricas coinciden con el motor.
- Pregunta abierta: ¿incluir dinámicas reales? v1: no.

## Anclas de ledger
K-010, K-019.

## Estado real (2026-10-26)
Pendiente: `GET /api/export.xlsx` y DoD de exportación.

Evidencia de build: sin código en `backend/app/engine/` (no existe `export.py`).

## Up

[[00-engines-MOC]]
