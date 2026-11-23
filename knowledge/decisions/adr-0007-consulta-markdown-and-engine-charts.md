---
type: decision
title: "ADR-0007 Consulta: Markdown renderizado y gráficos generados por el motor"
slug: adr-0007-consulta-markdown-and-engine-charts
status: accepted
last_updated: 2026-10-26
tags: [decision, consulta, frontend, charts]
---

# ADR-0007 Consulta: Markdown renderizado y gráficos generados por el motor

## Context
El usuario (2026-10-26) pidió que la conversación renderice Markdown (hoy se ve crudo: `##`, `**`) y que tenga gráficos. El no negociable 2 (el LLM nunca calcula cifras) y la verificación post-respuesta (03-TECHNICAL-DESIGN §7) se aplican también a lo que se dibuja.

## Decision
- `answer_md` es GFM y se renderiza con `react-markdown` + `remark-gfm`, sin HTML crudo.
- Los gráficos solo salen de la herramienta MCP `make_chart`: el motor calcula los valores y devuelve un `ChartSpec` con `id`. El LLM inserta un bloque ```` ```chart {"id": …} ```` ```` y nunca escribe valores. La API resuelve los ids contra el registro de llamadas; un id desconocido convierte la respuesta en no verificada.

## Alternatives
| Opción | Por qué no |
|---|---|
| El LLM escribe un JSON (Vega-Lite / Chart.js) con los datos | Permitiría que el LLM inventara o transformara cifras: rompe ADR-0006 |
| Renderizar HTML del LLM | Riesgo de inyección (los nombres de cliente son contenido no confiable) |
| Solo tablas Markdown | No cubre la petición del usuario |

## Consequences
- **Más fácil:** cada punto del gráfico es trazable a una llamada al motor; el gráfico hereda la verificación.
- **Más difícil:** el catálogo de gráficos está limitado a lo que `make_chart` sabe hacer (bar · line · stacked_bar · waterfall); un tipo nuevo requiere código en el motor.

## Evidence
- `docs/design/02-PRD.md` FR-13 · `docs/design/03-TECHNICAL-DESIGN.md` §7 (make_chart, formato de salida, render) · §8 `/api/ask`.

## Up
- [[00-decisions-MOC]]
