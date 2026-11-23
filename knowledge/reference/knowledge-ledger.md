---
type: reference
title: "Knowledge ledger (resumen)"
slug: knowledge-ledger
status: active
last_updated: 2026-10-26
tags: [ledger]
---
# Knowledge ledger (resumen)

Fuente canónica: `docs/design/15-KNOWLEDGE-LEDGER.md` (ruta relativa a `~/Documents/SPPMonitor/`). Cada hecho del PRD/TDS apunta a una fila K-/A-.

**Tiers:** `delivered` (hecho y usado en real) · `measured` (medido en sesión sobre datos reales) · `proposed` · `public` · `assumption`.

| Bloque | IDs | Contenido |
|---|---|---|
| A Datos de entrada | K-001..K-008 | Book1 13.026 x 95; hoja `database`; un mes; origen `B`; totales; ~27 dimensiones; calidad; Sub-CG = 0 |
| B Lógica PRD Close | K-010..K-020 | 12 hojas; 21 dinámicas; fórmulas; filtros; B/(W) Operations; reconciliación MM; diferencias; 7 bloques Responsable; Missing Rev; PRD cifrado |
| C Unidades y semántica | K-030..K-033 | k$/k€; GILC; patrón Q&A; uploader n8n |
| D Visión y contexto | K-040..K-045 | Modelo agéntico (proposed); brain candidate; mock de la maqueta; arquitectura BigDealHunter; lecciones de despliegue; value pools |
| E Supuestos | A-001..A-004 | Esquema estable; umbrales; códigos de Responsable; email |

**Lo que solo sabemos nosotros (7):** fórmulas y filtros extraídos del PRD cifrado (K-012, K-014); Book1 = hoja `database` (K-002); reconciliación celda a celda (K-016/017); semántica k$/k€ y GILC (K-030/031); patrón Q&A (K-032); problemas de calidad reales (K-007/008); mapeo Responsable (K-018).

## Up

[[00-reference-MOC]]
