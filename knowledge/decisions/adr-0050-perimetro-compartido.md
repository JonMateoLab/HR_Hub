---
type: decision
title: "ADR-0050 El perímetro es uno para todo el portal: un nodo del árbol más cinco filtros que se le acumulan, el mismo vocabulario en todas las pantallas, y viaja con cada enlace"
slug: adr-0050-perimetro-compartido
status: accepted (2026-11-26)
last_updated: 2026-11-26
tags: [decision, cargable, perimetro, ui, confidencialidad]
---

# ADR-0050 Un solo perímetro, y viaja contigo

«Qué trozo de Iberia estoy mirando» estaba escrito **tres veces**, y las tres distinto:

- el **Resumen** cortaba por `country` y `l3`, dos columnas del extracto;
- **Foco** acumulaba un nodo del árbol (`path`) más cinco filtros de detalle;
- **Horas** y **Explorar** solo entendían el nodo.

Las consecuencias no eran estéticas. Pasar de Foco al Resumen **devolvía a Iberia entera**, porque el enlace no se
llevaba nada; «Digital Core» se escribía `l3=Digital+Core` en una pantalla y `path=Digital+Core` en otra, así que ni
copiando la URL se conservaba; y el Resumen solo sabía cortar por dos dimensiones de las seis. El empujón vino de
comparar con la demo de un compañero (ADR-0049), cuyo lateral ofrece los mismos filtros en todas las pantallas del
área: la idea es suya, la forma de aplicarla es nuestra.

## Decisión

1. **El perímetro vive en `app/cargable/perimeter.py`, y es uno.** Un **nodo del árbol** (`path`, con su ruta completa:
   «Digital Core > AI and Data») más los **cinco filtros de detalle** que se le ACUMULAN —nivel, país, Management
   Level, Job Family Group e industria—. Con él viajan las cuatro cosas que se deducen del perímetro y antes se
   calculaban por separado: a qué filas corresponde (`apply`), si le aplica un objetivo **oficial** (`scope_for`),
   cómo se nombra (`chips`, `label`) y qué se puede seguir eligiendo sin quedarse sin datos (`options`). Aquí no se
   calcula ninguna cifra: solo se eligen filas.
2. **El Resumen adopta ese perímetro y pierde el suyo.** `l3=` desaparece: un servicio es un nodo de profundidad 1.
   La tabla principal deja de ser «por l3 o por l4» y pasa a ser **los hijos del nodo**, que vale a cualquier
   profundidad —el árbol del extracto tiene L5 real— y en la raíz da exactamente las mismas filas que antes.
3. **Los «(directos)» no heredan el objetivo oficial del padre.** Cada hijo se agrupa por su **ruta**, no por su
   nombre, y la de los directos nunca es un servicio (`Digital Core > (directos)`), así que `with_effective_goal` les
   da el dinámico. Son un trozo del servicio, no el servicio. Y a las filas de directos no se les da ruta en el
   payload: no son un nodo al que se pueda entrar, y la pantalla no debe ofrecer un enlace a un sitio que no existe.
4. **Cada tabla ignora su propio filtro, porque es donde se elige esa dimensión.** Con España puesto, la tabla de
   países la sigue enseñando entera (y lo dice); si aplicara el filtro, tendría una sola fila y no habría desde dónde
   cambiar de país. Lo mismo con Management Level Group. El total de cada tabla es el del perímetro **sin** ese
   filtro, que es con lo que hay que comparar sus porcentajes.
5. **El perímetro viaja con cada enlace entre secciones**, igual que el periodo y el corte: `href()` arrastra las seis
   claves (`PERIMETER_KEYS` en `lib/cut.ts`). Cambiar de sección deja de ser cambiar de perímetro.
6. **Una sola pieza de interfaz lo dibuja** (`components/shell/Perimetro.tsx`): «Estás mirando» —las piezas con su
   aspa, y quitar un trozo del camino devuelve al nodo padre, no al total— y «Filtrar por» —lo que sigue existiendo
   con el resto puesto—. El Resumen y Foco usan la misma, y el servidor manda las dos cosas ya resueltas, idénticas en
   `/api/cargable/report` y en `/api/cargable/focus`.
7. **Lo que una pantalla no puede aplicar, lo dice.** Horas y Explorar entienden el nodo pero no los detalles: sus
   motores cortan por unidad. Con un detalle puesto sale un aviso que lo nombra (`PerimetroNoAplica`). Callarlo sería
   lo peor de los dos mundos: el perímetro viaja, la pantalla lo ignora y las cifras no cuadran con las de la sección
   anterior sin que nada lo explique.
8. **Una unidad que no se publica tampoco se alcanza escribiendo su ruta.** La guarda (`perimeter.check`) vive donde
   vive el perímetro, así que vale para todas las pantallas. Antes la comprobaba **solo el Resumen**: en Foco,
   `?path=Commercial` entraba y la pantalla la enseñaba entera, con sus cifras y su evidencia. El mensaje es el mismo
   que para un nodo inexistente, a propósito: así no se puede distinguir una unidad oculta de una que no existe.
9. **`l3=` no se mantiene como alias.** El portal nunca se ha publicado fuera de esta máquina (ADR-0049), no hay
   enlaces viejos que respetar, y un segundo nombre para lo mismo es exactamente lo que esta decisión quita.

## Consecuencias

- Elegir el perímetro una vez vale para el Resumen y para Foco, y se mantiene al cambiar de sección o al mandar la URL.
- El Resumen pasa de dos dimensiones a seis, sin un motor nuevo: las calcula el mismo `aggregate` de siempre.
- **El Resumen y Foco ya no pueden discrepar**: misma selección, mismo objetivo y misma procedencia del objetivo.
  Medido sobre el corte del 15/11, cuatro perímetros distintos dan la misma cifra, el mismo FTE y el mismo
  `goal_source` en las dos pantallas (`test_cargable_perimeter.py`).
- Una fila del Resumen ya no se identifica por su columna (`l3`) sino por su ruta (`path`), así que las pruebas que
  comparaban filas con `views.by_service` comparan ahora **cifra a cifra** y no el diccionario entero.
- Horas y Explorar quedan a medias a propósito: entienden el nodo y avisan de lo demás. Llevarles el perímetro
  completo obliga a tocar `views._subtree`, que usa medio portal, y eso es un cambio aparte.

## Alternativas descartadas

- **Dejar que cada pantalla conserve su vocabulario y traducir en el front.** Es un tercer sitio donde «Digital Core»
  significa algo, y el que se olvida de actualizar.
- **Que el perímetro lo mantenga el armazón en memoria** (un contexto de React) en vez de la URL. Se pierde al
  recargar, no se puede mandar por correo y rompe el botón de atrás, que es justo lo que la URL resuelve.
- **Aplicar el filtro de país también a la tabla de países** (y el de nivel a la suya). Coherente sobre el papel e
  inservible en la mano: la tabla se queda con una fila y desaparece el sitio donde se cambia de país.
- **Mantener `l3=` como alias de `path=`.** Dos nombres para lo mismo, que es el problema que se está quitando.
- **Dar a los «(directos)» el objetivo oficial de su servicio.** Es el objetivo de TODO el servicio: dárselo a un
  trozo lo haría parecer en objetivo cuando no se sabe.
- **Llevar el perímetro completo a Horas y Explorar en el mismo cambio.** `views._subtree` lo usan la mitad de las
  vistas; tocarlo al final de un cambio grande es cómo se rompen las cifras.

## Up

[[00-decisions-MOC]]
