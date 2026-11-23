---
type: decision
title: "ADR-0021 Consulta en Azure con Azure OpenAI y autenticación Entra"
slug: adr-0021-consulta-on-azure-openai
status: proposed
last_updated: 2026-10-26
tags: [decision, azure, consulta, confidentiality]
---

# ADR-0021 Consulta en Azure con Azure OpenAI y autenticación Entra

> **Nota (2026-10-27):** la identidad de *usuario* en Azure es ahora GitHub SSO ([[adr-0030-github-sso-authentication]]). Entra sigue siendo solo la identidad gestionada de servicio hacia Azure OpenAI; el resto de este ADR no cambia.

## Context
ADR-0004 aprobó Consulta con `claude -p` local y solo agregados, y prevé "en Azure se sustituye por AzureOpenAI tras `ConsultaBackend`". Un contenedor no tiene CLI ni sesión interactiva. Enviar agregados a un servicio de nube de Azure no estaba cubierto por la aprobación del CLI local. Hoy `ConsultaBackend` no existe como interfaz: `app/consulta/runner.py: run_consulta` llama a `agents/consulta/agent.py: answer()` (subproceso).

## Decision
Amplía ADR-0004 (no lo sustituye en local). Extraer la interfaz `ConsultaBackend` (M1) con `ClaudeCodeCli` y un `AzureOpenAI` nuevo, selector `SPP_CONSULTA_BACKEND`. `AzureOpenAI`: bucle de function calling con las mismas herramientas `ConsultaTools` en proceso (sin MCP), token de Entra de la identidad gestionada (`disableLocalAuth: true`, sin claves), SKU `DataZoneStandard` en West Europe, private endpoint. Invariantes intactos: solo agregados (<=200 filas), `verify.py` contra la sesión, fence de etiquetas, respuesta no verificada = oculta. **Requiere aprobación del data owner de SPP antes de M0**; estado `proposed` hasta entonces. El golden set (S3 >=8/10) se mide de nuevo sobre el modelo de Azure.

## Alternatives
| Opción | Por qué no / veredicto |
|---|---|
| `claude -p` dentro del contenedor | Sin CLI ni sesión interactiva; licencia ligada a un portátil |
| API de OpenAI/Anthropic públicas | Salen del tenant y de la residencia West Europe |
| Azure OpenAI dedicado + identidad gestionada (elegida) | Dentro del tenant, private endpoint, sin claves; coste por token medible |
| Sin Consulta en Azure | Pierde el valor central de Fase 1 |

## Consequences
- **Más fácil:** sin claves que rotar; mismo contrato de herramientas y de verificación.
- **Más difícil:** cambia el modelo, por lo que B4 vuelve a `weak` hasta medir el golden set (R9); disponibilidad y cuota del modelo por región/SKU (R4); por defecto Microsoft puede retener prompts para detección de abuso, y con datos Confidential conviene solicitar la exención (aprobación de Microsoft); los logs solo llevan hashes, nunca texto de pregunta o respuesta (R11); NFR-06 (<=0,10 EUR/pregunta) se mide con el modelo real.

## Evidence
- `docs/design/09-AZURE-ARCHITECTURE.md:17` (D6) · `:256-266` (§7) · `:327` (§10.3) · `:357,362` (R4, R9)
- `backend/app/consulta/runner.py:57` (`run_consulta`) · [[adr-0004-consulta-claude-code-cli-aggregates-only]] · [[adr-0006-llm-never-computes-numbers]]

## Up
- [[00-decisions-MOC]]
