---
type: decision
title: "ADR-0020 Tabla fact ancha en Postgres frente a Parquet en Blob"
slug: adr-0020-postgres-wide-fact-vs-parquet-blob
status: proposed
last_updated: 2026-10-26
tags: [decision, azure, data]
---

# ADR-0020 Tabla fact ancha en Postgres frente a Parquet en Blob

## Context
Hoy `ParquetRepository` guarda cada carga en Parquet (107 columnas de datos) y la API carga la tabla completa en un DataFrame (`get_fact`); Postgres no aporta consultas parciales. ADR-0001 y K-043 fijan Postgres como destino por conversaciones y tracking relacionales. Falta decidir dónde vive `fact` (13.026 filas x 109 columnas por carga, una carga al mes).

## Decision
**Pendiente del test de paridad de M2** (estado `proposed`). Recomendación de 09: opción A, tabla `fact` ancha en Postgres (`double precision`, `row_no` para el orden, esquema y migración Alembic generados desde `columns.yaml`) más snapshot Parquet en Blob `loads/` como copia de auditoría y base del test de paridad. La opción B (Parquet en Blob como fuente de `fact`, Postgres solo para metadatos, tracking y conversaciones) es la salida si el coste del esquema ancho pesa más que su valor. Puerta: mismo hash de salida del motor (NFR-04) y reconciliación de las 12 hojas >=98 % (NFR-01) por ambos repositorios.

## Alternatives
| Opción | Por qué sí / no |
|---|---|
| A: `fact` ancha en Postgres + snapshot Parquet | Consultable y auditable con SQL, una sola historia de backup; coste: migración por cambio de Book1 y mapa de columnas |
| B: Parquet en Blob como fuente, Postgres solo metadatos | Paridad byte a byte trivial, Alembic más simple; dos almacenes con consistencia que mantener y sin SQL sobre los hechos |
| Azure SQL o Cosmos | Descartadas ya en 09 D2: fuera del módulo reutilizable de BDH y de ADR-0001 |

## Consequences
- **Más fácil (A):** SQL ad-hoc sobre los hechos y una sola política de backup/PITR.
- **Más difícil (A):** un cambio intencionado de Book1 exige migración Alembic generada y entrada nueva en `columns.yaml`; `NUMERIC` cambiaría el redondeo, por eso `double precision`; riesgo R5 (flotantes, orden, nulos) puede bloquear M2.
- **Más difícil (B):** dos fuentes de verdad y sin consulta de hechos en SQL.

## Evidence
- `docs/design/09-AZURE-ARCHITECTURE.md:13` (D2) · `:163-180` (§5.1) · `:230-232` (§5.4) · `:312` (M2) · `:358` (R5)
- `backend/app/repo/base.py` (`FinancialsRepository`) · [[adr-0001-local-first-stack-bigdealhunter]]

## Up
- [[00-decisions-MOC]]
