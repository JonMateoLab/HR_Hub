---
type: decision
title: "ADR-0009 Historial de Consulta por usuario, identidad en un único punto"
slug: adr-0009-consulta-history-per-user
status: accepted
last_updated: 2026-10-26
tags: [decision, consulta, persistence, identity]
---

# ADR-0009 Historial de Consulta por usuario, identidad en un único punto

## Context
El usuario (2026-10-26) pidió guardar las conversaciones antiguas por usuario. En local no hay login; en Azure la arquitectura de BigDealHunter usa Easy Auth de Container Apps. Las respuestas contienen agregados de datos confidenciales.

## Decision
- `ConversationStore` tras una interfaz: SQLite en `data/consulta.sqlite` (local, fuera de git) y Postgres en Azure.
- La identidad se resuelve en un solo módulo del backend. En local: `SPP_USER` o el login del sistema operativo. En Azure: la cabecera de Easy Auth. El navegador nunca decide quién es el usuario.
- Cada lectura o escritura filtra por usuario; las conversaciones ajenas responden 404.
- Una respuesta reabierta muestra lo que se verificó en su momento, con la carga (`load_id`) sobre la que se calculó.

## Alternatives
| Opción | Por qué no |
|---|---|
| Guardar en `localStorage` del navegador | No es "por usuario" real, se pierde al cambiar de equipo y no migra a Azure |
| Usuario como parámetro del frontend | Suplantable; rompe la separación cuando haya varios usuarios |
| Recalcular las respuestas al reabrir | Cambiaría lo que el usuario vio; la trazabilidad exige mostrar lo verificado y su carga |

## Consequences
- **Más fácil:** migrar a Azure cambia la implementación del store y la fuente de identidad, no la API.
- **Más difícil:** hay datos confidenciales persistidos (agregados). Falta una política de retención y borrado: queda en `known-issues`.

## Evidence
- `docs/design/02-PRD.md` FR-14 · `docs/design/03-TECHNICAL-DESIGN.md` §7 (historial) y §8 (endpoints).

## Up
- [[00-decisions-MOC]]
