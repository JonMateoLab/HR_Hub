---
type: engine
title: "Motor: Agente Consulta (Claude Code CLI + MCP)"
slug: engine-consulta
status: proposed
last_updated: 2026-10-26
tags: [engine, spec]
build_status: in progress
---
# Motor: Agente Consulta (Claude Code CLI + MCP)

**Estado de build:** in progress · **Fuente:** TDS §7 · FR-11 · NFR-06

## Propósito
Responder preguntas en lenguaje natural con cifras exactas llamando a herramientas deterministas del motor. El LLM explica, no calcula.

## Entradas
Pregunta; servidor MCP `spp` (stdio, solo lectura); prompt v1 versionado.

## Algoritmo
`claude -p "<pregunta>" --output-format json --mcp-config config/mcp.json --allowedTools "mcp__spp__*" --append-system-prompt-file app/agents/consulta/prompts/v1/system.md` (flags a verificar con `claude --help`), invocado por `POST /api/ask` como subproceso con timeout 60 s.

Herramientas MCP: `list_dimensions`, `list_values`, `get_kpis`, `get_view`, `top_contributors`, `get_alerts`, `explain_kpi`. Devuelven agregados (max 200 filas), nunca filas completas de contrato.

**Verificación post-respuesta:** cada número de la respuesta debe aparecer en un resultado de herramienta de la misma sesión (con redondeo); si no, "no verificada" y se oculta. Sin fallback silencioso.

## Configuración
Prompt v1 (semántica y sinónimos de K-032, reglas de moneda K-030, "si no hay herramienta, di que no lo sabes"); interfaz `ConsultaBackend` con `ClaudeCodeCli` (local) y `AzureOpenAI` (migración).

## Salidas
`{answer_md, tool_calls[], verified}`; log en `logs/consulta.jsonl`. Fallo: "Consulta no disponible: <motivo>", nunca una cifra. Coste <= 0,10 EUR/pregunta.

## Invariantes
- Toda cifra procede de una llamada a herramienta registrada.
- Etiquetas del dato = contenido no confiable.
- Golden set >=8/10 (S3); una cifra distinta del motor = no se promociona.

## Anclas de ledger
K-030, K-032, B4 (weak hasta medir). Ver ADR-0004 y ADR-0006 en `../decisions/`.

## Estado real (2026-10-26)
Decisiones: ADR-0006, ADR-0007, ADR-0009, ADR-0010 (capa semántica + componentes). Golden set aún no medido.

Evidencia de build: código sin comitear en `backend/app/agents/consulta/` y `backend/app/consulta`; historial FR-14 en `3fffcad`; frontend chat en `20d6b1e`, `8a90b11`.

## Up

[[00-engines-MOC]]
