---
type: decision
title: "ADR-0031 Proyecto de vuelta en Desktop/Song/Solutions"
slug: adr-0031-project-back-in-desktop-solutions
status: accepted
last_updated: 2026-10-27
tags: [decision, environment]
---

# ADR-0031 Proyecto de vuelta en Desktop/Song/Solutions

## Contexto
ADR-0005 llevó el proyecto a `~/Documents/SPPMonitor` porque macOS bloqueaba la lectura de `~/Desktop/Song/Solutions/SPPMonitor` para Claude Code. El 2026-10-27 el usuario pidió trabajar en Desktop/Song/Solutions. Esa mañana se comprobó que la sesión lista, escribe y lee en `~/Desktop/Song/Solutions` y que otra sesión compila allí sin errores.

## Decision
- El proyecto vive en `~/Desktop/Song/Solutions/SPPMonitor`. Se movió con `mv` en el mismo volumen, sin procesos abiertos.
- `~/Documents/SPPMonitor` queda como enlace simbólico solo por compatibilidad.
- El `.venv` se recreó en la nueva ruta para que los shebangs no dependan del enlace.
- `make verify` pasa en la nueva ruta: 486 unitarios y 77 de datos reales.

## Alternatives
| Opción | Por qué no |
|---|---|
| Seguir en Documents | El usuario quiere la carpeta de Solutions, y el bloqueo ya no se reproduce |
| Copiar en lugar de mover | Dos copias divergentes del repo y de `data/` |

## Consequences
- **Más fácil:** una sola ubicación junto al resto de soluciones.
- **Más difícil:** si el bloqueo de macOS vuelve (TCC sobre Desktop), las lecturas fallarán con "Operation not permitted". En ese caso, volver a mover el proyecto y reabrir ADR-0005.

## Evidence
- Prueba de lectura y escritura del 2026-10-27.
- `make verify` en la nueva ruta.

## Actualización 2026-10-27 (tarde)
A petición del usuario, el proyecto se mueve a `~/Desktop/Song/Solutions/Internal Tools/SPPMonitor`, junto al resto de herramientas internas. `~/Documents/SPPMonitor` apunta ahora ahí. La ruta tiene un espacio: el `.venv` se recreó (uv genera shebangs `/bin/sh` compatibles) y `make verify` pasa desde la nueva ruta.

## Up
- [[00-decisions-MOC]]
