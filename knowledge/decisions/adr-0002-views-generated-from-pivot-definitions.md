---
type: decision
title: "ADR-0002 Vistas generadas desde las definiciones de dinámicas"
slug: adr-0002-views-generated-from-pivot-definitions
status: active
last_updated: 2026-10-26
tags: [adr]
---
# ADR-0002 Vistas generadas desde las definiciones de dinámicas

## Contexto
El PRD Close son 21 tablas dinámicas con filtros, ocultos y campos calculados. Escribir 12 vistas a mano duplicaría lógica y haría la reconciliación un esfuerzo manual.

## Decisión
Un extractor lee las `pivotTable*.xml` del PRD de referencia desbloqueado y genera `config/views/*.yaml` versionados; el motor ejecuta esos YAML. Se regenera solo cuando cambia el PRD de referencia y se revisa el diff.

## Alternativas
| Alternativa | Por qué no / veredicto |
|---|---|
| Vistas a mano en código | Divergencia silenciosa y trabajo repetido por hoja |
| Leer valores del PRD y no recalcular | No es un motor; sin desglose ni trazabilidad |
| Generar desde dinámicas (elegida) | La reconciliación pasa a ser propiedad del sistema |

## Consecuencias
Sub CG reproducido 215/215 con este enfoque (K-016). Añadir un Client Group (FS, RES, CMT) cambia YAML, no código (PRD §13).

**Qué se vuelve más difícil:** Depende de un PRD de referencia desbloqueado y legible; el parser tiene artefactos (doble salto de índice de `pageField`, ISSUE-009); un PRD cifrado no sirve.

## Evidencia
docs/design/03-TECHNICAL-DESIGN.md:13 · docs/design/03-TECHNICAL-DESIGN.md:94-97 · docs/design/15-KNOWLEDGE-LEDGER.md:30-31,34 (K-010, K-011, K-014) · docs/design/10-VIABILITY.md B1

## Up

[[00-decisions-MOC]]
