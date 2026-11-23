---
type: decision
title: "ADR-0037 Portal como escaparate de capacidades; ideas en pizarra (retira /ideas)"
slug: adr-0037-portal-as-showcase-ideas-on-whiteboard
status: accepted
last_updated: 2026-10-27
tags: [decision, product, scope]
---

# ADR-0037 Portal como escaparate de capacidades; ideas en pizarra (retira /ideas)

## Contexto
`/ideas` (formulario, matriz valor × facilidad, exportación CSV/Markdown, precarga de la reunión del 26/10) se construyó para recoger ideas durante la sesión presencial de Castellana. El usuario ha decidido que las ideas se recogerán en una pizarra y que el portal debe ser una herramienta de **escaparate** ("demostrar a lo que podemos llegar"), no una herramienta de sesión.

## Decision
- Se **retira la función de ideas**: ruta `frontend/src/app/ideas`, `components/ideas`, la entrada de menú "Ideas (sesión)", su spec de Playwright (`tests/ideas.spec.ts`); en el backend, el router `/api/ideas`, el paquete `app/ideas` y `tests/api/test_ideas.py`. El historial de git conserva el código.
- `data/ideas.sqlite` (ignorado por git) no se borra; queda huérfano en disco y puede eliminarse a mano.
- La demo (`docs/session/castellana-demo-guion.md`) termina en el menú **Agentes**: Consulta y Diagnóstico (Fase 1, vivos) y Previsión, Simulación, Estrategia, Talento y Seguimiento (Fases 2-3) como "a lo que podemos llegar". Las ideas del grupo van en la pizarra.
- El portal sigue sin escribir en los sistemas origen; lo único que guarda es local (Missing Rev, historial de Consulta, configuración, usuarios).

## Alternatives
| Opción | Por qué no |
|---|---|
| Mantener `/ideas` oculto del menú | Código y API sin uso que mantener y auditar |
| Mantener `/ideas` como bloc de notas del equipo | Contradice el propósito de escaparate; la pizarra lo cubre sin software |

## Consequences
- **Más fácil:** el portal cuenta una sola historia (capacidades), menos superficie de API y de pruebas.
- **Más difícil:** las ideas de la sesión no quedan en el portal ni se exportan; se fotografía y consolida la pizarra.
- La matriz valor × facilidad y la precarga del 26/10 solo existen ya en el historial de git.

## Up
[[00-decisions-MOC]]
