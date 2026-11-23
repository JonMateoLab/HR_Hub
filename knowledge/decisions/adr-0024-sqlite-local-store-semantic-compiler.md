---
type: decision
title: "ADR-0024 Almacén local SQLite y compilador de la capa semántica a SQL"
slug: adr-0024-sqlite-local-store-semantic-compiler
status: accepted
last_updated: 2026-10-26
tags: [decision]
---

# ADR-0024 Almacén local SQLite y compilador de la capa semántica a SQL

## Context
El motor carga `fact.parquet` en pandas en memoria al arrancar el API. Sirve para 13.026 filas de un mes, pero no escala a la "database" multimes que anuncia el controller (K-077). Además no se parece al destino en Azure (Postgres, ADR-0020) y deja la consulta al criterio de cada función. El usuario (2026-10-26) pidió SQLite en local, coherente con el resto de stores (conversaciones, seguimiento de Missing Rev).

## Decision
- `data/spp.sqlite` con las tablas `loads` y `fact`, indexada por `load_id`, tipo de fila y dimensiones principales.
- `FinancialsRepository.aggregate()` y `rows()` como única vía de acceso a datos.
- `app/semantic/` compila peticiones de métricas a SQL **parametrizado y compatible con Postgres**. Los guardarraíles se aplican al compilar: aditividad, nunca mezclar k$ y k€, MM-Cluster solo en MM-PRD y ámbito por tipo de fila.
- Las ratios se siguen calculando en `kpis.py` sobre sumas de grupo.
- Puerta: paridad celda a celda con el motor actual, reconciliación idéntica (99,25 %) y hash del export sin cambios.

## Alternatives
| Opción | Por qué no |
|---|---|
| pandas en memoria (actual) | No escala, no hay consulta real y no se parece a Azure |
| DuckDB | Columnar y rápido, pero añade una dependencia y un dialecto distinto; a este volumen SQLite basta y es coherente con el resto |
| Postgres local (Docker) | Fricción en el portátil; queda para Azure |

## Consequences
- **Más fácil:** cargar varios meses, depurar con SQL y migrar a Postgres reutilizando el mismo compilador.
- **Más difícil:** SQLite guarda por filas: si el volumen crece mucho (millones de filas), revisar índices o pasar a DuckDB/Postgres.

## Evidence
- Petición del usuario (2026-10-26).
- `docs/design/09-AZURE-ARCHITECTURE.md` (DDL de Postgres).
- `knowledge/decisions/adr-0020-*` (fact table en Postgres).

## Up
- [[00-decisions-MOC]]
