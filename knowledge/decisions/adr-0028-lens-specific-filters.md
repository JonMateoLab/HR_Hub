---
type: decision
title: "ADR-0028 Filtros propios de cada lente: perímetro y dato"
slug: adr-0028-lens-specific-filters
status: accepted
last_updated: 2026-10-27
tags: [decision, product, lenses, filters]
---

# ADR-0028 Filtros propios de cada lente: perímetro y dato

## Context
Los 5 filtros globales (País, Service Dimension, Service Group, Trimestre/Mes, G Bucket) no sirven para lo que cada líder mira: en Responsable no se podía elegir el responsable ni su Sub-Ind; en Mid Market no se podía elegir el segmento (Accenture Edge / ELE) ni el MM-Cluster. La lente ya tenía `?block=` para sus secciones, pero Alertas no lo conocía.

## Decision
1. **Un filtro por dimensión natural de la lente**, los mismos en `/lens/<lente>` y `/alerts?lens=<lente>`, como parámetros planos de URL y de API (no dentro del JSON `filters=`, que sigue siendo global):

| Lente | Filtro (clave) | Tipo | Columna Book1 |
|---|---|---|---|
| Responsable | Responsable (`block`) | perímetro | selecciona la parte `responsable-<bloque>` (NS, JMP, AM, JC, BP, AG, MO) |
| Responsable | Sub-Ind (`sub_ind`) | perímetro | `Sub-Ind` (dentro del bloque) |
| Mid Market | Segmento (`segment`) | **dato** | `Segment Classification-NEW` (Accenture Edge / ELE) |
| Mid Market | MM-Cluster (`mm_cluster`) | perímetro | `MM-Cluster` |
| Clusters | Sub-Ind (`sub_ind`) | perímetro | `Sub-Ind` |
| Clusters | Cluster (`cluster`) | perímetro | `Cluster` |
| Top Clients | Cliente (`client`) | perímetro | `Master Client Level 1 Name` (bajo Top Client) |
| CG Lead | Sub-CG (`sub_cg`) | perímetro | `Sub-CG` |

2. **Motor.** Un filtro de lente es un filtro de filas sobre su columna, mezclado con los globales antes de agregar (`merge_filters`: se intersecan con los filtros de página de la vista). Todo (cifras, secciones, alertas, contribuyentes) se recalcula en el motor; el frontend solo pinta. `block` no es filtro de filas: la lente construye siempre sus 7 bloques (comparación con pares) y la página/alertas eligen uno. La caché de lentes y de vistas incluye los filtros de lente en su clave (más `config_version()`).
3. **Perímetro vs dato.**
   - *Perímetro* (la dimensión es un nivel de jerarquía de la lente): la lente se restringe a un subárbol. Las alertas de un nodo dentro del perímetro llevan exactamente las cifras de siempre. Un nodo *por encima* del nivel del filtro (p. ej. "Total NS" con Sub-Ind = LS) pasa a ser el total de la porción: se re-evalúa con las mismas reglas sobre las filas filtradas y su ubicación lo dice (`Total NS · Sub-Ind LS`). No se descartan: en Responsable y Top Clients las reglas solo existen en el nodo raíz/bloque, así que descartar los ancestros dejaría siempre cero alertas.
   - *Dato* (segmento): filtro de filas que cambia el dato (no es un nivel de la dinámica que se pueda "entrar"): todo el árbol y todas las alertas se recalculan, igual que un filtro global; la ubicación de los totales lo dice (`Total Mid Market · Segmento ELE`).
4. **Alertas de control** (coherencia Summary/Sub CG, reconciliación) juzgan el cierre PRD completo: no se muestran en una lente con filtro de lente activo.
5. **Opciones reales**: `GET /api/lenses/{lente}/filters` → `[{key, label, kind, options:[{value,label}]}]`, leídas del árbol de la vista de la lente (nunca inventadas), con la etiqueta de negocio ("0" → "Pequeñas cuentas (sin cliente)"). Los filtros dependientes se acotan por el padre (Sub-Ind del bloque elegido, Cluster del Sub-Ind elegido). Un valor que no es opción es 422; un parámetro de otra lente se ignora (un enlace viejo no rompe).
6. **UI.** Después de un divisor en la FilterBar, solo en la pestaña de la lente; cambiar de pestaña descarta los filtros que no aplican (los globales se conservan); chips y "Quitar filtros" los cubren; cambiar un padre vacía sus dependientes. En la página de Responsable los chips de bloque siguen siendo el selector visual y leen/escriben el mismo `block`.

## Consequences
- Los enlaces "Ver desglose" llevan solo los filtros globales: el Explorador no conoce los de lente, así que con Segmento activo el desglose muestra el nodo sin el filtro de segmento (ISSUE-024).
- En Responsable, el `alerts` de la página ahora es solo el del bloque elegido (antes los 7 bloques mezclados mientras `my_alerts` ya era del bloque).
- Identidad comprobada: Σ alertas de los 7 bloques = alertas de la lente sin filtro.

## Evidence
- `backend/app/api/filters.py` (`LENS_FILTERS`) · `backend/app/api/lens_filters.py` · `backend/app/api/lenses.py` (`_alerts`, `_slice_suffix`)
- `backend/tests/api/test_lens_filters_synthetic.py` · `backend/tests/lenses/test_pages_real.py` (Edge 10.228,60 k$; NS 9.670,91 k$)
- `frontend/src/components/ui/LensFilters.tsx` · `frontend/tests/lens-filters.spec.ts`

## Up
[[00-decisions-MOC]]
