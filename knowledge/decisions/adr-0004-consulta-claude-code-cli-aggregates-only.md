---
type: decision
title: "ADR-0004 Consulta vía Claude Code CLI, solo agregados"
slug: adr-0004-consulta-claude-code-cli-aggregates-only
status: active
last_updated: 2026-10-26
tags: [adr]
---
# ADR-0004 Consulta vía Claude Code CLI, solo agregados

## Contexto
El agente Consulta necesita un LLM, pero los datos son confidenciales (D3).

## Decisión
Aprobado por el usuario 2026-10-26: `claude -p` en modo headless con un servidor MCP local de solo lectura que devuelve agregados (max 200 filas). Nunca recibe Book1 en bruto. En Azure se sustituye por AzureOpenAI tras `ConsultaBackend`.

## Alternativas
| Alternativa | Por qué no / veredicto |
|---|---|
| Solo local con plantillas de pregunta | Sin lenguaje natural; no demuestra el valor de Consulta |
| API de LLM directa con el Excel | Rompe confidencialidad |
| Claude Code CLI + MCP, agregados (elegida) | Reutiliza licencia corporativa y herramientas deterministas |

## Consecuencias
Cada cifra viene de una llamada registrada (`logs/consulta.jsonl`); verificación post-respuesta; fallo explícito si no hay `claude`.

**Qué se vuelve más difícil:** Dependencia de que `claude` esté instalado y con sesión en el portátil; los flags exactos se verifican en el build; coste y latencia por pregunta (NFR-06); B4 sigue `weak` hasta medir el golden set.

## Evidencia
docs/design/02-PRD.md:165 (D3) · docs/design/02-PRD.md:88 (FR-11) · docs/design/03-TECHNICAL-DESIGN.md:166-180 · docs/design/03-TECHNICAL-DESIGN.md:216 · docs/design/10-VIABILITY.md B4, B7

## Up

[[00-decisions-MOC]]
