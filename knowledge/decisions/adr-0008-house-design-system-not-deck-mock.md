---
type: decision
title: "ADR-0008 Portal con el sistema de diseño de la casa, no con la estética de la maqueta"
slug: adr-0008-house-design-system-not-deck-mock
status: accepted
last_updated: 2026-10-26
tags: [decision, frontend, design-system]
---

# ADR-0008 Portal con el sistema de diseño de la casa, no con la estética de la maqueta

## Context
La base del frontend (commit `f974c26`) copió la estética de la maqueta del portal de `spp_presentation.html`: fondo navy oscuro y morado Accenture `#A100FF` como acento. El usuario (2026-10-26) pidió usar nuestro sistema de diseño en lugar del de la presentación. Ese sistema (`deliver/references/design-system.md` §3, §8) prohíbe explícitamente el "dark mode AI" con acentos morados o cian brillantes y exige un acento desaturado.

## Decision
El portal adopta el sistema de diseño de la casa:
- light-default calmo con la paleta de §3, adaptada con un acento desaturado;
- tokens de dinero reservados a P&L;
- Geist con numerales tabulares;
- las reglas de layout §5 y la guía B2B de `product-ui-reference.md` (presets de `design-taste-frontend`, checklist de producto, ChurnSight como app de referencia, puerta de capturas antes/después).

La maqueta solo aporta la **estructura**: lentes por nivel, agentes en la barra lateral y tarjetas de estado.

## Alternatives
| Opción | Por qué no |
|---|---|
| Mantener la estética de la maqueta | El usuario la rechaza; viola design-system §3 y §8 |
| Tema dual oscuro/claro | Duplica el trabajo de verificación; light-default primero, el oscuro en todo caso después |

## Consequences
- **Más fácil:** coherencia con el resto de herramientas internas (ChurnSight, BigDealHunter) y lectura financiera más sobria.
- **Más difícil:** la demo se parece menos a la diapositiva 15 de la presentación; hay que explicar que la estructura es la misma.

## Evidence
- `docs/design/03-TECHNICAL-DESIGN.md` §2 (Estética, amended)
- `~/.claude/skills/deliver/references/design-system.md` §3 (palette), §8 (anti-slop)

## Up
- [[00-decisions-MOC]]
