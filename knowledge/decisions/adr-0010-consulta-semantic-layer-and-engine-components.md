---
type: decision
title: "ADR-0010 Consulta: capa semántica única y respuestas con componentes generados por el motor (estilo A2UI)"
slug: adr-0010-consulta-semantic-layer-and-engine-components
status: accepted
last_updated: 2026-10-26
tags: [decision, consulta, semantic-layer]
---

# ADR-0010 Consulta: capa semántica única (`semantic_layer.yaml`) y respuestas con componentes generados por el motor (estilo A2UI)

## Context
El usuario (2026-10-26) preguntó si la ontología del agente es suficientemente buena y pidió componentes tipo A2UI en lugar de tablas. Evaluación:
- El conocimiento está disperso: ledger (K-012, K-050..K-061), `kpis.py`, YAML de vistas, lentes y alertas, y la capa semántica del flujo n8n (escrita para otra tabla).
- No hay sinónimos en español para Book1 ni alias de entidades (clientes, bloques de Responsable, clusters).
- No hay modelo de tiempo (solo una carga, Sep FY27).
- Nada impide que el LLM agrupe Cluster bajo Sub-Ind (K-058), sume columnas no aditivas (K-056) o mezcle k$ y k€.
- Las tablas Markdown escritas por el LLM contienen cifras que no vienen del motor, lo que viola ADR-0006.

## Decision
1. `backend/config/semantic_layer.yaml` es la **fuente única**: dimensiones y jerarquías válidas, medidas con unidad y aditividad, sinónimos ES/EN, alias de entidades, reglas de moneda y tiempo. La consumen las herramientas MCP (validación de argumentos: rechazan agrupaciones y agregaciones inválidas) y el prompt del sistema (se renderiza desde el YAML, no se escribe a mano).
2. Los componentes de interfaz los produce **el motor**: `table`, `kpi`, `chart`, `alert_list`, cada uno con `id` registrado en la sesión (herramientas `make_table`, `make_kpi`, `make_chart`, `get_alerts`). El LLM solo los referencia con un bloque ```` ```ui {"id": "..."} ```` ````; la API resuelve cada id y devuelve `components[]`.
3. Una tabla Markdown con cifras escrita por el LLM marca la respuesta como **no verificada**; un id desconocido, también.
4. Catálogo propio estilo A2UI ahora; valorar adoptar el protocolo A2UI real en la etapa Azure.

## Alternatives
| Opción | Por qué no |
|---|---|
| El LLM escribe las tablas en Markdown | Cifras tecleadas por el modelo; viola ADR-0006 y no se pueden verificar contra el motor |
| Adoptar ya el protocolo A2UI | Dependencia de un estándar joven y de un renderer externo antes de tener el catálogo mínimo; se reevalúa en Azure |
| Statu quo (conocimiento disperso) | El agente puede construir agrupaciones inválidas y no entiende el vocabulario del usuario |

## Consequences
- **Más fácil:** un único sitio donde corregir una definición; validación determinista de cada pregunta; todo número visible pasa por el motor; el renderer es parecido al de askLUKA (react-markdown + remark-gfm + prose) y añade `skipHtml`, enlaces internos y bloques verificados.
- **Más difícil:** mantener el YAML sincronizado con `kpis.py` y las vistas (hace falta un test de coherencia); catálogo de componentes que versionar; respuestas más rígidas (el LLM no puede improvisar una tabla); coste de migrar al protocolo A2UI si se adopta.

## Evidence
- `docs/design/15-KNOWLEDGE-LEDGER.md` K-012, K-050..K-061
- `backend/app/engine/kpis.py` (fórmulas y unidades), `backend/config/lenses.yaml`, `backend/config/alerts.yaml`
- `knowledge/decisions/adr-0006-llm-never-computes-numbers.md`, `knowledge/decisions/adr-0007-consulta-markdown-and-engine-charts.md`
- `docs/design/03-TECHNICAL-DESIGN.md` §7-§8

## Up
- [[00-decisions-MOC]]
