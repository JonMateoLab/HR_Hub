---
type: product
title: "Escenarios fixture F1-F5"
slug: scenario-fixtures
status: active
last_updated: 2026-10-26
tags: [fixtures, testing]
---
# Escenarios fixture F1-F5

**Fuente:** PRD §3.

| id | Escenario | Qué prueba |
|---|---|---|
| F1 | Book1 de Sep FY27 real (camino feliz) | Todo S1-S5; demo completa |
| F2 | Book1 con una columna renombrada | La carga falla con el nombre exacto de la columna (FR-01) |
| F3 | Un perímetro sin desviaciones | **Estado vacío legítimo:** "Sin alertas: todo dentro de umbral", con los umbrales visibles (FR-09, TDS §6) |
| F4 | Solo Portugal (filtro país) | Filtros globales (FR-12) |
| F5 | Sub-CG = 0 | Calidad del dato (K-008, FR-02) |

**Nota F3:** un estado vacío no es un fallo; ocultar los umbrales activos sí lo sería. Un perímetro sin alertas debe poder distinguirse de uno que no se evaluó.

## Up

[[00-product-MOC]]
