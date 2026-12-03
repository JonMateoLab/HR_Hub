---
type: decision
title: "ADR-0047 El armazón del Chargeability Monitor lleva la marca: una banda oscura de Accenture en el lateral, el cromo separado del papel, y cuatro familias de píldora que se distinguen por la forma"
slug: adr-0047-cargable-shell-brand-and-pills
status: accepted (2026-11-25)
last_updated: 2026-11-25
tags: [decision, cargable, ui, branding, accesibilidad]
---

# ADR-0047 La marca en el armazón y el idioma de las píldoras

El lateral de ADR-0045 resolvió **dónde** va cada cosa, pero salió plano: blanco sobre blanco, sin nada de Accenture
salvo una línea de texto, y con todas las píldoras iguales —redondas, borde gris, fondo gris—, de modo que había que
**leerlas** para saber cuál era un filtro que se podía quitar, cuál una opción que se podía elegir y cuál una etiqueta
que solo informaba.

## Decisión

1. **Una banda de marca, y es el único fondo oscuro del portal.** La cabecera del lateral va a sangre en `#460073`
   —el extremo oscuro de la familia Accenture— con el cuadro de la marca en blanco, el glifo en `#A100FF` (5,3:1
   dentro del cuadro) y el nombre en blanco (**13,9:1**; el «Accenture · Iberia» al 70 %, **7,2:1**). El morado oscuro
   deja de ser «solo la marca, nunca una superficie» (ADR-0045): **es una superficie, la del armazón**, y sigue sin
   tocar ninguna cifra. Debajo de `lg` la banda ocupa el ancho de la cabecera y el periodo y el corte bajan a su
   propia fila: la cabecera crece ~48 px en un móvil y a cambio la marca no compite con un desplegable.
2. **El cromo no es papel.** El lateral estrena su propia superficie, `--rgb-shell` `#F7F5FA`, un blanco frío que no es
   el lienzo del contenido (`#FAFAF9`, cálido) ni una tarjeta (`#FFFFFF`). La diferencia es mínima a propósito
   (1,04:1 y 1,08:1): no se ve como color, se nota como profundidad, y hace que cada `select` y cada píldora blanca
   de dentro se lean como algo que se puede tocar. Los rótulos de sección del lateral (`aside .eyebrow`) llevan el
   morado oscuro de la marca, **12,9:1** sobre el cromo.
3. **Cuatro familias de píldora, y lo que las separa es la forma, no el color** (`app/globals.css`, `@layer
   components`). El portal decía cuatro cosas distintas con el mismo aspecto; ahora cada una se reconoce de lejos:
   - `.pill-filter` — **un filtro puesto, que se puede quitar**: redonda, tinte de marca `#EDD6FF`, borde del morado
     oscuro al 45 % y un aspa. Texto `#460073` a **10,4:1**, su etiqueta al 70 % a 5,2:1.
   - `.pill-choice` — **una opción de un grupo donde manda una** (desglosar por, cortar por, categoría): redonda y
     hueca sobre el cromo; la elegida se rellena de acento (blanco sobre `#A100FF`, 5,3:1) y lleva `aria-current`.
   - `.pill-tag` — **una etiqueta que solo informa**: esquina recta, sin borde, fondo hundido y **tinta plena**
     (15,4:1), porque dice qué se está mirando y eso hay que poder leerlo.
   - `.pill-state` — **un estado o la procedencia de una cifra**: cuadrada y pequeña. Ahí viven ya la severidad de
     las alertas y el origen del objetivo, cada una con su familia de color y su icono.
4. **Un botón no es una píldora.** Lo que ejecuta algo —«Esta quincena», «Siempre el último corte», los ejemplos de
   Consulta— pasa a la forma de los botones (`--radius-md`), aunque esté en la misma fila que las píldoras. Antes eran
   redondos y se confundían con una opción.
