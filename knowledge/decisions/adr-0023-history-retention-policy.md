---
type: decision
title: "ADR-0023 Política de retención del historial de Consulta"
slug: adr-0023-history-retention-policy
status: proposed
last_updated: 2026-10-26
tags: [decision, history, retention, confidentiality]
---

# ADR-0023 Política de retención del historial de Consulta

## Context
ADR-0009 deja abierto que las conversaciones guardan agregados confidenciales (y preguntas con nombres de cliente) sin caducidad (ISSUE-011). 09 propone 180 días configurables y borrado real a petición (FR-14); el tracker mencionaba 90 días. El negocio todavía no ha decidido.

## Decision
`proposed`; **cierra el abierto de ADR-0009 cuando el negocio decida**, con el data owner de SPP, antes de M9 (piloto). Opciones: (a) 90 días desde la última actividad, (b) hasta fin del año fiscal, (c) solo borrado manual por el usuario. Sin decisión, el valor por defecto técnico es borrado manual (c) más parámetro `SPP_HISTORY_RETENTION_DAYS` desactivado. En cualquier opción: borrado real en `conversation`/`turn` (cascada) y el historial se trata con control de acceso C3 aunque guarde agregados.

## Alternatives
| Opción | Ventaja | Coste |
|---|---|---|
| 90 días | Menor exposición de datos; coherente con retención de logs | Se pierde contexto entre cierres mensuales (3 meses cubren un trimestre) |
| Fin del año fiscal | Alinea con el ciclo de cierre y con el comparativo anual | Exposición larga (hasta 12 meses) de nombres de cliente |
| Manual | Control del usuario, sin pérdidas sorpresa | Depende de la disciplina; los datos se acumulan |
| 180 días (propuesta de 09) | Término medio | Sin respaldo del negocio |

## Consequences
- **Más fácil:** un tope temporal reduce el riesgo R12 y la superficie de una fuga.
- **Más difícil:** hace falta un job de purga (Container Apps Job) y su prueba; las copias PITR de Postgres conservan lo borrado hasta 7/14 días y hay que documentarlo; la UI debe avisar de que las conversaciones caducan; el export o archivado antes de borrar queda fuera de alcance.

## Evidence
- `docs/design/09-AZURE-ARCHITECTURE.md:86` (§3.1) · `:328` (§10.4) · `:365` (R12)
- `docs/design/03-TECHNICAL-DESIGN.md` §7 (historial, "sin caducidad en v1") · [[adr-0009-consulta-history-per-user]] · ISSUE-011 en [known-issues](../reviews/known-issues.md)

## Up
- [[00-decisions-MOC]]
