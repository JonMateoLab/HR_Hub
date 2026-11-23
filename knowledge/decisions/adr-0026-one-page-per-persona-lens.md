---
type: decision
title: "ADR-0026 Una página distinta por lente/persona"
slug: adr-0026-one-page-per-persona-lens
status: accepted
last_updated: 2026-10-26
tags: [decision, product, lenses]
---

# ADR-0026 Una página distinta por lente/persona

## Context
Las 5 lentes de Resumen usaban la misma plantilla y solo cambiaba el dato. El usuario (2026-10-26) señaló que cada persona necesita algo distinto. La presentación ya diferenciaba foco y tipo de acción por nivel (K-040), pero las notas de persona solo decían qué lente usa cada una, no qué decide.

## Decision
Cada lente es una página propia, construida desde su pregunta y sus decisiones (`docs/design/16-LENS-DESIGNS.md`):
- **CG Lead:** briefing de comité.
- **Top Clients:** salud de cuentas.
- **Clusters:** posición por industria.
- **Mid Market:** cumplimiento y eficiencia.
- **Responsable:** mi cartera, con tareas.

El API devuelve `layout` + `sections[]` con componentes del mismo catálogo que Consulta. Las señales de cuenta y cartera son reglas deterministas en `config/signals.yaml`, etiquetadas "señal, no predicción" y provisionales. Cada página pasa una puerta de persona sintética antes de darse por buena.

## Alternatives
| Opción | Por qué no |
|---|---|
| Una plantilla con filtros (lo actual) | Todas las páginas parecen iguales; obliga a cada persona a buscar su respuesta |
| Dashboard configurable por el usuario | Más coste; las preguntas por nivel ya son conocidas (K-040) |

## Consequences
- **Más fácil:** cada persona llega a su respuesta en ≤2 clics; las secciones reutilizan Analyzer, política visual y renderer.
- **Más difícil:** más contratos de sección que mantener; las señales necesitan validación de negocio (umbrales provisionales); la cobertura de backlog es aproximada con un solo mes.

## Evidence
- `docs/design/16-LENS-DESIGNS.md`
- `sources/vision/spp_presentation.html` (slide "Un modelo para cada nivel de gestión")
- `knowledge/product/persona-*.md`

## Up
- [[00-decisions-MOC]]