5. **Las clases van en `@layer components`.** CSS sin capa gana siempre al CSS en capa, así que una píldora definida
   fuera de capa no se podría retocar con una utilidad suelta (`font-normal` en el origen del objetivo, por ejemplo).
   Dentro de la capa, Tailwind sigue mandando donde haga falta.
6. **El borde de la píldora hueca sigue siendo el de los controles** (`--rgb-border`, 1,4:1 sobre el cromo) y no se
   oscurece para llegar a 3:1. Una píldora se identifica por su texto y su relleno, no por su contorno; subirlo
   dejaría el lateral más pesado que cualquier otro control del portal. Lo que sí se midió y se subió es el borde del
   **filtro**, que sí necesita separarse del cromo: **3,3:1**.

7. **En un móvil, el panel de la página va detrás de las cifras.** ADR-0045 convirtió el lateral en cabecera por
   debajo de `lg` y se llevó con él **todo** el panel, así que en Foco había **~1.190 px** de filtros, medidas y
   selectores antes de la primera cifra. Ahora `AppShell` reserva **dos huecos** —`#panel-lateral` en la columna y
   `#panel-lateral-movil` entre el contenido y el pie— y `SidePanel` elige uno según el ancho, con el mismo corte que
   usa el armazón (`(min-width: 64rem)`). El contenido **existe una sola vez en el DOM**: son dos puntos de montaje,
   nunca dos copias, así que no hay nada duplicado para un lector de pantalla ni dos campos con el mismo nombre. Es la
   única media query que se escucha desde JavaScript en el portal, y se escucha porque un portal necesita un **nodo**,
   no una clase: no es estado de la página ni un menú que abrir y cerrar, y al cambiar el ancho el panel se muda sin
   recargar. El hueco del móvil es su propio `<aside>` etiquetado («Perímetro y filtros de la pantalla») y el del
   armazón se queda con «Navegación» a secas —antes decía «Navegación y perímetro», que en un móvil ya no es verdad—,
   de modo que las dos colocaciones son un *landmark* anunciado y sin solaparse, y los rótulos de sección siguen
   cogiendo el morado de `aside .eyebrow`. Medido: la cabecera baja de ~1.190 px a **162 px** y el título del contenido
   queda a 186 px.

## Consecuencias

- El portal se reconoce como de Accenture en el primer vistazo, y sigue sin haber color de marca encima de un número.
- «Estás mirando Spain» y «desglosar por país» ya no se parecen: una tiene aspa y tinte, la otra se rellena al elegirla.
- Hay un sitio único donde cambiar el aspecto de una píldora, y las cuatro familias están escritas con su razón.
- En un móvil se ve una cifra nada más abrir la pantalla, y los filtros siguen ahí, debajo, para quien los busque.

## Alternativas descartadas

- **El lateral entero en morado oscuro.** Es lo más «corporativo» posible y lo peor para lo que hay dentro: habría que
  rehacer el contraste de los selectores, las cuatro cifras del perímetro, los filtros y las píldoras, y el portal
  pasaría a tener dos mundos de color para la misma información.
- **Diferenciar las píldoras solo por color.** Falla en daltonismo y en una captura en blanco y negro, que es como
  viaja la mitad de estas pantallas en un correo.
- **Un token por cada píldora de cada pantalla.** Es lo que había de hecho, repetido a mano en seis sitios; el
  problema no era la falta de colores sino la falta de un idioma.
- **Plegar el panel en un `<details>` en el móvil.** Hace falta JavaScript igual (un `<details>` cerrado no se puede
  abrir desde CSS, y en escritorio tiene que estar siempre abierto), y encima añade un estado que el usuario puede
  dejar cerrado sin querer. Mover el nodo cuesta lo mismo y no deja nada que recordar.
- **Montar el panel en los dos huecos y esconder uno con CSS.** Duplica el contenido en el DOM: dos veces cada
  `<select>` con la misma etiqueta y dos veces cada enlace para un lector de pantalla.

## Up

[[00-decisions-MOC]]
