---
type: engine
title: "Motor: Ingesta y calidad"
slug: engine-ingesta-calidad
status: active
last_updated: 2026-10-26
tags: [engine]
build_status: built
---
# Motor: Ingesta y calidad

**Estado de build:** built · **Fuente:** TDS §4 · FR-01, FR-02

## Propósito
Cargar un Book1, validar su esquema, normalizar etiquetas sin destruir el valor original y producir el informe de calidad del dato.

## Entradas
`.xlsx` con cabecera en la fila 1 (K-001), hoja `Sheet1`, 13.026 filas x 95 columnas.

## Algoritmo
1. `pandas.read_excel(engine="openpyxl")`; nombres de columna normalizados con `' '.join(c.split())` (el `\n` de "CTD\nRev" pasa a espacio).
2. Validación: el conjunto de columnas debe coincidir con `columns.yaml` (95). Error 422 con `missing`/`unexpected`. Métricas numéricas o vacías; vacíos = 0 en sumas.
3. Normalización no destructiva: columna `*_raw` por dimensión modificada, `strip()`, colapso de espacios, alias de `normalisation.yaml` (Industrials a INDUSTRIALS, Technology Services a TECHNOLOGY SERVICES, International Managed a Internat. Managed). El valor `0` se conserva y se etiqueta "Sin asignar (0)".
4. Reconciliar compara valores *raw*; las vistas de negocio usan normalizados salvo `match: raw`.
5. Calidad (`reports/dq.json`): (a) dimensiones 0/vacío con impacto en Sales/Rev/Plan; (b) familias de alias; (c) KPIs no definidos, umbral |GILC| > 10 = "GILC no significativo"; (d) filas con Month/Quarter = 0; (e) coherencia B/(W) estándar vs Operations.

## Configuración
`config/columns.yaml` (esquema + tipos), `config/normalisation.yaml` (alias, tabla versionada, nunca parche en código).

## Salidas
`fact.parquet` + `manifest.json` (sha256 del fichero, filas por `B`, periodo detectado = Quarter/Month mayoritario) + `dq.json`.

## Invariantes
- Carga inválida: se rechaza con el diff de columnas y se mantiene la carga anterior.
- Misma entrada, mismo `fact.parquet` (determinismo).
- Solo este motor conoce Excel.

## Anclas de ledger
K-001, K-003, K-004, K-007, K-008, A-001. Ver `../domain/concept-g-bucket.md`.

## Estado real (2026-10-26)
Hecho: 4 problemas DQ de S4 detectados en `/api/quality`. Decisiones: ADR-0011.

Evidencia de build: commits `06e2e2a` (carga, validación, normalización, DQ, ParquetRepository), `f4b62d4` (N/A como etiqueta, ADR-0011).

## Up

[[00-engines-MOC]]
