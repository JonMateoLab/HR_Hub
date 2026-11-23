---
type: decision
title: "ADR-0005 Proyecto en Documents, no en Desktop"
slug: adr-0005-project-in-documents-not-desktop
status: superseded
last_updated: 2026-10-27
tags: [adr]
---
# ADR-0005 Proyecto en Documents, no en Desktop

> **Sustituida por [[adr-0031-project-back-in-desktop-solutions]] (2026-10-27):** el bloqueo de lectura ya no se reproduce y el proyecto vuelve a `~/Desktop/Song/Solutions/SPPMonitor`.

## Contexto
macOS bloquea la lectura de `~/Desktop/Song/Solutions/SPPMonitor` para esta sesión (se puede escribir pero no leer) y el email `.eml` quedó ilegible.

## Decisión
El usuario eligió el 2026-10-26 `~/Documents/SPPMonitor`; se copiará a `Desktop/Song/Solutions/SPPMonitor` cuando se resuelva el permiso.

## Alternativas
| Alternativa | Por qué no / veredicto |
|---|---|
| Desktop | Bloqueado para lectura |
| Dar permisos de disco completo | Cambio de seguridad fuera de alcance |
| Documents (elegida) | Funciona hoy, sin cambiar permisos |

## Consecuencias
El build y el vault viven en Documents; el `.gitignore` cubre `../sources/`, `data/`, `exports/`.

**Qué se vuelve más difícil:** Hay que acordarse de la copia posterior a Desktop; la ruta difiere de la convención de Solutions.

## Evidencia
docs/design/02-PRD.md:151,166 (D4) · docs/design/01-PRODUCT-STRATEGY.md:79 (D4) · docs/design/01-PRODUCT-STRATEGY.md:76 (D1)

## Up

[[00-decisions-MOC]]
