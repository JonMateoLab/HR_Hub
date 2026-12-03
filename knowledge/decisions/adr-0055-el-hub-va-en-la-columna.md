---
type: decision
title: "ADR-0055 El hub va en la columna y cada escalafón es una puerta"
slug: adr-0055-el-hub-va-en-la-columna
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, portal, armazon, marca, escalafon]
---
# ADR-0055 El hub va en la columna y cada escalafón es una puerta

## Contexto

Dos cosas que solo se ven usando el portal, no leyéndolo:

1. **La cabecera se iba con el scroll.** La firma de la casa, «← All areas» y el bloque del área (icono + «Chargeability
   Monitor» + «Iberia») vivían en una barra superior que no está anclada. En cuanto se baja a las tablas —que es donde se
   pasa el rato— la pantalla deja de decir de qué área del hub se está leyendo. La **columna izquierda sí es pegajosa**
   (`lg:sticky lg:top-0`) y ya llevaba los filtros y los enlaces a las pantallas.
2. **El perfil por escalafón era un dibujo.** La ADR-0053 hizo que las filas de Management Level Group del Resumen
   llevaran a Foco, pero ese enlace estaba solo en la **tabla**; encima de ella está `LevelProfile`, que es lo primero
   que mira el ojo (nombre, chargeability, barra de FTE y desvío), y sus nombres no se podían pulsar. El camino existía
   y parecía no existir.

## Decisión

| Qué | Cómo |
|---|---|
| La casa y el área, en la columna | El armazón **no tiene barra superior**: arriba de la columna van `accenture >` y «← All areas» en una línea, y debajo el bloque del área. Como la columna es pegajosa, en cualquier vista y a cualquier altura se ve qué se está leyendo |
| Una sola forma | El armazón tenía dos (`layout="top"`, la barra de pestañas clásica, y `layout="side"`): la primera no la usaba ninguna área, así que se quitó con el `controls` que tampoco pasaba nadie. Un solo camino que mantener, y ningún área que elegir |
| La metodología, al final de la columna | Deja de ser un enlace suelto arriba a la derecha y cierra la columna, debajo de los enlaces a las pantallas. La columna pasa de 14 a 15 rem |
| Cada escalafón es una puerta | `LevelProfile` acepta `hrefFor` (y `linkTitle`): cada nombre abre **lo mismo que su tabla de debajo**. En el Resumen, Foco con ese nivel puesto; en Foco, el filtro por ese nivel |
| Cambiar de grupo sigue soltando el career level | El enlace del Resumen (`levelHref`) manda `mgmt_level: null`: las opciones de un CL solo existen dentro de su grupo (ADR-0054) |

## Alternativas
| Alternativa | Por qué no |
|---|---|
| Anclar la barra superior | Roba alto en todas las pantallas y repite lo que la columna ya tiene al lado; dos sitios que pueden discrepar |
| Dejar el área solo en la barra y añadir el nombre del hub en la columna | El nombre aparecería dos veces y la barra seguiría yéndose con el scroll |
| Dejar el perfil como dibujo y confiar en la tabla | El ojo va al dibujo: una puerta que está en otro sitio es una puerta que no se usa |
| Que el nivel filtrase dentro del propio Resumen | El Resumen ya enseña la tabla de niveles; lo que se busca al pulsar uno (a dónde van sus horas, quién va peor, su desglose por career level) está en Foco |

## Consecuencias

* Las cinco áreas comparten `AreaShell` y ya no eligen forma, así que **todas** ganan lo mismo (comprobado en
  Chargeability, HC Plan y Talent Acquisition). Un área que quisiera la barra de pestañas tendría que volver a
  escribirla; mientras ninguna la pida, no se mantiene de balde.
* En un portátil de 768 px de alto la columna mide más que la pantalla: tiene scroll propio y el enlace a la
  metodología queda al final de ese scroll. Es el precio de no robarle alto al contenido.
* En móvil la columna es un bloque encima del contenido y el orden es **marca → pestañas → filtros → metodología**.
* `LevelProfile` sin `hrefFor` sigue siendo el dibujo de antes: ninguna pantalla se rompe por no pasarlo.

## Evidencia

* `frontend/src/components/shell/AreaShell.tsx` — `identity`, `brand`, `methodology` y la columna.
* `frontend/src/components/charts/LevelProfile.tsx` — `hrefFor` / `linkTitle`.
* `frontend/src/components/pages/ReportPage.tsx` — `levelHref` (Foco con el nivel puesto, sin el career level anterior).
* `frontend/src/components/pages/FocusPage.tsx` — el perfil abre lo que abre su tabla (`rowHref("level", …)`).

## Up

[[00-decisions-MOC]]
