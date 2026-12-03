---
type: decision
title: "ADR-0045 Chargeability Monitor: la dimensión se llama Management Level Group, el escalafón manda en el orden (y el CL sale del dato), y el armazón pasa a un lateral"
slug: adr-0045-cargable-ladder-and-sidebar
status: accepted (2026-11-24)
last_updated: 2026-12-03
tags: [decision, cargable, ui, naming]
---

# ADR-0045 El escalafón y el lateral

> **Estado sobre la base del 2026-12-03** (ADR-0051): **portada a la base nueva**. El orden por senioridad es `ingest.LEVEL_ORDER` + `ingest.value_rank` + `views.sort_rows`, el único sitio donde se ordena una lista de filas, y lo usan Summary, Focus y Hours; las tablas de escalafón del front ya no llevan `initialSort` (`lib/filters.ts`, `isLadder`). Antes de portarlo, la base nueva sacaba los dos escalafones por FTE: «11-Analyst» salía antes que «5-Associate Director». El lateral de esta ADR lo cubre ahora `AreaShell layout="side"`, que es de todas las áreas y no solo de Chargeability.

Tres cosas que el portal hacía mal sin que ninguna fuera un error de cálculo: llamaba «Nivel de gestión» a una
dimensión que en la fuente —y en la conversación de negocio— se llama **Management Level Group**; ordenaba los niveles
**por tamaño**, de modo que una lista que se lee como un escalafón salía con Analyst arriba y Accenture Leadership
abajo (y en el Management Level, alfabéticamente, `10-Senior Analyst` antes que `5-Associate Director`); y daba a
**Calidad** una pestaña igual que a las vistas de negocio, cuando es una comprobación técnica del fichero.

## Decisión

1. **La dimensión se llama como en la fuente: Management Level Group.** En pantalla, en los títulos de tabla, en las
   alertas y en lo que escribe Consulta. `understand.py` ya aceptaba «management level group» como sinónimo al leer una
   pregunta, así que no cambia lo que se entiende, solo lo que se dice.
2. **El orden de presentación es el escalafón, y se decide en un solo sitio.** `views.sort_rows(rows, dim)` es la única
   función que ordena una lista de filas: por FTE descendente salvo en `level` y `mgmt_level`, que van por senioridad.
   La usan `views._grouped`, `views.tree`, `views.by_dimension`, `report._table` y `focus.focus`, así que las cuatro
   pantallas que enseñan niveles no pueden discrepar. En el front, la tabla **no reordena** un escalafón (sin
   `initialSort`), que si no el servidor ordenaba y el cliente deshacía.
3. **El career level sale del propio dato, no de una tabla escrita a mano.** El Management Level llega como
   `11-Analyst`, `12-Associate`…: el número ES el CL, así que `ingest.value_rank` lo lee del valor y solo mantiene a
   mano los dos que no lo traen (`Senior Managing Director` y `Managing Director`, por delante de cualquier numerado).
   Un CL nuevo se coloca solo; lo que no tiene sitio va al final y **nunca se descarta**, con un test contra los cortes
   reales que avisa si aparece un valor desconocido. Se descartó escribir el mapeo CL↔grupo (Accenture Leadership =
   CL1-2, Senior Manager = CL3-4…): no está en el extracto y sería una cifra inventada dentro del portal.
4. **Calidad deja de ser una sección.** Vive en el pie de página (y en Cargar, antes de publicar), con la frase de que
   es una comprobación técnica y no una vista oficial. No se borra nada: la página, la API y las alertas de calidad
   siguen donde estaban; lo que cambia es que no compite por atención con las cifras de negocio. **Mi panel** sigue el
   mismo camino (2026-11-24, tarde): son vistas que uno se guarda, no una vista de negocio, así que queda en el pie
   como «Mis vistas guardadas» y su página explica en una frase qué guarda (la pregunta, no la respuesta).
5. **El armazón es un lateral.** A la izquierda la marca, el periodo, el corte, las secciones y **el panel que aporte la
   página**; a la derecha, la pantalla entera para los números. El panel viaja por **portal** (`ui/SidePanel.tsx`), no
   por props: la página sigue siendo dueña de su estado y de sus enlaces, y `AppShell` no tiene que saber nada de Foco.
   Por debajo de `lg` el lateral vuelve a ser cabecera con las secciones en fila, porque en un portátil estrecho una
   columna fija se come el sitio de la tabla. **Corregido el 25/11 (ADR-0047 §7): en esa cabecera va solo el armazón**
   —marca, periodo, corte y secciones—, y el panel de la página se monta debajo del contenido; tal y como estaba, en un
   móvil había ~1.190 px de panel que atravesar antes de la primera cifra.
6. **Cada pantalla pone en ese lateral lo que elige QUÉ se mira, no lo que se mira.** Foco: el perímetro con sus
   filtros acumulados, las cuatro medidas del nodo y el selector de desglose (su centro arranca con el nombre del
   perímetro y sigue con «a dónde van las horas», los tres rankings y la tabla). Resumen: los filtros de país y
   servicio. Explorar: la lente (organización, Management Level Group, país, Management Level, job family, industria),
   con la misma forma que el «desglosar por» de Foco; la ruta del árbol y las cifras del nodo se quedan en el centro,
   porque son lo que se está mirando.
7. **El perfil del escalafón son DOS gráficos que comparten las filas** (`charts/LevelProfile.tsx`): distribución de FTE
   y desvío frente al objetivo. Nunca dos ejes en un gráfico: son escalas distintas (personas y pp). Cada barra lleva su
   número al lado y la tabla completa está debajo, así que el color no es nunca la única información.

## Consecuencias

- Una lista de niveles se puede leer de arriba abajo como lo que es. Antes había que buscar dónde estaba Leadership.
- El Management Level, que llegó a valer poco (solo venía relleno para Accenture Leadership, el 1,9 % del FTE), hoy
  cubre el 100 % y por fin se puede recorrer: Senior MD, MD y de CL5 a CL13.
- El portal deja de tener dos nombres para la misma cosa.
- Queda una tentación rechazada: usar el orden para contar una historia (peor primero). Para eso están las tres medidas
  del gap y la lista de prioridad del Análisis, que dicen con qué criterio ordenan.

## Alternativas descartadas

- **Ordenar por FTE y marcar el escalafón con un icono.** Sigue obligando a leer la lista dos veces.
- **Una tabla CL↔Management Level Group escrita a mano** para enseñar «Accenture Leadership (CL1-2)». No está en el
  dato; el portal no inventa cifras ni clasificaciones.
- **Quitar la página de Calidad.** La necesita quien publica un corte; lo que sobraba era su sitio, no la página.
- **Un lateral también por debajo de `lg`, con menú desplegable.** Más estado que mantener y un sitio menos donde leer
  la tabla. (Se mantiene: lo que se arregló en ADR-0047 §7 no es un desplegable, es dónde se monta el panel.)

## Up

[[00-decisions-MOC]]
