---
type: meta
title: "Convenciones del vault"
slug: conventions
status: active
last_updated: 2026-10-26
tags: [meta]
---
# Convenciones del vault

## Estructura
`00-index.md` (raíz) + 8 ramas: product, architecture, engines, domain, plans, decisions, reviews, reference. Cada rama tiene `00-<rama>-MOC.md`. `_meta/` guarda convenciones, ontología, plantillas y `audit.py`.

## Nombres
kebab-case, legibles, sin fechas (salvo diarios). Prefijos: `persona-pN-`, `engine-`, `concept-`, `adr-NNNN-`, `plan-`. El basename es único en todo el vault (los wikilinks resuelven por basename).

## Frontmatter (obligatorio)
```
type: persona|engine|concept|decision|plan|review|product|architecture|reference|moc|meta
title: "..."
slug: <igual que el nombre de fichero sin .md>
status: active|proposed|open|superseded|done|abandoned
last_updated: YYYY-MM-DD
tags: [a, b]
```
Opcional: `build_status` (engines: `spec (not built)`).

## Enlaces y escalonado estricto
- Cada nota (salvo `00-index`) tiene una sección `## Up` con **exactamente un** wikilink: su MOC de rama (los MOC apuntan a `[[00-index]]`).
- Un MOC enlaza solo a sus hijos directos + su Up. El índice raíz enlaza solo a los MOC.
- Sin wikilinks entre ramas desde notas hoja. Las referencias cruzadas se escriben como rutas relativas en markdown o en código, por ejemplo `../engines/engine-prd-close.md`.
- Una idea por nota; añadir toda nota nueva a su MOC.

## Idioma
Español (como PRD/TDS). Cifras con unidad (k$, k€, %, pp). Citar PRD §, TDS §, ids K-/A- del ledger y `fichero:línea` en ADRs.

## Auditoría
`python3 knowledge/_meta/audit.py` desde la raíz del proyecto. Código de salida = número de violaciones. Debe ser 0 tras cada edición.

## Up

[[00-index]]
