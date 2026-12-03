---
type: decision
title: "ADR-0056 Una sola cascada para los filtros de las cinco áreas"
slug: adr-0056-una-sola-cascada-de-filtros
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, portal, filtros, armazon, url]
---
# ADR-0056 Una sola cascada para los filtros de las cinco áreas

## Contexto

Las cinco áreas del hub (Cargable, HC Plan, Talent Acquisition, Attrition y Supply & Demand) guardan sus filtros en la
URL y cada una se había escrito la misma mecánica por su cuenta: leer cada clave de `useSearchParams`, copiar la query,
escribir los cambios, borrar lo que arrastran y llamar a `router.replace`. Cinco copias de lo mismo en `lib/filters.ts`,
`lib/hcfilters.ts`, `lib/talent.ts`, `lib/attrition.ts` y `lib/supply.ts`.

El problema no es el tamaño, es **dónde acababa la cascada** —la regla de que elegir un Org Unit suelta los de debajo,
que se eligieron dentro de él—:

| Área | Dónde vivía la cascada |
|---|---|
| Attrition | Dentro del `set`, mirando `AT_ORG_KEYS` |
| Cargable | En una función aparte (`clearedBy`) que **cada sitio que cambia un filtro tenía que recordar llamar** (la columna, la barra de selección, `filterHref`) |
| Talent | En cada select: `set({ l1: v, l2: null, unit: null })` |
| HC Plan | En cada select: `set({ org2: v, unit: null })` |
| Supply | No hay cascada (sus filtros se cruzan, no se anidan) |

Escrita en el select, la regla se olvida en el select nuevo: la pantalla no se rompe, se queda enseñando una unidad
dentro de un padre que ya no está seleccionado. Y las cinco columnas de filtros repetían también el marco —el título,
el botón «Clear filters» con sus quince clases y la nota de las hojas que no se cortan por la selección, escrita cuatro
veces palabra por palabra—.

## Decisión

| Qué | Cómo |
|---|---|
| Un solo sitio que mueve filtros | **`lib/urlfilters.ts`**: `useUrlFilters(keys, cascade?)` devuelve `values`, `any`, `set` y `clear`. Las cinco librerías lo usan y cada una se queda con lo suyo: qué claves tiene, qué cascada sigue y qué query pide su API |
| La cascada se declara, no se recuerda | `nested(["l1", "l2", "unit"])` dice que un escalafón suelta lo de debajo. Se pasa al hook **una vez**, al lado de las claves, y vale para todas las formas de cambiar un filtro: el select, la pulsación de una fila y la aspa de una píldora |
| Lo que el cambio nombra manda sobre la cascada | `applyFilters` no borra una clave que el propio cambio trae: un servicio elegido desde un L4 suelto añade el L3 **sin perder** ese L4 (la excepción de Cargable sigue siendo una línea) |
| Quitarlos todos es `clear()` | Desaparecen `NO_FILTERS` y los cuatro `set({ a: null, b: null, … })` escritos a mano, que había que ampliar cada vez que un área ganaba un filtro |
| El marco de la columna, una vez | **`components/shell/FilterPanel.tsx`**: título, los selects que le pasen, el botón de limpiar cuando hay algo puesto y la nota. `ASK_NOTE` deja de estar copiada en cuatro ficheros |

## Alternativas
| Alternativa | Por qué no |
|---|---|
| Un único `useFilters` para las cinco áreas, con todas las claves | Cada área tiene sus claves, su cascada y su query; un hook que las sepa todas es un sitio donde el filtro de un área puede tocar al de otra |
| Dejar la cascada en cada select y solo compartir el `set` | Es justo la mitad que se olvida: lo que se repite no es escribir la query, es acordarse de la regla |
| Un contexto de React con los filtros | La URL ya es el estado compartido (y lo que hace que una pantalla se pueda pegar en un correo); un contexto encima sería un segundo sitio donde mirar |
| Generar también los `<FilterSelect>` desde una descripción | Cada área enseña y esconde los suyos con sus propias condiciones (el país solo en algunos segmentos, el Org Unit 5 solo dentro del 4): la tabla que lo describiera sería más larga que el JSX |

## Consecuencias

* `-248 / +182` líneas en 13 ficheros, y la mecánica de la URL pasa de cinco copias a una.
* **Talent y HC Plan ganan la cascada de verdad**: antes la hacía el select que la recordaba; ahora la hace el hook,
  así que también la siguen los caminos que no pasan por el select.
* Las áreas que no la tenían (Supply) pasan el hook **sin cascada**: no se les inventa un anidamiento que su dato no tiene.
* Al limpiar, la URL se queda **sin `?`** en las cuatro áreas que usan `set` (HC Plan dejaba `?` colgando).
* `keys` y `cascade` tienen que ser constantes del módulo: son dependencias del `set` memorizado y un literal escrito en
  el render lo rehace en cada vuelta.
* Supply & Demand no tiene pantallas (sigue en pausa), así que su columna de filtros **no se ha podido comprobar en vivo**:
  solo compila y es el mismo marco que las otras cuatro.

## Evidencia

* `frontend/src/lib/urlfilters.ts` — `nested`, `applyFilters`, `useUrlFilters`.
* `frontend/src/lib/{filters,hcfilters,talent,attrition,supply}.ts` — cada área, sus claves y su cascada.
* `frontend/src/components/shell/FilterPanel.tsx` — el marco y `ASK_NOTE`.
* `frontend/src/components/shell/Selection.tsx` — la aspa de una píldora usa la misma regla que la columna.

## Up

[[00-decisions-MOC]]
