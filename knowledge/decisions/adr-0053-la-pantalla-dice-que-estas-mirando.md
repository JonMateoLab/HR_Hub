---
type: decision
title: "ADR-0053 La pantalla dice qué estás mirando: el perímetro arriba, el escalafón con salida, la barra a su escala, las conclusiones en puntos y lo vacío fuera"
slug: adr-0053-la-pantalla-dice-que-estas-mirando
status: accepted (2026-12-03)
last_updated: 2026-12-03
tags: [decision, cargable, portal, lectura, marca]
---
# ADR-0053 La pantalla dice qué estás mirando

## Contexto

Seis cosas que el portal hacía y que, leídas en una reunión, costaban más de lo que valían:

1. **El filtro era invisible.** Clicas «Digital Core» en una tabla, la página recarga con otras cifras y **nada en
   pantalla se llama Digital Core**: el único rastro está en un desplegable del lateral, una línea entre cinco.
2. **El escalafón era una tabla muerta.** El Management Level Group del Resumen listaba seis filas que no llevaban a
   ninguna parte; para mirar un nivel por dentro había que ir al lateral, buscarlo y volver.
3. **La barra de no cargable estaba fijada al 20 %.** Iberia no cargable es el 14,8 %, así que la barra salía a tres
   cuartos y los tramos pequeños —MD&I, 0,04 %— no se veían.
4. **Las conclusiones eran tres renglones largos.** La posición global metía chargeability, objetivo, dinero, corte
   anterior y récord en una sola frase; «por debajo» y «por encima» eran tres nombres separados por puntos y coma.
5. **Salían filas de nadie.** Unidades que existen en el árbol pero que ese mes no tienen gente aparecían con un
   guion en todas las columnas y sin objetivo con el que compararlas.
6. **No parecía de la casa.** El acento era un violeta de sistema de diseño, correcto y anónimo.

## Decisión

| Qué | Cómo |
|---|---|
| El perímetro, arriba y en palabras | `SelectionBar`, en el armazón de Chargeability: una píldora por filtro puesto, cada una con su aspa, y «Total Iberia» cuando no hay ninguno. Quitar una unidad quita también las de debajo. No aparece en Consulta, que no corta por la selección |
| El escalafón con salida | Las filas de Management Level Group del Resumen llevan a **Foco con ese nivel puesto**, donde ya existe el desglose por Management Level (el CL del propio dato) |
| La barra a su escala | `CategoryBar` sin `scaleMax` toma como escala el **total de la propia selección**: la barra sale llena y el rótulo dice cuánto vale. Un `scaleMax` dado sigue siendo un suelo, nunca un techo |
| Conclusiones en puntos | `_summary` devuelve una frase de entrada y sus **puntos**: el dinero, el corte anterior y el récord dejan de ir pegados, y cada fila destacada es un punto |
| Lo vacío, fuera | `views.drop_empty`, aplicado en los cuatro sitios donde se arman filas: fuera la fila sin FTE, sin horas disponibles y sin horas cargadas. Una fila **con gente** y sin objetivo se queda: ahí sí hay algo que mirar |
| La marca | El acento pasa al morado de la casa (`#A100FF`, 5,3:1 sobre blanco, así que aguanta texto) y la firma es **tipográfica**: `Wordmark` compone el nombre en la fuente del portal con el signo en morado. Pie: «Accenture internal use only» |

## Alternativas
| Alternativa | Por qué no |
|---|---|
| Portar el perímetro compartido de la ADR-0050 | Dependía de un `filters.chips` del servidor y de un modelo de `path` que esta base no tiene; aquí los filtros ya están en la URL y se pintan en el cliente sin pedir nada |
| Una pantalla nueva dedicada al escalafón | Foco ya hace eso mismo para cualquier selección, pestaña de Management Level incluida: otra pantalla sería la misma con otro nombre |
| Redondear la escala de la barra al 5 % superior | Dos selecciones parecidas compartirían escala y se compararían de un vistazo, pero vuelve a dejar la barra a medias; se eligió el total exacto, con el rótulo como aviso |
| Quitar también las opciones de los desplegables que no dan a nadie | Las opciones se calculan sin el filtro de país, así que una opción «vacía» ahí puede no estarlo al cambiar de país: se deja para cuando las opciones se crucen de verdad |
| Meter el logotipo oficial | Un SVG de marca en una herramienta local es un problema de licencia y de assets; la firma tipográfica dice lo mismo sin reproducir nada |

## Consecuencias

* El contrato de `/api/cargable/report` cambia en dos sitios: cada conclusión lleva `points`, y la respuesta trae
  `head` (el periodo que se está leyendo) además de `headline`. Ninguna cifra cambia.
* Las filas que desaparecen **suman cero**, así que los totales siguen cuadrando con el informe oficial.
* El árbol (`views.tree`) también las quita, porque alimenta a Consulta y al recorrido de alertas y las dos tienen que
  enseñar lo mismo que las tablas. En el corte del 15/11 eso deja el contador «saltados por no tener objetivo» en 0
  —los 15 que había eran unidades vacías— **sin cambiar ni una alerta**: 21 alertas y 121 nodos evaluados, antes y
  después.
* Dos tablas que antes se leían igual ahora se leen distinto a propósito: la barra de una selección pequeña y la de
  Iberia ya no comparten escala. El rótulo lo dice en las dos.

**Qué se vuelve más difícil:** comparar de un vistazo dos barras de no cargable de pantallas distintas; hay que leer
el rótulo de la escala. Y el morado de la casa es un tono fuerte: cualquier elemento nuevo que lo use como fondo tiene
que comprobarse contra el texto que lleve encima.

## Evidencia

* `frontend/src/components/shell/Selection.tsx`, `frontend/src/components/shell/Wordmark.tsx` — las dos piezas nuevas.
* `backend/app/cargable/views.py` — `drop_empty` junto a `sort_rows`, los dos únicos puntos por donde pasan las filas.
* `backend/tests/cargable/test_cargable_report.py` — `test_the_conclusions_are_points_and_not_one_run_on_line`.
* Corte del 15/11/2026 con `l3=Digital Core`: antes salían cuatro L4 sin nadie (Cloud, Connected Solutions,
  Enterprise Platforms, IBM & Red Hat); ahora no salen y el total de Digital Core es el mismo.

## Up

[[00-decisions-MOC]]
