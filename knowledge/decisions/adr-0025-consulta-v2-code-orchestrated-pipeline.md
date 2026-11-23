---
type: decision
title: "ADR-0025 Consulta v2: pipeline orquestado por código (Planner, Data, Analyzer, Visualizer, Writer, Verifier)"
slug: adr-0025-consulta-v2-code-orchestrated-pipeline
status: accepted
last_updated: 2026-10-26
tags: [decision]
---

# ADR-0025 Consulta v2: pipeline orquestado por código (Planner, Data, Analyzer, Visualizer, Writer, Verifier)

## Context
En Consulta v1 una sola sesión `claude -p` lo hace todo: entender la pregunta, pedir datos, analizar, elegir el visual y redactar. El prompt explica cómo referenciar `make_chart`, pero no cuándo ni qué gráfico usar, así que lo improvisa el modelo. Solo la verificación está desacoplada (`verify.py`). El usuario preguntó (2026-10-26) si debíamos desacoplar y orquestar agentes.

## Decision
Pipeline **orquestado por código**, no agentes LLM que conversan entre sí:
1. **Planner** (LLM, salida JSON validada).
2. **Data Requester** (determinista, mediante el compilador semántico de ADR-0024).
3. **Analyzer** (determinista; descomposición de desviaciones, drivers, rendimiento frente a pequeñas cuentas, significancia; compartido con Diagnóstico y el futuro borrador del comentario de cierre).
4. **Visualizer** (política determinista en `config/visual_policy.yaml`: puente → waterfall Plan→Real; ranking → barras; composición → barras apiladas; valor → KPI; tendencia solo con más de un periodo).
5. **Writer** (LLM, sin herramientas, solo con evidencias y hallazgos; estilo del comentario del controller, K-071).
6. **Verifier** (determinista, reutiliza `verify.py`).

El prompt v2 explica qué es cada componente y por qué se eligió. v2 convive con v1 (`SPP_CONSULTA_VERSION`) y **solo se promociona** si iguala o mejora a v1 en el golden set (10 preguntas), saca ≥5/6 en las nuevas intenciones y no acepta ninguna respuesta sin verificar.

## Alternatives
| Opción | Por qué no |
|---|---|
| Un solo agente con herramientas (v1) | El análisis y el visual dependen de la improvisación del LLM; es difícil de testear y explicar |
| Orquestador LLM con varios agentes LLM | Más coste, latencia e imprevisibilidad; la mayoría de los pasos son validables y deben ser deterministas (Agent Design Playbook: complejidad × validabilidad) |

## Consequences
- **Más fácil:** testear por paso, inspeccionar el plan ("qué entendió"), reutilizar el Analyzer y el Visualizer, y cumplir por construcción que el LLM nunca calcula.
- **Más difícil:** dos llamadas LLM por pregunta, mantener los contratos tipados entre pasos y el refactor de `tools.py`.

## Evidence
- `backend/app/agents/consulta/prompts/v1/system.md` (la regla 5 solo dice cómo referenciar, no cuándo).
- `docs/design/06-EVALUATION.md` (regla de promoción).

## Promotion 2026-10-26
Golden set 16 preguntas (v2 con planner Haiku): original 9/10 (= v1), nuevas 6/6 (v1 2/6), 0 sin verificar aceptadas, p95 18,3 s (v1 25,4 s), coste 0,10 USD (v1 0,30). Regla cumplida (`evals/consulta/compare.py`): **v2 es el default**; v1 sigue disponible con `SPP_CONSULTA_VERSION=v1`. Q6 (Transportation en Mid Market) falla en ambas versiones: revisar el oráculo.

## Up
- [[00-decisions-MOC]]
